from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class UserModel(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    email: Mapped[str] = mapped_column(String(255))
    hashed_password: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class CustomerModel(Base):
    __tablename__ = "customers"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(255))
    email: Mapped[str] = mapped_column(String(255))
    address: Mapped[str] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(String(30))
    status: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    documents: Mapped[list["CustomerDocumentModel"]] = relationship(
        cascade="all, delete-orphan", order_by="CustomerDocumentModel.id", lazy="selectin"
    )


class CustomerDocumentModel(Base):
    __tablename__ = "customer_documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id", ondelete="CASCADE"))
    document: Mapped[str] = mapped_column(String(14), unique=True)


class VehicleModel(Base):
    __tablename__ = "vehicles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    plate: Mapped[str] = mapped_column(String(7), unique=True)
    state: Mapped[str] = mapped_column(String(2))
    city: Mapped[str] = mapped_column(String(120))
    color: Mapped[str] = mapped_column(String(60))
    brand: Mapped[str] = mapped_column(String(80))
    model: Mapped[str] = mapped_column(String(80))
    year: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


ACTIVE_ORDER = text("status <> 'Entregue'")


class ServiceOrderModel(Base):
    __tablename__ = "service_orders"
    __table_args__ = (
        Index(
            "uq_service_orders_active_vehicle",
            "vehicle_id",
            unique=True,
            postgresql_where=ACTIVE_ORDER,
            sqlite_where=ACTIVE_ORDER,
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[int] = mapped_column(ForeignKey("customers.id"), index=True)
    vehicle_id: Mapped[int] = mapped_column(ForeignKey("vehicles.id"), index=True)
    status: Mapped[str] = mapped_column(String(40), index=True)
    priority: Mapped[str] = mapped_column(String(20))
    mechanic_name: Mapped[str | None] = mapped_column(String(120))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    service_ids: Mapped[list[str]] = mapped_column(JSON, server_default="[]")
    products: Mapped[list[dict[str, str | int]]] = mapped_column(JSON, server_default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now
    )
    history: Mapped[list["StatusHistoryModel"]] = relationship(
        cascade="all, delete-orphan", order_by="StatusHistoryModel.id", lazy="selectin"
    )


class StatusHistoryModel(Base):
    __tablename__ = "service_order_status_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    service_order_id: Mapped[int] = mapped_column(
        ForeignKey("service_orders.id", ondelete="CASCADE"), index=True
    )
    from_status: Mapped[str] = mapped_column(String(40))
    to_status: Mapped[str] = mapped_column(String(40))
    transition_type: Mapped[str] = mapped_column(String(60))
    reason: Mapped[str | None] = mapped_column(Text)
    actor: Mapped[str | None] = mapped_column(String(120))
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


ACTIVE_SAGA = text("status NOT IN ('COMPLETED', 'COMPENSATED')")


class SagaModel(Base):
    __tablename__ = "sagas"
    __table_args__ = (
        Index(
            "uq_sagas_active_order",
            "service_order_id",
            unique=True,
            postgresql_where=ACTIVE_SAGA,
            sqlite_where=ACTIVE_SAGA,
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    service_order_id: Mapped[int] = mapped_column(ForeignKey("service_orders.id"), index=True)
    parts: Mapped[list[dict[str, str | int]]] = mapped_column(JSON)
    total: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(30))
    stock: Mapped[str] = mapped_column(String(20))
    paid: Mapped[bool]
    approval_url: Mapped[str | None] = mapped_column(Text)
    failure_reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class OutboxModel(Base):
    """Comandos gravados e ainda nao enviados."""

    __tablename__ = "outbox"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    service_order_id: Mapped[int] = mapped_column(Integer, index=True)
    destination: Mapped[str] = mapped_column(String(30))
    body: Mapped[str] = mapped_column(Text)


class ProcessedMessageModel(Base):
    __tablename__ = "processed_messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
