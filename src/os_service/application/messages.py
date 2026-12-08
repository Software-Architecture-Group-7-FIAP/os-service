"""Envelope das mensagens da saga. `saga_id` e o correlation id entre os servicos."""

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class Message(BaseModel):
    model_config = ConfigDict(frozen=True)

    id: str
    type: str
    saga_id: str | None = None
    service_order_id: int | None = None
    occurred_at: datetime
    data: dict[str, Any] = {}
    # Cabecalhos W3C do trace de quem gerou a mensagem.
    trace: dict[str, str] = {}

    @property
    def group(self) -> str:
        """Ordem FIFO por OS."""
        return str(self.service_order_id)
