"""Command-line jobs around accounts: the first admin, and cleaning up old rows.

`create-admin` exists because there is no public sign-up: someone must create the
first admin, and every other user is then created by an admin in the app.
"""

import getpass
import logging
import re
import sys
from datetime import timedelta
from typing import TextIO

from sqlalchemy import Engine, delete, select
from sqlalchemy.orm import Session

from feedback_insights.auth import login, passwords, sessions
from feedback_insights.db import utc_now
from feedback_insights.models import LoginFailure, User
from feedback_insights.settings import Settings
from feedback_insights.vocabulary import Role

logger = logging.getLogger("admin")

USERNAME = re.compile(r"^[A-Za-z0-9._-]{3,64}$")


class AdminError(Exception):
    """A refusal to show the operator, without a stack trace."""


def read_password(from_stdin: bool, stdin: TextIO | None = None) -> str:
    # Never a command-line argument: it would stay in the shell history and be
    # visible to every user of the machine in `ps`.
    if from_stdin:
        # sys.stdin is read at call time, not bound as a default when imported.
        return (stdin or sys.stdin).readline().rstrip("\r\n")
    first = getpass.getpass("Password: ")
    if getpass.getpass("Password again: ") != first:
        raise AdminError("the two passwords differ")
    return first


def create_admin(engine: Engine, username: str, password: str) -> int:
    """Create an active admin; returns the new user's id."""
    if not USERNAME.match(username):
        raise AdminError("the username must be 3-64 letters, digits, '.', '_' or '-'")
    problem = passwords.policy_problem(password, username)
    if problem is not None:
        raise AdminError(problem)
    with Session(engine) as db:
        if db.scalars(select(User.id).where(User.username == username)).first() is not None:
            # Refused, not overwritten: re-running the command must never reset a
            # working admin's password behind their back.
            raise AdminError("this username exists already")
        now = utc_now()
        user = User(
            username=username,
            password_hash=passwords.hash_password(password),
            role=Role.ADMIN,
            # The operator chose this password; there is nobody to hand it over to.
            must_change_password=False,
            password_changed_at=now,
            created_at=now,
        )
        db.add(user)
        db.commit()
        return user.id


def cleanup(engine: Engine, settings: Settings) -> dict[str, int]:
    """Delete expired sessions and login failures older than the per-IP window.

    Logins already remove the user's own expired sessions; this removes the rest
    (users who never come back). On the platform: a CronJob, like `digest`.
    """
    now = utc_now()
    lifetime = sessions.Lifetime(
        idle=timedelta(minutes=settings.session_idle_minutes),
        absolute=timedelta(hours=settings.session_max_hours),
    )
    with Session(engine) as db:
        expired = sessions.delete_expired(db, now, lifetime)
        failures = db.execute(
            delete(LoginFailure).where(LoginFailure.created_at <= now - login.IP_WINDOW)
        ).rowcount  # type: ignore[attr-defined]
        db.commit()
    return {"sessions": expired, "loginFailures": int(failures)}
