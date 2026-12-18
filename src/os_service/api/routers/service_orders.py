from typing import Annotated

from fastapi import APIRouter, Query, status

from os_service.api.deps import CommitAndSend, CurrentUser, ServiceOrders
from os_service.api.schemas import (
    AssignMechanicIn,
    ExecutionTimeOut,
    PriorityIn,
    ServiceOrderCreate,
    ServiceOrderOut,
    ServiceOrderPage,
    StatusOverrideIn,
)
from os_service.domain.enums import ServiceOrderStatus
from os_service.domain.service_order import ServiceOrder

router = APIRouter(prefix="/service-orders", tags=["service-orders"])


def _out(order: ServiceOrder) -> ServiceOrderOut:
    return ServiceOrderOut.model_validate(order)


@router.post("", response_model=ServiceOrderOut, status_code=status.HTTP_201_CREATED)
def open_order(
    body: ServiceOrderCreate, service: ServiceOrders, send: CommitAndSend, user: CurrentUser
) -> ServiceOrderOut:
    """Servicos e pecas sao opcionais: ficam guardados para o orcamento, feito no diagnostico."""
    order = service.open(
        body.customer_id,
        body.vehicle_id,
        body.priority,
        user.username,
        body.service_ids,
        [line.to_domain() for line in body.products],
    )
    out = _out(order)
    send(out.id)
    return out


@router.get("", response_model=ServiceOrderPage)
def list_orders(
    service: ServiceOrders,
    _: CurrentUser,
    status_filter: Annotated[ServiceOrderStatus | None, Query(alias="status")] = None,
    include_closed: bool = False,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> ServiceOrderPage:
    items, total = service.list(status_filter, include_closed, page, page_size)
    return ServiceOrderPage(
        items=[_out(o) for o in items], total=total, page=page, page_size=page_size
    )


@router.get("/metrics/execution-time", response_model=ExecutionTimeOut)
def execution_time(service: ServiceOrders, _: CurrentUser) -> ExecutionTimeOut:
    return ExecutionTimeOut.model_validate(service.execution_time())


@router.get("/{order_id}", response_model=ServiceOrderOut)
def get(order_id: int, service: ServiceOrders, _: CurrentUser) -> ServiceOrderOut:
    return _out(service.get(order_id))


@router.patch("/{order_id}/assign-mechanic", response_model=ServiceOrderOut)
def assign_mechanic(
    order_id: int,
    body: AssignMechanicIn,
    service: ServiceOrders,
    send: CommitAndSend,
    user: CurrentUser,
) -> ServiceOrderOut:
    order = service.assign_mechanic(order_id, body.mechanic_name, body.reason, user.username)
    send(order_id)
    return _out(order)


@router.patch("/{order_id}/priority", response_model=ServiceOrderOut)
def set_priority(
    order_id: int, body: PriorityIn, service: ServiceOrders, _: CurrentUser
) -> ServiceOrderOut:
    return _out(service.set_priority(order_id, body.priority))


@router.patch("/{order_id}/status-override", response_model=ServiceOrderOut)
def override_status(
    order_id: int,
    body: StatusOverrideIn,
    service: ServiceOrders,
    send: CommitAndSend,
    user: CurrentUser,
) -> ServiceOrderOut:
    order = service.override_status(order_id, body.status, body.reason, user.username)
    send(order_id)
    return _out(order)


@router.post("/{order_id}/deliver", response_model=ServiceOrderOut)
def deliver(
    order_id: int, service: ServiceOrders, send: CommitAndSend, user: CurrentUser
) -> ServiceOrderOut:
    order = service.deliver(order_id, user.username)
    send(order_id)
    return _out(order)
