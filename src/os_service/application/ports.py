"""Portas da camada de aplicacao. Os adapters (SQLAlchemy, bcrypt, JWT) as implementam."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from os_service.application.messages import Message
from os_service.domain.customer import Customer
from os_service.domain.enums import ServiceOrderStatus
from os_service.domain.saga import ProductLine, Saga
from os_service.domain.service_order import ServiceOrder
from os_service.domain.user import User
from os_service.domain.vehicle import Vehicle


class CustomerRepository(Protocol):
    def add(self, customer: Customer) -> Customer: ...
    def update(self, customer: Customer) -> Customer: ...
    def get(self, customer_id: int) -> Customer | None: ...
    def get_by_document(self, document: str) -> Customer | None: ...
    def list(self, skip: int, limit: int) -> list[Customer]: ...
    def delete(self, customer_id: int) -> None: ...


class VehicleRepository(Protocol):
    def add(self, vehicle: Vehicle) -> Vehicle: ...
    def update(self, vehicle: Vehicle) -> Vehicle: ...
    def get(self, vehicle_id: int) -> Vehicle | None: ...
    def get_by_plate(self, plate: str) -> Vehicle | None: ...
    def list(self, customer_id: int | None, skip: int, limit: int) -> list[Vehicle]: ...
    def delete(self, vehicle_id: int) -> None: ...


@dataclass(frozen=True)
class ServiceOrderQuery:
    statuses: frozenset[ServiceOrderStatus]
    page: int = 1
    page_size: int = 20
    customer_id: int | None = None


@dataclass(frozen=True)
class ExecutionTime:
    finished_orders: int
    average_seconds: float | None


class ServiceOrderRepository(Protocol):
    def add(self, order: ServiceOrder) -> ServiceOrder: ...
    def save(self, order: ServiceOrder) -> ServiceOrder: ...
    def get(self, order_id: int) -> ServiceOrder | None: ...

    def execution_time(self) -> ExecutionTime: ...

    def get_for_update(self, order_id: int) -> ServiceOrder | None:
        """Trava a linha ate o fim da transacao. Toda mudanca na OS comeca por aqui."""
        ...

    def list(self, query: ServiceOrderQuery) -> tuple[list[ServiceOrder], int]: ...
    def has_active_for_vehicle(self, vehicle_id: int) -> bool: ...
    def exists_for_customer(self, customer_id: int) -> bool: ...


class SagaRepository(Protocol):
    def add(self, saga: Saga) -> None: ...
    def save(self, saga: Saga) -> None: ...
    def get(self, saga_id: str) -> Saga | None: ...
    def latest(self, order_id: int) -> Saga | None: ...
    def active(self, order_id: int) -> Saga | None: ...


class MessageStore(Protocol):
    def register(self, message_id: str) -> bool:
        """False se o evento ja foi aplicado."""
        ...

    def enqueue(self, destination: str, message: Message) -> None:
        """Grava o comando no outbox, na transacao atual."""
        ...


@dataclass(frozen=True)
class QuoteLine:
    kind: str
    item_id: str
    name: str
    quantity: int
    unit_price: str


@dataclass(frozen=True)
class Quote:
    lines: tuple[QuoteLine, ...]
    parts: tuple[ProductLine, ...]
    total: str


class QuoteGateway(Protocol):
    def quote(self, service_ids: Sequence[str], products: Sequence[ProductLine]) -> Quote: ...


class UserRepository(Protocol):
    def get_by_username(self, username: str) -> User | None: ...


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...
    def verify(self, password: str, hashed: str) -> bool: ...


class TokenService(Protocol):
    def issue(self, user: User) -> str: ...
    def subject(self, token: str) -> str: ...
