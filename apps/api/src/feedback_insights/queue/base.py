"""What the worker needs from a queue, and nothing more.

The worker code depends on this interface, not on boto3. The only implementation
that runs in the image is SqsQueue (sqs.py); the tests add a recording queue of
their own (tests/memory_queue.py) for the database logic, and test the real
queue behaviour (visibility, redelivery, the dead-letter queue) against ElasticMQ.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

# SQS's limit for one batch call (send, delete, change visibility) and for one
# receive.
MAX_BATCH = 10


class QueueError(Exception):
    """A call to the queue failed as a whole (unreachable, refused, timed out)."""

    def __init__(self, operation: str, reason: str) -> None:
        super().__init__(f"{operation} failed: {reason}")
        # The SQS operation, for the queue_errors_total label.
        self.operation = operation


@dataclass(frozen=True)
class Message:
    body: str
    # The handle for deleting this delivery or handing it back.
    receipt: str
    # How many times SQS has delivered the message, this time included.
    receive_count: int


class Queue(Protocol):
    @property
    def name(self) -> str:
        """For logs and metrics; never the full URL (it holds the account id)."""
        ...

    def send_batch(self, entries: Mapping[str, str]) -> set[str]:
        """Send at most MAX_BATCH messages (entry id -> body). Returns the entry ids
        SQS accepted; the others were refused one by one. Raises QueueError when
        the call itself failed."""
        ...

    def receive(
        self, max_messages: int, wait_seconds: int, visibility_seconds: int
    ) -> list[Message]:
        """Wait at most wait_seconds for up to max_messages messages, and hide them
        from other consumers for visibility_seconds."""
        ...

    def delete(self, messages: Sequence[Message]) -> None:
        """Delete handled messages. A delete that fails only means the message
        comes back once more, which the worker's idempotency handles."""
        ...

    def release(self, messages: Sequence[Message]) -> None:
        """Hand unstarted messages back at once (visibility 0), at shutdown."""
        ...
