"""Liga a saga as filas: aplica eventos e envia os comandos gravados no outbox."""

import logging
from collections.abc import Callable

from sqlalchemy.orm import Session, sessionmaker

from os_service.adapters.db.repositories import SqlServiceOrderRepository
from os_service.adapters.db.saga_repo import SqlMessageStore, SqlSagaRepository
from os_service.application.messages import Message
from os_service.application.saga import SagaService

logger = logging.getLogger(__name__)

Send = Callable[[str, Message], None]
# Eventos que podem ter devolvido estoque a outras OS.
STOCK_EVENTS = frozenset({"StockReplenished", "ExecutionCancelled", "ExecutionFailed"})


class OutboxDispatcher:
    def __init__(self, sessions: sessionmaker, send: Send) -> None:
        self._sessions = sessions
        self._send = send
        self._failed: set[int] = set()
        self._recovered = False

    def drain(self, order_id: int) -> None:
        """Envia na ordem de gravacao. A trava na OS impede dois pods de inverter comandos."""
        self._failed.add(order_id)
        with self._sessions.begin() as session:
            SqlServiceOrderRepository(session).get_for_update(order_id)
            for row in SqlMessageStore(session).pending(order_id):
                self._send(row.destination, Message.model_validate_json(row.body))
                session.delete(row)
        self._failed.discard(order_id)

    def try_drain(self, order_id: int) -> None:
        """O comando ja esta gravado e o worker tenta de novo: uma OS com falha nao derruba a rota
        HTTP nem impede o consumo das outras."""
        try:
            self.drain(order_id)
        except Exception:
            logger.exception("Comandos da OS %s nao enviados; o worker vai repetir", order_id)

    def retry_failed(self) -> None:
        """So consulta o banco na partida (queda do pod) ou se algo falhou: o Aurora pode pausar."""
        if not self._recovered:
            with self._sessions() as session:
                self._failed.update(SqlMessageStore(session).pending_orders())
            self._recovered = True
        for order_id in sorted(self._failed):
            self.try_drain(order_id)


class EventConsumer:
    def __init__(
        self,
        sessions: sessionmaker,
        build: Callable[[Session], SagaService],
        dispatcher: OutboxDispatcher,
    ) -> None:
        self._sessions = sessions
        self._build = build
        self._dispatcher = dispatcher

    def handle(self, event: Message) -> None:
        if event.service_order_id is not None:
            with self._sessions.begin() as session:
                self._build(session).handle(event)
            # Tambem na repeticao: a primeira entrega pode ter caido antes de enviar.
            self._dispatcher.drain(event.service_order_id)
        if event.type in STOCK_EVENTS:
            self._retry_reservations()

    def _retry_reservations(self) -> None:
        """Uma transacao por OS: nunca segura duas travas."""
        with self._sessions() as session:
            waiting = SqlSagaRepository(session).orders_waiting_for_stock()
        for order_id in waiting:
            with self._sessions.begin() as session:
                self._build(session).retry_reservation(order_id)
            self._dispatcher.drain(order_id)
