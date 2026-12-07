"""Estado da saga de orcamento, pagamento e execucao de uma OS. Cada tentativa e uma saga nova; a OS
tem no maximo uma ativa. Pagamento e estoque andam em paralelo durante PREPARING."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class SagaStatus(StrEnum):
    STARTED = "STARTED"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    PREPARING = "PREPARING"
    QUEUED = "QUEUED"
    EXECUTING = "EXECUTING"
    COMPENSATING = "COMPENSATING"
    COMPLETED = "COMPLETED"
    COMPENSATED = "COMPENSATED"


class StockStatus(StrEnum):
    PENDING = "PENDING"
    RESERVED = "RESERVED"
    SHORTAGE = "SHORTAGE"


ENDED_STATUSES = frozenset({SagaStatus.COMPLETED, SagaStatus.COMPENSATED})


@dataclass(frozen=True)
class ProductLine:
    product_id: str
    quantity: int


@dataclass(frozen=True)
class Saga:
    id: str
    service_order_id: int
    parts: tuple[ProductLine, ...]
    total: str
    created_at: datetime
    updated_at: datetime
    status: SagaStatus = SagaStatus.STARTED
    stock: StockStatus = StockStatus.PENDING
    paid: bool = False
    approval_url: str | None = None
    failure_reason: str | None = None

    @property
    def is_waiting_for_stock(self) -> bool:
        return self.status == SagaStatus.PREPARING and self.stock != StockStatus.RESERVED

    @property
    def is_ready_to_execute(self) -> bool:
        return self.paid and self.stock == StockStatus.RESERVED
