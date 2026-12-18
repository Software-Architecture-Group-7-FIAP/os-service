"""Cotacao por HTTP e transporte SQS (moto)."""

import json
import time
from collections.abc import Iterator
from threading import Event

import boto3
import httpx
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws
from sqlalchemy import Engine
from sqlalchemy.orm import sessionmaker

from os_service.adapters.execution_client import ExecutionClient
from os_service.adapters.messaging import run_forever
from os_service.application.ports import ProductLine, QuoteLine
from os_service.config import Settings
from os_service.domain.exceptions import NotFoundError, UpstreamError, ValidationError
from os_service.main import create_app
from tests.saga.driver import Driver

QUOTE = {
    "lines": [
        {
            "kind": "product",
            "item_id": "p1",
            "name": "Óleo",
            "quantity": 4,
            "unit_price": "30.00",
            "total": "120.00",
        }
    ],
    "parts": [{"product_id": "p1", "quantity": 4}],
    "total": "120.00",
}


def _client(status: int, body: object) -> ExecutionClient:
    def respond(request: httpx.Request) -> httpx.Response:
        assert request.headers["X-Internal-Token"] == "token"
        assert json.loads(request.content)["products"] == [{"product_id": "p1", "quantity": 4}]
        return httpx.Response(status, json=body)

    return ExecutionClient("http://execution", lambda: "token", httpx.MockTransport(respond))


def test_quote() -> None:
    quote = _client(200, QUOTE).quote(["s1"], [ProductLine("p1", 4)])

    assert quote.total == "120.00"
    assert quote.lines == (QuoteLine("product", "p1", "Óleo", 4, "30.00"),)
    assert quote.parts == (ProductLine("p1", 4),)


@pytest.mark.parametrize(
    ("status", "error"),
    [(404, NotFoundError), (422, ValidationError), (500, UpstreamError), (401, UpstreamError)],
)
def test_quote_errors(status: int, error: type[Exception]) -> None:
    with pytest.raises(error):
        _client(status, {"detail": "motivo"}).quote([], [ProductLine("p1", 4)])


def test_quote_unavailable() -> None:
    def fail(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    with pytest.raises(UpstreamError):
        ExecutionClient("http://x", lambda: "t", httpx.MockTransport(fail)).quote([], [])


@pytest.fixture
def queues(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict[str, str]]:
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    with mock_aws():
        sqs = boto3.client("sqs", region_name="us-east-1")
        yield {
            name: sqs.create_queue(
                QueueName=f"{name}.fifo", Attributes={"FifoQueue": "true", "VisibilityTimeout": "0"}
            )["QueueUrl"]
            for name in ("os", "billing", "execution", "email")
        }


def _send(url: str, body: str) -> None:
    boto3.client("sqs", region_name="us-east-1").send_message(
        QueueUrl=url, MessageBody=body, MessageGroupId="1", MessageDeduplicationId=str(hash(body))
    )


def _bodies(url: str) -> list[dict]:
    sqs = boto3.client("sqs", region_name="us-east-1")
    return [json.loads(m["Body"]) for m in sqs.receive_message(QueueUrl=url).get("Messages", [])]


SETTINGS = Settings(
    queue_name="os.fifo",
    billing_queue_name="billing.fifo",
    execution_queue_name="execution.fifo",
    email_queue_name="email.fifo",
)


def test_commands_reach_the_queue_and_events_are_consumed(
    saga: Driver, queues: dict[str, str]
) -> None:
    runtime = saga.runtime
    for cached in ("send", "dispatcher"):
        del runtime.__dict__[cached]
    runtime.settings = runtime.settings.model_copy(update=SETTINGS.model_dump(exclude_unset=True))
    saga.request_budget()
    assert [m["type"] for m in _bodies(queues["billing"])] == ["CreateBudget"]

    event = saga.event("BudgetCreated", approval_url="https://pay.test/y")
    _send(queues["os"], event.model_dump_json())
    runtime.worker.poll(wait_seconds=0)
    runtime.worker.poll(wait_seconds=0)

    assert saga.state == ("Aguardando aprovação", "AWAITING_APPROVAL")
    assert _bodies(queues["os"]) == []
    assert "https://pay.test/y" in _bodies(queues["email"])[0]["data"]["text"]


def test_invalid_event_stays_in_queue(saga: Driver, queues: dict[str, str]) -> None:
    runtime = saga.runtime
    runtime.settings = runtime.settings.model_copy(update={"queue_name": "os.fifo"})
    _send(queues["os"], '{"not": "a message"}')

    with pytest.raises(ValueError):
        runtime.worker.poll(wait_seconds=0)

    assert len(_bodies(queues["os"])) == 1


def test_loop_survives_errors() -> None:
    stop, calls = Event(), []

    def step() -> None:
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("boom")
        stop.set()

    run_forever("test", step, stop, backoff=0)

    assert len(calls) == 2


def test_shutdown_waits_for_the_consumer(
    engine: Engine, queues: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    finished = []

    def slow(name: str, step: object, stop: Event) -> None:
        stop.wait()
        time.sleep(0.2)
        finished.append(name)

    monkeypatch.setattr("os_service.runtime.run_forever", slow)
    with TestClient(create_app(Settings(queue_name="os.fifo"), sessionmaker(bind=engine))):
        assert finished == []

    assert "consumidor" in finished


def test_app_consumes_in_background(
    engine: Engine,
    queues: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("os_service.main.SHUTDOWN_SECONDS", 0)  # o long poll do moto dura 20 s
    body = '{"id": "1", "type": "BudgetPaid", "service_order_id": 9, "saga_id": "x"'
    _send(queues["os"], body + ', "occurred_at": "2026-12-07T12:00:00Z"}')

    with TestClient(create_app(SETTINGS, sessionmaker(bind=engine))):
        for _ in range(100):
            if not _bodies(queues["os"]):
                break
            Event().wait(0.05)

    assert _bodies(queues["os"]) == []
