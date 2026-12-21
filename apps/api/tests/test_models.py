"""The tables refuse bad data themselves, against a real MySQL 9.7: a bug in the
code, or a hand-written query, cannot store a value outside the vocabulary."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine, func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session

from feedback_insights.models import Feedback, FeedbackTopic, Topic
from feedback_insights.vocabulary import Channel, Status, TopicCode, TopicSource

pytestmark = pytest.mark.mysql

RECEIVED = datetime(2026, 3, 1, 12, 0)


def _add(session: Session, **values: object) -> Feedback:
    item = Feedback(channel=Channel.EMAIL, text="The parcel was late.", received_at=RECEIVED)
    for key, value in values.items():
        setattr(item, key, value)
    session.add(item)
    session.flush()
    return item


def _insert_raw(db: Engine, columns: str, values: str) -> None:
    # Raw SQL on purpose: the ORM's own validation is bypassed, only the
    # database's constraints stand in the way.
    with db.begin() as conn:
        conn.execute(text(f"INSERT INTO feedback ({columns}) VALUES ({values})"))  # noqa: S608


def test_defaults_of_a_new_item(db: Engine) -> None:
    with Session(db) as session:
        item = _add(session)
        session.commit()
        session.refresh(item)
        assert item.status is Status.NEW
        assert item.language == "en"
        assert item.human_reviewed is False
        assert item.sentiment is None
        # The session runs in UTC (db.py), so NOW() is close to the UTC clock.
        now = datetime.now(UTC).replace(tzinfo=None)
        assert abs(item.created_at - now) < timedelta(minutes=1)


def test_enum_values_are_stored_lowercase(db: Engine) -> None:
    with Session(db) as session:
        _add(session, channel=Channel.APP_REVIEW, rating=4)
        session.commit()
    with db.connect() as conn:
        assert conn.execute(text("SELECT channel FROM feedback")).scalar() == "app_review"


def test_text_keeps_emoji_and_accents(db: Engine) -> None:
    sample = "Szuper gyors szállítás 🚚👍 — très bien"
    with Session(db) as session:
        item_id = _add(session, text=sample).id
        session.commit()
    with Session(db) as session:
        assert session.get_one(Feedback, item_id).text == sample


@pytest.mark.parametrize(
    ("columns", "values"),
    [
        ("channel, text, received_at", "'fax', 'x', NOW()"),
        ("channel, text, received_at, rating", "'survey', 'x', NOW(), 7"),
        ("channel, text, received_at, rating", "'survey', 'x', NOW(), 0"),
        ("channel, text, received_at, status", "'email', 'x', NOW(), 'lost'"),
        ("channel, text, received_at, sentiment", "'email', 'x', NOW(), 'angry'"),
        ("channel, text, received_at, sentiment_score", "'email', 'x', NOW(), 1.5"),
        ("channel, text, received_at, urgency", "'email', 'x', NOW(), 'urgent'"),
    ],
)
def test_bad_values_are_refused(db: Engine, columns: str, values: str) -> None:
    with pytest.raises(DBAPIError):
        _insert_raw(db, columns, values)


def test_external_id_is_unique_but_may_be_missing(db: Engine) -> None:
    with Session(db) as session:
        # Any number of items without an external id.
        _add(session)
        _add(session)
        _add(session, external_id="OH-1")
        session.commit()
    with Session(db) as session, pytest.raises(IntegrityError):
        _add(session, external_id="OH-1")


def test_topic_links_go_with_the_item(db: Engine) -> None:
    with Session(db) as session:
        topic = session.scalars(select(Topic).where(Topic.code == TopicCode.DELIVERY)).one()
        item = _add(session)
        item.topic_links.append(FeedbackTopic(topic=topic, source=TopicSource.AI, confidence=0.9))
        session.commit()
        item_id = item.id
    # A delete that bypasses the ORM: the foreign key's ON DELETE CASCADE cleans up.
    with db.begin() as conn:
        conn.execute(text("DELETE FROM feedback WHERE id = :id"), {"id": item_id})
    with Session(db) as session:
        assert session.scalar(select(func.count()).select_from(FeedbackTopic)) == 0


def test_confidence_outside_zero_to_one_is_refused(db: Engine) -> None:
    with Session(db) as session:
        topic = session.scalars(select(Topic).where(Topic.code == TopicCode.PRICE)).one()
        item = _add(session)
        item.topic_links.append(FeedbackTopic(topic=topic, source=TopicSource.AI, confidence=1.5))
        with pytest.raises(DBAPIError):
            session.flush()
