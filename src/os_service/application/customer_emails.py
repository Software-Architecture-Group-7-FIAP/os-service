"""E-mail ao cliente a cada mudanca de status da OS, gravado no outbox na mesma transacao."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from os_service.application.messages import Message
from os_service.application.ports import (
    CustomerRepository,
    MessageStore,
    SagaRepository,
    VehicleRepository,
)
from os_service.domain.enums import ServiceOrderStatus
from os_service.domain.saga import Saga, SagaStatus
from os_service.domain.service_order import ServiceOrder

EMAIL = "email"
S = ServiceOrderStatus

TEXTS: dict[ServiceOrderStatus, str] = {
    S.RECEBIDA: "Recebemos o {car}. O próximo passo é o diagnóstico.",
    S.EM_DIAGNOSTICO: "O {car} está em diagnóstico. Você recebe o orçamento por e-mail.",
    S.AGUARDANDO_APROVACAO: "O orçamento do {car} está pronto.",
    S.AGUARDANDO_INICIO: "Orçamento do {car} aprovado. O reparo começa depois do pagamento e da "
    "reserva das peças.",
    S.AGUARDANDO_COMPRA: "O reparo do {car} está esperando a chegada de uma peça.",
    S.EM_EXECUCAO: "O reparo do {car} começou.",
    S.FINALIZADA: "O {car} está pronto. Você já pode buscar.",
    S.ENTREGUE: "O {car} foi entregue. Obrigado pela confiança.",
}
UNDONE = "O orçamento do {car} foi encerrado e o carro voltou para o diagnóstico."
REFUNDED = " O valor pago foi devolvido."
BUDGET_UNDONE = frozenset({"budget_rejected", "budget_compensated"})


def _brl(total: str) -> str:
    return f"R$ {Decimal(total):,.2f}".translate(str.maketrans(",.", ".,"))


def _text(order: ServiceOrder, saga: Saga | None, car: str) -> str:
    if order.history[-1].transition_type in BUDGET_UNDONE:
        refund = REFUNDED if saga is not None and saga.paid else ""
        return UNDONE.format(car=car) + refund
    text = TEXTS[order.status].format(car=car)
    # Status corrigido a mao pode nao ter saga, ou ter so uma ja encerrada.
    if order.status != S.AGUARDANDO_APROVACAO or saga is None:
        return text
    if saga.status != SagaStatus.AWAITING_APPROVAL:
        return text
    return f"{text} Total: {_brl(saga.total)}.\n\nPara aprovar e pagar:\n{saga.approval_url}"


class CustomerEmails:
    def __init__(
        self,
        customers: CustomerRepository,
        vehicles: VehicleRepository,
        sagas: SagaRepository,
        messages: MessageStore,
    ) -> None:
        self._customers = customers
        self._vehicles = vehicles
        self._sagas = sagas
        self._messages = messages

    def status_changed(self, order: ServiceOrder) -> None:
        customer = self._customers.get(order.customer_id)
        vehicle = self._vehicles.get(order.vehicle_id)
        if order.id is None or customer is None or vehicle is None:
            return
        car = f"{vehicle.brand} {vehicle.model} ({vehicle.plate})"
        text = _text(order, self._sagas.latest(order.id), car)
        message = Message(
            id=str(uuid4()),
            type="SendEmail",
            service_order_id=order.id,
            occurred_at=datetime.now(UTC),
            data={
                "to": customer.email,
                "subject": f"OS {order.id}: {order.status.value}",
                "text": f"Olá, {customer.name}.\n\n{text}\n\nOficina",
            },
        )
        self._messages.enqueue(EMAIL, message)
