"""A person's correction of an item's tags.

The request carries the whole tag set (sentiment, urgency, topics), as the person
sees it after editing; only the differences are written, one `tag_correction` row
each. The item is then `human_reviewed`: the worker's writes all require
`human_reviewed = false`, so the AI never overwrites it, and a reprocessing never
selects it.

Topics keep who chose them: a topic the AI set and the person kept stays `ai`,
with the AI's confidence; one the person added is `human`. The item-level flag is
the lock, `source` is the history.
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from feedback_insights.metrics import TAG_CORRECTIONS
from feedback_insights.models import Feedback, FeedbackTopic, TagCorrection, Topic
from feedback_insights.vocabulary import (
    CorrectionField,
    Sentiment,
    Status,
    TopicCode,
    TopicSource,
    Urgency,
)

audit = logging.getLogger("audit")


class ItemNotFoundError(Exception):
    pass


@dataclass(frozen=True)
class NewTags:
    sentiment: Sentiment
    urgency: Urgency
    topics: frozenset[TopicCode]


def correct_tags(
    engine: Engine, item_id: int, tags: NewTags, *, user_id: int, now: datetime
) -> list[TagCorrection]:
    """Apply a correction and commit. Returns the changes written (maybe none).

    Its own session, in READ COMMITTED as in the worker: under REPEATABLE READ the
    locking reads and the topic deletes below would also lock the gaps between
    other items' topic rows, and a worker writing a neighbour could deadlock with
    us. (The request's session cannot be switched: the login check has already
    used its connection, and SQLAlchemy then ignores a new isolation level.)
    """
    rc_engine = engine.execution_options(isolation_level="READ COMMITTED")
    with Session(rc_engine, expire_on_commit=False) as db:
        return _correct(db, item_id, tags, user_id=user_id, now=now)


def _correct(
    db: Session, item_id: int, tags: NewTags, *, user_id: int, now: datetime
) -> list[TagCorrection]:
    # The item's row lock orders us with the worker: its write takes the same
    # row first. If it committed before us, we see (and log) its tags; if we
    # commit first, its write finds human_reviewed and changes nothing.
    item = db.scalar(
        select(Feedback)
        .where(Feedback.id == item_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if item is None:
        raise ItemNotFoundError
    links = db.execute(
        select(FeedbackTopic, Topic.code)
        .join(Topic)
        .where(FeedbackTopic.feedback_id == item_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).all()
    current = {TopicCode(code): link for link, code in links}

    changes: list[TagCorrection] = []

    def record(field: CorrectionField, old: StrEnum | None, new: StrEnum | None) -> None:
        changes.append(
            TagCorrection(
                feedback_id=item_id,
                user_id=user_id,
                field=field,
                old_value=old.value if old is not None else None,
                new_value=new.value if new is not None else None,
                # The version that produced the tag being replaced: which model
                # and prompt the person disagreed with.
                model_id=item.model_id,
                prompt_version=item.prompt_version,
                created_at=now,
            )
        )

    if item.sentiment != tags.sentiment:
        record(CorrectionField.SENTIMENT, item.sentiment, tags.sentiment)
        item.sentiment = tags.sentiment
        # A person gives no score, and the AI's score belonged to the AI's
        # sentiment: -0.8 next to "positive" would be a wrong number.
        item.sentiment_score = None
    if item.urgency != tags.urgency:
        record(CorrectionField.URGENCY, item.urgency, tags.urgency)
        item.urgency = tags.urgency

    for code in sorted(current.keys() - tags.topics):
        record(CorrectionField.TOPIC, code, None)
        db.delete(current[code])
    added = sorted(tags.topics - current.keys())
    if added:
        topic_ids = {
            code: topic_id
            for code, topic_id in db.execute(
                select(Topic.code, Topic.id).where(Topic.code.in_(added))
            )
        }
        for code in added:
            record(CorrectionField.TOPIC, None, code)
            db.add(
                FeedbackTopic(
                    feedback_id=item_id,
                    topic_id=topic_ids[code],
                    source=TopicSource.HUMAN,
                    confidence=None,
                )
            )

    # Set even when nothing changed: the person looked and agreed, and from now
    # on the AI must not change the tags.
    item.human_reviewed = True
    if item.status is not Status.DONE:
        # A new, queued or failed item now has tags. `done` also keeps the
        # dispatcher from sending a new item (its pick does not look at
        # human_reviewed) and the list from showing it as waiting.
        item.status = Status.DONE
        item.status_changed_at = now
    item.last_error = None
    db.add_all(changes)
    db.commit()

    for change in changes:
        TAG_CORRECTIONS.labels(change.field.value).inc()
    audit.info(
        "tags corrected",
        extra={
            "actorId": user_id,
            "feedbackId": item_id,
            "changes": len(changes),
            "fields": sorted({c.field.value for c in changes}),
        },
    )
    return changes
