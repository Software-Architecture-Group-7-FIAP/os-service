"""Recursos do processo criados sob demanda (engine, segredos), para nao exigir banco/SSM
no import e permitir injecao nos testes."""

from dataclasses import dataclass, field
from functools import cached_property
from threading import Event, Thread
from typing import Any

import boto3
from sqlalchemy.orm import Session, sessionmaker

from os_service.adapters.db.repositories import SqlCustomerRepository, SqlServiceOrderRepository
from os_service.adapters.db.saga_repo import SqlMessageStore, SqlSagaRepository
from os_service.adapters.db.session import build_engine, build_session_factory
from os_service.adapters.dispatcher import EventConsumer, OutboxDispatcher, Send
from os_service.adapters.execution_client import ExecutionClient
from os_service.adapters.messaging import SqsSender, SqsWorker, run_forever
from os_service.application.ports import QuoteGateway
from os_service.application.saga import SagaService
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

    def _execution_token(self) -> str:
        settings = self.settings
        return resolve(
            settings, settings.execution_internal_token, settings.execution_internal_token_parameter
        )

    @cached_property
    def quotes(self) -> QuoteGateway:
        return ExecutionClient(self.settings.execution_url, self._execution_token)

    def saga_service(self, session: Session) -> SagaService:
        return SagaService(
            SqlServiceOrderRepository(session),
            SqlCustomerRepository(session),
            SqlSagaRepository(session),
            SqlMessageStore(session),
            self.quotes,
        )

    @cached_property
    def _sqs(self) -> Any:
        return boto3.client("sqs", region_name=self.settings.aws_region)

    def _queue_url(self, name: str | None) -> str:
        return str(self._sqs.get_queue_url(QueueName=name)["QueueUrl"])

    @cached_property
    def send(self) -> Send:
        settings = self.settings
        names = {"billing": settings.billing_queue_name, "execution": settings.execution_queue_name}
        return SqsSender(self._sqs, {key: self._queue_url(name) for key, name in names.items()})

    @cached_property
    def dispatcher(self) -> OutboxDispatcher:
        # `send` resolvido a cada envio: fila ainda inexistente vira nova tentativa, nao queda.
        return OutboxDispatcher(self.session_factory, lambda to, message: self.send(to, message))

    @cached_property
    def consumer(self) -> EventConsumer:
        return EventConsumer(self.session_factory, self.saga_service, self.dispatcher)

    @cached_property
    def worker(self) -> SqsWorker:
        return SqsWorker(self._sqs, self._queue_url(self.settings.queue_name), self.consumer.handle)

    def _consume(self) -> None:
        self.dispatcher.retry_failed()
        self.worker.poll()

    def start_messaging(self, stop: Event) -> None:
        args = ("consumidor", self._consume, stop)
        Thread(target=run_forever, args=args, name="consumidor", daemon=True).start()
