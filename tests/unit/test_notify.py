import json
import logging
from collections.abc import Iterator

import boto3
import pytest
from botocore.exceptions import ClientError
from botocore.stub import ANY, Stubber

from infra.notify import notify

EVENT = {
    "Records": [
        {
            "body": json.dumps(
                {
                    "service_order_id": 7,
                    "data": {"to": "ana@example.com", "subject": "OS 7", "text": "segredo"},
                }
            )
        }
    ]
}


@pytest.fixture
def ses(monkeypatch: pytest.MonkeyPatch) -> Iterator[Stubber]:
    keys = {"aws_access_key_id": "testing", "aws_secret_access_key": "testing"}
    client = boto3.client("sesv2", region_name="us-east-1", **keys)
    monkeypatch.setenv("SENDER", "oficina@example.com")
    monkeypatch.setattr(notify, "ses", lambda: client)
    with Stubber(client) as stubber:
        yield stubber


def test_should_send_the_queued_email(ses: Stubber) -> None:
    expected = {
        "FromEmailAddress": "oficina@example.com",
        "Destination": {"ToAddresses": ["ana@example.com"]},
        "Content": ANY,
    }
    ses.add_response("send_email", {"MessageId": "1"}, expected)

    notify.handler(EVENT, None)

    ses.assert_no_pending_responses()


@pytest.mark.parametrize("code", ["MessageRejected", "BadRequestException"])
def test_should_drop_the_email_when_the_recipient_is_refused(
    ses: Stubber, caplog: pytest.LogCaptureFixture, code: str
) -> None:
    ses.add_client_error("send_email", code, "ana@example.com is not verified")

    with caplog.at_level(logging.INFO):
        notify.handler(EVENT, None)

    assert f"E-mail da OS 7 recusado: {code}" in caplog.text
    assert "ana@example.com" not in caplog.text
    assert "segredo" not in caplog.text


def test_should_fail_when_ses_is_throttling_so_the_queue_retries(ses: Stubber) -> None:
    ses.add_client_error("send_email", "TooManyRequestsException")

    with pytest.raises(ClientError):
        notify.handler(EVENT, None)
