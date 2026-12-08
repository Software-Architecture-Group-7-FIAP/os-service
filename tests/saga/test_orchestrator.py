import pytest

from os_service.application.messages import Message
from tests.saga.driver import Driver

APPROVED = ("BudgetCreated", "BudgetApproved")
QUEUED = (*APPROVED, "StockReserved", "BudgetPaid")


def test_full_flow(saga: Driver) -> None:
    assert saga.request_budget() == 202
    assert saga.state == ("Em diagnóstico", "STARTED")

    assert saga.receive("BudgetCreated") == ("Aguardando aprovação", "AWAITING_APPROVAL")
    assert saga.saga["approval_url"] == "https://pay.test/x"
    assert saga.receive("BudgetApproved") == ("Aguardando início", "PREPARING")
    assert saga.receive("StockReserved", "BudgetPaid") == ("Aguardando início", "QUEUED")
    assert saga.receive("ExecutionStarted") == ("Em execução", "EXECUTING")
    assert saga.receive("ExecutionFinished") == ("Finalizada", "COMPLETED")
    assert saga.post("deliver") == 200

    assert saga.outbound.kinds == [
        "billing:CreateBudget",
        "execution:ReserveStock",
        "execution:EnqueueExecution",
    ]
    create, reserve, enqueue = (message for _, message in saga.outbound.sent)
    assert create.data["lines"] == [
        {
            "kind": "service",
            "item_id": "s1",
            "name": "Troca de óleo",
            "quantity": 1,
            "unit_price": "100.00",
        }
    ]
    assert create.data["customer_name"]
    assert reserve.data == {"items": [{"product_id": "p1", "quantity": 4}]}
    assert enqueue.data == {"priority": "Normal"}
    assert {m.saga_id for m in (create, reserve, enqueue)} == {saga.saga["id"]}


def test_payment_before_stock_and_before_approval_event(saga: Driver) -> None:
    saga.request_budget()

    assert saga.receive("BudgetCreated", "BudgetPaid") == ("Aguardando início", "PREPARING")
    assert saga.receive("BudgetApproved", "StockReserved") == ("Aguardando início", "QUEUED")
    assert saga.outbound.kinds.count("execution:ReserveStock") == 1


def test_order_without_parts_skips_stock(saga: Driver) -> None:
    saga.quotes.parts = ()
    saga.request_budget()

    assert saga.receive(*APPROVED, "BudgetPaid") == ("Aguardando início", "QUEUED")
    assert "execution:ReserveStock" not in saga.outbound.kinds


def test_customer_rejects_and_gets_a_new_budget(saga: Driver) -> None:
    saga.request_budget()

    assert saga.receive("BudgetCreated", "BudgetRejected") == ("Em diagnóstico", "COMPENSATED")
    assert saga.outbound.kinds == ["billing:CreateBudget"]
    assert saga.request_budget() == 202
    assert saga.saga["status"] == "STARTED"


def test_refused_payment_releases_stock_and_closes_budget(saga: Driver) -> None:
    saga.request_budget()

    saga.receive(*APPROVED, "StockReserved", "PaymentRefused")
    assert saga.state == ("Aguardando início", "COMPENSATING")
    assert saga.outbound.kinds[-1] == "execution:CancelExecution"
    saga.receive("ExecutionCancelled")
    assert saga.outbound.kinds[-1] == "billing:CloseBudget"
    assert saga.receive("BudgetClosed") == ("Em diagnóstico", "COMPENSATED")

    last = saga.order["history"][-1]
    assert last["reason"] == "Pagamento recusado (orçamento: Cancelado)"
    assert saga.request_budget() == 202


@pytest.mark.parametrize(
    "events",
    [(), ("BudgetCreated",), APPROVED, (*APPROVED, "StockShortage", "BudgetPaid"), QUEUED],
)
def test_admin_cancels_before_execution_starts(saga: Driver, events: tuple[str, ...]) -> None:
    saga.request_budget()
    saga.receive(*events)

    assert saga.post("budget/cancel", reason="peça descontinuada") == 202
    assert saga.post("budget/cancel", reason="de novo") == 202

    assert saga.outbound.kinds.count("execution:CancelExecution") == 1
    assert saga.receive("ExecutionCancelled", "BudgetClosed") == ("Em diagnóstico", "COMPENSATED")
    assert "peça descontinuada" in saga.saga["failure_reason"]


