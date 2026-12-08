"""Lambda: envia pelo SES os e-mails que o os-service deixou na fila.

Nunca registra destinatario nem texto: o e-mail do orcamento leva o link de aprovacao.
"""

import json
import logging
import os
from functools import lru_cache
from typing import Any

import boto3

logger = logging.getLogger()
logger.setLevel(logging.INFO)


@lru_cache
def ses() -> Any:
    return boto3.client("sesv2")


def handler(event: dict[str, Any], _context: object) -> None:
    for record in event["Records"]:
        _send(json.loads(record["body"]))


def _send(message: dict[str, Any]) -> None:
    email, order_id = message["data"], message["service_order_id"]
    content = {
        "Simple": {
            "Subject": {"Data": email["subject"], "Charset": "UTF-8"},
            "Body": {"Text": {"Data": email["text"], "Charset": "UTF-8"}},
        }
    }
    errors = ses().exceptions
    try:
        ses().send_email(
            FromEmailAddress=os.environ["SENDER"],
            Destination={"ToAddresses": [email["to"]]},
            Content=content,
        )
    except (errors.MessageRejected, errors.BadRequestException) as error:
        # Definitivo (no sandbox do SES, destinatario nao verificado): repetir nao resolve.
        logger.warning("E-mail da OS %s recusado: %s", order_id, type(error).__name__)
        return
    logger.info("E-mail da OS %s enviado", order_id)
