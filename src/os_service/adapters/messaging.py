"""SQS FIFO: envio de comandos e consumo de eventos, numa thread do processo da API."""

import logging
from collections.abc import Callable
from threading import Event
from typing import Any

from os_service import telemetry
from os_service.application.messages import Message

logger = logging.getLogger(__name__)

# boto3 nao tem tipos para os clients; o alias deixa explicito onde eles circulam.
AwsClient = Any

POLL_SECONDS = 20


class SqsSender:
    def __init__(self, sqs: AwsClient, queue_url: Callable[[str], str]) -> None:
        self._sqs = sqs
        self._queue_url = queue_url

    def __call__(self, destination: str, message: Message) -> None:
        self._sqs.send_message(
            QueueUrl=self._queue_url(destination),
            MessageBody=message.model_dump_json(),
            MessageGroupId=message.group,
            MessageDeduplicationId=message.id,
        )


class SqsWorker:
    def __init__(self, sqs: AwsClient, queue_url: str, handle: Callable[[Message], None]) -> None:
        self._sqs = sqs
        self._queue_url = queue_url
        self._handle = handle

    def poll(self, wait_seconds: int = POLL_SECONDS) -> None:
        """Uma mensagem por vez, apagada so depois de aplicada."""
        response = self._sqs.receive_message(
            QueueUrl=self._queue_url, MaxNumberOfMessages=1, WaitTimeSeconds=wait_seconds
        )
        for raw in response.get("Messages", []):
            message = Message.model_validate_json(raw["Body"])
            with telemetry.consuming(message):
                self._handle(message)
            self._sqs.delete_message(QueueUrl=self._queue_url, ReceiptHandle=raw["ReceiptHandle"])


def run_forever(name: str, step: Callable[[], None], stop: Event, backoff: float = 5) -> None:
    while not stop.is_set():
        try:
            step()
        except Exception:  # a thread nao pode morrer com o pod saudavel
            logger.exception("Falha em %s; nova tentativa em %ss", name, backoff)
            stop.wait(backoff)