def test_late_events_do_not_disturb_compensation(saga: Driver) -> None:
    saga.request_budget()
    saga.receive("BudgetCreated")
    saga.post("budget/cancel", reason="desistiu")

    state = saga.receive("BudgetApproved", "BudgetPaid", "StockReserved", "StockShortage")

    assert state == ("Aguardando aprovação", "COMPENSATING")
    assert "execution:EnqueueExecution" not in saga.outbound.kinds


@pytest.mark.parametrize("answer", ["ExecutionCancelRejected", "ExecutionStarted"])
def test_cancel_loses_to_started_execution(saga: Driver, answer: str) -> None:
    saga.request_budget()
    saga.receive(*QUEUED)
    saga.post("budget/cancel", reason="tarde demais")

    assert saga.receive(answer) == ("Em execução", "EXECUTING")
    assert saga.receive("ExecutionStarted", "ExecutionCancelRejected")[1] == "EXECUTING"
    assert "billing:CloseBudget" not in saga.outbound.kinds
    assert saga.saga["failure_reason"] is None
    assert saga.post("budget/cancel", reason="x") == 409
    assert saga.receive("ExecutionFinished") == ("Finalizada", "COMPLETED")


def test_failed_repair_refunds_and_returns_to_diagnosis(saga: Driver) -> None:
    saga.request_budget()
    saga.receive(*QUEUED, "ExecutionStarted")

    assert saga.receive("ExecutionFailed") == ("Em execução", "COMPENSATING")
    assert saga.outbound.kinds[-1] == "billing:CloseBudget"
    assert "execution:CancelExecution" not in saga.outbound.kinds  # a oficina ja liberou as pecas
    assert saga.receive("BudgetClosed") == ("Em diagnóstico", "COMPENSATED")

    reason = "Reparo não concluído: bloco trincado (orçamento: Cancelado)"
    assert saga.saga["failure_reason"] == reason
    assert saga.request_budget() == 202


@pytest.mark.parametrize(
    "late", ["ExecutionStarted", "ExecutionCancelRejected", "ExecutionCancelled", "ExecutionFailed"]
)
def test_late_workshop_events_do_not_disturb_a_failed_repair(saga: Driver, late: str) -> None:
    """Admin cancela enquanto a oficina inicia e falha; as respostas chegam fora de ordem."""
    saga.request_budget()
    saga.receive(*QUEUED)
    saga.post("budget/cancel", reason="desistiu")

    assert saga.receive("ExecutionFailed", late) == ("Em execução", "COMPENSATING")
    assert saga.outbound.kinds.count("billing:CloseBudget") == 1
    assert saga.receive("BudgetClosed", late) == ("Em diagnóstico", "COMPENSATED")


def test_failed_repair_converges_when_the_cancel_reply_comes_first(saga: Driver) -> None:
    saga.request_budget()
    saga.receive(*QUEUED)
    saga.post("budget/cancel", reason="desistiu")

    saga.receive("ExecutionCancelled", "ExecutionStarted", "BudgetClosed", "ExecutionFailed")

    assert saga.receive("BudgetClosed") == ("Em diagnóstico", "COMPENSATED")


def test_finished_before_started_applies_both(saga: Driver) -> None:
    saga.request_budget()

    state = saga.receive(*QUEUED, "ExecutionFinished", "ExecutionStarted")

    assert state == ("Finalizada", "COMPLETED")
    assert saga.order["started_at"] and saga.order["finished_at"]


def test_shortage_waits_for_restock(saga: Driver) -> None:
    saga.request_budget()

    assert saga.receive(*APPROVED, "StockShortage") == ("Aguardando compra", "PREPARING")
    saga.restock()
    assert saga.receive("StockShortage") == ("Aguardando compra", "PREPARING")
    saga.restock()
    assert saga.receive("StockReserved") == ("Aguardando início", "PREPARING")
    saga.restock()

    assert saga.outbound.kinds.count("execution:ReserveStock") == 3
    assert saga.receive("BudgetPaid") == ("Aguardando início", "QUEUED")


