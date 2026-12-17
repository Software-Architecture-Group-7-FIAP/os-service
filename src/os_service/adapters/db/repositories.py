"""Repositorios SQLAlchemy: traduzem modelos <-> entidades imutaveis do dominio."""

from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime

from sqlalchemy import case, extract, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from os_service import telemetry
from os_service.adapters.db.models import (
    CustomerDocumentModel,
    CustomerModel,
    ServiceOrderModel,
    StatusHistoryModel,
    UserModel,
    VehicleModel,
)
from os_service.application.ports import ExecutionTime, ServiceOrderQuery
from os_service.domain.customer import Customer
from os_service.domain.enums import CustomerStatus, Priority, ServiceOrderStatus, UserRole
from os_service.domain.exceptions import ConflictError
from os_service.domain.saga import ProductLine
from os_service.domain.service_order import (
    ACTIVE_STATUSES,
    LISTING_ORDER,
    ServiceOrder,
    StatusTransition,
)
from os_service.domain.user import User
from os_service.domain.vehicle import Vehicle


def _customer(model: CustomerModel) -> Customer:
    return Customer(
        id=model.id,
        name=model.name,
        email=model.email,
        address=model.address,
        documents=tuple(doc.document for doc in model.documents),
        phone=model.phone,
        status=CustomerStatus(model.status),
        created_at=model.created_at,
    )


def _vehicle(model: VehicleModel) -> Vehicle:
    return Vehicle(
        id=model.id,
        customer_id=model.customer_id,
        plate=model.plate,
        state=model.state,
        city=model.city,
        color=model.color,
        brand=model.brand,
        model=model.model,
        year=model.year,
        created_at=model.created_at,
    )


def _order(model: ServiceOrderModel) -> ServiceOrder:
    return ServiceOrder(
        id=model.id,
        customer_id=model.customer_id,
        vehicle_id=model.vehicle_id,
        status=ServiceOrderStatus(model.status),
        priority=Priority(model.priority),
        mechanic_name=model.mechanic_name,
        started_at=model.started_at,
        finished_at=model.finished_at,
        created_at=model.created_at,
        history=tuple(
            StatusTransition(
                from_status=ServiceOrderStatus(h.from_status),
                to_status=ServiceOrderStatus(h.to_status),
                transition_type=h.transition_type,
                reason=h.reason,
                actor=h.actor,
                occurred_at=h.occurred_at,
            )
            for h in model.history
        ),
        service_ids=tuple(model.service_ids),
        products=tuple(ProductLine(**line) for line in model.products),
    )


def _history_row(entry: StatusTransition) -> StatusHistoryModel:
    return StatusHistoryModel(
        from_status=entry.from_status.value,
        to_status=entry.to_status.value,
        transition_type=entry.transition_type,
        reason=entry.reason,
        actor=entry.actor,
        occurred_at=entry.occurred_at,
    )


class SqlCustomerRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, customer: Customer) -> Customer:
        model = CustomerModel(
            name=customer.name,
            email=customer.email,
            address=customer.address,
            phone=customer.phone,
            status=customer.status.value,
            documents=[CustomerDocumentModel(document=d) for d in customer.documents],
        )
        self._session.add(model)
        self._session.flush()
        return _customer(model)

    def update(self, customer: Customer) -> Customer:
        model = self._session.get_one(CustomerModel, customer.id)
        model.name = customer.name
        model.email = customer.email
        model.address = customer.address
        model.phone = customer.phone
        model.status = customer.status.value
        known = {doc.document for doc in model.documents}
        model.documents.extend(
            CustomerDocumentModel(document=d) for d in customer.documents if d not in known
        )
        self._session.flush()
        return _customer(model)

    def get(self, customer_id: int) -> Customer | None:
        model = self._session.get(CustomerModel, customer_id)
        return _customer(model) if model else None

    def get_by_document(self, document: str) -> Customer | None:
        model = self._session.scalar(
            select(CustomerModel)
            .join(CustomerDocumentModel)
            .where(CustomerDocumentModel.document == document)
        )
        return _customer(model) if model else None

    def list(self, skip: int, limit: int) -> list[Customer]:
        rows = self._session.scalars(
            select(CustomerModel).order_by(CustomerModel.id).offset(skip).limit(limit)
        )
        return [_customer(m) for m in rows]

    def delete(self, customer_id: int) -> None:
        self._session.delete(self._session.get_one(CustomerModel, customer_id))
        self._session.flush()


class SqlVehicleRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, vehicle: Vehicle) -> Vehicle:
        model = VehicleModel(
            customer_id=vehicle.customer_id,
            plate=vehicle.plate,
            state=vehicle.state,
            city=vehicle.city,
            color=vehicle.color,
            brand=vehicle.brand,
            model=vehicle.model,
            year=vehicle.year,
        )
        self._session.add(model)
        self._session.flush()
        return _vehicle(model)

    def update(self, vehicle: Vehicle) -> Vehicle:
        model = self._session.get_one(VehicleModel, vehicle.id)
        model.state = vehicle.state
        model.city = vehicle.city
        model.color = vehicle.color
        model.brand = vehicle.brand
        model.model = vehicle.model
        model.year = vehicle.year
        self._session.flush()
        return _vehicle(model)

    def get(self, vehicle_id: int) -> Vehicle | None:
        model = self._session.get(VehicleModel, vehicle_id)
        return _vehicle(model) if model else None

    def get_by_plate(self, plate: str) -> Vehicle | None:
        model = self._session.scalar(select(VehicleModel).where(VehicleModel.plate == plate))
        return _vehicle(model) if model else None

    def list(self, customer_id: int | None, skip: int, limit: int) -> list[Vehicle]:
        query = select(VehicleModel).order_by(VehicleModel.id)
        if customer_id is not None:
            query = query.where(VehicleModel.customer_id == customer_id)
        return [_vehicle(m) for m in self._session.scalars(query.offset(skip).limit(limit))]

    def delete(self, vehicle_id: int) -> None:
        self._session.delete(self._session.get_one(VehicleModel, vehicle_id))
        self._session.flush()


