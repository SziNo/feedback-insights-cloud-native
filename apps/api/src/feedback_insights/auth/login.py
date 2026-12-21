"""The login check, with the failure counters that slow down password guessing.

Two limits, both kept in MySQL because several api copies serve the same users:
- per account: MAX_FAILURES wrong passwords in a row lock it for LOCK_TIME;
- per client IP: IP_MAX_FAILURES failed logins within IP_WINDOW give a 429. This
  one also covers guessing usernames that do not exist.

Every failure looks the same to the client (one message, the same status, and an
argon2 check even for an unknown username), so a login attempt never tells
whether a username exists. Known trade-off: whoever knows a username can lock that
account for LOCK_TIME. Acceptable for an internal tool.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from feedback_insights.auth import passwords, sessions
from feedback_insights.models import LoginFailure, User

MAX_FAILURES = 5
LOCK_TIME = timedelta(minutes=15)
IP_MAX_FAILURES = 20
IP_WINDOW = timedelta(minutes=15)


class Result(StrEnum):
    OK = "ok"
    BAD_CREDENTIALS = "bad_credentials"
    IP_LIMITED = "ip_limited"


@dataclass(frozen=True)
class Outcome:
    result: Result
    user: User | None = None
    retry_after: int | None = None  # seconds, for IP_LIMITED


def ip_retry_after(db: Session, ip: str, now: datetime) -> int | None:
    """Seconds until this IP may try again, or None if it is below the limit."""
    since = now - IP_WINDOW
    recent = db.scalars(
        select(LoginFailure.created_at)
        .where(LoginFailure.ip == ip, LoginFailure.created_at > since)
        .order_by(LoginFailure.created_at.desc())
        .limit(IP_MAX_FAILURES)
    ).all()
    if len(recent) < IP_MAX_FAILURES:
        return None
    # The limit lifts when the oldest of the last IP_MAX_FAILURES leaves the window.
    return max(1, int((recent[-1] + IP_WINDOW - now).total_seconds()))


def record_failure(
    db: Session,
    ip: str,
    now: datetime,
    user_id: int | None = None,
    max_failures: int = MAX_FAILURES,
) -> None:
    """Count one failed login for the IP and, if known, for the account.

    The account counter grows with `failed_logins = failed_logins + 1` in SQL, not
    read-add-write in Python: two api copies handling two wrong passwords at the
    same moment would otherwise both write the same number and lose one. The
    UPDATE also locks the row until commit, so reading the new value and setting
    the lock in the same transaction is safe.
    """
    db.add(LoginFailure(ip=ip, created_at=now))
    # Old rows of this IP are no longer needed for the limit (the index covers
    # ip + created_at, so this is cheap). `feedback-insights cleanup` removes the rest.
    db.execute(
        delete(LoginFailure).where(
            LoginFailure.ip == ip, LoginFailure.created_at <= now - IP_WINDOW
        )
    )
    if user_id is None:
        return
    db.execute(update(User).where(User.id == user_id).values(failed_logins=User.failed_logins + 1))
    failures = db.scalar(select(User.failed_logins).where(User.id == user_id))
    if failures is not None and failures >= max_failures:
        # The counter starts again, so after the lock a user has the full number
        # of tries, not one.
        db.execute(
            update(User)
            .where(User.id == user_id)
            .values(failed_logins=0, locked_until=now + LOCK_TIME)
        )


def authenticate(
    db: Session,
    username: str,
    password: str,
    ip: str,
    now: datetime,
    lifetime: sessions.Lifetime,
) -> Outcome:
    """Check a login. The caller commits (also on failure: the counters must stay)."""
    retry_after = ip_retry_after(db, ip, now)
    if retry_after is not None:
        return Outcome(Result.IP_LIMITED, retry_after=retry_after)

    user = db.scalars(select(User).where(User.username == username)).one_or_none()
    if user is None:
        passwords.burn_time(password)
        record_failure(db, ip, now)
        return Outcome(Result.BAD_CREDENTIALS)

    password_ok = passwords.verify_password(user.password_hash, password)
    locked = user.locked_until is not None and user.locked_until > now
    if not password_ok or locked or not user.is_active:
        # Only a wrong password counts towards the account's lock; a right password
        # on a locked or disabled account is refused without making it worse.
        record_failure(db, ip, now, user_id=None if password_ok else user.id)
        return Outcome(Result.BAD_CREDENTIALS)

    if passwords.needs_rehash(user.password_hash):
        user.password_hash = passwords.hash_password(password)
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = now
    sessions.delete_expired(db, now, lifetime, user_id=user.id)
    return Outcome(Result.OK, user=user)
