"""Orquestrador da saga. Cada chamada trava a linha da OS e grava OS, saga e comandos (outbox) na
mesma transacao. Evento que nao se aplica ao estado atual e ignorado, nao e erro: repeticoes e
corridas entre servicos sao esperadas."""

import logging
from collections.abc import Sequence
from dataclasses import asdict, replace
from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from os_service.application.messages import Message
from os_service.application.ports import (
    CustomerRepository,
    MessageStore,
    QuoteGateway,
    SagaRepository,
    ServiceOrderRepository,
)
from os_service.domain.enums import ServiceOrderStatus
from os_service.domain.exceptions import ConflictError, NotFoundError, ValidationError
from os_service.domain.saga import ProductLine, Saga, SagaStatus, StockStatus
from os_service.domain.service_order import ServiceOrder

logger = logging.getLogger(__name__)

S = SagaStatus
ACTOR = "saga"
BILLING = "billing"
EXECUTION = "execution"
CANCELLABLE = frozenset({S.STARTED, S.AWAITING_APPROVAL, S.PREPARING, S.QUEUED})


class SagaService:
    def __init__(
        self,
        orders: ServiceOrderRepository,
        customers: CustomerRepository,
        sagas: SagaRepository,
        messages: MessageStore,
        quotes: QuoteGateway,
    ) -> None:
        self._orders = orders
        self._customers = customers
        self._sagas = sagas
        self._messages = messages
        self._quotes = quotes

    def current(self, order_id: int) -> Saga:
        saga = self._sagas.latest(order_id)
        if saga is None:
            raise NotFoundError("OS ainda não teve orçamento solicitado")
        return saga

    def start(
        self, order_id: int, service_ids: Sequence[str], products: Sequence[ProductLine]
    ) -> Saga:
        # Cotacao antes da trava: chamada HTTP nao segura a linha da OS.
        quote = self._quotes.quote(service_ids, products)
        order = self._locked(order_id)
        if self._sagas.active(order_id):
            raise ConflictError("OS já tem orçamento em andamento")
        if order.status != ServiceOrderStatus.EM_DIAGNOSTICO or not order.mechanic_name:
            raise ValidationError("OS precisa estar em diagnóstico, com mecânico atribuído")
        customer = self._customers.get(order.customer_id)
        if customer is None:
            raise NotFoundError("Cliente não encontrado")
        now = datetime.now(UTC)
        saga = Saga(str(uuid4()), order_id, quote.parts, quote.total, now, now)
        self._sagas.add(saga)
        lines = [asdict(line) for line in quote.lines]
        self._send(BILLING, "CreateBudget", saga, customer_name=customer.name, lines=lines)
        return saga

    def cancel(self, order_id: int, reason: str, actor: str) -> Saga:
        """Compensacao pedida pelo admin, antes de a oficina comecar. Se a execucao ja tiver
        iniciado, o execution-service recusa e a saga segue."""
        self._locked(order_id)
        saga = self._sagas.active(order_id)
        if saga is not None and saga.status == S.COMPENSATING:
            return saga
        if saga is None or saga.status not in CANCELLABLE:
            raise ConflictError("OS não tem orçamento que possa ser cancelado")
        return self._compensate(saga, f"Cancelado por {actor}: {reason}")

    def retry_reservation(self, order_id: int) -> None:
        """Entrou estoque: tenta de novo, inclusive quem ainda nao recebeu a resposta de falta."""
        self._locked(order_id)
        saga = self._sagas.active(order_id)
        if saga is not None and saga.is_waiting_for_stock:
            self._reserve(saga)

    def handle(self, event: Message) -> None:
        order_id = event.service_order_id
        order = self._orders.get_for_update(order_id) if order_id is not None else None
        saga = self._sagas.get(event.saga_id) if event.saga_id else None
        if order is None or saga is None or saga.service_order_id != order_id:
            logger.warning("Evento %s sem saga correspondente: %s", event.type, event.id)
            return
        if not self._messages.register(event.id):
            return
        before = saga.status
        after = self._apply(event, order, saga)
        logger.info("Saga %s (OS %s) %s: %s -> %s", saga.id, order_id, event.type, before, after)

    def _apply(self, event: Message, order: ServiceOrder, saga: Saga) -> SagaStatus:
        status = saga.status
        # Reparo que falhou: a OS segue em execucao ate o reembolso. Respostas atrasadas da oficina
        # a um cancelamento anterior nao valem mais.
        repair_failed = status == S.COMPENSATING and order.status == ServiceOrderStatus.EM_EXECUCAO
        match event.type:
            case _ if repair_failed and event.type != "BudgetClosed":
                logger.info("Evento %s ignorado: reparo ja falhou", event.type)
            case "BudgetCreated" if status == S.STARTED:
                # Saga antes da OS: o e-mail da mudanca de status leva o link.
                url = event.data.get("approval_url")
                saga = self._save(saga, status=S.AWAITING_APPROVAL, approval_url=url)
                self._orders.save(order.submit_for_approval(ACTOR))
            case "BudgetApproved" if status == S.AWAITING_APPROVAL:
                saga = self._approve(order, saga)
            case "BudgetRejected" if status == S.AWAITING_APPROVAL:
                self._orders.save(order.reject_budget(ACTOR))
                reason = "Orçamento recusado pelo cliente"
                saga = self._save(saga, status=S.COMPENSATED, failure_reason=reason)
            case "BudgetPaid" if status in {S.AWAITING_APPROVAL, S.PREPARING}:
                # Pagamento implica aprovacao, mesmo que o evento dela chegue depois.
                if status == S.AWAITING_APPROVAL:
                    saga = self._approve(order, saga)
                saga = self._enqueue_if_ready(order, self._save(saga, paid=True))
            case "PaymentRefused" if status in {S.AWAITING_APPROVAL, S.PREPARING}:
                saga = self._compensate(saga, "Pagamento recusado")
            case "StockReserved" if saga.is_waiting_for_stock:
                if order.status == ServiceOrderStatus.AGUARDANDO_COMPRA:
                    order = self._orders.save(order.mark_ready_to_start(ACTOR))
                saga = self._enqueue_if_ready(order, self._save(saga, stock=StockStatus.RESERVED))
            case "StockShortage" if saga.is_waiting_for_stock:
                if order.status == ServiceOrderStatus.AGUARDANDO_INICIO:
                    self._orders.save(order.mark_waiting_for_purchase(ACTOR))
                saga = self._save(saga, stock=StockStatus.SHORTAGE)
            case "ExecutionStarted" if status in {S.QUEUED, S.COMPENSATING}:
                _, saga = self._begin(event, order, saga)
            case "ExecutionCancelRejected" if status == S.COMPENSATING:
                _, saga = self._begin(event, order, saga)
            case "ExecutionFinished" if status in {S.QUEUED, S.COMPENSATING, S.EXECUTING}:
                if status != S.EXECUTING:
                    order, saga = self._begin(event, order, saga)
                self._orders.save(order.finish_execution(event.occurred_at, ACTOR))
                saga = self._save(saga, status=S.COMPLETED)
            case "ExecutionFailed" if status in {S.QUEUED, S.COMPENSATING, S.EXECUTING}:
                if status != S.EXECUTING:
                    _, saga = self._begin(event, order, saga)
                saga = self._fail_repair(event, saga)
            case "ExecutionCancelled" if status == S.COMPENSATING:
                self._send(BILLING, "CloseBudget", saga)
            case "BudgetClosed" if status == S.COMPENSATING:
                saga = self._close(event, order, saga)
            case _:
                logger.info("Evento %s nao se aplica a saga em %s", event.type, status)
        return saga.status

    def _approve(self, order: ServiceOrder, saga: Saga) -> Saga:
        self._orders.save(order.approve_budget(ACTOR))
        if not saga.parts:
            return self._save(saga, status=S.PREPARING, stock=StockStatus.RESERVED)
        self._reserve(saga)
        return self._save(saga, status=S.PREPARING)

    def _reserve(self, saga: Saga) -> None:
        self._send(EXECUTION, "ReserveStock", saga, items=[asdict(part) for part in saga.parts])

    def _enqueue_if_ready(self, order: ServiceOrder, saga: Saga) -> Saga:
        if not saga.is_ready_to_execute:
            return saga
        self._send(EXECUTION, "EnqueueExecution", saga, priority=order.priority.value)
        return self._save(saga, status=S.QUEUED)

    def _begin(self, event: Message, order: ServiceOrder, saga: Saga) -> tuple[ServiceOrder, Saga]:
        started = self._orders.save(order.start_execution(event.occurred_at, ACTOR))
        return started, self._save(saga, status=S.EXECUTING, failure_reason=None)

    def _compensate(self, saga: Saga, reason: str) -> Saga:
        """Primeiro a oficina (fila e estoque); so depois o billing cancela ou reembolsa."""
        self._send(EXECUTION, "CancelExecution", saga)
        return self._save(saga, status=S.COMPENSATING, failure_reason=reason)

    def _fail_repair(self, event: Message, saga: Saga) -> Saga:
        """A oficina ja liberou as pecas; falta cancelar ou reembolsar o orcamento."""
        self._send(BILLING, "CloseBudget", saga)
        reason = f"Reparo não concluído: {event.data.get('reason')}"
        return self._save(saga, status=S.COMPENSATING, failure_reason=reason)

    def _close(self, event: Message, order: ServiceOrder, saga: Saga) -> Saga:
        budget_status = event.data.get("budget_status") or "não criado"
        reason = f"{saga.failure_reason} (orçamento: {budget_status})"
        if order.status != ServiceOrderStatus.EM_DIAGNOSTICO:
            self._orders.save(order.return_to_diagnosis(reason, ACTOR))
        return self._save(saga, status=S.COMPENSATED, failure_reason=reason)

    def _locked(self, order_id: int) -> ServiceOrder:
        order = self._orders.get_for_update(order_id)
        if order is None:
            raise NotFoundError("Ordem de serviço não encontrada")
        return order

    def _save(self, saga: Saga, **changes: Any) -> Saga:
        updated = replace(saga, updated_at=datetime.now(UTC), **changes)
        self._sagas.save(updated)
        return updated

    def _send(self, destination: str, kind: str, saga: Saga, **data: Any) -> None:
        message = Message(
            id=str(uuid4()),
            type=kind,
            saga_id=saga.id,
            service_order_id=saga.service_order_id,
            occurred_at=datetime.now(UTC),
            data=data,
        )
        self._messages.enqueue(destination, message)
