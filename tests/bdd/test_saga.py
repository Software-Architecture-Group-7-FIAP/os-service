"""Passos de saga.feature: API e banco reais; billing e execution entram como eventos."""

from pytest_bdd import given, parsers, scenarios, then, when

from tests.saga.driver import Driver

scenarios("saga.feature")


@given("uma OS em diagnóstico com mecânico atribuído")
def order_in_diagnosis(saga: Driver) -> None:
    assert saga.order["status"] == "Em diagnóstico"
    assert saga.order["mechanic_name"]


@given("que o atendente pediu o orçamento")
@then("o atendente pode pedir um novo orçamento")
def request_budget(saga: Driver) -> None:
    assert saga.request_budget() == 202
    assert saga.outbound.kinds[-1] == "billing:CreateBudget"


@given("que o billing-service criou o orçamento")
def budget_created(saga: Driver) -> None:
    assert saga.receive("BudgetCreated") == ("Aguardando aprovação", "AWAITING_APPROVAL")


@given("que o cliente aprovou o orçamento")
def budget_approved(saga: Driver) -> None:
    assert saga.receive("BudgetApproved") == ("Aguardando início", "PREPARING")
    assert saga.outbound.kinds[-1] == "execution:ReserveStock"


@given("que o estoque foi reservado")
@when("o estoque é reservado")
def stock_reserved(saga: Driver) -> None:
    assert saga.receive("StockReserved") == ("Aguardando início", "PREPARING")


@given("que o pagamento foi aprovado")
@when("o pagamento é aprovado")
def payment_approved(saga: Driver) -> None:
    saga.receive("BudgetPaid")


@when("o pagamento é recusado")
def payment_refused(saga: Driver) -> None:
    saga.receive("PaymentRefused")


@then("a OS entra na fila da oficina")
def order_queued(saga: Driver) -> None:
    assert saga.state == ("Aguardando início", "QUEUED")
    assert saga.outbound.kinds[-1] == "execution:EnqueueExecution"


@when("a oficina inicia e finaliza o reparo")
def repair(saga: Driver) -> None:
    assert saga.receive("ExecutionStarted") == ("Em execução", "EXECUTING")
    saga.receive("ExecutionFinished")


@when("a oficina inicia o reparo e não consegue concluir")
def repair_fails(saga: Driver) -> None:
    assert saga.receive("ExecutionStarted") == ("Em execução", "EXECUTING")
    assert saga.receive("ExecutionFailed") == ("Em execução", "COMPENSATING")


@when("o atendente entrega o veículo")
def deliver(saga: Driver) -> None:
    assert saga.post("deliver") == 200


@then("a oficina recebe a ordem de liberar o estoque")
def stock_release_requested(saga: Driver) -> None:
    assert saga.outbound.kinds[-1] == "execution:CancelExecution"


@when("a oficina confirma a liberação")
def stock_released(saga: Driver) -> None:
    saga.receive("ExecutionCancelled")


@then("o billing-service recebe a ordem de encerrar o orçamento")
def budget_close_requested(saga: Driver) -> None:
    assert saga.outbound.kinds[-1] == "billing:CloseBudget"


@when("o billing-service confirma o encerramento")
def budget_closed(saga: Driver) -> None:
    saga.receive("BudgetClosed")


@then(parsers.parse('a OS fica "{order}" e a saga "{saga_status}"'))
def final_state(saga: Driver, order: str, saga_status: str) -> None:
    assert saga.state == (order, saga_status)
