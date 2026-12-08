from datetime import UTC, datetime, timedelta

import jwt
import pytest
from pydantic import SecretStr

from os_service import config
from os_service.adapters.security import AUDIENCE, ISSUER, BcryptHasher, JwtTokenService
from os_service.config import Settings, database_url, resolve
from os_service.domain.enums import UserRole
from os_service.domain.exceptions import UnauthorizedError
from os_service.domain.user import User
from os_service.runtime import Runtime

SECRET = "jwt-secret-for-tests-0123456789abcdef"
OTHER_SECRET = "another-secret-for-tests-0123456789ab"
USER = User(id=1, username="admin", email="a@b.c", hashed_password="x", role=UserRole.ADMIN)


def test_bcrypt_round_trip() -> None:
    hasher = BcryptHasher()
    hashed = hasher.hash("s3nha")
    assert hasher.verify("s3nha", hashed)
    assert not hasher.verify("outra", hashed)


def test_jwt_issue_and_subject() -> None:
    tokens = JwtTokenService(SECRET, 5)
    assert tokens.subject(tokens.issue(USER)) == "admin"


def test_jwt_rejects_wrong_secret_and_expired() -> None:
    with pytest.raises(UnauthorizedError):
        JwtTokenService(SECRET, 5).subject(JwtTokenService(OTHER_SECRET, 5).issue(USER))
    expired = jwt.encode(
        {"sub": "admin", "aud": AUDIENCE, "iss": ISSUER, "exp": datetime.now(UTC) - timedelta(1)},
        SECRET,
        algorithm="HS256",
    )
    with pytest.raises(UnauthorizedError):
        JwtTokenService(SECRET, 5).subject(expired)


def test_resolve_prefers_value_then_ssm(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings()
    assert resolve(settings, SecretStr("v"), "/p") == "v"
    assert resolve(settings, "plain", None) == "plain"
    monkeypatch.setattr(config, "_ssm_value", lambda name, region: f"ssm:{name}:{region}")
    assert resolve(settings, None, "/p") == "ssm:/p:us-east-1"
    with pytest.raises(RuntimeError):
        resolve(settings, None, None)


def test_database_url_variants() -> None:
    assert str(database_url(Settings(database_url="sqlite://"))) == "sqlite://"
    settings = Settings(
        db_host="db.local",
        db_name="os_hml",
        db_user="os_hml",
        db_password=SecretStr("app"),
        db_master_user="os_admin",
        db_master_password=SecretStr("master"),
    )
    app_url = database_url(settings)
    assert (app_url.username, app_url.database, app_url.password) == ("os_hml", "os_hml", "app")
    master_url = database_url(settings, master=True, database="postgres")
    assert (master_url.username, master_url.database) == ("os_admin", "postgres")


def test_customer_tokens_use_the_environment_issuer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "_ssm_value", lambda name, region: "https://gateway.test")
    created = []
    monkeypatch.setattr(jwt, "PyJWKClient", lambda uri, timeout: created.append((uri, timeout)))
    runtime = Runtime(Settings(gateway_url_parameter="/url", customer_issuer_path="/hml"))

    assert runtime.customer_tokens is runtime.customer_tokens
    assert created == [("https://gateway.test/hml/.well-known/jwks.json", 5)]
