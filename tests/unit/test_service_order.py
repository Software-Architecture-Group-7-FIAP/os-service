from datetime import UTC, datetime

import pytest

from os_service.domain.enums import Priority
from os_service.domain.enums import ServiceOrderStatus as S
from os_service.domain.exceptions import ValidationError
from os_service.domain.service_order import ServiceOrder

NOW = datetime(2026, 12, 4, tzinfo=UTC)


def _open() -> ServiceOrder:
    return ServiceOrder.open(customer_id=1, vehicle_id=2, actor="admin")


def _in_diagnosis() -> ServiceOrder:
    return _open().assign_mechanic("João", actor="admin")


def _waiting_start() -> ServiceOrder:
    return _in_diagnosis().submit_for_approval().approve_budget()


def test_open_records_history() -> None:
    order = _open()
    assert order.status == S.RECEBIDA
    assert order.history[0].transition_type == "opened"
    assert order.is_active and not order.is_closed


def test_happy_path_to_delivered() -> None:
    order = (
        _waiting_start()
        .start_execution(NOW, actor="admin")
        .finish_execution(NOW, actor="admin")
        .deliver(actor="admin")
    )
    assert order.status == S.ENTREGUE
    assert order.started_at == NOW and order.finished_at == NOW
    assert [h.to_status for h in order.history][-3:] == [S.EM_EXECUCAO, S.FINALIZADA, S.ENTREGUE]
    assert not order.is_active


def test_operations_do_not_mutate_original() -> None:
    order = _open()
    order.assign_mechanic("João")
    assert order.status == S.RECEBIDA and order.mechanic_name is None


def test_invalid_transitions() -> None:
    with pytest.raises(ValidationError, match="não permitida"):
        _open().transition_to(S.FINALIZADA)
    with pytest.raises(ValidationError, match="já está"):
        _open().transition_to(S.RECEBIDA)
    with pytest.raises(ValidationError, match="finalizada"):
        _open().deliver()
    with pytest.raises(ValidationError, match="não pode ser iniciada"):
        _open().start_execution(NOW)


def test_budget_rejection_returns_to_diagnosis() -> None:
    order = _in_diagnosis().submit_for_approval().reject_budget()
    assert order.status == S.EM_DIAGNOSTICO
    with pytest.raises(ValidationError, match="aguardando aprovação"):
        _in_diagnosis().reject_budget()


def test_purchase_wait_and_reconcile() -> None:
    waiting = _waiting_start().mark_waiting_for_purchase()
    assert waiting.status == S.AGUARDANDO_COMPRA
    assert waiting.mark_ready_to_start().status == S.AGUARDANDO_INICIO
    with pytest.raises(ValidationError):
        _open().mark_waiting_for_purchase()
    with pytest.raises(ValidationError):
        _open().mark_ready_to_start()


def test_mechanic_assignment_rules() -> None:
    order = _in_diagnosis()
    assert order.assign_mechanic("João") is order
    with pytest.raises(ValidationError, match="Motivo"):
        order.assign_mechanic("Maria")
    swapped = order.assign_mechanic("Maria", reason="férias")
    assert swapped.mechanic_name == "Maria"
    assert swapped.history[-1].transition_type == "mechanic_reassignment"
    with pytest.raises(ValidationError, match="primeira atribuição"):
        ServiceOrder(id=1, customer_id=1, vehicle_id=1, status=S.EM_EXECUCAO).assign_mechanic("X")
    late = ServiceOrder(id=1, customer_id=1, vehicle_id=1, status=S.AGUARDANDO_INICIO)
    assert late.assign_mechanic("X").mechanic_name == "X"
    closed = ServiceOrder(id=1, customer_id=1, vehicle_id=1, status=S.FINALIZADA, mechanic_name="A")
    with pytest.raises(ValidationError, match="encerrada"):
        closed.assign_mechanic("B", reason="x")


def test_start_requires_mechanic() -> None:
    order = ServiceOrder(id=1, customer_id=1, vehicle_id=1, status=S.AGUARDANDO_INICIO)
    with pytest.raises(ValidationError, match="Mecânico"):
        order.start_execution(NOW)


def test_priority_and_override() -> None:
    assert _open().set_priority(Priority.URGENT).priority == Priority.URGENT
    closed = ServiceOrder(id=1, customer_id=1, vehicle_id=1, status=S.ENTREGUE)
    with pytest.raises(ValidationError, match="prioridade"):
        closed.set_priority(Priority.LOW)
    fixed = _in_diagnosis().override_status(S.RECEBIDA, "erro de cadastro", actor="admin")
    assert fixed.status == S.RECEBIDA
    assert fixed.history[-1].transition_type == "break_glass_override"
    with pytest.raises(ValidationError, match="Motivo"):
        _open().override_status(S.EM_DIAGNOSTICO, " ")
    with pytest.raises(ValidationError, match="estados iniciais"):
        _open().override_status(S.EM_EXECUCAO, "x")
    with pytest.raises(ValidationError, match="já está"):
        _open().override_status(S.RECEBIDA, "x")
