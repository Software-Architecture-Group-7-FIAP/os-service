"""Injecao de dependencias: sessao por requisicao, servicos e autenticacao."""

import secrets
from collections.abc import Callable, Iterator
from typing import Annotated

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from os_service.adapters.db.repositories import (
    SqlCustomerRepository,
    SqlServiceOrderRepository,
    SqlUserRepository,
    SqlVehicleRepository,
)
from os_service.adapters.db.saga_repo import SqlSagaRepository
from os_service.adapters.security import BcryptHasher, JwtTokenService
from os_service.application.auth import AuthService
from os_service.application.customers import CustomerService
from os_service.application.saga import SagaService
from os_service.application.service_orders import ServiceOrderService
from os_service.application.vehicles import VehicleService
from os_service.domain.exceptions import UnauthorizedError
from os_service.domain.user import User

_bearer = HTTPBearer(auto_error=False)


def get_session(request: Request) -> Iterator[Session]:
    session: Session = request.app.state.runtime.session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


SessionDep = Annotated[Session, Depends(get_session)]


def get_commit_and_send(request: Request, session: SessionDep) -> Callable[[int], None]:
    """Commit antes de enviar o outbox da OS: o `get_session` so faria isso depois da resposta."""

    def commit_and_send(order_id: int) -> None:
        session.commit()
        request.app.state.runtime.dispatcher.try_drain(order_id)

    return commit_and_send


CommitAndSend = Annotated[Callable[[int], None], Depends(get_commit_and_send)]


def get_auth_service(request: Request, session: SessionDep) -> AuthService:
    runtime = request.app.state.runtime
    tokens = JwtTokenService(runtime.jwt_secret(), runtime.settings.jwt_ttl_minutes)
    return AuthService(SqlUserRepository(session), BcryptHasher(), tokens)


AuthDep = Annotated[AuthService, Depends(get_auth_service)]


def current_user(
    auth: AuthDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> User:
    if credentials is None:
        raise UnauthorizedError("Token ausente")
    return auth.current_user(credentials.credentials)


CurrentUser = Annotated[User, Depends(current_user)]


def current_customer_id(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> int:
    if credentials is None:
        raise UnauthorizedError("Token ausente")
    return int(request.app.state.runtime.customer_tokens.customer_id(credentials.credentials))


CurrentCustomerId = Annotated[int, Depends(current_customer_id)]


def require_internal_token(
    request: Request, x_internal_token: Annotated[str | None, Header()] = None
) -> None:
    expected = request.app.state.runtime.internal_token()
    if x_internal_token is None or not secrets.compare_digest(
        x_internal_token.encode(), expected.encode()
    ):
        raise UnauthorizedError("Token interno inválido")


def _repos(
    session: Session,
) -> tuple[SqlCustomerRepository, SqlVehicleRepository, SqlServiceOrderRepository]:
    return (
        SqlCustomerRepository(session),
        SqlVehicleRepository(session),
        SqlServiceOrderRepository(session),
    )


def get_customer_service(session: SessionDep) -> CustomerService:
    customers, vehicles, orders = _repos(session)
    return CustomerService(customers, vehicles, orders)


def get_vehicle_service(session: SessionDep) -> VehicleService:
    customers, vehicles, orders = _repos(session)
    return VehicleService(vehicles, customers, orders)


def get_service_order_service(request: Request, session: SessionDep) -> ServiceOrderService:
    customers, vehicles, _ = _repos(session)
    runtime = request.app.state.runtime
    return ServiceOrderService(
        runtime.orders(session), customers, vehicles, SqlSagaRepository(session), runtime.quotes
    )


def get_saga_service(request: Request, session: SessionDep) -> SagaService:
    return request.app.state.runtime.saga_service(session)


Customers = Annotated[CustomerService, Depends(get_customer_service)]
Vehicles = Annotated[VehicleService, Depends(get_vehicle_service)]
ServiceOrders = Annotated[ServiceOrderService, Depends(get_service_order_service)]
Sagas = Annotated[SagaService, Depends(get_saga_service)]
