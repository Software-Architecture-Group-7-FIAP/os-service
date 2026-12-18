"""Agregado Ordem de Servico. Maquina de status herdada da Fase 3 (monolito).

Imutavel: cada operacao devolve uma nova instancia com a transicao registrada no historico.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime

from os_service.domain.enums import Priority, ServiceOrderStatus
from os_service.domain.exceptions import ValidationError
from os_service.domain.saga import ProductLine
from os_service.domain.validators import required_text

S = ServiceOrderStatus

ALLOWED_TRANSITIONS: dict[ServiceOrderStatus, frozenset[ServiceOrderStatus]] = {
    S.RECEBIDA: frozenset({S.EM_DIAGNOSTICO}),
    S.EM_DIAGNOSTICO: frozenset({S.AGUARDANDO_APROVACAO}),
    S.AGUARDANDO_APROVACAO: frozenset({S.AGUARDANDO_INICIO, S.EM_DIAGNOSTICO}),
    S.AGUARDANDO_INICIO: frozenset(
        {S.EM_EXECUCAO, S.AGUARDANDO_APROVACAO, S.AGUARDANDO_COMPRA, S.EM_DIAGNOSTICO}
    ),
    S.AGUARDANDO_COMPRA: frozenset({S.AGUARDANDO_INICIO, S.AGUARDANDO_APROVACAO, S.EM_DIAGNOSTICO}),
    S.EM_EXECUCAO: frozenset({S.FINALIZADA, S.EM_DIAGNOSTICO}),
    S.FINALIZADA: frozenset({S.ENTREGUE}),
    S.ENTREGUE: frozenset(),
}

# Override administrativo so corrige os estados iniciais (antes de existir trabalho executado).
BREAK_GLASS_STATUSES = frozenset(
    {S.RECEBIDA, S.EM_DIAGNOSTICO, S.AGUARDANDO_APROVACAO, S.AGUARDANDO_INICIO, S.AGUARDANDO_COMPRA}
)
CLOSED_STATUSES = frozenset({S.FINALIZADA, S.ENTREGUE})
ACTIVE_STATUSES = frozenset(S) - {S.ENTREGUE}
# Ordem da listagem (enunciado da Fase 2: execucao, aprovacao, diagnostico, recebida). Os status
# criados depois entram na posicao em que o carro esta no fluxo; as encerradas vao para o fim.
LISTING_ORDER = (
    S.EM_EXECUCAO,
    S.AGUARDANDO_INICIO,
    S.AGUARDANDO_COMPRA,
    S.AGUARDANDO_APROVACAO,
    S.EM_DIAGNOSTICO,
    S.RECEBIDA,
    S.FINALIZADA,
    S.ENTREGUE,
)


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class StatusTransition:
    """Registro de auditoria (append-only) de uma mudanca na OS."""

    from_status: ServiceOrderStatus
    to_status: ServiceOrderStatus
    transition_type: str
    reason: str | None = None
    actor: str | None = None
    occurred_at: datetime = field(default_factory=_now)


@dataclass(frozen=True)
class ServiceOrder:
    id: int | None
    customer_id: int
    vehicle_id: int
    status: ServiceOrderStatus = S.RECEBIDA
    priority: Priority = Priority.NORMAL
    mechanic_name: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    created_at: datetime | None = None
    history: tuple[StatusTransition, ...] = ()
    # Pedido do cliente na abertura; o orcamento parte daqui.
    service_ids: tuple[str, ...] = ()
    products: tuple[ProductLine, ...] = ()

    @classmethod
    def open(
        cls,
        customer_id: int,
        vehicle_id: int,
        priority: Priority = Priority.NORMAL,
        actor: str | None = None,
        service_ids: Sequence[str] = (),
        products: Sequence[ProductLine] = (),
    ) -> "ServiceOrder":
        opened = StatusTransition(S.RECEBIDA, S.RECEBIDA, "opened", actor=actor)
        return cls(
            id=None,
            customer_id=customer_id,
            vehicle_id=vehicle_id,
            priority=Priority(priority),
            history=(opened,),
            service_ids=tuple(service_ids),
            products=tuple(products),
        )

    @property
    def is_active(self) -> bool:
        return self.status in ACTIVE_STATUSES

    @property
    def is_closed(self) -> bool:
        return self.status in CLOSED_STATUSES

    def _record(
        self,
        to_status: ServiceOrderStatus,
        transition_type: str,
        reason: str | None,
        actor: str | None,
        **changes: object,
    ) -> "ServiceOrder":
        entry = StatusTransition(self.status, to_status, transition_type, reason, actor)
        return replace(self, status=to_status, history=(*self.history, entry), **changes)

    def transition_to(
        self,
        status: ServiceOrderStatus,
        transition_type: str = "workflow",
        reason: str | None = None,
        actor: str | None = None,
        **changes: object,
    ) -> "ServiceOrder":
        if status == self.status:
            raise ValidationError("OS já está neste status")
        if status not in ALLOWED_TRANSITIONS[self.status]:
            raise ValidationError(
                f"Transição de {self.status.value} para {status.value} não permitida"
            )
        return self._record(status, transition_type, reason, actor, **changes)

    def assign_mechanic(
        self, mechanic_name: str, reason: str | None = None, actor: str | None = None
    ) -> "ServiceOrder":
        name = required_text(mechanic_name, "Nome do mecânico é obrigatório")
        if self.mechanic_name is None:
            if self.status == S.RECEBIDA:
                return self.transition_to(
                    S.EM_DIAGNOSTICO, "mechanic_assignment", actor=actor, mechanic_name=name
                )
            if self.status in {S.AGUARDANDO_INICIO, S.AGUARDANDO_COMPRA}:
                return self._record(
                    self.status, "mechanic_assignment", None, actor, mechanic_name=name
                )
            raise ValidationError(
                "A primeira atribuição de mecânico só é permitida para OS recebida "
                "ou aguardando início/compra"
            )
        if name == self.mechanic_name:
            return self
        if self.is_closed:
            raise ValidationError("Não é possível trocar o mecânico de uma OS encerrada")
        if not reason or not reason.strip():
            raise ValidationError("Motivo da troca de mecânico é obrigatório")
        return self._record(
            self.status, "mechanic_reassignment", reason.strip(), actor, mechanic_name=name
        )

    def submit_for_approval(self, actor: str | None = None) -> "ServiceOrder":
        return self.transition_to(S.AGUARDANDO_APROVACAO, "budget_submitted", actor=actor)

    def approve_budget(self, actor: str | None = None) -> "ServiceOrder":
        return self.transition_to(S.AGUARDANDO_INICIO, "budget_approved", actor=actor)

    def reject_budget(self, actor: str | None = None) -> "ServiceOrder":
        if self.status != S.AGUARDANDO_APROVACAO:
            raise ValidationError("A OS não está aguardando aprovação")
        return self.transition_to(S.EM_DIAGNOSTICO, "budget_rejected", actor=actor)

    def return_to_diagnosis(self, reason: str, actor: str | None = None) -> "ServiceOrder":
        """Saga compensada: a OS pode receber um novo orcamento."""
        return self.transition_to(S.EM_DIAGNOSTICO, "budget_compensated", reason, actor)

    def mark_waiting_for_purchase(self, actor: str | None = None) -> "ServiceOrder":
        if self.status != S.AGUARDANDO_INICIO:
            raise ValidationError("OS deve estar aguardando início para aguardar compra")
        return self.transition_to(S.AGUARDANDO_COMPRA, "inventory_shortage", actor=actor)

    def mark_ready_to_start(self, actor: str | None = None) -> "ServiceOrder":
        if self.status != S.AGUARDANDO_COMPRA:
            raise ValidationError("OS deve estar aguardando compra para voltar à fila de início")
        return self.transition_to(S.AGUARDANDO_INICIO, "inventory_reconciled", actor=actor)

    def start_execution(self, started_at: datetime, actor: str | None = None) -> "ServiceOrder":
        if self.status != S.AGUARDANDO_INICIO:
            raise ValidationError("OS não pode ser iniciada neste status")
        if not self.mechanic_name:
            raise ValidationError("Mecânico deve ser atribuído antes de iniciar a OS")
        return self.transition_to(
            S.EM_EXECUCAO, "execution_started", actor=actor, started_at=started_at
        )

    def finish_execution(self, finished_at: datetime, actor: str | None = None) -> "ServiceOrder":
        return self.transition_to(
            S.FINALIZADA, "execution_finished", actor=actor, finished_at=finished_at
        )

    def deliver(self, actor: str | None = None) -> "ServiceOrder":
        if self.status != S.FINALIZADA:
            raise ValidationError("OS deve estar finalizada para ser entregue")
        return self.transition_to(S.ENTREGUE, "delivered", actor=actor)

    def set_priority(self, priority: Priority) -> "ServiceOrder":
        if self.is_closed:
            raise ValidationError("Não é permitido alterar a prioridade de uma OS encerrada")
        return replace(self, priority=Priority(priority))

    def override_status(
        self, status: ServiceOrderStatus, reason: str, actor: str | None = None
    ) -> "ServiceOrder":
        if not reason.strip():
            raise ValidationError("Motivo da alteração de status é obrigatório")
        if self.status not in BREAK_GLASS_STATUSES or status not in BREAK_GLASS_STATUSES:
            raise ValidationError(
                "Override administrativo só pode corrigir os estados iniciais da OS"
            )
        if self.status == status:
            raise ValidationError("OS já está neste status")
        return self._record(status, "break_glass_override", reason.strip(), actor)
