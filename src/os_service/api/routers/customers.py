from fastapi import APIRouter, Query, status

from os_service.api.deps import CurrentUser, Customers, Vehicles
from os_service.api.schemas import (
    CustomerCreate,
    CustomerOut,
    CustomerStatusIn,
    CustomerUpdate,
    DocumentIn,
    VehicleOut,
)
from os_service.domain.customer import Customer

router = APIRouter(prefix="/customers", tags=["customers"])


def _out(customer: Customer) -> CustomerOut:
    return CustomerOut.model_validate(customer)


@router.post("", response_model=CustomerOut, status_code=status.HTTP_201_CREATED)
def create(body: CustomerCreate, service: Customers, _: CurrentUser) -> CustomerOut:
    return _out(service.create(body.name, body.document, body.email, body.address, body.phone))


@router.get("", response_model=list[CustomerOut])
def list_customers(
    service: Customers,
    _: CurrentUser,
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
) -> list[CustomerOut]:
    return [_out(c) for c in service.list(skip, limit)]


# Documento vai no corpo (POST), nunca na URL: e dado pessoal.
@router.post("/by-document", response_model=CustomerOut)
def by_document(body: DocumentIn, service: Customers, _: CurrentUser) -> CustomerOut:
    return _out(service.get_by_document(body.document))


@router.get("/{customer_id}", response_model=CustomerOut)
def get(customer_id: int, service: Customers, _: CurrentUser) -> CustomerOut:
    return _out(service.get(customer_id))


@router.get("/{customer_id}/vehicles", response_model=list[VehicleOut])
def vehicles_of(
    customer_id: int, customers: Customers, vehicles: Vehicles, _: CurrentUser
) -> list[VehicleOut]:
    customers.get(customer_id)
    return [VehicleOut.model_validate(v) for v in vehicles.list(customer_id)]


@router.put("/{customer_id}", response_model=CustomerOut)
def update(
    customer_id: int, body: CustomerUpdate, service: Customers, _: CurrentUser
) -> CustomerOut:
    return _out(service.update(customer_id, body.name, body.email, body.phone, body.address))


@router.patch("/{customer_id}/status", response_model=CustomerOut)
def change_status(
    customer_id: int, body: CustomerStatusIn, service: Customers, _: CurrentUser
) -> CustomerOut:
    return _out(service.change_status(customer_id, body.status))


@router.post("/{customer_id}/documents", response_model=CustomerOut)
def add_document(
    customer_id: int, body: DocumentIn, service: Customers, _: CurrentUser
) -> CustomerOut:
    return _out(service.add_document(customer_id, body.document))


@router.delete("/{customer_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete(customer_id: int, service: Customers, _: CurrentUser) -> None:
    service.delete(customer_id)
