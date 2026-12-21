"""The dashboard's numbers, for any filter the list takes.

Every number is a count of the items the list would show for the same filter
(`build_conditions`), with one more condition: the "negative" tile counts what
the list shows with `sentiment=negative` added, and so on. A click on a tile or
a bar can then open the list, and the list's total is the number that was
clicked. Days and weeks are UTC; a week starts on Monday, as in the digest.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from enum import StrEnum

from sqlalchemy import ColumnElement, case, func, select, true
from sqlalchemy.orm import Session

from feedback_insights.feedback.query import FeedbackFilter, build_conditions, mismatch_condition
from feedback_insights.models import Feedback, FeedbackTopic, Topic
from feedback_insights.vocabulary import Sentiment, Status, TopicCode, Urgency


class Bucket(StrEnum):
    AUTO = "auto"
    DAY = "day"
    WEEK = "week"


# Longer than about a quarter, daily bars get too thin to read: weeks then.
AUTO_WEEKS_AFTER_DAYS = 90
# One answer never carries thousands of points.
MAX_DAYS = 366
MAX_WEEKS = 520


class RangeTooLongError(ValueError):
    pass


@dataclass(frozen=True)
class Kpis:
    total: int
    tagged: int
    negative: int
    high_urgency: int
    mismatch: int
    human_reviewed: int


@dataclass(frozen=True)
class SentimentPoint:
    start: date
    positive: int
    neutral: int
    negative: int
    # Not tagged (yet): the bars still add up to every item of the day or week.
    untagged: int


@dataclass(frozen=True)
class TopicCount:
    code: TopicCode
    label: str
    count: int
    positive: int
    neutral: int
    negative: int


@dataclass(frozen=True)
class Stats:
    kpis: Kpis
    bucket: Bucket
    sentiment_over_time: list[SentimentPoint]
    topics: list[TopicCount]


def _count_if(condition: ColumnElement[bool]) -> ColumnElement[int]:
    return func.coalesce(func.sum(case((condition, 1), else_=0)), 0)


def _first_day(f: FeedbackFilter, earliest: datetime | None) -> date | None:
    if f.received_from is not None:
        return f.received_from.date()
    return earliest.date() if earliest is not None else None


def _last_day(f: FeedbackFilter, latest: datetime | None) -> date | None:
    if f.received_to is not None:
        # `to` is exclusive: midnight belongs to the day before.
        return (f.received_to - timedelta(microseconds=1)).date()
    return latest.date() if latest is not None else None


def choose_bucket(requested: Bucket, first: date, last: date) -> Bucket:
    """Raises RangeTooLongError when the range has too many points."""
    days = (last - first).days + 1
    bucket = requested
    if bucket is Bucket.AUTO:
        bucket = Bucket.WEEK if days > AUTO_WEEKS_AFTER_DAYS else Bucket.DAY
    if bucket is Bucket.DAY and days > MAX_DAYS:
        raise RangeTooLongError(
            f"Daily points cover at most {MAX_DAYS} days. Choose weeks or a shorter range."
        )
    if bucket is Bucket.WEEK and days > MAX_WEEKS * 7:
        raise RangeTooLongError(f"Weekly points cover at most {MAX_WEEKS} weeks.")
    return bucket


def _monday(day: date) -> date:
    return day - timedelta(days=day.weekday())


def _starts(bucket: Bucket, first: date, last: date) -> list[date]:
    step = timedelta(days=7 if bucket is Bucket.WEEK else 1)
    day = _monday(first) if bucket is Bucket.WEEK else first
    starts = []
    while day <= last:
        starts.append(day)
        day += step
    return starts


def compute(db: Session, f: FeedbackFilter, requested: Bucket = Bucket.AUTO) -> Stats:
    """Three grouped queries; nothing is counted row by row in Python.
    Raises RangeTooLongError."""
    where = build_conditions(f)

    row = db.execute(
        select(
            func.count(),
            _count_if(Feedback.status == Status.DONE),
            _count_if(Feedback.sentiment == Sentiment.NEGATIVE),
            _count_if(Feedback.urgency == Urgency.HIGH),
            _count_if(mismatch_condition()),
            _count_if(Feedback.human_reviewed.is_(True)),
            func.min(Feedback.received_at),
            func.max(Feedback.received_at),
        )
        .select_from(Feedback)
        .where(*where)
    ).one()
    kpis = Kpis(*(int(v) for v in row[:6]))
    earliest, latest = row[6], row[7]

    first = _first_day(f, earliest) or _last_day(f, latest)
    last = _last_day(f, latest) or first
    if first is None or last is None or last < first:
        bucket = Bucket.WEEK if requested is Bucket.WEEK else Bucket.DAY
        points: list[SentimentPoint] = []
    else:
        bucket = choose_bucket(requested, first, last)
        day = func.date(Feedback.received_at)
        # WEEKDAY() is 0 on Monday: going back that many days gives the Monday.
        start = (
            func.subdate(day, func.weekday(Feedback.received_at)) if bucket is Bucket.WEEK else day
        )
        counts: dict[tuple[date, Sentiment | None], int] = {}
        for bucket_start, sentiment, count in db.execute(
            select(start, Feedback.sentiment, func.count())
            .where(*where)
            .group_by(start, Feedback.sentiment)
        ):
            counts[_as_date(bucket_start), sentiment] = int(count)
        points = [
            SentimentPoint(
                start=s,
                positive=counts.get((s, Sentiment.POSITIVE), 0),
                neutral=counts.get((s, Sentiment.NEUTRAL), 0),
                negative=counts.get((s, Sentiment.NEGATIVE), 0),
                untagged=counts.get((s, None), 0),
            )
            for s in _starts(bucket, first, last)
        ]

    by_topic: dict[str, dict[Sentiment | None, int]] = defaultdict(dict)
    labels: dict[str, str] = {}
    for code, label, sentiment, count in db.execute(
        select(Topic.code, Topic.label, Feedback.sentiment, func.count())
        .select_from(Feedback)
        .join(FeedbackTopic, FeedbackTopic.feedback_id == Feedback.id)
        .join(Topic, Topic.id == FeedbackTopic.topic_id)
        .where(*where)
        # With a topic filter, only the chosen topics: a bar for another topic
        # would count items the list cannot show (its topics are "any of").
        .where(Topic.code.in_([t.value for t in f.topics]) if f.topics else true())
        .group_by(Topic.code, Topic.label, Feedback.sentiment)
    ):
        by_topic[code][sentiment] = int(count)
        labels[code] = label
    topics = sorted(
        (
            TopicCount(
                code=TopicCode(code),
                label=labels[code],
                count=sum(values.values()),
                positive=values.get(Sentiment.POSITIVE, 0),
                neutral=values.get(Sentiment.NEUTRAL, 0),
                negative=values.get(Sentiment.NEGATIVE, 0),
            )
            for code, values in by_topic.items()
        ),
        # The most mentioned first; equal counts in a fixed order, so the
        # dashboard does not reshuffle between two loads.
        key=lambda t: (-t.count, t.code),
    )
    return Stats(kpis=kpis, bucket=bucket, sentiment_over_time=points, topics=topics)


def _as_date(value: date | datetime | str) -> date:
    # PyMySQL gives DATE() a date, but SUBDATE() on a DATE may come back as a
    # string, depending on how MySQL types the expression.
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return date.fromisoformat(value)
