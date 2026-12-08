from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from os_service.config import Settings, database_url


def build_engine(settings: Settings) -> Engine:
    # NullPool: nenhuma conexao fica ociosa aberta, entao o Aurora pode pausar sem trafego.
    return create_engine(database_url(settings), poolclass=NullPool)


def build_session_factory(engine: Engine) -> sessionmaker:
    return sessionmaker(bind=engine, expire_on_commit=False)
