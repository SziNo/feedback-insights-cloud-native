"""The dashboard's numbers, for analysts and admins.

It takes the list's filter parameters through the list's own dependency, so any
list filter narrows the dashboard too, and the two can never disagree.
"""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query

from feedback_insights.api_models import ApiModel
from feedback_insights.auth.deps import CurrentUser, Db
from feedback_insights.errors import ApiError
from feedback_insights.feedback.stats import Bucket, RangeTooLongError, compute
from feedback_insights.routes.feedback import Filter
from feedback_insights.vocabulary import TopicCode

router = APIRouter(prefix="/stats", tags=["stats"])


class KpisOut(ApiModel):
    total: int
    tagged: int
    negative: int
    high_urgency: int
    mismatch: int
    human_reviewed: int


class SentimentPointOut(ApiModel):
    start: date
    positive: int
    neutral: int
    negative: int
    untagged: int


class TopicCountOut(ApiModel):
    code: TopicCode
    label: str
    count: int
    positive: int
    neutral: int
    negative: int


class StatsOut(ApiModel):
    kpis: KpisOut
    # The bucket used: "auto" in the request becomes "day" or "week" here.
    bucket: Bucket
    sentiment_over_time: list[SentimentPointOut]
    # Every topic with at least one item, the most mentioned first.
    topics: list[TopicCountOut]


@router.get("")
def get_stats(
    user: CurrentUser,
    db: Db,
    f: Filter,
    bucket: Annotated[Bucket, Query(description="day, week, or auto (weeks past 90 days)")] = (
        Bucket.AUTO
    ),
) -> StatsOut:
    try:
        stats = compute(db, f, bucket)
    except RangeTooLongError as exc:
        raise ApiError(422, "range_too_long", str(exc)) from None
    return StatsOut.model_validate(stats)
