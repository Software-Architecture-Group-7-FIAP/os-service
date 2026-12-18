from os_service.application.ports import (
    CustomerRepository,
    ServiceOrderRepository,
    VehicleRepository,
)
from os_service.domain.customer import Customer
from os_service.domain.enums import CustomerStatus
from os_service.domain.exceptions import ConflictError, NotFoundError
from os_service.domain.validators import normalize_document


class CustomerService:
    def __init__(
        self,
        customers: CustomerRepository,
        vehicles: VehicleRepository,
        orders: ServiceOrderRepository,
    ) -> None:
        self._customers = customers
        self._vehicles = vehicles
        self._orders = orders

    def create(
        self, name: str, document: str, email: str, address: str, phone: str | None = None
    ) -> Customer:
        customer = Customer.create(name, document, email, address, phone)
        self._ensure_document_free(customer.documents[0])
        return self._customers.add(customer)

    def get(self, customer_id: int) -> Customer:
        customer = self._customers.get(customer_id)
        if customer is None:
            raise NotFoundError("Cliente não encontrado")
        return customer

    def get_by_document(self, document: str) -> Customer:
        customer = self._customers.get_by_document(normalize_document(document))
        if customer is None:
            raise NotFoundError("Cliente não encontrado")
        return customer

    def list(self, skip: int = 0, limit: int = 100) -> list[Customer]:
        return self._customers.list(skip, limit)

    def update(
        self,
        customer_id: int,
        name: str | None = None,
        email: str | None = None,
        phone: str | None = None,
        address: str | None = None,
    ) -> Customer:
        updated = self.get(customer_id).update_contact(name, email, phone, address)
        return self._customers.update(updated)

    def add_document(self, customer_id: int, document: str) -> Customer:
        customer = self.get(customer_id)
        updated = customer.add_document(document)
        self._ensure_document_free(updated.documents[-1])
        return self._customers.update(updated)

    def change_status(self, customer_id: int, status: CustomerStatus) -> Customer:
        return self._customers.update(self.get(customer_id).change_status(status))

    def delete(self, customer_id: int) -> None:
        self.get(customer_id)
        if self._vehicles.list(customer_id, 0, 1) or self._orders.exists_for_customer(customer_id):
            raise ConflictError("Cliente possui veículos ou ordens de serviço")
        self._customers.delete(customer_id)

    def _ensure_document_free(self, document: str) -> None:
        if self._customers.get_by_document(document) is not None:
            raise ConflictError("Documento já cadastrado para outro cliente")
