from fastapi.testclient import TestClient
from sqlalchemy import Engine, inspect

from tests.conftest import INTERNAL_TOKEN

CPF = "52998224725"


def test_migrations_create_schema(engine: Engine) -> None:
    tables = set(inspect(engine).get_table_names())
    assert {"customers", "vehicles", "service_orders", "users"} <= tables


def test_login_and_me(client: TestClient, auth: dict[str, str]) -> None:
    me = client.get("/auth/me", headers=auth)
    assert me.status_code == 200
    assert me.json()["username"] == "admin"


def test_login_rejects_bad_credentials(client: TestClient) -> None:
    response = client.post("/auth/login", json={"username": "admin", "password": "errada"})
    assert response.status_code == 401
    assert client.post("/auth/login", json={"username": "x", "password": "y"}).status_code == 401


def test_business_routes_require_token(client: TestClient) -> None:
    assert client.get("/customers").status_code == 401
    bad = {"Authorization": "Bearer invalido"}
    assert client.get("/customers", headers=bad).status_code == 401


def test_internal_lookup_requires_shared_token(client: TestClient, auth: dict[str, str]) -> None:
    client.post(
        "/customers",
        json={"name": "Ana", "document": CPF, "email": "ana@example.com", "address": "Rua A"},
        headers=auth,
    )
    body = {"document": "529.982.247-25"}
    assert client.post("/internal/customers/lookup", json=body).status_code == 401
    wrong = {"X-Internal-Token": "errado"}
    assert client.post("/internal/customers/lookup", json=body, headers=wrong).status_code == 401
    accented = {"X-Internal-Token": "é".encode()}
    assert client.post("/internal/customers/lookup", json=body, headers=accented).status_code == 401
    ok = client.post(
        "/internal/customers/lookup", json=body, headers={"X-Internal-Token": INTERNAL_TOKEN}
    )
    assert ok.status_code == 200
    assert ok.json()["name"] == "Ana"
