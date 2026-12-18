from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from tests.saga.conftest import saga as saga
from tests.saga.driver import Driver

URL = "/service-orders/metrics/execution-time"
START = datetime(2026, 12, 7, 23, 50, tzinfo=UTC)


def _finish(saga: Driver, plate: str | None, minutes: int) -> None:
    if plate:
        customer = saga.order["customer_id"]
        saga.open_order(plate, customer)
    saga.request_budget()
    saga.receive("BudgetCreated", "BudgetApproved", "StockReserved", "BudgetPaid")
    for kind, at in (
        ("ExecutionStarted", START),
        ("ExecutionFinished", START + timedelta(minutes=minutes)),
    ):
        saga.runtime.consumer.handle(saga.event(kind).model_copy(update={"occurred_at": at}))


def test_average_of_finished_orders(saga: Driver) -> None:
    def metrics() -> dict:
        return saga.client.get(URL, headers=saga.auth).json()

    assert metrics() == {"finished_orders": 0, "average_seconds": None}

    _finish(saga, None, 20)
    assert metrics() == {"finished_orders": 1, "average_seconds": 1200}

    saga.post("deliver")
    _finish(saga, "DEF4G56", 41)
    assert metrics() == {"finished_orders": 2, "average_seconds": 1830}

    saga.open_order("GHI7J89", saga.order["customer_id"])
    assert metrics()["finished_orders"] == 2


def test_requires_admin(client: TestClient) -> None:
    assert client.get(URL).status_code == 401