def test_restock_before_the_shortage_event_is_not_lost(saga: Driver) -> None:
    saga.request_budget()
    saga.receive(*APPROVED)

    saga.restock()

    assert saga.outbound.kinds.count("execution:ReserveStock") == 2


@pytest.mark.parametrize(
    "release",
    [
        ("PaymentRefused", "ExecutionCancelled"),
        ("BudgetPaid", "ExecutionStarted", "ExecutionFailed"),
    ],
)
def test_stock_released_by_one_order_is_offered_to_another(
    saga: Driver, release: tuple[str, ...]
) -> None:
    first = saga.order_id
    saga.request_budget()
    saga.receive(*APPROVED, "StockReserved")
    saga.open_order("XYZ9876", saga.order["customer_id"])
    saga.request_budget()
    saga.receive(*APPROVED, "StockShortage")
    second, saga.order_id = saga.order_id, first

    saga.receive(*release)

    assert saga.outbound.sent[-1][1].type == "ReserveStock"
    assert saga.outbound.sent[-1][1].service_order_id == second


def test_duplicate_message_is_applied_once(saga: Driver) -> None:
    saga.request_budget()
    saga.receive("BudgetCreated")
    approved = saga.event("BudgetApproved")

    saga.runtime.consumer.handle(approved)
    saga.runtime.consumer.handle(approved)

    assert saga.outbound.kinds.count("execution:ReserveStock") == 1


def test_events_of_other_sagas_are_ignored(saga: Driver) -> None:
    saga.request_budget()

    saga.runtime.consumer.handle(saga.event("BudgetCreated", saga_id="ghost"))
    unknown_order = saga.event("BudgetCreated").model_copy(update={"service_order_id": 999})
    saga.runtime.consumer.handle(unknown_order)
    saga.runtime.consumer.handle(saga.event("SomethingNew"))

    assert saga.state == ("Em diagnóstico", "STARTED")


def test_rules_to_request_and_cancel(saga: Driver) -> None:
    assert saga.post("budget/cancel", reason="nada") == 409
    assert saga.client.get("/service-orders/999/saga", headers=saga.auth).status_code == 404
    assert saga.request_budget() == 202
    assert saga.request_budget() == 409
    assert saga.patch("status-override", status="Recebida", reason="erro") == 409
    saga.receive("BudgetCreated", "BudgetRejected")
    assert saga.patch("status-override", status="Recebida", reason="erro") == 200
    assert saga.request_budget() == 422
    saga.order_id = 999
    assert saga.request_budget() == 404
    assert saga.client.post("/service-orders/1/budget", json={}).status_code == 401


def test_order_without_mechanic_cannot_request_budget(saga: Driver) -> None:
    customer = saga.order["customer_id"]
    saga.patch = lambda *_, **__: 0  # type: ignore[method-assign]
    saga.open_order("XYZ9876", customer)
    del saga.patch
    saga.patch("status-override", status="Em diagnóstico", reason="teste")

    assert saga.request_budget() == 422


def test_failed_send_is_retried_in_order(saga: Driver) -> None:
    saga.outbound.down = True
    assert saga.request_budget() == 202  # gravado; a fila esta fora
    with pytest.raises(ConnectionError):
        saga.runtime.consumer.handle(saga.event("BudgetCreated"))
    saga.post("budget/cancel", reason="x")
    saga.runtime.dispatcher.retry_failed()  # falha de envio nao para o consumidor
    assert saga.outbound.sent == []

    saga.outbound.down = False
    saga.runtime.dispatcher.retry_failed()
    saga.runtime.dispatcher.retry_failed()

    assert saga.outbound.kinds == ["billing:CreateBudget", "execution:CancelExecution"]


def test_message_is_immutable_and_grouped_by_order(saga: Driver) -> None:
    message = saga.event("X", saga_id="s")

    assert isinstance(message, Message)
    assert message.group == str(saga.order_id)
