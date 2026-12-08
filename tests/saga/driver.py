"""Conduz a saga pela API e por eventos, sem fila: os comandos enviados ficam em `sent`."""

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import uuid4

from fastapi.testclient import TestClient

from os_service.application.messages import Message
from os_service.application.ports import ProductLine, Quote, QuoteLine
from os_service.runtime import Runtime
from tests.api.test_customers_vehicles import _customer, _vehicle

PARTS = [{"product_id": "p1", "quantity": 4}]


@dataclass
class FakeQuotes:
    parts: tuple[ProductLine, ...] = (ProductLine("p1", 4),)

    def quote(self, service_ids: list[str], products: list[ProductLine]) -> Quote:
        lines = (QuoteLine("service", "s1", "Troca de óleo", 1, "100.00"),)
        return Quote(lines=lines, parts=self.parts, total="100.00")


@dataclass
class Outbound:
    sent: list[tuple[str, Message]] = field(default_factory=list)
    emails: list[Message] = field(default_factory=list)
    down: bool = False

    def __call__(self, destination: str, message: Message) -> None:
        if self.down:
            raise ConnectionError("SQS fora do ar")
        if destination == "email":
            self.emails = [*self.emails, message]
        else:
            self.sent = [*self.sent, (destination, message)]

    @property
    def kinds(self) -> list[str]:
        return [f"{destination}:{message.type}" for destination, message in self.sent]


@dataclass
class Driver:
    client: TestClient
    auth: dict[str, str]
    outbound: Outbound
    quotes: FakeQuotes
    order_id: int = 0

    @property
    def runtime(self) -> Runtime:
        return self.client.app.state.runtime  # type: ignore[attr-defined]

    def open_order(self, plate: str = "ABC1D23", customer_id: int | None = None) -> int:
        customer = customer_id or _customer(self.client, self.auth)["id"]
        vehicle = _vehicle(self.client, self.auth, customer, plate)
        body = {"customer_id": customer, "vehicle_id": vehicle["id"]}
        created = self.client.post("/service-orders", json=body, headers=self.auth)
        self.order_id = int(created.json()["id"])
        self.patch("assign-mechanic", mechanic_name="João")
        return self.order_id

    def patch(self, action: str, **body: object) -> int:
        url = f"/service-orders/{self.order_id}/{action}"
        return self.client.patch(url, json=body, headers=self.auth).status_code

    def post(self, action: str, **body: object) -> int:
        url = f"/service-orders/{self.order_id}/{action}"
        return self.client.post(url, json=body, headers=self.auth).status_code

    def request_budget(self) -> int:
        return self.post("budget", service_ids=["s1"])

    @property
    def order(self) -> dict:
        return self.client.get(f"/service-orders/{self.order_id}", headers=self.auth).json()

    @property
    def saga(self) -> dict:
        return self.client.get(f"/service-orders/{self.order_id}/saga", headers=self.auth).json()

    @property
    def state(self) -> tuple[str, str]:
        return self.order["status"], self.saga["status"]

    def event(self, kind: str, saga_id: str | None = None, **data: object) -> Message:
        return Message(
            id=str(uuid4()),
            type=kind,
            saga_id=saga_id or self.saga["id"],
            service_order_id=self.order_id,
            occurred_at=datetime.now(UTC),
            data=data,
        )

    def receive(self, *kinds: str) -> tuple[str, str]:
        data = {
            "BudgetCreated": {"approval_url": "https://pay.test/x"},
            "BudgetClosed": {"budget_status": "Cancelado"},
            "ExecutionFailed": {"reason": "bloco trincado"},
        }
        for kind in kinds:
            self.runtime.consumer.handle(self.event(kind, **data.get(kind, {})))
        return self.state

    def restock(self) -> None:
        message = Message(
            id=str(uuid4()), type="StockReplenished", occurred_at=datetime.now(UTC), data={}
        )
        self.runtime.consumer.handle(message)
