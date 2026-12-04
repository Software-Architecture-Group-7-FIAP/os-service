from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field

from os_service.domain.enums import CustomerStatus, Priority, ServiceOrderStatus, UserRole


class _Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=200)


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserOut(_Out):
    username: str
    email: str
    role: UserRole


class CustomerCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)
    document: str = Field(min_length=11, max_length=18, description="CPF ou CNPJ")
    email: EmailStr
    address: str = Field(min_length=1)
    phone: str | None = Field(default=None, max_length=30)


class CustomerUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=255)
    email: EmailStr | None = None
    address: str | None = Field(default=None, min_length=1)
    phone: str | None = Field(default=None, max_length=30)


class DocumentIn(BaseModel):
    document: str = Field(min_length=11, max_length=18)


class CustomerStatusIn(BaseModel):
    status: CustomerStatus


class CustomerOut(_Out):
    id: int
    name: str
    email: str
    address: str
    phone: str | None
    status: CustomerStatus
    documents: list[str]
    created_at: datetime | None


class VehicleCreate(BaseModel):
    customer_id: int
    plate: str = Field(min_length=7, max_length=8)
    state: str = Field(min_length=2, max_length=2)
    city: str = Field(min_length=1, max_length=120)
    color: str = Field(min_length=1, max_length=60)
    brand: str = Field(min_length=1, max_length=80)
    model: str = Field(min_length=1, max_length=80)
    year: int


class VehicleUpdate(BaseModel):
    state: str | None = Field(default=None, min_length=2, max_length=2)
    city: str | None = Field(default=None, min_length=1, max_length=120)
    color: str | None = Field(default=None, min_length=1, max_length=60)
    brand: str | None = Field(default=None, min_length=1, max_length=80)
    model: str | None = Field(default=None, min_length=1, max_length=80)
    year: int | None = None


class VehicleOut(_Out):
    id: int
    customer_id: int
    plate: str
    state: str
    city: str
    color: str
    brand: str
    model: str
    year: int
    created_at: datetime | None


class ServiceOrderCreate(BaseModel):
    customer_id: int
    vehicle_id: int
    priority: Priority = Priority.NORMAL


class AssignMechanicIn(BaseModel):
    mechanic_name: str = Field(min_length=1, max_length=120)
    reason: str | None = Field(default=None, max_length=500)


class PriorityIn(BaseModel):
    priority: Priority


class StatusOverrideIn(BaseModel):
    status: ServiceOrderStatus
    reason: str = Field(min_length=1, max_length=500)


class TransitionOut(_Out):
    from_status: ServiceOrderStatus
    to_status: ServiceOrderStatus
    transition_type: str
    reason: str | None
    actor: str | None
    occurred_at: datetime


class ServiceOrderOut(_Out):
    id: int
    customer_id: int
    vehicle_id: int
    status: ServiceOrderStatus
    priority: Priority
    mechanic_name: str | None
    started_at: datetime | None
    finished_at: datetime | None
    created_at: datetime | None
    history: list[TransitionOut]


class ServiceOrderPage(BaseModel):
    items: list[ServiceOrderOut]
    total: int
    page: int
    page_size: int


class InternalCustomerOut(_Out):
    """Dados minimos para a lambda-auth emitir o token do cliente."""

    id: int
    name: str
    status: CustomerStatus
