"""The numbers of one week's digest, and writing the digest.

A week is Monday 00:00 to the next Monday 00:00, UTC, by `received_at`: when the
customer wrote, not when the item was imported or tagged, so a late import still
lands in its own week. Every number counts tagged items only (`done`), with the
tags as they stand, a person's corrections included.

Each week is compared with the average of the four weeks before it. Weeks before
the first item are not counted as zeros: the first weeks of the data would
otherwise all look like a jump.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import Connection, Engine, text
from sqlalchemy.dialects.mysql import insert

from feedback_insights.digest.text import write_text
from feedback_insights.models import WeeklyDigest
from feedback_insights.vocabulary import TOPIC_LABELS, Sentiment, TopicCode

BASELINE_WEEKS = 4
WEEK = timedelta(days=7)

# The bucket of an item: 0..3 are the baseline weeks, 4 is the week itself.
_BUCKET = "FLOOR(TIMESTAMPDIFF(SECOND, :start, f.received_at) / 604800)"
_WINDOW = "f.received_at >= :start AND f.received_at < :end"

_ITEMS = text(
    f"SELECT {_BUCKET} AS w, COUNT(*), SUM(f.status = 'done' AND f.sentiment IS NOT NULL),"  # noqa: S608  # fixed SQL
    " SUM(f.status = 'done' AND f.urgency = 'high'),"
    " SUM(f.status = 'done' AND ((f.rating >= 4 AND f.sentiment = 'negative')"
    " OR (f.rating <= 2 AND f.sentiment = 'positive')))"
    f" FROM feedback f WHERE {_WINDOW} GROUP BY w"
)
_SENTIMENTS = text(
    f"SELECT {_BUCKET} AS w, f.sentiment, COUNT(*) FROM feedback f"  # noqa: S608  # fixed SQL
    f" WHERE {_WINDOW} AND f.status = 'done' AND f.sentiment IS NOT NULL"
    " GROUP BY w, f.sentiment"
)
_TOPICS = text(
    f"SELECT {_BUCKET} AS w, t.code, COUNT(*), SUM(f.sentiment = 'negative')"  # noqa: S608  # fixed SQL
    " FROM feedback f JOIN feedback_topic ft ON ft.feedback_id = f.id"
    " JOIN topic t ON t.id = ft.topic_id"
    f" WHERE {_WINDOW} AND f.status = 'done' AND f.sentiment IS NOT NULL"
    " GROUP BY w, t.code"
)
# Corrections made during the week (an activity), whatever week the item is from.
_CORRECTIONS = text(
    "SELECT COUNT(*) FROM tag_correction WHERE created_at >= :week AND created_at < :end"
)
# Any item at all before the window's week: is a baseline week before the data?
_FIRST_ITEM = text("SELECT MIN(received_at) FROM feedback")


def week_start(day: date) -> date:
    """The Monday of the ISO week that contains the day."""
    return day - timedelta(days=day.weekday())


def last_full_week(today: date) -> date:
    return week_start(today) - WEEK


def _ratio(part: float, whole: float) -> float | None:
    return round(part / whole, 3) if whole else None


def _change_pct(value: float, baseline: float | None) -> float | None:
    if not baseline:
        return None
    return round((value - baseline) / baseline * 100, 1)


@dataclass(frozen=True)
class Digest:
    week_start: date
    items: int
    tagged: int
    data: dict[str, Any]
    text: str


def compute(conn: Connection, monday: date) -> Digest:
    start = datetime.combine(monday - BASELINE_WEEKS * WEEK, datetime.min.time())
    week = datetime.combine(monday, datetime.min.time())
    end = week + WEEK
    params = {"start": start, "end": end}

    first: datetime | None = conn.execute(_FIRST_ITEM).scalar()
    # Baseline weeks that begin before the first item ever received are left out.
    baseline = [
        w for w in range(BASELINE_WEEKS) if first is not None and start + (w + 1) * WEEK > first
    ]
    weeks = len(baseline)

    items: dict[int, int] = defaultdict(int)
    tagged: dict[int, int] = defaultdict(int)
    high: dict[int, int] = defaultdict(int)
    mismatch = 0
    for w, count, done, high_count, mismatched in conn.execute(_ITEMS, params):
        items[int(w)] = int(count)
        tagged[int(w)] = int(done or 0)
        high[int(w)] = int(high_count or 0)
        if int(w) == BASELINE_WEEKS:
            mismatch = int(mismatched or 0)

    sentiments: dict[tuple[int, str], int] = defaultdict(int)
    for w, sentiment, count in conn.execute(_SENTIMENTS, params):
        sentiments[int(w), sentiment] = int(count)

    topic_counts: dict[tuple[int, str], int] = defaultdict(int)
    topic_negative: dict[str, int] = defaultdict(int)
    for w, code, count, negative in conn.execute(_TOPICS, params):
        topic_counts[int(w), code] = int(count)
        if int(w) == BASELINE_WEEKS:
            topic_negative[code] = int(negative or 0)

    corrections = conn.execute(_CORRECTIONS, {"week": week, "end": end}).scalar() or 0

    now = BASELINE_WEEKS
    base_tagged = sum(tagged[w] for w in baseline)

    def average(values: dict[int, int]) -> float | None:
        return round(sum(values[w] for w in baseline) / weeks, 1) if weeks else None

    sentiment_data = {}
    for s in Sentiment:
        share = _ratio(sentiments[now, s.value], tagged[now])
        base_share = _ratio(sum(sentiments[w, s.value] for w in baseline), base_tagged)
        sentiment_data[s.value] = {
            "count": sentiments[now, s.value],
            "share": share,
            "baselineShare": base_share,
            "changePoints": (
                round((share - base_share) * 100, 1)
                if share is not None and base_share is not None
                else None
            ),
        }

    topics: list[dict[str, Any]] = []
    for code in TopicCode:
        count = topic_counts[now, code.value]
        base = (
            round(sum(topic_counts[w, code.value] for w in baseline) / weeks, 1) if weeks else None
        )
        topics.append(
            {
                "code": code.value,
                "label": TOPIC_LABELS[code],
                "count": count,
                "baselineAverage": base,
                "changePct": _change_pct(count, base),
                "negativeShare": _ratio(topic_negative[code.value], count),
            }
        )
    topics.sort(key=lambda t: (-t["count"], t["code"]))

    high_base = average(high)
    data: dict[str, Any] = {
        "weekStart": monday.isoformat(),
        "weekEnd": (monday + WEEK - timedelta(days=1)).isoformat(),
        "baselineWeeks": weeks,
        "items": items[now],
        "tagged": tagged[now],
        "taggedShare": _ratio(tagged[now], items[now]),
        "sentiment": sentiment_data,
        "topics": topics,
        "highUrgency": {
            "count": high[now],
            "baselineAverage": high_base,
            "changePct": _change_pct(high[now], high_base),
        },
        "mismatch": mismatch,
        "corrections": int(corrections),
    }
    return Digest(
        week_start=monday,
        items=items[now],
        tagged=tagged[now],
        data=data,
        text=write_text(data),
    )


def write(engine: Engine, monday: date, now: datetime) -> Digest:
    """Compute one week and store it; a second run for the same week replaces
    the first (the latest data wins), so a CronJob that runs twice is harmless."""
    with engine.begin() as conn:
        digest = compute(conn, monday)
        stmt = insert(WeeklyDigest).values(
            week_start=digest.week_start,
            item_count=digest.items,
            tagged_count=digest.tagged,
            data=digest.data,
            text=digest.text,
            created_at=now,
            updated_at=now,
        )
        conn.execute(
            stmt.on_duplicate_key_update(
                item_count=stmt.inserted.item_count,
                tagged_count=stmt.inserted.tagged_count,
                data=stmt.inserted.data,
                text=stmt.inserted.text,
                updated_at=stmt.inserted.updated_at,
            )
        )
    return digest
