"""Bootstrap e migracoes do banco (`python -m os_service.migrate`, no initContainer).

1. Com o usuario master (so na nuvem): cria o usuario e o banco do ambiente, se nao existirem.
2. Com o usuario da app: aplica as migracoes Alembic sob advisory lock (seguro com varios pods).
3. Garante o usuario admin inicial (senha vinda do SSM).
"""

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Connection, Engine, create_engine, select, text
from sqlalchemy.pool import NullPool

from os_service.adapters.db.models import UserModel
from os_service.adapters.security import BcryptHasher
from os_service.config import Settings, database_url, get_settings, resolve
from os_service.domain.enums import UserRole

logger = logging.getLogger("os_service.migrate")
_LOCK_ID = 727_001  # advisory lock das migracoes do os-service
ADMIN_USERNAME = "admin"


def _quote(identifier: str) -> str:
    if not identifier.replace("_", "").isalnum():
        raise ValueError(f"Identificador invalido: {identifier}")
    return f'"{identifier}"'


def bootstrap_database(settings: Settings) -> None:
    """Cria usuario e banco do ambiente com o usuario master (idempotente)."""
    if not settings.db_master_user:
        return
    password = resolve(settings, settings.db_password, settings.db_password_parameter)
    master = create_engine(
        database_url(settings, master=True, database="postgres"),
        poolclass=NullPool,
        isolation_level="AUTOCOMMIT",
    )
    user, db = settings.db_user, settings.db_name
    with master.connect() as conn:
        role_exists = conn.scalar(text("SELECT 1 FROM pg_roles WHERE rolname = :u"), {"u": user})
        statement = "ALTER" if role_exists else "CREATE"
        # Senha como literal (DDL nao aceita bind); vem do SSM, alfanumerica.
        literal = password.replace("'", "''")
        conn.execute(text(f"{statement} ROLE {_quote(user)} LOGIN PASSWORD '{literal}'"))
        if not conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :d"), {"d": db}):
            # PG16: o master precisa poder assumir o papel para criar o banco com esse dono.
            conn.execute(text(f"GRANT {_quote(user)} TO CURRENT_USER WITH SET TRUE"))
            conn.execute(text(f"CREATE DATABASE {_quote(db)} OWNER {_quote(user)}"))
            logger.info("banco %s criado", db)
    master.dispose()


def _alembic_config(connection: Connection) -> Config:
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    config.attributes["connection"] = connection
    return config


def upgrade(engine: Engine) -> None:
    with engine.begin() as conn:
        if conn.dialect.name == "postgresql":
            conn.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": _LOCK_ID})
        command.upgrade(_alembic_config(conn), "head")


def ensure_admin(engine: Engine, password: str) -> None:
    """Cria o admin ou, se a senha do SSM mudou, regrava o hash: a senha antiga deixa de valer."""
    hasher = BcryptHasher()
    with engine.begin() as conn:
        current = conn.execute(
            select(UserModel.id, UserModel.hashed_password).where(
                UserModel.username == ADMIN_USERNAME
            )
        ).first()
        if current is not None:
            if not hasher.verify(password, current.hashed_password):
                conn.execute(
                    UserModel.__table__.update()
                    .where(UserModel.id == current.id)
                    .values(hashed_password=hasher.hash(password))
                )
                logger.info("senha do admin atualizada")
            return
        conn.execute(
            UserModel.__table__.insert().values(
                username=ADMIN_USERNAME,
                email="admin@oficina.local",
                hashed_password=hasher.hash(password),
                role=UserRole.ADMIN.value,
                is_active=True,
            )
        )
        logger.info("usuario admin criado")


def run(settings: Settings) -> None:
    bootstrap_database(settings)
    engine = create_engine(database_url(settings), poolclass=NullPool)
    upgrade(engine)
    ensure_admin(
        engine, resolve(settings, settings.admin_password, settings.admin_password_parameter)
    )
    engine.dispose()


if __name__ == "__main__":  # pragma: no cover
    logging.basicConfig(level=logging.INFO)
    run(get_settings())
