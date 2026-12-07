from dataclasses import asdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from os_service import telemetry
from os_service.adapters.db.models import OutboxModel, ProcessedMessageModel, SagaModel
from os_service.application.messages import Message
from os_service.domain.saga import ENDED_STATUSES, ProductLine, Saga, SagaStatus, StockStatus


def _saga(model: SagaModel) -> Saga:
    return Saga(
        id=model.id,
        service_order_id=model.service_order_id,
        parts=tuple(ProductLine(**part) for part in model.parts),
        total=model.total,
        created_at=model.created_at,
        updated_at=model.updated_at,
        status=SagaStatus(model.status),
        stock=StockStatus(model.stock),
        paid=model.paid,
        approval_url=model.approval_url,
        failure_reason=model.failure_reason,
    )


def _report(saga: Saga, before: str | None) -> None:
    if before != saga.status:
        telemetry.record(
            "SagaStep",
            saga_id=saga.id,
            service_order_id=saga.service_order_id,
            from_status=before,
            to_status=saga.status.value,
        )


class SqlSagaRepository:
    """As leituras que decidem algo acontecem depois da trava na linha da OS."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, saga: Saga) -> None:
        self._session.add(
            SagaModel(
                id=saga.id,
                service_order_id=saga.service_order_id,
                parts=[asdict(part) for part in saga.parts],
                total=saga.total,
                status=saga.status.value,
                stock=saga.stock.value,
                paid=saga.paid,
                created_at=saga.created_at,
                updated_at=saga.updated_at,
            )
        )
        self._session.flush()
        _report(saga, None)

    def save(self, saga: Saga) -> None:
        model = self._session.get_one(SagaModel, saga.id)
        before = model.status
        model.status = saga.status.value
        model.stock = saga.stock.value
        model.paid = saga.paid
        model.approval_url = saga.approval_url
        model.failure_reason = saga.failure_reason
        model.updated_at = saga.updated_at
        self._session.flush()
        _report(saga, before)

    def get(self, saga_id: str) -> Saga | None:
        model = self._session.get(SagaModel, saga_id)
        return _saga(model) if model else None

    def latest(self, order_id: int) -> Saga | None:
        model = self._session.scalar(
            select(SagaModel)
            .where(SagaModel.service_order_id == order_id)
            .order_by(SagaModel.created_at.desc())
            .limit(1)
        )
        return _saga(model) if model else None

    def active(self, order_id: int) -> Saga | None:
        ended = [status.value for status in ENDED_STATUSES]
        model = self._session.scalar(
            select(SagaModel).where(
                SagaModel.service_order_id == order_id, SagaModel.status.not_in(ended)
            )
        )
        return _saga(model) if model else None

    def orders_waiting_for_stock(self) -> list[int]:
        """Mais antigas primeiro."""
        rows = self._session.scalars(
            select(SagaModel.service_order_id)
            .where(
                SagaModel.status == SagaStatus.PREPARING.value,
                SagaModel.stock != StockStatus.RESERVED.value,
            )
            .order_by(SagaModel.created_at)
        )
        return list(rows)


class SqlMessageStore:
    """Outbox dos comandos e registro dos eventos ja aplicados."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def register(self, message_id: str) -> bool:
        if self._session.get(ProcessedMessageModel, message_id) is not None:
            return False
        self._session.add(ProcessedMessageModel(id=message_id))
        self._session.flush()
        return True

    def enqueue(self, destination: str, message: Message) -> None:
        self._session.add(
            OutboxModel(
                service_order_id=message.service_order_id,
                destination=destination,
                body=telemetry.traced(message).model_dump_json(),
            )
        )
        self._session.flush()

    def pending(self, order_id: int) -> list[OutboxModel]:
        rows = select(OutboxModel).where(OutboxModel.service_order_id == order_id)
        return list(self._session.scalars(rows.order_by(OutboxModel.id)))

    def pending_orders(self) -> set[int]:
        return set(self._session.scalars(select(OutboxModel.service_order_id).distinct()))
