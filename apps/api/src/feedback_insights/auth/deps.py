"""FastAPI dependencies: the database session, the clock, the logged-in user.

The CSRF check sits in `current_auth`, the one place every session-based request
passes through, so no endpoint can forget it: a request that changes something
(any method but GET/HEAD/OPTIONS) must carry the session's token in X-CSRF-Token.
"""

import hmac
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from feedback_insights.auth import sessions
from feedback_insights.db import utc_now
from feedback_insights.errors import ApiError
from feedback_insights.models import User, UserSession
from feedback_insights.settings import Settings
from feedback_insights.vocabulary import Role

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
CSRF_HEADER = "X-CSRF-Token"


def get_db(request: Request) -> Iterator[Session]:
    # expire_on_commit=False: an object read before a commit can still be
    # returned in the response without another query.
    with Session(request.app.state.engine, expire_on_commit=False) as db:
        yield db


def get_now() -> datetime:
    """The clock; the tests replace it to step over idle and lock times."""
    return utc_now()


def get_settings(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_lifetime(settings: Annotated[Settings, Depends(get_settings)]) -> sessions.Lifetime:
    return sessions.Lifetime(
        idle=timedelta(minutes=settings.session_idle_minutes),
        absolute=timedelta(hours=settings.session_max_hours),
    )


def get_client_ip(request: Request) -> str:
    # Set by RequestMiddleware from the trusted-proxy chain (client_ip.py).
    ip: str = getattr(request.state, "client_ip", None) or "unknown"
    return ip


Db = Annotated[Session, Depends(get_db)]
Now = Annotated[datetime, Depends(get_now)]
Lifetime = Annotated[sessions.Lifetime, Depends(get_lifetime)]
ClientIp = Annotated[str, Depends(get_client_ip)]


@dataclass(frozen=True)
class Auth:
    user: User
    session: UserSession


def current_auth(request: Request, db: Db, now: Now, lifetime: Lifetime) -> Auth:
    token = request.cookies.get(sessions.COOKIE_NAME)
    row = sessions.find(db, token, now, lifetime) if token else None
    if row is None:
        raise ApiError(401, "not_authenticated", "Please log in.")
    if request.method not in SAFE_METHODS:
        sent = request.headers.get(CSRF_HEADER, "")
        # compare_digest: the time taken does not reveal how much of it matched.
        if not hmac.compare_digest(sent.encode(), row.csrf_token.encode()):
            raise ApiError(403, "csrf_failed", "The CSRF token is missing or wrong.")
    sessions.touch(db, row, now)
    db.commit()
    return Auth(user=row.user, session=row)


CurrentAuth = Annotated[Auth, Depends(current_auth)]


def current_user(auth: CurrentAuth) -> User:
    """The logged-in user, once a temporary password has been replaced."""
    if auth.user.must_change_password:
        raise ApiError(
            403, "password_change_required", "Please change your temporary password first."
        )
    return auth.user


CurrentUser = Annotated[User, Depends(current_user)]


def require_admin(user: CurrentUser) -> User:
    if user.role is not Role.ADMIN:
        raise ApiError(403, "forbidden", "This needs the admin role.")
    return user


Admin = Annotated[User, Depends(require_admin)]
