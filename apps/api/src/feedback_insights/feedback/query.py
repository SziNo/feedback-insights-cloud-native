"""The filtered feedback list: one filter builder for the list, its count and the
export, so an export is always exactly the list the user was looking at."""

import re
from dataclasses import dataclass, field, replace
from datetime import datetime
from enum import StrEnum

from sqlalchemy import ColumnElement, Select, and_, case, or_, select
from sqlalchemy.dialects import mysql
from sqlalchemy.orm import selectinload

from feedback_insights.models import Feedback, FeedbackTopic, Topic
from feedback_insights.vocabulary import Channel, Sentiment, Status, TopicCode, Urgency

# InnoDB's defaults (innodb_ft_min_token_size, INNODB_FT_DEFAULT_STOPWORD). A test
# compares the list with the server's. Words shorter than this are not in the index.
FT_MIN_TOKEN_SIZE = 3
FT_STOPWORDS = frozenset(
    {
        "a",
        "about",
        "an",
        "are",
        "as",
        "at",
        "be",
        "by",
        "com",
        "de",
        "en",
        "for",
        "from",
        "how",
        "i",
        "in",
        "is",
        "it",
        "la",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "und",
        "was",
        "what",
        "when",
        "where",
        "who",
        "will",
        "with",
        "www",
    }
)
MAX_SEARCH_WORDS = 10
_WORD = re.compile(r"[^\W_]+")


class SearchTermsError(ValueError):
    """The search text has no word the index can find."""


def fulltext_query(q: str) -> str:
    """Turn what a user typed into a safe BOOLEAN MODE query: every word required,
    each as a prefix ("batter" finds "battery").

    Only letters and digits get through. MySQL's boolean operators (+ - @ ( ) " ~
    < > *) typed by a user would change the meaning, and many combinations are a
    syntax error, i.e. a 500. Stopwords and short words are dropped first: as a
    required word a stopword matches nothing (InnoDB does not index it), and as
    a prefix ("the*") it matches unrelated words ("there", "them").
    """
    words: list[str] = []
    for word in _WORD.findall(q.lower()):
        if len(word) >= FT_MIN_TOKEN_SIZE and word not in FT_STOPWORDS and word not in words:
            words.append(word)
    if not words:
        raise SearchTermsError(
            "Search for at least one word of three or more letters (common words such as "
            "'the' are ignored)."
        )
    return " ".join(f"+{w}*" for w in words[:MAX_SEARCH_WORDS])


def _match(terms: str) -> ColumnElement[float]:
    # SQLAlchemy's MySQL construct: MATCH (text) AGAINST (:terms IN BOOLEAN MODE),
    # with the terms bound as a parameter, never formatted into the SQL.
    return mysql.match(Feedback.text.expression, against=terms).in_boolean_mode()


class SortKey(StrEnum):
    RECEIVED_AT = "receivedAt"
    RECEIVED_AT_DESC = "-receivedAt"
    RATING = "rating"
    RATING_DESC = "-rating"
    SENTIMENT_SCORE = "sentimentScore"
    SENTIMENT_SCORE_DESC = "-sentimentScore"
    RELEVANCE = "relevance"


@dataclass(frozen=True)
class FeedbackFilter:
    received_from: datetime | None = None  # inclusive, naive UTC
    received_to: datetime | None = None  # exclusive, naive UTC
    channels: tuple[Channel, ...] = ()
    products: tuple[str, ...] = ()
    sentiments: tuple[Sentiment, ...] = ()
    urgencies: tuple[Urgency, ...] = ()
    statuses: tuple[Status, ...] = ()
    # Any of these topics (OR): "delivery or returns" is the usual question.
    topics: tuple[TopicCode, ...] = ()
    human_reviewed: bool | None = None
    mismatch: bool = False
    q: str | None = None
    # Which model and prompt tagged the item: a reprocessing after a prompt
    # change picks the items of the old version.
    model_ids: tuple[str, ...] = ()
    prompt_versions: tuple[str, ...] = ()
    # The search, already made safe; set from q by `with_search`.
    fulltext: str | None = field(default=None, compare=False)

    def as_log(self) -> dict[str, object]:
        """The filter as plain JSON, for the export log."""
        values: dict[str, object] = {}
        if self.received_from:
            values["from"] = self.received_from.isoformat()
        if self.received_to:
            values["to"] = self.received_to.isoformat()
        for name in (
            "channels",
            "products",
            "sentiments",
            "urgencies",
            "statuses",
            "topics",
        ):
            items = getattr(self, name)
            if items:
                values[name] = [str(i) for i in items]
        if self.human_reviewed is not None:
            values["humanReviewed"] = self.human_reviewed
        if self.mismatch:
            values["mismatch"] = True
        if self.q:
            values["q"] = self.q
        if self.model_ids:
            values["modelIds"] = list(self.model_ids)
        if self.prompt_versions:
            values["promptVersions"] = list(self.prompt_versions)
        return values


