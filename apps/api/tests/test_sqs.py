"""The queue's behaviour, against a real ElasticMQ: visibility, redelivery, the
dead-letter queue, handing messages back, the redrive check. The worker's database
logic is tested with a recording queue; everything here needs the real thing.
"""

import json
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from sqlalchemy import Engine

from feedback_insights.cli import check_redrive
from feedback_insights.queue.base import Message, QueueError
from feedback_insights.queue.sqs import SqsQueue, make_sqs_client, max_receive_count
from feedback_insights.settings import WorkerSettings
from feedback_insights.worker import message
from feedback_insights.worker.dispatch import dispatch
from feedback_insights.worker.drain import drain
from feedback_insights.worker.process import process_batch
from tests.worker_support import Clock, CountingProvider, add_items, row, statuses

pytestmark = pytest.mark.sqs

MAX_RECEIVES = 2


@dataclass
class Queues:
    main: SqsQueue
    dlq: SqsQueue
    main_url: str
    dlq_url: str
    client: Any


@pytest.fixture
def queues(sqs_endpoint: str) -> Iterator[Queues]:
    """A fresh main queue and dead-letter queue per test, with a redrive policy
    of MAX_RECEIVES deliveries, as Terraform will create them."""
    client = make_sqs_client("eu-west-1")
    name = f"test-{uuid.uuid4().hex[:12]}"
    dlq_url = client.create_queue(QueueName=f"{name}-dlq")["QueueUrl"]
    dlq_arn = client.get_queue_attributes(QueueUrl=dlq_url, AttributeNames=["QueueArn"])[
        "Attributes"
    ]["QueueArn"]
    policy = {"deadLetterTargetArn": dlq_arn, "maxReceiveCount": MAX_RECEIVES}
    main_url = client.create_queue(
        QueueName=name, Attributes={"RedrivePolicy": json.dumps(policy)}
    )["QueueUrl"]
    yield Queues(SqsQueue(client, main_url), SqsQueue(client, dlq_url), main_url, dlq_url, client)
    client.delete_queue(QueueUrl=main_url)
    client.delete_queue(QueueUrl=dlq_url)


def receive_soon(queue: SqsQueue, visibility: int = 30, wait: int = 1) -> list[Message]:
    return queue.receive(10, wait_seconds=wait, visibility_seconds=visibility)


# How long a test waits for something ElasticMQ does on its own time: a message
# coming back after its visibility timeout, or moving to the dead-letter queue.
# ElasticMQ does not do these to the millisecond (a fixed sleep of 1.2 s after a
# 1 s visibility failed about 1 run in 4), so the tests poll until a deadline
# instead; when all is well they return as soon as it has happened.
DEADLINE_SECONDS = 15


def receive_again(queue: SqsQueue, visibility: int) -> list[Message]:
    """Poll until a hidden message is delivered again, or fail at the deadline."""
    deadline = time.monotonic() + DEADLINE_SECONDS
    while time.monotonic() < deadline:
        received = receive_soon(queue, visibility=visibility, wait=1)
        if received:
            return received
    pytest.fail(f"no message came back within {DEADLINE_SECONDS} s")


def wait_until_dead(queues: Queues) -> None:
    """Poll until the message has moved to the dead-letter queue.

    A message over its receive limit moves when a receive finds it visible
    again; an empty receive alone cannot tell "moved" from "still hidden", so
    the dead-letter queue's count decides. Nothing may be delivered meanwhile:
    that would be one delivery too many."""
    deadline = time.monotonic() + DEADLINE_SECONDS
    while time.monotonic() < deadline:
        assert receive_soon(queues.main, visibility=1, wait=1) == []
        attributes = queues.client.get_queue_attributes(
            QueueUrl=queues.dlq_url, AttributeNames=["ApproximateNumberOfMessages"]
        )["Attributes"]
        if int(attributes["ApproximateNumberOfMessages"]) >= 1:
            return
    pytest.fail(f"the message did not reach the dead-letter queue within {DEADLINE_SECONDS} s")


def test_send_receive_delete(queues: Queues) -> None:
    accepted = queues.main.send_batch({"1": message.encode(1), "2": message.encode(2)})
    assert accepted == {"1", "2"}

    received = receive_soon(queues.main)
    assert sorted(message.decode(m.body) or 0 for m in received) == [1, 2]
    assert {m.receive_count for m in received} == {1}

    queues.main.delete(received)
    assert receive_soon(queues.main, visibility=0) == []


def test_more_than_ten_per_call_is_refused(queues: Queues) -> None:
    with pytest.raises(ValueError, match="at most 10"):
        queues.main.send_batch({str(i): message.encode(i) for i in range(1, 12)})


def test_a_received_message_is_hidden_until_its_visibility_ends(queues: Queues) -> None:
    queues.main.send_batch({"1": message.encode(1)})
    [first] = receive_soon(queues.main, visibility=1)

    # Hidden from every other consumer for the visibility timeout ...
    assert queues.main.receive(10, wait_seconds=0, visibility_seconds=1) == []
    # ... then delivered again, with a higher receive count.
    [again] = receive_again(queues.main, visibility=30)
    assert again.body == first.body
    assert again.receive_count == 2


