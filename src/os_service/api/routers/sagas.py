"""Orcamento da OS: pede, acompanha e cancela a saga."""

from fastapi import APIRouter, status

from os_service.api.deps import CommitAndSend, CurrentUser, Sagas
from os_service.api.schemas import BudgetCancelIn, BudgetRequestIn, SagaOut

router = APIRouter(prefix="/service-orders/{order_id}", tags=["saga"])


@router.post("/budget", response_model=SagaOut, status_code=status.HTTP_202_ACCEPTED)
def request_budget(
    order_id: int,
    body: BudgetRequestIn,
    send: CommitAndSend,
    sagas: Sagas,
    _: CurrentUser,
) -> SagaOut:
    """Cota servicos e pecas e inicia a saga. O link de aprovacao aparece em `GET /saga`."""
    products = [line.to_domain() for line in body.products]
    saga = sagas.start(order_id, body.service_ids, products)
    send(order_id)
    return SagaOut.model_validate(saga)


@router.post("/budget/cancel", response_model=SagaOut, status_code=status.HTTP_202_ACCEPTED)
def cancel_budget(
    order_id: int,
    body: BudgetCancelIn,
    send: CommitAndSend,
    sagas: Sagas,
    user: CurrentUser,
) -> SagaOut:
    """Desfaz tudo antes de a execucao comecar: libera estoque e cancela ou reembolsa."""
    saga = sagas.cancel(order_id, body.reason, user.username)
    send(order_id)
    return SagaOut.model_validate(saga)


@router.get("/saga", response_model=SagaOut)
def current_saga(order_id: int, sagas: Sagas, _: CurrentUser) -> SagaOut:
    return SagaOut.model_validate(sagas.current(order_id))
