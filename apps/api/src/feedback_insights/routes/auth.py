"""Login, logout, the current user, and changing one's own password.

The routes are plain `def`: argon2 and the database calls block, so FastAPI runs
them in its thread pool and the event loop stays free.
"""

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field

from feedback_insights.api_models import ApiModel, UtcDatetime
from feedback_insights.auth import login, passwords, sessions
from feedback_insights.auth.deps import ClientIp, CurrentAuth, Db, Lifetime, Now, get_settings
from feedback_insights.errors import ApiError
from feedback_insights.metrics import AUTH_LOGINS
from feedback_insights.models import User, UserSession
from feedback_insights.settings import Settings
from feedback_insights.vocabulary import Role

router = APIRouter(prefix="/auth", tags=["auth"])
logger = logging.getLogger("auth")

BAD_CREDENTIALS = "Invalid username or password."


class UserOut(ApiModel):
    id: int
    username: str
    role: Role
    is_active: bool
    must_change_password: bool
    last_login_at: UtcDatetime | None
    locked_until: UtcDatetime | None
    created_at: UtcDatetime


class SessionOut(ApiModel):
    user: UserOut
    # The frontend keeps it in memory and sends it in X-CSRF-Token.
    csrf_token: str


class LoginIn(ApiModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=passwords.MAX_LENGTH)


class PasswordChangeIn(ApiModel):
    current_password: str = Field(min_length=1, max_length=passwords.MAX_LENGTH)
    new_password: str = Field(min_length=1, max_length=passwords.MAX_LENGTH)


def require_json(request: Request) -> None:
    """Login has no session yet, so no CSRF token can protect it. What protects it
    is this: a page on another site can send text/plain or a form to us without
    asking, but not application/json; that needs a CORS preflight, and we allow no
    cross-site requests."""
    media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if media_type != "application/json":
        raise ApiError(415, "unsupported_media_type", "Send the request as application/json.")


def _set_cookie(response: Response, token: str, settings: Settings) -> None:
    response.set_cookie(
        sessions.COOKIE_NAME,
        token,
        max_age=settings.session_max_hours * 3600,
        path="/api",
        secure=settings.cookie_secure,
        httponly=True,  # page scripts cannot read it, so an XSS bug cannot steal it
        samesite="lax",
    )


def _session_out(user: User, row: UserSession) -> SessionOut:
    return SessionOut(user=UserOut.model_validate(user), csrf_token=row.csrf_token)


@router.post("/login", dependencies=[Depends(require_json)])
def log_in(
    body: LoginIn,
    request: Request,
    response: Response,
    db: Db,
    now: Now,
    lifetime: Lifetime,
    ip: ClientIp,
    settings: Annotated[Settings, Depends(get_settings)],
) -> SessionOut:
    outcome = login.authenticate(db, body.username, body.password, ip, now, lifetime)
    AUTH_LOGINS.labels(outcome.result.value).inc()
    if outcome.result is login.Result.IP_LIMITED:
        logger.warning("login", extra={"result": outcome.result.value, "ip": ip})
        raise ApiError(
            429,
            "too_many_attempts",
            "Too many failed logins. Please try again later.",
            headers={"Retry-After": str(outcome.retry_after)},
        )
    if outcome.user is None:
        # Commit the counters before refusing: they are the point of the check.
        db.commit()
        # The username is not logged: a failed attempt often has a password typed
        # into the username field.
        logger.info("login", extra={"result": outcome.result.value, "ip": ip})
        raise ApiError(401, "invalid_credentials", BAD_CREDENTIALS)

    user = outcome.user
    # Always a new session at login: a session id planted before the login
    # (session fixation) is never promoted.
    token, row = sessions.create(db, user, now, lifetime, ip, request.headers.get("user-agent", ""))
    db.commit()
    _set_cookie(response, token, settings)
    logger.info("login", extra={"result": outcome.result.value, "userId": user.id, "ip": ip})
    return _session_out(user, row)


@router.post("/logout", status_code=204)
def log_out(
    auth: CurrentAuth, db: Db, settings: Annotated[Settings, Depends(get_settings)]
) -> Response:
    sessions.end(db, auth.session.id)
    db.commit()
    response = Response(status_code=204)
    response.delete_cookie(
        sessions.COOKIE_NAME,
        path="/api",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )
    logger.info("logout", extra={"userId": auth.user.id})
    return response


@router.get("/me")
def me(auth: CurrentAuth) -> SessionOut:
    """Who is logged in, with the CSRF token: a reloaded page gets it back here."""
    return _session_out(auth.user, auth.session)


@router.post("/password")
def change_password(
    body: PasswordChangeIn,
    auth: CurrentAuth,
    request: Request,
    response: Response,
    db: Db,
    now: Now,
    lifetime: Lifetime,
    ip: ClientIp,
    settings: Annotated[Settings, Depends(get_settings)],
) -> SessionOut:
    """Allowed with a temporary password too: that is how it gets replaced."""
    user = auth.user
    if not passwords.verify_password(user.password_hash, body.current_password):
        # Someone with a stolen session must not get unlimited guesses either.
        login.record_failure(db, ip, now, user_id=user.id)
        db.commit()
        raise ApiError(400, "wrong_password", "The current password is wrong.")
    problem = passwords.policy_problem(body.new_password, user.username)
    if problem is None and body.new_password == body.current_password:
        problem = "The new password must differ from the current one."
    if problem is not None:
        raise ApiError(422, "password_policy", problem)

    user.password_hash = passwords.hash_password(body.new_password)
    user.must_change_password = False
    user.password_changed_at = now
    # Every other browser is logged out (one of them may be the reason for the
    # change), and this one gets a fresh session as well.
    sessions.end_all_for(db, user.id)
    token, row = sessions.create(db, user, now, lifetime, ip, request.headers.get("user-agent", ""))
    db.commit()
    _set_cookie(response, token, settings)
    logger.info("password changed", extra={"userId": user.id})
    return _session_out(user, row)