def test_a_released_message_is_visible_at_once(queues: Queues) -> None:
    queues.main.send_batch({"1": message.encode(1)})
    received = receive_soon(queues.main, visibility=60)
    queues.main.release(received)
    assert len(receive_soon(queues.main, visibility=60, wait=0)) == 1


def test_after_the_last_delivery_the_message_moves_to_the_dead_letter_queue(
    queues: Queues,
) -> None:
    queues.main.send_batch({"7": message.encode(7)})
    for _ in range(MAX_RECEIVES):
        assert len(receive_again(queues.main, visibility=1)) == 1
    # The next receive that finds it visible moves it instead of delivering it.
    wait_until_dead(queues)
    [dead] = receive_soon(queues.dlq)
    assert message.decode(dead.body) == 7


def test_the_redrive_policy_is_read(queues: Queues) -> None:
    client = make_sqs_client("eu-west-1")
    assert max_receive_count(client, queues.main_url) == MAX_RECEIVES
    assert max_receive_count(client, queues.dlq_url) is None


def test_an_unreachable_queue_fails_fast(
    sqs_endpoint: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Nothing listens on port 1. The short timeouts and two attempts bound the
    # wait, so a dispatcher never holds its row locks for long.
    monkeypatch.setenv("AWS_ENDPOINT_URL_SQS", "http://127.0.0.1:1")
    queue = SqsQueue(make_sqs_client("eu-west-1"), "http://127.0.0.1:1/000000000000/x")
    start = time.monotonic()
    with pytest.raises(QueueError) as excinfo:
        queue.send_batch({"1": message.encode(1)})
    assert excinfo.value.operation == "send_message_batch"
    assert time.monotonic() - start < 10


def test_the_worker_refuses_to_start_when_max_receives_differs(
    queues: Queues,
    make_worker_settings: Callable[..., WorkerSettings],
    capsys: pytest.CaptureFixture[str],
) -> None:
    settings = make_worker_settings(
        SQS_QUEUE_URL=queues.main_url, SQS_DLQ_URL=queues.dlq_url, SQS_MAX_RECEIVES="5"
    )
    with pytest.raises(SystemExit) as excinfo:
        check_redrive(settings)
    assert excinfo.value.code == 1

    matching = make_worker_settings(
        SQS_QUEUE_URL=queues.main_url,
        SQS_DLQ_URL=queues.dlq_url,
        SQS_MAX_RECEIVES=str(MAX_RECEIVES),
    )
    check_redrive(matching)  # no exit


def test_the_worker_refuses_a_queue_without_a_redrive_policy(
    queues: Queues, make_worker_settings: Callable[..., WorkerSettings]
) -> None:
    settings = make_worker_settings(SQS_QUEUE_URL=queues.dlq_url, SQS_DLQ_URL=queues.dlq_url)
    with pytest.raises(SystemExit):
        check_redrive(settings)


# --- the whole path, with MySQL ---------------------------------------------------


@pytest.mark.mysql
def test_items_go_from_new_to_done_through_the_real_queue(db: Engine, queues: Queues) -> None:
    ids = add_items(db, 15)
    clock = Clock()
    assert dispatch(db, queues.main, now=clock(), stale_minutes=30).new == 15

    done = 0
    for _ in range(5):
        received = receive_soon(queues.main)
        if not received:
            break
        outcome = process_batch(
            db,
            queues.main,
            CountingProvider(),
            received,
            received_at=clock(),
            clock=clock,
            visibility_seconds=30,
            batch_size=10,
            mask=True,
        )
        done += outcome.done
    assert done == 15
    assert statuses(db, ids) == ["done"] * 15
    assert receive_soon(queues.main, visibility=0, wait=0) == []  # every message deleted


@pytest.mark.mysql
def test_an_item_that_always_fails_ends_as_failed(db: Engine, queues: Queues) -> None:
    [item] = add_items(db, 1)
    clock = Clock()
    dispatch(db, queues.main, now=clock(), stale_minutes=30)
    provider = CountingProvider(fail_ids={str(item)})

    for _ in range(MAX_RECEIVES):
        received = receive_again(queues.main, visibility=1)
        assert len(received) == 1
        clock.advance(seconds=2)
        process_batch(
            db,
            queues.main,
            provider,
            received,
            received_at=clock(),
            clock=clock,
            visibility_seconds=1,
            batch_size=10,
            mask=True,
        )
        assert statuses(db, [item]) == ["queued"]
    wait_until_dead(queues)

    assert drain(db, queues.dlq, now=clock(), visibility_seconds=30) == 1
    failed = row(db, item)
    assert failed["status"] == "failed"
    assert failed["last_error"] == "gave up: every delivery failed"
    assert provider.tagged == [str(item)] * MAX_RECEIVES
