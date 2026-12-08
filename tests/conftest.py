from collections.abc import Iterator
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from os_service.config import Settings
from os_service.main import create_app
from os_service.migrate import ensure_admin, upgrade

ADMIN_PASSWORD = "admin-password-for-tests"
INTERNAL_TOKEN = "internal-token-for-tests-0123456789"


@pytest.fixture
def engine() -> Iterator[Engine]:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    event.listen(engine, "connect", lambda conn, _: conn.execute("PRAGMA foreign_keys=ON"))
    upgrade(engine)
    ensure_admin(engine, ADMIN_PASSWORD)
    yield engine
    engine.dispose()


@pytest.fixture
def client(engine: Engine) -> TestClient:
    settings = Settings(
        jwt_secret=SecretStr("jwt-secret-for-tests-0123456789abcdef"),
        internal_token=SecretStr(INTERNAL_TOKEN),
    )
    app = create_app(settings, sessionmaker(bind=engine))
    app.state.runtime.__dict__["send"] = Mock()  # sem AWS; os testes da saga trocam
    return TestClient(app)


@pytest.fixture
def auth(client: TestClient) -> dict[str, str]:
    response = client.post("/auth/login", json={"username": "admin", "password": ADMIN_PASSWORD})
    return {"Authorization": f"Bearer {response.json()['access_token']}"}
