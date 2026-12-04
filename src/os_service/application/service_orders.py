from os_service.application.ports import (
    CustomerRepository,
    ServiceOrderQuery,
    ServiceOrderRepository,
    VehicleRepository,
)
from os_service.domain.enums import Priority, ServiceOrderStatus
from os_service.domain.exceptions import ConflictError, NotFoundError, ValidationError
from os_service.domain.service_order import ACTIVE_STATUSES, CLOSED_STATUSES, ServiceOrder

MAX_PAGE_SIZE = 100


class ServiceOrderService:
    def __init__(
        self,
        orders: ServiceOrderRepository,
        customers: CustomerRepository,
        vehicles: VehicleRepository,
    ) -> None:
        self._orders = orders
        self._customers = customers
        self._vehicles = vehicles

    def open(
        self,
        customer_id: int,
        vehicle_id: int,
        priority: Priority = Priority.NORMAL,
        actor: str | None = None,
    ) -> ServiceOrder:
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
        return self._orders.add(ServiceOrder.open(customer_id, vehicle_id, priority, actor))

    def get(self, order_id: int) -> ServiceOrder:
        order = self._orders.get(order_id)
        if order is None:
            raise NotFoundError("Ordem de serviço não encontrada")
        return order

    def list(
        self,
        status: ServiceOrderStatus | None = None,
        include_closed: bool = False,
        page: int = 1,
        page_size: int = 20,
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
        return self._orders.list(ServiceOrderQuery(statuses, page, page_size))

    def assign_mechanic(
        self, order_id: int, mechanic_name: str, reason: str | None, actor: str
    ) -> ServiceOrder:
        return self._orders.save(self.get(order_id).assign_mechanic(mechanic_name, reason, actor))

    def set_priority(self, order_id: int, priority: Priority) -> ServiceOrder:
        return self._orders.save(self.get(order_id).set_priority(priority))

    def override_status(
        self, order_id: int, status: ServiceOrderStatus, reason: str, actor: str
    ) -> ServiceOrder:
        return self._orders.save(self.get(order_id).override_status(status, reason, actor))

    def deliver(self, order_id: int, actor: str) -> ServiceOrder:
        return self._orders.save(self.get(order_id).deliver(actor))
