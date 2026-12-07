"""Acompanhamento da OS pelo proprio cliente (token emitido pela lambda-auth)."""

from fastapi import APIRouter, Query

from os_service.api.deps import CurrentCustomerId, ServiceOrders
from os_service.api.schemas import CustomerOrderOut, CustomerOrderPage

router = APIRouter(prefix="/customer/service-orders", tags=["customer"])


@router.get("", response_model=CustomerOrderPage)
def list_own_orders(
    service: ServiceOrders,
    customer_id: CurrentCustomerId,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
) -> CustomerOrderPage:
    items, total = service.list(
        include_closed=True, page=page, page_size=page_size, customer_id=customer_id
    )
    return CustomerOrderPage(
        items=[CustomerOrderOut.model_validate(order) for order in items],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get("/{order_id}", response_model=CustomerOrderOut)
def get_own_order(
    order_id: int, service: ServiceOrders, customer_id: CurrentCustomerId
) -> CustomerOrderOut:
    return CustomerOrderOut.model_validate(service.get_for_customer(order_id, customer_id))