def mismatch_condition() -> ColumnElement[bool]:
    """The stars and the AI's sentiment disagree: 4-5 stars with a negative text,
    or 1-2 stars with a positive one. Items without a rating or without tags are
    never a mismatch (a NULL comparison is not true)."""
    return or_(
        and_(Feedback.rating >= 4, Feedback.sentiment == Sentiment.NEGATIVE),
        and_(Feedback.rating <= 2, Feedback.sentiment == Sentiment.POSITIVE),
    )


def build_conditions(f: FeedbackFilter) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = []
    if f.received_from is not None:
        conditions.append(Feedback.received_at >= f.received_from)
    if f.received_to is not None:
        conditions.append(Feedback.received_at < f.received_to)
    if f.channels:
        conditions.append(Feedback.channel.in_(f.channels))
    if f.products:
        conditions.append(Feedback.product.in_(f.products))
    if f.sentiments:
        conditions.append(Feedback.sentiment.in_(f.sentiments))
    if f.urgencies:
        conditions.append(Feedback.urgency.in_(f.urgencies))
    if f.statuses:
        conditions.append(Feedback.status.in_(f.statuses))
    if f.topics:
        # The (topic_id, feedback_id) index answers this without the link table's rows.
        tagged = (
            select(FeedbackTopic.feedback_id)
            .join(Topic, Topic.id == FeedbackTopic.topic_id)
            .where(Topic.code.in_([t.value for t in f.topics]))
        )
        conditions.append(Feedback.id.in_(tagged))
    if f.human_reviewed is not None:
        conditions.append(Feedback.human_reviewed.is_(f.human_reviewed))
    if f.mismatch:
        conditions.append(mismatch_condition())
    if f.model_ids:
        conditions.append(Feedback.model_id.in_(f.model_ids))
    if f.prompt_versions:
        conditions.append(Feedback.prompt_version.in_(f.prompt_versions))
    if f.fulltext is not None:
        conditions.append(_match(f.fulltext) > 0)
    return conditions


def with_search(f: FeedbackFilter) -> FeedbackFilter:
    """The filter with its search made safe. Raises SearchTermsError."""
    if f.q is None or not f.q.strip():
        return replace(f, q=None, fulltext=None)
    return replace(f, fulltext=fulltext_query(f.q))


def _nulls_last(column: ColumnElement[object]) -> ColumnElement[int]:
    # MySQL puts NULL first in ascending order; an unrated or untagged item at
    # the top of "lowest rating first" would hide the real answers.
    return case((column.is_(None), 1), else_=0)


def ordered(stmt: Select[Feedback], f: FeedbackFilter, sort: SortKey) -> Select[Feedback]:
    """The sort, always ending in the id: rows with equal values keep one fixed
    order, so paging never shows a row twice or skips one."""
    if sort is SortKey.RELEVANCE and f.fulltext is not None:
        return stmt.order_by(_match(f.fulltext).desc(), Feedback.id.desc())
    column: ColumnElement[object]
    if sort in (SortKey.RATING, SortKey.RATING_DESC):
        column = Feedback.rating  # type: ignore[assignment]
    elif sort in (SortKey.SENTIMENT_SCORE, SortKey.SENTIMENT_SCORE_DESC):
        column = Feedback.sentiment_score  # type: ignore[assignment]
    else:
        column = Feedback.received_at  # type: ignore[assignment]
    if sort.value.startswith("-") or sort is SortKey.RELEVANCE:
        return stmt.order_by(_nulls_last(column), column.desc(), Feedback.id.desc())
    return stmt.order_by(_nulls_last(column), column.asc(), Feedback.id.asc())


def feedback_select(f: FeedbackFilter, sort: SortKey) -> Select[Feedback]:
    stmt = (
        select(Feedback)
        .where(*build_conditions(f))
        .options(selectinload(Feedback.topic_links).selectinload(FeedbackTopic.topic))
    )
    return ordered(stmt, f, sort)
