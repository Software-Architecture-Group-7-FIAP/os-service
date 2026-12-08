from tests.saga.driver import Driver

QUEUED = ("BudgetCreated", "BudgetApproved", "StockReserved", "BudgetPaid")


def _texts(saga: Driver) -> list[str]:
    return [email.data["text"] for email in saga.outbound.emails]


def _statuses(saga: Driver) -> list[str]:
    return [email.data["subject"].split(": ")[1] for email in saga.outbound.emails]


def test_should_email_the_customer_at_every_status_change(saga: Driver) -> None:
    saga.request_budget()
    saga.receive(*QUEUED, "ExecutionStarted", "ExecutionFinished")
    saga.post("deliver")

    assert _statuses(saga) == [
        "Recebida",
        "Em diagnóstico",
        "Aguardando aprovação",
        "Aguardando início",
        "Em execução",
        "Finalizada",
        "Entregue",
    ]
    first = saga.outbound.emails[0]
    customer = saga.client.get(f"/customers/{saga.order['customer_id']}", headers=saga.auth).json()
    assert first.data["to"] == customer["email"]
    assert first.data["subject"] == f"OS {saga.order_id}: Recebida"
    assert customer["name"] in first.data["text"]
    assert "(ABC1D23)" in first.data["text"]


def test_should_send_the_total_and_the_link_only_with_the_budget(saga: Driver) -> None:
    saga.request_budget()
    saga.receive(*QUEUED)

    with_link = [text for text in _texts(saga) if "https://pay.test/x" in text]

    assert len(with_link) == 1
    assert "Total: R$ 100,00." in with_link[0]


def test_should_say_the_money_is_back_when_a_paid_repair_fails(saga: Driver) -> None:
    saga.request_budget()
    saga.receive(*QUEUED, "ExecutionStarted", "ExecutionFailed", "BudgetClosed")

    assert "O valor pago foi devolvido." in _texts(saga)[-1]
    assert "bloco trincado" not in _texts(saga)[-1]


def test_should_not_mention_a_refund_when_nothing_was_paid(saga: Driver) -> None:
    saga.request_budget()
    saga.receive("BudgetCreated", "BudgetRejected")

    assert "voltou para o diagnóstico" in _texts(saga)[-1]
    assert "devolvido" not in _texts(saga)[-1]


def test_should_not_email_when_only_the_mechanic_or_the_priority_changes(saga: Driver) -> None:
    before = len(saga.outbound.emails)

    assert saga.patch("assign-mechanic", mechanic_name="Sandra", reason="folga") == 200
    assert saga.patch("priority", priority="Alta") == 200

    assert len(saga.outbound.emails) == before


def test_should_not_reuse_an_old_link_when_the_status_is_corrected_by_hand(saga: Driver) -> None:
    saga.patch("status-override", status="Aguardando aprovação", reason="teste")
    assert "Total" not in _texts(saga)[-1]
    saga.patch("status-override", status="Em diagnóstico", reason="teste")
    saga.request_budget()
    saga.receive("BudgetCreated", "BudgetRejected")

    saga.patch("status-override", status="Aguardando aprovação", reason="teste")

    assert "https://pay.test/x" not in _texts(saga)[-1]


def test_should_keep_the_order_open_when_the_queue_is_down(saga: Driver) -> None:
    customer, sent = saga.order["customer_id"], len(saga.outbound.emails)
    saga.outbound.down = True
    saga.open_order("XYZ9876", customer)
    assert saga.order["status"] == "Em diagnóstico"

    saga.outbound.down = False
    saga.runtime.dispatcher.retry_failed()

    assert _statuses(saga)[sent:] == ["Recebida", "Em diagnóstico"]
