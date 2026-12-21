"""The weekly digests, for analysts and admins. Read-only: the `digest` command
writes them."""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Query
from sqlalchemy import select

from feedback_insights.api_models import ApiModel, UtcDatetime
from feedback_insights.auth.deps import CurrentUser, Db
from feedback_insights.digest.compute import week_start
from feedback_insights.errors import ApiError
from feedback_insights.models import WeeklyDigest

router = APIRouter(prefix="/digests", tags=["digests"])


class DigestOut(ApiModel):
    week_start: date
    item_count: int
    tagged_count: int
    # The numbers behind the text (see digest/compute.py), for the dashboard.
    data: dict[str, Any]
    text: str
    # When it was last written: a digest of the current data may be rewritten.
    updated_at: UtcDatetime


def _out(row: WeeklyDigest) -> DigestOut:
    return DigestOut(
        week_start=row.week_start,
        item_count=row.item_count,
        tagged_count=row.tagged_count,
        data=row.data,
        text=row.text,
        updated_at=row.updated_at,
    )


@router.get("")
def list_digests(
    user: CurrentUser, db: Db, limit: Annotated[int, Query(ge=1, le=104)] = 12
) -> list[DigestOut]:
    rows = db.scalars(select(WeeklyDigest).order_by(WeeklyDigest.week_start.desc()).limit(limit))
    return [_out(r) for r in rows]


@router.get("/{day}")
def get_digest(day: date, user: CurrentUser, db: Db) -> DigestOut:
    """Any day of the week will do: the frontend can ask for "the week of this
    date" without computing the Monday itself."""
    row = db.scalar(select(WeeklyDigest).where(WeeklyDigest.week_start == week_start(day)))
    if row is None:
        raise ApiError(404, "not_found", "No digest for that week.")
    return _out(row)
