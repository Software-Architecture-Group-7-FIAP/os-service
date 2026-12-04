"""Recursos do processo criados sob demanda (engine, segredos), para nao exigir banco/SSM
no import e permitir injecao nos testes."""

from dataclasses import dataclass, field
from functools import cached_property

from sqlalchemy.orm import sessionmaker

from os_service.adapters.db.session import build_engine, build_session_factory
from os_service.config import Settings, resolve


@dataclass
class Runtime:
    settings: Settings
    _session_factory: sessionmaker | None = field(default=None)

    @cached_property
    def session_factory(self) -> sessionmaker:
        if self._session_factory is not None:
            return self._session_factory
        return build_session_factory(build_engine(self.settings))

    def jwt_secret(self) -> str:
        return resolve(self.settings, self.settings.jwt_secret, self.settings.jwt_secret_parameter)

    def internal_token(self) -> str:
        return resolve(
            self.settings, self.settings.internal_token, self.settings.internal_token_parameter
        )
