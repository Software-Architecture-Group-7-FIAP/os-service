from sqlalchemy import Engine, select

from os_service.adapters.db.models import UserModel
from os_service.adapters.security import BcryptHasher
from os_service.migrate import ensure_admin
from tests.conftest import ADMIN_PASSWORD


def _admin_hash(engine: Engine) -> str:
    with engine.connect() as connection:
        query = select(UserModel.hashed_password).where(UserModel.username == "admin")
        return str(connection.scalar(query))


def test_should_rewrite_the_hash_when_the_admin_password_changes(engine: Engine) -> None:
    ensure_admin(engine, "rotated-password")

    hashed = _admin_hash(engine)
    assert BcryptHasher().verify("rotated-password", hashed)
    assert not BcryptHasher().verify(ADMIN_PASSWORD, hashed)


def test_should_keep_the_hash_when_the_admin_password_is_the_same(engine: Engine) -> None:
    before = _admin_hash(engine)

    ensure_admin(engine, ADMIN_PASSWORD)

    assert _admin_hash(engine) == before
