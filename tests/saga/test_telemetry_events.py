"""Eventos de negocio e trace gravados pela saga."""

import pytest

from os_service import telemetry
from tests.saga.driver import Driver

TRACE = {"traceparent": "00-abc-def-01"}


@pytest.fixture
def recorded(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    monkeypatch.setattr(telemetry, "record", lambda name, **data: events.append((name, data)))
    return events


def _steps(recorded: list[tuple[str, dict]], name: str) -> list[tuple[str | None, str]]:
    return [(e["from_status"], e["to_status"]) for kind, e in recorded if kind == name]


def test_status_changes_are_recorded(saga: Driver, recorded: list[tuple[str, dict]]) -> None:
    saga.open_order("DEF4G56", saga.order["customer_id"])
    saga.patch("priority", priority="Alta")
    saga.patch("assign-mechanic", mechanic_name="Ana", reason="Troca de turno")
    saga.request_budget()
    saga.receive("BudgetCreated", "BudgetRejected")

    assert _steps(recorded, "ServiceOrderStatus") == [
        (None, "Recebida"),
        ("Recebida", "Em diagnóstico"),
        ("Em diagnóstico", "Aguardando aprovação"),
        ("Aguardando aprovação", "Em diagnóstico"),
    ]
    assert _steps(recorded, "SagaStep") == [
        (None, "STARTED"),
        ("STARTED", "AWAITING_APPROVAL"),
        ("AWAITING_APPROVAL", "COMPENSATED"),
    ]
    orders = [data for kind, data in recorded if kind == "ServiceOrderStatus"]
    assert orders[0]["seconds"] is None
    assert all(0 <= data["seconds"] < 60 for data in orders[1:])
    assert {data["service_order_id"] for _, data in recorded} == {saga.order_id}


def test_outbox_stores_the_trace_of_the_request(
    saga: Driver, monkeypatch: pytest.MonkeyPatch
) -> None:
    saga.outbound.down = True
    monkeypatch.setattr(telemetry, "trace_headers", lambda: TRACE)
    saga.request_budget()
    monkeypatch.setattr(telemetry, "trace_headers", lambda: {})
    saga.outbound.down = False

    saga.runtime.dispatcher.retry_failed()

    [(_, message)] = saga.outbound.sent
    assert message.trace == TRACE
