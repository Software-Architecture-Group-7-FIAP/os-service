"""Orcamento da OS: pede, acompanha e cancela a saga."""

from fastapi import APIRouter, Request, status
from sqlalchemy.orm import Session

from os_service.api.deps import CurrentUser, Sagas, SessionDep
from os_service.api.schemas import BudgetCancelIn, BudgetRequestIn, SagaOut
from os_service.domain.saga import Saga
from os_service.runtime import Runtime

router = APIRouter(prefix="/service-orders/{order_id}", tags=["saga"])


def _accepted(request: Request, session: Session, saga: Saga) -> SagaOut:
    """Commit antes de enviar: o `get_session` so faria isso depois da resposta."""
    session.commit()
    runtime: Runtime = request.app.state.runtime
    runtime.dispatcher.try_drain(saga.service_order_id)
    return SagaOut.model_validate(saga)


@router.post("/budget", response_model=SagaOut, status_code=status.HTTP_202_ACCEPTED)
def request_budget(
    order_id: int,
    body: BudgetRequestIn,
    request: Request,
    session: SessionDep,
    sagas: Sagas,
    _: CurrentUser,
) -> SagaOut:
    """Cota servicos e pecas e inicia a saga. O link de aprovacao aparece em `GET /saga`."""
    products = [line.to_domain() for line in body.products]
    return _accepted(request, session, sagas.start(order_id, body.service_ids, products))


@router.post("/budget/cancel", response_model=SagaOut, status_code=status.HTTP_202_ACCEPTED)
def cancel_budget(
    order_id: int,
    body: BudgetCancelIn,
    request: Request,
    session: SessionDep,
    sagas: Sagas,
    user: CurrentUser,
) -> SagaOut:
    """Desfaz tudo antes de a execucao comecar: libera estoque e cancela ou reembolsa."""
    return _accepted(request, session, sagas.cancel(order_id, body.reason, user.username))


@router.get("/saga", response_model=SagaOut)
def current_saga(order_id: int, sagas: Sagas, _: CurrentUser) -> SagaOut:
    return SagaOut.model_validate(sagas.current(order_id))
