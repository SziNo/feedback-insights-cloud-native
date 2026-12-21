"""A recording queue for the worker's database tests. Tests only: it is not in
the package, so no setting can start a worker with it.

It does not imitate SQS on purpose: no visibility timeout, no redelivery, no
dead-letter queue. A test hands it the messages the worker should receive
(`deliver`), and checks what the worker sent, deleted and handed back. Everything
about the real queue's behaviour is tested against ElasticMQ (test_sqs.py).
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import count

from feedback_insights.queue.base import MAX_BATCH, Message, QueueError
from feedback_insights.worker import message

_receipts = count(1)


@dataclass
class RecordingQueue:
    name: str = "test-queue"
    sent: list[str] = field(default_factory=list)
    deleted: list[Message] = field(default_factory=list)
    released: list[Message] = field(default_factory=list)
    to_receive: list[Message] = field(default_factory=list)
    # Make the n-th send call (1-based) fail as a whole.
    fail_send_call: int | None = None
    # Entry ids (item ids as strings) the queue refuses one by one.
    refuse: set[str] = field(default_factory=set)
    # Called inside every send, e.g. to block or to crash at that point.
    on_send: Callable[[], None] | None = None
    send_calls: int = 0

    def send_batch(self, entries: Mapping[str, str]) -> set[str]:
        assert len(entries) <= MAX_BATCH
        self.send_calls += 1
        if self.on_send is not None:
            self.on_send()
        if self.send_calls == self.fail_send_call:
            raise QueueError("send_message_batch", "EndpointConnectionError")
        accepted = {key for key in entries if key not in self.refuse}
        self.sent.extend(entries[key] for key in entries if key in accepted)
        return accepted

    def receive(
        self, max_messages: int, wait_seconds: int, visibility_seconds: int
    ) -> list[Message]:
        taken, self.to_receive = self.to_receive[:max_messages], self.to_receive[max_messages:]
        return taken

    def delete(self, messages: Sequence[Message]) -> None:
        self.deleted.extend(messages)

    def release(self, messages: Sequence[Message]) -> None:
        self.released.extend(messages)

    # --- for the tests ---

    def deliver(self, *item_ids: int, receive_count: int = 1) -> list[Message]:
        """Queue up messages for the given items, as if SQS delivered them."""
        new = [make_message(message.encode(i), receive_count) for i in item_ids]
        self.to_receive.extend(new)
        return new

    def sent_ids(self) -> list[int]:
        ids = [message.decode(body) for body in self.sent]
        assert None not in ids
        return [i for i in ids if i is not None]

    def deleted_ids(self) -> list[int | None]:
        return [message.decode(m.body) for m in self.deleted]


def make_message(body: str, receive_count: int = 1) -> Message:
    return Message(body=body, receipt=f"receipt-{next(_receipts)}", receive_count=receive_count)
