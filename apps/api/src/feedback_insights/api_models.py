"""Shared pieces of the JSON request and response models."""

from datetime import UTC, datetime
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict
from pydantic.alias_generators import to_camel


def _as_utc(value: datetime) -> datetime:
    # The database holds naive UTC times; marking them UTC makes the JSON say
    # "...Z", so a browser in any time zone reads them right.
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


type UtcDatetime = Annotated[datetime, AfterValidator(_as_utc)]


def naive_utc(value: datetime | None) -> datetime | None:
    """A time from a request, in the database's form: one with a zone is
    converted, one without is taken as UTC, as the database holds it."""
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone(UTC).replace(tzinfo=None)


class ApiModel(BaseModel):
    """camelCase in JSON (the frontend's convention), snake_case in Python."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        validate_by_name=True,
        validate_by_alias=True,
        from_attributes=True,
        # Unknown fields are refused: a typo in a request ("isActiv") must not be
        # ignored silently.
        extra="forbid",
    )
