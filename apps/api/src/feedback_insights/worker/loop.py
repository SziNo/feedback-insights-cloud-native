"""The worker's loop: one thread, three jobs.

Each round: drain the dead-letter queue (every 30 s), dispatch new items (every
DISPATCH_INTERVAL_SECONDS), then receive up to one batch with a short long poll
and process it. One thread keeps it simple: no shared state, no locks; the queue
spreads the work over several worker copies instead.

On SIGTERM the stop event is set: the batch in hand is finished, a batch received
after the signal is handed back unstarted, and the loop ends. The long poll is 5
seconds, so the worker stops well within the platform's 25-second budget.
"""

import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import Engine

from feedback_insights.ai.provider import Provider
from feedback_insights.metrics import QUEUE_ERRORS, WORKER_LOOP_ERRORS
from feedback_insights.queue.base import Queue, QueueError
from feedback_insights.worker.dispatch import dispatch
from feedback_insights.worker.drain import drain
from feedback_insights.worker.process import ProviderUnavailableError, process_batch

logger = logging.getLogger("worker")

RECEIVE_WAIT_SECONDS = 5
DRAIN_INTERVAL_SECONDS = 30
# After a failed round the loop waits 1, 2, 4 ... seconds, at most this long.
MAX_BACKOFF_SECONDS = 30
# After this many provider refusals in a row (and no success between them),
# /readyz reports the worker not ready. One refusal may be a passing hiccup;
# three in a row, over at least half a minute of backoff, is a configuration
# problem someone has to see.
PROVIDER_FAILURES_NOT_READY = 3


class Worker:
    def __init__(
        self,
        engine: Engine,
        queue: Queue,
        dlq: Queue,
        provider: Provider,
        *,
        clock: Callable[[], datetime],
        visibility_seconds: int,
        stale_minutes: int,
        dispatch_interval_seconds: int,
        batch_size: int,
        mask: bool,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.engine = engine
        self.queue = queue
        self.dlq = dlq
        self.provider = provider
        self.clock = clock
        self.visibility_seconds = visibility_seconds
        self.stale_minutes = stale_minutes
        self.dispatch_interval_seconds = dispatch_interval_seconds
        self.batch_size = batch_size
        self.mask = mask
        self.monotonic = monotonic
        # When the loop last started a round; /healthz reads it.
        self.last_beat = monotonic()
        self._next_drain = 0.0
        self._next_dispatch = 0.0
        # Provider refusals in a row; /readyz reads it.
        self.provider_failures = 0

    def provider_ready(self) -> bool:
        return self.provider_failures < PROVIDER_FAILURES_NOT_READY

    def run_once(self, stop: threading.Event) -> None:
        """One round. Raises on a database or queue error; run() handles that."""
        self.last_beat = self.monotonic()
        # The drain first: after a long outage, the items whose message reached
        # the dead-letter queue become failed before the dispatcher could take
        # them for stuck ones and send them again.
        if self.last_beat >= self._next_drain:
            drain(
                self.engine, self.dlq, now=self.clock(), visibility_seconds=self.visibility_seconds
            )
            self._next_drain = self.last_beat + DRAIN_INTERVAL_SECONDS
        if self.last_beat >= self._next_dispatch:
            dispatch(self.engine, self.queue, now=self.clock(), stale_minutes=self.stale_minutes)
            self._next_dispatch = self.last_beat + self.dispatch_interval_seconds
        # Up to one provider batch per receive (SQS gives at most 10). The time
        # is taken before the receive: it becomes the claim time.
        received_at = self.clock()
        messages = self.queue.receive(
            self.batch_size,
            wait_seconds=RECEIVE_WAIT_SECONDS,
            visibility_seconds=self.visibility_seconds,
        )
        if stop.is_set():
            if messages:
                self.queue.release(messages)
                logger.info("handed back unstarted messages", extra={"count": len(messages)})
            return
        if messages:
            try:
                outcome = process_batch(
                    self.engine,
                    self.queue,
                    self.provider,
                    messages,
                    received_at=received_at,
                    clock=self.clock,
                    visibility_seconds=self.visibility_seconds,
                    batch_size=self.batch_size,
                    mask=self.mask,
                )
            except ProviderUnavailableError:
                self.provider_failures += 1
                raise
            if outcome.provider_called:
                self.provider_failures = 0

    def run(self, stop: threading.Event) -> None:
        backoff = 0
        while not stop.is_set():
            try:
                self.run_once(stop)
                backoff = 0
            except Exception as exc:
                # The worker survives a database or queue outage, and a bug that
                # one item triggers: that message comes back and, after its last
                # delivery, ends in the dead-letter queue instead of crash-looping
                # the pod.
                WORKER_LOOP_ERRORS.inc()
                if isinstance(exc, QueueError):
                    QUEUE_ERRORS.labels(exc.operation).inc()
                    logger.warning("queue error", extra={"error": str(exc)})
                elif isinstance(exc, ProviderUnavailableError):
                    logger.error(
                        "provider unavailable",
                        extra={"error": str(exc), "inARow": self.provider_failures},
                    )
                else:
                    logger.exception("round failed")
                backoff = min(max(1, backoff * 2), MAX_BACKOFF_SECONDS)
                # wait() returns at once on SIGTERM.
                stop.wait(backoff)
        logger.info("worker stopped")
