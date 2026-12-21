"""Reprocessing, admins only: put selected items back for tagging.

Two steps, as for a paid eval: `confirm: false` counts and estimates the cost and
changes nothing; `confirm: true` selects again, puts the items back and returns
how many really went back. The filter fields are the list's, in JSON (plural
names, as in the export log).
"""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import Field, StringConstraints

from feedback_insights.api_models import ApiModel, naive_utc
from feedback_insights.auth.deps import Admin, Db, Now
from feedback_insights.errors import ApiError
from feedback_insights.feedback.query import FeedbackFilter, SearchTermsError, with_search
from feedback_insights.feedback.reprocess import (
    ReprocessBusyError,
    TooManyItemsError,
    dry_run,
    reprocess,
)
from feedback_insights.settings import Settings
from feedback_insights.vocabulary import Channel, Sentiment, Status, TopicCode, Urgency

router = APIRouter(prefix="/reprocess", tags=["reprocess"])


class ReprocessIn(ApiModel):
    received_from: datetime | None = Field(default=None, alias="from")
    received_to: datetime | None = Field(default=None, alias="to")
    channels: tuple[Channel, ...] = ()
    products: tuple[Annotated[str, StringConstraints(max_length=100)], ...] = ()
    sentiments: tuple[Sentiment, ...] = ()
    urgencies: tuple[Urgency, ...] = ()
    # Only done and failed items are ever taken; another status selects nothing.
    statuses: tuple[Status, ...] = ()
    topics: tuple[TopicCode, ...] = ()
    mismatch: bool = False
    q: str | None = Field(default=None, max_length=200)
    model_ids: tuple[Annotated[str, StringConstraints(max_length=128)], ...] = ()
    prompt_versions: tuple[Annotated[str, StringConstraints(max_length=32)], ...] = ()
    # No humanReviewed field: reviewed items are never taken, and extra="forbid"
    # refuses an attempt to ask for them.
    confirm: bool = False

    def as_filter(self) -> FeedbackFilter:
        return with_search(
            FeedbackFilter(
                received_from=naive_utc(self.received_from),
                received_to=naive_utc(self.received_to),
                channels=self.channels,
                products=self.products,
                sentiments=self.sentiments,
                urgencies=self.urgencies,
                statuses=self.statuses,
                topics=self.topics,
                mismatch=self.mismatch,
                q=self.q,
                model_ids=self.model_ids,
                prompt_versions=self.prompt_versions,
            )
        )


class EstimateOut(ApiModel):
    items: int
    calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: float
    model_id: str


class ReprocessOut(ApiModel):
    confirmed: bool
    # The dry run: items selected now. The real run: items really put back.
    count: int
    max_items: int
    # None in a dry run over max_items (the real run would be refused).
    estimate: EstimateOut | None


def _estimate_out(value: object) -> EstimateOut | None:
    return EstimateOut.model_validate(value, from_attributes=True) if value else None


@router.post("")
def start_reprocess(
    request: Request, body: ReprocessIn, admin: Admin, db: Db, now: Now
) -> ReprocessOut:
    settings: Settings = request.app.state.settings
    try:
        f = body.as_filter()
    except SearchTermsError as exc:
        raise ApiError(422, "bad_search", str(exc)) from None
    limit = settings.reprocess_max_items

    if not body.confirm:
        plan = dry_run(db, f, settings)
        return ReprocessOut(
            confirmed=False,
            count=plan.count,
            max_items=limit,
            estimate=_estimate_out(plan.estimate),
        )

    try:
        result = reprocess(request.app.state.engine, f, settings, user_id=admin.id, now=now)
    except ReprocessBusyError:
        raise ApiError(409, "reprocess_busy", "Another reprocessing is running.") from None
    except TooManyItemsError as exc:
        raise ApiError(
            422,
            "too_many_items",
            f"{exc.count} items selected; at most {exc.limit} can be reprocessed at once."
            " Narrow the filter.",
        ) from None
    return ReprocessOut(
        confirmed=True,
        count=result.queued,
        max_items=limit,
        estimate=_estimate_out(result.estimate),
    )
