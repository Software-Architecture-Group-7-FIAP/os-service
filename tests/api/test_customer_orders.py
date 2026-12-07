"""Acompanhamento da OS pelo cliente, com o token RS256 da lambda-auth."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from os_service.adapters.security import CustomerTokenVerifier
from tests.api.test_customers_vehicles import OTHER_CPF, _customer, _vehicle

ISSUER = "https://gateway.test/hml"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
PATH = "/customer/service-orders"


class FakeKeys:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error

    def get_signing_key_from_jwt(self, token: str) -> SimpleNamespace:
        if self.error is not None:
            raise self.error
        return SimpleNamespace(key=KEY.public_key())


def _headers(
    customer_id: int = 1, key: rsa.RSAPrivateKey = KEY, **changes: object
) -> dict[str, str]:
    claims = {
        "sub": str(customer_id),
        "scope": "customer",
        "iss": ISSUER,
        "aud": "auto-shop-api",
        "exp": datetime.now(UTC) + timedelta(minutes=5),
        **changes,
    }
    present = {name: value for name, value in claims.items() if value is not None}
    return {"Authorization": f"Bearer {jwt.encode(present, key, algorithm='RS256')}"}


@pytest.fixture
def use_keys(client: TestClient) -> Callable[[FakeKeys], None]:
    def install(keys: FakeKeys) -> None:
        client.app.state.runtime.customer_tokens = CustomerTokenVerifier(keys, ISSUER)

    install(FakeKeys())
    return install


def _order(client: TestClient, auth: dict[str, str], customer_id: int, **vehicle: str) -> int:
    body = {
        "customer_id": customer_id,
        "vehicle_id": _vehicle(client, auth, customer_id, **vehicle)["id"],
    }
    return int(client.post("/service-orders", json=body, headers=auth).json()["id"])


@pytest.mark.usefixtures("use_keys")
def test_customer_sees_only_own_orders(client: TestClient, auth: dict[str, str]) -> None:
    mine = _customer(client, auth)["id"]
    other = _customer(client, auth, OTHER_CPF)["id"]
    order = _order(client, auth, mine)
    foreign = _order(client, auth, other, plate="XYZ9A87")

    page = client.get(PATH, headers=_headers(mine)).json()

    assert (page["total"], [item["id"] for item in page["items"]]) == (1, [order])
    assert client.get(f"{PATH}/{order}", headers=_headers(mine)).json()["status"] == "Recebida"
    assert client.get(f"{PATH}/{foreign}", headers=_headers(mine)).status_code == 404
    assert client.get(f"{PATH}/999", headers=_headers(mine)).status_code == 404


@pytest.mark.usefixtures("use_keys")
def test_response_hides_internal_fields(client: TestClient, auth: dict[str, str]) -> None:
    customer = _customer(client, auth)["id"]
    order = _order(client, auth, customer)

    body = client.get(f"{PATH}/{order}", headers=_headers(customer)).json()

    assert set(body) == {"id", "vehicle_id", "status", "created_at", "started_at", "finished_at"}


@pytest.mark.parametrize(
    "headers",
    [
        pytest.param({}, id="missing"),
        pytest.param({"Authorization": "Bearer not-a-token"}, id="malformed"),
        pytest.param(_headers(key=OTHER_KEY), id="signature"),
        pytest.param(_headers(iss="https://gateway.test/prod"), id="other-environment"),
        pytest.param(_headers(aud="gateway"), id="audience"),
        pytest.param(_headers(exp=datetime.now(UTC) - timedelta(minutes=1)), id="expired"),
        pytest.param(_headers(exp=None), id="without-expiration"),
        pytest.param(_headers(sub=None), id="without-subject"),
        pytest.param(_headers(sub="admin"), id="non-numeric-subject"),
        pytest.param(_headers(scope="admin"), id="scope"),
        pytest.param(_headers(scope=None), id="without-scope"),
    ],
)
@pytest.mark.usefixtures("use_keys")
def test_invalid_customer_token_is_rejected(client: TestClient, headers: dict[str, str]) -> None:
    assert client.get(PATH, headers=headers).status_code == 401


@pytest.mark.usefixtures("use_keys")
def test_tokens_are_not_interchangeable(client: TestClient, auth: dict[str, str]) -> None:
    assert client.get(PATH, headers=auth).status_code == 401
    assert client.get("/service-orders", headers=_headers()).status_code == 401


def test_unknown_key_is_unauthorized(client: TestClient, use_keys: Callable) -> None:
    use_keys(FakeKeys(jwt.PyJWKClientError("no matching key")))

    assert client.get(PATH, headers=_headers()).status_code == 401


def test_unavailable_keys_are_an_upstream_error(client: TestClient, use_keys: Callable) -> None:
    use_keys(FakeKeys(jwt.PyJWKClientConnectionError("timeout")))

    assert client.get(PATH, headers=_headers()).status_code == 502


def test_customer_login_not_configured_is_unauthorized(client: TestClient) -> None:
    assert client.get(PATH, headers=_headers()).status_code == 401
