from dataclasses import dataclass, replace
from datetime import datetime

from os_service.domain.enums import CustomerStatus
from os_service.domain.exceptions import ValidationError
from os_service.domain.validators import is_cpf, normalize_document, required_text


@dataclass(frozen=True)
class Customer:
    id: int | None
    name: str
    email: str
    address: str
    documents: tuple[str, ...]
    phone: str | None = None
    status: CustomerStatus = CustomerStatus.ACTIVE
    created_at: datetime | None = None

    @classmethod
    def create(
        cls, name: str, document: str, email: str, address: str, phone: str | None = None
    ) -> "Customer":
        return cls(
            id=None,
            name=required_text(name, "Nome é obrigatório"),
            email=email,
            address=required_text(address, "Endereço é obrigatório"),
            documents=(normalize_document(document),),
            phone=phone,
        )

    def add_document(self, raw: str) -> "Customer":
        document = normalize_document(raw)
        if document in self.documents:
            raise ValidationError("Documento já cadastrado.")
        if is_cpf(document) and any(is_cpf(existing) for existing in self.documents):
            raise ValidationError("CPF já cadastrado.")
        return replace(self, documents=(*self.documents, document))

    def has_document(self, raw: str) -> bool:
        return normalize_document(raw) in self.documents

    def update_contact(
        self,
        name: str | None = None,
        email: str | None = None,
        phone: str | None = None,
        address: str | None = None,
    ) -> "Customer":
        return replace(
            self,
            name=self.name if name is None else required_text(name, "Nome é obrigatório"),
            email=self.email if email is None else email,
            phone=self.phone if phone is None else phone,
            address=(
                self.address
                if address is None
                else required_text(address, "Endereço é obrigatório")
            ),
        )

    def change_status(self, status: CustomerStatus) -> "Customer":
        return replace(self, status=CustomerStatus(status))

    @property
    def is_active(self) -> bool:
        return self.status == CustomerStatus.ACTIVE