def _utc(moment: datetime) -> datetime:
    """O SQLite dos testes devolve datas sem fuso."""
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _report(order: ServiceOrder, saved: int) -> None:
    """Um evento por mudanca de status nova, com o tempo passado no status anterior."""
    since: datetime | None = None
    for position, entry in enumerate(order.history):
        if since is not None and entry.from_status == entry.to_status:
            continue  # troca de mecanico
        now = _utc(entry.occurred_at)
        if position >= saved:
            telemetry.record(
                "ServiceOrderStatus",
                service_order_id=order.id,
                from_status=None if since is None else entry.from_status.value,
                to_status=entry.to_status.value,
                seconds=None if since is None else (now - since).total_seconds(),
            )
        since = now


class SqlServiceOrderRepository:
    def __init__(
        self,
        session: Session,
        on_status_change: Callable[[ServiceOrder], None] = lambda _: None,
    ) -> None:
        self._session = session
        self._on_status_change = on_status_change

    def add(self, order: ServiceOrder) -> ServiceOrder:
        model = ServiceOrderModel(
            customer_id=order.customer_id,
            vehicle_id=order.vehicle_id,
            status=order.status.value,
            priority=order.priority.value,
            mechanic_name=order.mechanic_name,
            history=[_history_row(entry) for entry in order.history],
            service_ids=list(order.service_ids),
            products=[asdict(line) for line in order.products],
        )
        self._session.add(model)
        try:
            self._session.flush()
        except IntegrityError as error:
            # Cliente e veiculo ja foram validados: sobra o indice de uma OS ativa por veiculo,
            # violado por uma abertura simultanea.
            raise ConflictError("Veículo já possui ordem de serviço ativa") from error
        added = _order(model)
        _report(added, 0)
        self._on_status_change(added)
        return added

    def save(self, order: ServiceOrder) -> ServiceOrder:
        model = self._session.get_one(ServiceOrderModel, order.id)
        changed = model.status != order.status.value
        model.status = order.status.value
        model.priority = order.priority.value
        model.mechanic_name = order.mechanic_name
        model.started_at = order.started_at
        model.finished_at = order.finished_at
        # Historico e append-only: grava so as entradas novas.
        saved = len(model.history)
        model.history.extend(_history_row(e) for e in order.history[saved:])
        self._session.flush()
        _report(order, saved)
        if changed:
            self._on_status_change(order)
        return _order(model)

    def get(self, order_id: int) -> ServiceOrder | None:
        model = self._session.get(ServiceOrderModel, order_id)
        return _order(model) if model else None

    def get_for_update(self, order_id: int) -> ServiceOrder | None:
        model = self._session.scalar(
            select(ServiceOrderModel)
            .where(ServiceOrderModel.id == order_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return _order(model) if model else None

    def list(self, query: ServiceOrderQuery) -> tuple[list[ServiceOrder], int]:
        statuses = [s.value for s in query.statuses]
        where = [ServiceOrderModel.status.in_(statuses)]
        rank = case(
            {status.value: position for position, status in enumerate(LISTING_ORDER)},
            value=ServiceOrderModel.status,
        )
        order_by = [rank, ServiceOrderModel.id]
        if query.customer_id is not None:
            where = [*where, ServiceOrderModel.customer_id == query.customer_id]
            order_by = [ServiceOrderModel.id.desc()]  # o cliente ve a OS mais recente primeiro
        total = self._session.scalar(
            select(func.count()).select_from(ServiceOrderModel).where(*where)
        )
        rows = self._session.scalars(
            select(ServiceOrderModel)
            .where(*where)
            .order_by(*order_by)
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return [_order(m) for m in rows], int(total or 0)

    def execution_time(self) -> ExecutionTime:
        """Do inicio ao fim do reparo, nas OS finalizadas."""
        started, finished = ServiceOrderModel.started_at, ServiceOrderModel.finished_at
        seconds = extract("epoch", finished) - extract("epoch", started)
        count, average = self._session.execute(
            select(func.count(), func.avg(seconds)).where(finished.is_not(None))
        ).one()
        return ExecutionTime(count, None if average is None else round(float(average), 1))

    def has_active_for_vehicle(self, vehicle_id: int) -> bool:
        active = [s.value for s in ACTIVE_STATUSES]
        return self._exists(
            ServiceOrderModel.vehicle_id == vehicle_id, ServiceOrderModel.status.in_(active)
        )

    def exists_for_customer(self, customer_id: int) -> bool:
        return self._exists(ServiceOrderModel.customer_id == customer_id)

    def _exists(self, *conditions: object) -> bool:
        query = select(ServiceOrderModel.id).where(*conditions).limit(1)  # type: ignore[arg-type]
        return self._session.scalar(query) is not None


class SqlUserRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_username(self, username: str) -> User | None:
        model = self._session.scalar(select(UserModel).where(UserModel.username == username))
        if model is None:
            return None
        return User(
            id=model.id,
            username=model.username,
            email=model.email,
            hashed_password=model.hashed_password,
            role=UserRole(model.role),
            is_active=model.is_active,
            created_at=model.created_at,
        )
