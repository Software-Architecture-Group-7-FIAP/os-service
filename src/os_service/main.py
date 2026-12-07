from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.metadata import version
from threading import Event

from fastapi import FastAPI
from sqlalchemy.orm import sessionmaker

from os_service.api.errors import register_error_handlers
from os_service.api.routers import (
    auth,
    customer,
    customers,
    health,
    internal,
    sagas,
    service_orders,
    vehicles,
)
from os_service.config import Settings, get_settings
from os_service.runtime import Runtime

# Encerrar no meio do long poll (20 s) faz o SQS entregar a mensagem a um pod morto, e ela so volta
# 60 s depois. Cabe nos 30 s que o Kubernetes espera.
SHUTDOWN_SECONDS = 25


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    runtime: Runtime = app.state.runtime
    stop = Event()
    consumer = runtime.start_messaging(stop) if runtime.settings.queue_name else None
    yield
    stop.set()
    if consumer is not None:
        consumer.join(SHUTDOWN_SECONDS)


def create_app(
    settings: Settings | None = None, session_factory: sessionmaker | None = None
) -> FastAPI:
    app = FastAPI(title="os-service", version=version("os-service"), lifespan=_lifespan)
    app.state.runtime = Runtime(settings or get_settings(), session_factory)
    register_error_handlers(app)
    for router in (health, auth, customers, vehicles, service_orders, sagas, customer, internal):
        app.include_router(router.router)
    return app


app = create_app()
