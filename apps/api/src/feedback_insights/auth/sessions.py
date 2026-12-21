"""Server-side sessions.

The cookie holds a random token (256 bits). The database holds only its SHA-256:
a leaked table or backup gives nobody a usable session. A plain hash is enough
here, unlike for passwords, because the token is random, not chosen by a person.

Every request looks the session up together with its user, so a logout or a
disabled user takes effect at once, on every api copy.
"""

import hashlib
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from feedback_insights.models import User, UserSession

COOKIE_NAME = "fi_session"
TOKEN_BYTES = 32
# last_seen_at is written at most this often: one write per request would turn
# every page view into a database write.
TOUCH_INTERVAL = timedelta(minutes=1)
USER_AGENT_MAX = 255


@dataclass(frozen=True)
class Lifetime:
    idle: timedelta
    absolute: timedelta


def new_token() -> str:
    return secrets.token_urlsafe(TOKEN_BYTES)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create(
    db: Session, user: User, now: datetime, lifetime: Lifetime, ip: str, user_agent: str
) -> tuple[str, UserSession]:
    """A new session for the user; returns the cookie token and the row."""
    token = new_token()
    row = UserSession(
        id=token_hash(token),
        user_id=user.id,
        csrf_token=new_token(),
        created_at=now,
        last_seen_at=now,
        expires_at=now + lifetime.absolute,
        ip=ip,
        user_agent=user_agent[:USER_AGENT_MAX],
    )
    db.add(row)
    return token, row


def find(db: Session, token: str, now: datetime, lifetime: Lifetime) -> UserSession | None:
    """The live session of an active user for this token, or None."""
    return db.scalars(
        select(UserSession)
        .join(UserSession.user)
        .where(
            UserSession.id == token_hash(token),
            UserSession.expires_at > now,
            UserSession.last_seen_at > now - lifetime.idle,
            User.is_active.is_(True),
        )
    ).one_or_none()


def touch(db: Session, row: UserSession, now: datetime) -> None:
    if now - row.last_seen_at >= TOUCH_INTERVAL:
        row.last_seen_at = now


def end(db: Session, session_id: str) -> None:
    db.execute(delete(UserSession).where(UserSession.id == session_id))


def end_all_for(db: Session, user_id: int, keep: str | None = None) -> None:
    """End every session of the user (except `keep`): after a password change or a
    reset, or when the user is disabled."""
    query = delete(UserSession).where(UserSession.user_id == user_id)
    if keep is not None:
        query = query.where(UserSession.id != keep)
    db.execute(query)


def delete_expired(
    db: Session, now: datetime, lifetime: Lifetime, user_id: int | None = None
) -> int:
    """Delete sessions past their absolute or idle end; returns how many."""
    query = delete(UserSession).where(
        or_(UserSession.expires_at <= now, UserSession.last_seen_at <= now - lifetime.idle)
    )
    if user_id is not None:
        query = query.where(UserSession.user_id == user_id)
    return db.execute(query).rowcount  # type: ignore[attr-defined, no-any-return]
