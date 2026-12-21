"""The queue on Amazon SQS (locally ElasticMQ, which speaks the same API).

Credentials come only from boto3's default chain (Pod Identity on the platform).
The endpoint is not a setting of ours: botocore reads AWS_ENDPOINT_URL_SQS itself,
so the local and the AWS runs take exactly the same code path.
"""

import json
import logging
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from feedback_insights.queue.base import MAX_BATCH, Message, QueueError

if TYPE_CHECKING:
    from types_boto3_sqs.client import SQSClient
else:
    SQSClient = object

logger = logging.getLogger("queue")

# Short timeouts and few retries: the dispatcher holds row locks on the items it
# is sending, so a slow SQS must fail fast instead of keeping them locked. The
# read timeout must stay above the receive's long poll (5 s, see worker/loop.py).
CLIENT_CONFIG = Config(
    connect_timeout=2,
    read_timeout=10,
    retries={"max_attempts": 2, "mode": "standard"},
)


def make_sqs_client(region: str) -> SQSClient:
    return boto3.client("sqs", region_name=region, config=CLIENT_CONFIG)


def queue_name(url: str) -> str:
    return url.rstrip("/").rsplit("/", 1)[-1]


def max_receive_count(client: SQSClient, url: str) -> int | None:
    """The queue's maxReceiveCount from its redrive policy; None without one."""
    try:
        attributes = client.get_queue_attributes(QueueUrl=url, AttributeNames=["RedrivePolicy"])
    except (BotoCoreError, ClientError) as exc:
        raise QueueError("get_queue_attributes", type(exc).__name__) from exc
    policy = attributes.get("Attributes", {}).get("RedrivePolicy")
    if not policy:
        return None
    # SQS returns the count as a number, some versions as a string.
    return int(json.loads(policy)["maxReceiveCount"])


class SqsQueue:
    def __init__(self, client: SQSClient, url: str) -> None:
        self._client = client
        self._url = url
        self.name = queue_name(url)

    def send_batch(self, entries: Mapping[str, str]) -> set[str]:
        if not entries:
            return set()
        if len(entries) > MAX_BATCH:
            raise ValueError(f"at most {MAX_BATCH} messages per call")
        try:
            response = self._client.send_message_batch(
                QueueUrl=self._url,
                Entries=[{"Id": key, "MessageBody": body} for key, body in entries.items()],
            )
        except (BotoCoreError, ClientError) as exc:
            raise QueueError("send_message_batch", type(exc).__name__) from exc
        failed = response.get("Failed", [])
        if failed:
            logger.warning(
                "messages refused",
                extra={"queue": self.name, "codes": sorted({f["Code"] for f in failed})},
            )
        return {entry["Id"] for entry in response.get("Successful", [])}

    def receive(
        self, max_messages: int, wait_seconds: int, visibility_seconds: int
    ) -> list[Message]:
        try:
            response = self._client.receive_message(
                QueueUrl=self._url,
                MaxNumberOfMessages=min(max_messages, MAX_BATCH),
                WaitTimeSeconds=wait_seconds,
                # Given on every receive, so the worker's setting counts and not
                # whatever default the queue was created with.
                VisibilityTimeout=visibility_seconds,
                MessageSystemAttributeNames=["ApproximateReceiveCount"],
            )
        except (BotoCoreError, ClientError) as exc:
            raise QueueError("receive_message", type(exc).__name__) from exc
        return [
            Message(
                body=m["Body"],
                receipt=m["ReceiptHandle"],
                receive_count=int(m.get("Attributes", {}).get("ApproximateReceiveCount", "1")),
            )
            for m in response.get("Messages", [])
        ]

    def delete(self, messages: Sequence[Message]) -> None:
        for start in range(0, len(messages), MAX_BATCH):
            chunk = messages[start : start + MAX_BATCH]
            try:
                response = self._client.delete_message_batch(
                    QueueUrl=self._url,
                    Entries=[
                        {"Id": str(i), "ReceiptHandle": m.receipt} for i, m in enumerate(chunk)
                    ],
                )
            except (BotoCoreError, ClientError) as exc:
                raise QueueError("delete_message_batch", type(exc).__name__) from exc
            if response.get("Failed"):
                # The message comes back once more and is then deleted as done.
                logger.warning(
                    "messages not deleted",
                    extra={"queue": self.name, "count": len(response["Failed"])},
                )

    def release(self, messages: Sequence[Message]) -> None:
        for start in range(0, len(messages), MAX_BATCH):
            chunk = messages[start : start + MAX_BATCH]
            try:
                self._client.change_message_visibility_batch(
                    QueueUrl=self._url,
                    Entries=[
                        {"Id": str(i), "ReceiptHandle": m.receipt, "VisibilityTimeout": 0}
                        for i, m in enumerate(chunk)
                    ],
                )
            except (BotoCoreError, ClientError) as exc:
                raise QueueError("change_message_visibility_batch", type(exc).__name__) from exc
