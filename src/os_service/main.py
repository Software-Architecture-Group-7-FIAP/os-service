from importlib.metadata import version

from fastapi import FastAPI
from sqlalchemy.orm import sessionmaker

from os_service.api.errors import register_error_handlers
from os_service.api.routers import auth, customers, health, internal, service_orders, vehicles
from os_service.config import Settings, get_settings
from os_service.runtime import Runtime


def create_app(
    settings: Settings | None = None, session_factory: sessionmaker | None = None
) -> FastAPI:
    app = FastAPI(title="os-service", version=version("os-service"))
    app.state.runtime = Runtime(settings or get_settings(), session_factory)
    register_error_handlers(app)
    for router in (health, auth, customers, vehicles, service_orders, internal):
        app.include_router(router.router)
    return app


app = create_app()
