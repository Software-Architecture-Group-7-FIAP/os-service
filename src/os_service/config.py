"""Configuracao por variaveis de ambiente (prefixo OS_).

Segredos: valor direto (local/testes) ou nome de parametro SSM (nuvem), lido com a role da EC2.
"""

from functools import lru_cache

import boto3
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="OS_", extra="ignore")

    environment: str = "local"
    aws_region: str = "us-east-1"

    database_url: str | None = None
    db_host: str | None = None
    db_host_parameter: str | None = None
    db_port: int = 5432
    db_name: str = "os_local"
    db_user: str = "os_local"
    db_password: SecretStr | None = None
    db_password_parameter: str | None = None

    db_master_user: str | None = None
    db_master_password: SecretStr | None = None
    db_master_password_parameter: str | None = None

    jwt_secret: SecretStr | None = None
    jwt_secret_parameter: str | None = None
    jwt_ttl_minutes: int = 60

    # Emissor do token do cliente (lambda-auth): URL do API Gateway (SSM) + caminho do ambiente.
    # Sem o caminho, as rotas do cliente respondem 401.
    gateway_url_parameter: str | None = None
    customer_issuer_path: str | None = None

    internal_token: SecretStr | None = None
    internal_token_parameter: str | None = None

    # Saga: fila de eventos deste servico e filas de comandos dos outros. Sem fila, o consumidor
    # nao sobe e os comandos ficam no outbox.
    queue_name: str | None = None
    billing_queue_name: str | None = None
    execution_queue_name: str | None = None
    # E-mails ao cliente. Sem fila, nenhum e-mail e gravado.
    email_queue_name: str | None = None

    execution_url: str = "http://execution-service"
    execution_internal_token: SecretStr | None = None
    execution_internal_token_parameter: str | None = None

    admin_password: SecretStr | None = None
    admin_password_parameter: str | None = None


@lru_cache
def _ssm_value(name: str, region: str) -> str:
    response = boto3.client("ssm", region_name=region).get_parameter(Name=name, WithDecryption=True)
    return str(response["Parameter"]["Value"])


def resolve(settings: Settings, value: SecretStr | str | None, parameter: str | None) -> str:
    if value is not None:
        return value.get_secret_value() if isinstance(value, SecretStr) else value
    if parameter:
        return _ssm_value(parameter, settings.aws_region)
    raise RuntimeError("Configuracao ausente: defina o valor ou o parametro SSM")


def database_url(settings: Settings, *, master: bool = False, database: str | None = None) -> URL:
    if settings.database_url and not master:
        from sqlalchemy.engine import make_url

        return make_url(settings.database_url)
    host = resolve(settings, settings.db_host, settings.db_host_parameter)
    if master:
        user = settings.db_master_user or ""
        password = resolve(
            settings, settings.db_master_password, settings.db_master_password_parameter
        )
    else:
        user = settings.db_user
        password = resolve(settings, settings.db_password, settings.db_password_parameter)
    return URL.create(
        "postgresql+psycopg",
        username=user,
        password=password,
        host=host,
        port=settings.db_port,
        database=database or settings.db_name,
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
