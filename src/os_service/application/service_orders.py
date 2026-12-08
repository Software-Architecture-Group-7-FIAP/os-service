from collections.abc import Sequence

from os_service.application.ports import (
    CustomerRepository,
    ExecutionTime,
    QuoteGateway,
    SagaRepository,
    ServiceOrderQuery,
    ServiceOrderRepository,
    VehicleRepository,
)
from os_service.domain.enums import Priority, ServiceOrderStatus
from os_service.domain.exceptions import ConflictError, NotFoundError, ValidationError
from os_service.domain.saga import ProductLine
from os_service.domain.service_order import ACTIVE_STATUSES, CLOSED_STATUSES, ServiceOrder

MAX_PAGE_SIZE = 100


class ServiceOrderService:
    def __init__(
        self,
        orders: ServiceOrderRepository,
        customers: CustomerRepository,
        vehicles: VehicleRepository,
        sagas: SagaRepository,
        quotes: QuoteGateway,
    ) -> None:
        self._orders = orders
        self._customers = customers
        self._vehicles = vehicles
        self._sagas = sagas
        self._quotes = quotes

    def open(
        self,
        customer_id: int,
        vehicle_id: int,
        priority: Priority = Priority.NORMAL,
        actor: str | None = None,
        service_ids: Sequence[str] = (),
        products: Sequence[ProductLine] = (),
    ) -> ServiceOrder:
        if service_ids or products:
            self._quotes.quote(service_ids, products)  # item fora do catalogo e erro ja na abertura
        customer = self._customers.get(customer_id)
        if customer is None:
            raise NotFoundError("Cliente não encontrado")
        if not customer.is_active:
            raise ValidationError("Cliente inativo não pode abrir OS")
        vehicle = self._vehicles.get(vehicle_id)
        if vehicle is None or vehicle.customer_id != customer_id:
            raise NotFoundError("Veículo não encontrado para este cliente")
        if self._orders.has_active_for_vehicle(vehicle_id):
            raise ConflictError("Veículo já possui ordem de serviço ativa")
        order = ServiceOrder.open(customer_id, vehicle_id, priority, actor, service_ids, products)
        return self._orders.add(order)

    def get(self, order_id: int) -> ServiceOrder:
        return self._found(self._orders.get(order_id))

    def get_for_customer(self, order_id: int, customer_id: int) -> ServiceOrder:
        """OS de outro cliente responde como inexistente."""
        order = self._orders.get(order_id)
        return self._found(order if order and order.customer_id == customer_id else None)

    def _locked(self, order_id: int) -> ServiceOrder:
        return self._found(self._orders.get_for_update(order_id))

    @staticmethod
    def _found(order: ServiceOrder | None) -> ServiceOrder:
        if order is None:
            raise NotFoundError("Ordem de serviço não encontrada")
        return order

    def list(
        self,
        status: ServiceOrderStatus | None = None,
        include_closed: bool = False,
        page: int = 1,
        page_size: int = 20,
        customer_id: int | None = None,
    ) -> tuple[list[ServiceOrder], int]:
        if page < 1 or page_size < 1 or page_size > MAX_PAGE_SIZE:
            raise ValidationError(
                f"Paginação inválida (page >= 1, 1 <= page_size <= {MAX_PAGE_SIZE})"
            )
        if status is not None:
            statuses = frozenset({status})
        elif include_closed:
            statuses = ACTIVE_STATUSES | CLOSED_STATUSES
        else:
            statuses = ACTIVE_STATUSES - CLOSED_STATUSES
        return self._orders.list(ServiceOrderQuery(statuses, page, page_size, customer_id))

    def execution_time(self) -> ExecutionTime:
        return self._orders.execution_time()

    def assign_mechanic(
        self, order_id: int, mechanic_name: str, reason: str | None, actor: str
    ) -> ServiceOrder:
        order = self._locked(order_id)
        return self._orders.save(order.assign_mechanic(mechanic_name, reason, actor))

    def set_priority(self, order_id: int, priority: Priority) -> ServiceOrder:
        return self._orders.save(self._locked(order_id).set_priority(priority))

    def override_status(
        self, order_id: int, status: ServiceOrderStatus, reason: str, actor: str
    ) -> ServiceOrder:
        order = self._locked(order_id)
        if self._sagas.active(order_id):
            raise ConflictError("OS com orçamento em andamento: cancele o orçamento antes")
        return self._orders.save(order.override_status(status, reason, actor))

    def deliver(self, order_id: int, actor: str) -> ServiceOrder:
        return self._orders.save(self._locked(order_id).deliver(actor))
