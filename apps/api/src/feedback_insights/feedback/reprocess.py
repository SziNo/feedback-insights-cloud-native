"""Reprocessing: an admin puts selected items back for tagging.

After a new prompt or model, the items an older version tagged are put back to
`new`, the worker's outbox: the dispatcher sends them, and the worker replaces the
AI's tags (never a person's). Nothing is sent from the api, so there is one
sending path and the api needs no queue permission.

The selection is the list's filter plus two fixed conditions: not reviewed by a
person (the AI never overwrites a correction), and `done` or `failed` (an item in
flight gets its tags anyway). The dry run and the real run use the same
selection, so the estimate is for exactly the items that would go back.
"""

import logging
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any, cast

from sqlalchemy import ColumnElement, CursorResult, Engine, Row, func, select, text, update
from sqlalchemy.orm import Session

from feedback_insights.ai.estimate import Estimate, estimate
from feedback_insights.ai.schema import ItemIn
from feedback_insights.feedback.query import FeedbackFilter, build_conditions
from feedback_insights.metrics import REPROCESSED_ITEMS
from feedback_insights.models import Feedback, ReprocessLog
from feedback_insights.settings import Settings
from feedback_insights.vocabulary import Channel, Status

audit = logging.getLogger("audit")

# A named MySQL lock, as for imports: one reprocessing at a time across every api
# copy. Two at once would not corrupt anything (the row locks order them), but
# each would report and log a count the other one changed.
LOCK_NAME = "feedback_insights_reprocess"
REPROCESSABLE = (Status.DONE, Status.FAILED)


class ReprocessBusyError(Exception):
    """Another reprocessing holds the lock."""


class TooManyItemsError(Exception):
    def __init__(self, count: int, limit: int) -> None:
        super().__init__(f"{count} items selected, at most {limit} allowed")
        self.count = count
        self.limit = limit


@dataclass(frozen=True)
class DryRun:
    count: int
    # None when the count is over the limit: the run would be refused anyway,
    # and the texts of an unbounded selection are not read.
    estimate: Estimate | None


@dataclass(frozen=True)
class Queued:
    queued: int
    estimate: Estimate


def selection(f: FeedbackFilter) -> list[ColumnElement[bool]]:
    return [
        *build_conditions(f),
        Feedback.human_reviewed.is_(False),
        Feedback.status.in_(REPROCESSABLE),
    ]


def _items(rows: Sequence[Row[int, str, Channel, str | None]]) -> list[ItemIn]:
    return [
        ItemIn(id=str(item_id), text=text_, channel=channel, product=product)
        for item_id, text_, channel, product in rows
    ]


_ITEM_COLUMNS = (Feedback.id, Feedback.text, Feedback.channel, Feedback.product)


def dry_run(db: Session, f: FeedbackFilter, settings: Settings) -> DryRun:
    """Count and estimate; changes nothing and takes no lock."""
    count = db.scalar(select(func.count()).select_from(Feedback).where(*selection(f))) or 0
    if count > settings.reprocess_max_items:
        return DryRun(count=count, estimate=None)
    rows = db.execute(select(*_ITEM_COLUMNS).where(*selection(f))).all()
    return DryRun(count=count, estimate=estimate(_items(rows), settings))


def reprocess(
    engine: Engine, f: FeedbackFilter, settings: Settings, *, user_id: int, now: datetime
) -> Queued:
    """Select again, lock, put back. Never trusts an earlier dry run's count: an
    item may have been corrected or picked up since.

    Raises ReprocessBusyError and TooManyItemsError (nothing changed then).
    """
    # GET_LOCK belongs to one connection (see imports/service.py): everything
    # runs on this one, and the lock is released on it.
    with engine.connect() as conn:
        got_lock = conn.execute(text("SELECT GET_LOCK(:name, 0)"), {"name": LOCK_NAME}).scalar()
        conn.commit()
        if got_lock != 1:
            raise ReprocessBusyError
        try:
            # READ COMMITTED: the locking read below then locks only the rows it
            # selects, not the gaps around them, so imports and the dispatcher
            # are not blocked meanwhile. Set between transactions; the pool
            # resets it when the connection is returned.
            conn.execution_options(isolation_level="READ COMMITTED")
            with Session(bind=conn) as db:
                result = _locked_reprocess(db, f, settings, user_id=user_id, now=now)
        finally:
            conn.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": LOCK_NAME})
            conn.commit()

    REPROCESSED_ITEMS.inc(result.queued)
    audit.info(
        "reprocessing started",
        extra={
            "actorId": user_id,
            "queued": result.queued,
            "estimatedCostUsd": result.estimate.cost_usd,
            "modelId": result.estimate.model_id,
            "filters": f.as_log(),
        },
    )
    return result


def _locked_reprocess(
    db: Session, f: FeedbackFilter, settings: Settings, *, user_id: int, now: datetime
) -> Queued:
    rows = db.execute(select(*_ITEM_COLUMNS).where(*selection(f)).with_for_update()).all()
    if len(rows) > settings.reprocess_max_items:
        db.rollback()
        raise TooManyItemsError(len(rows), settings.reprocess_max_items)
    ids = [item_id for item_id, *_ in rows]
    queued = 0
    if ids:
        # The same fixed conditions again: the rows are locked, so this is the
        # same set, and the count returned is what really went back.
        updated = db.execute(
            update(Feedback)
            .where(
                Feedback.id.in_(ids),
                Feedback.human_reviewed.is_(False),
                Feedback.status.in_(REPROCESSABLE),
            )
            .values(status=Status.NEW, status_changed_at=now, last_error=None)
            .execution_options(synchronize_session=False)
        )
        queued = cast(CursorResult[Any], updated).rowcount
    plan = estimate(_items(rows), settings)
    db.add(
        ReprocessLog(
            user_id=user_id,
            filters=f.as_log(),
            item_count=queued,
            estimated_cost_usd=Decimal(str(plan.cost_usd)),
            created_at=now,
        )
    )
    db.commit()
    return Queued(queued=queued, estimate=plan)
