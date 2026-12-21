"""User management, admins only. There is no public sign-up and no e-mail: an
admin creates a user with a temporary password and tells it to them; the user
must replace it at the first login."""

import logging

from fastapi import APIRouter, Response
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from feedback_insights.api_models import ApiModel
from feedback_insights.auth import passwords, sessions
from feedback_insights.auth.deps import Admin, Db, Now
from feedback_insights.errors import ApiError
from feedback_insights.models import User
from feedback_insights.routes.auth import UserOut
from feedback_insights.vocabulary import Role

router = APIRouter(prefix="/users", tags=["users"])
# Every change an admin makes to an account is written here, with who did it.
audit = logging.getLogger("audit")

USERNAME_PATTERN = r"^[A-Za-z0-9._-]{3,64}$"


class UserCreateIn(ApiModel):
    username: str = Field(pattern=USERNAME_PATTERN)
    role: Role
    temporary_password: str = Field(min_length=1, max_length=passwords.MAX_LENGTH)


class UserUpdateIn(ApiModel):
    role: Role | None = None
    is_active: bool | None = None


class PasswordResetIn(ApiModel):
    temporary_password: str = Field(min_length=1, max_length=passwords.MAX_LENGTH)


def _check_policy(password: str, username: str) -> None:
    problem = passwords.policy_problem(password, username)
    if problem is not None:
        raise ApiError(422, "password_policy", problem)


def _lock_actor_and_target(db: Session, admin: User, user_id: int) -> User:
    """Lock the acting admin's row and the target's row, in id order, and check
    under the lock that the actor is still an active admin.

    Without this, two admins demoting each other at the same moment would both
    pass their checks and leave no admin at all. With it, the second one waits,
    then finds it is no admin any more. One statement, rows locked in primary-key
    order: two such requests cannot deadlock.
    """
    rows = db.scalars(
        select(User)
        .where(User.id.in_([admin.id, user_id]))
        .order_by(User.id)
        .with_for_update()
        # Read the rows again under the lock, not from the session's cache.
        .execution_options(populate_existing=True)
    ).all()
    by_id = {row.id: row for row in rows}
    actor = by_id.get(admin.id)
    if actor is None or actor.role is not Role.ADMIN or not actor.is_active:
        raise ApiError(403, "forbidden", "This needs the admin role.")
    target = by_id.get(user_id)
    if target is None:
        raise ApiError(404, "not_found", "No such user.")
    return target


@router.get("")
def list_users(admin: Admin, db: Db) -> list[UserOut]:
    users = db.scalars(select(User).order_by(User.username)).all()
    return [UserOut.model_validate(u) for u in users]


@router.post("", status_code=201)
def create_user(body: UserCreateIn, admin: Admin, db: Db, now: Now) -> UserOut:
    _check_policy(body.temporary_password, body.username)
    user = User(
        username=body.username,
        password_hash=passwords.hash_password(body.temporary_password),
        role=body.role,
        must_change_password=True,
        password_changed_at=now,
        created_at=now,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        # The unique index decides, not a check before the insert: two admins
        # creating the same name at once cannot both succeed.
        raise ApiError(409, "conflict", "This username is taken.") from None
    audit.info("user created", extra={"actorId": admin.id, "targetId": user.id, "role": user.role})
    return UserOut.model_validate(user)


@router.patch("/{user_id}")
def update_user(user_id: int, body: UserUpdateIn, admin: Admin, db: Db) -> UserOut:
    user = _lock_actor_and_target(db, admin, user_id)
    # Nobody may remove their own admin role or disable themselves. Together with
    # the lock above this also keeps the last admin: only an admin can demote
    # someone, and never themselves.
    if user.id == admin.id and (body.role is Role.ANALYST or body.is_active is False):
        raise ApiError(
            409, "conflict", "You cannot remove your own admin role or disable yourself."
        )
    if body.role is not None:
        user.role = body.role
    if body.is_active is not None:
        user.is_active = body.is_active
        if not body.is_active:
            # Logged out at once, not at the session's end.
            sessions.end_all_for(db, user.id)
    db.commit()
    audit.info(
        "user updated",
        extra={
            "actorId": admin.id,
            "targetId": user.id,
            "role": user.role,
            "isActive": user.is_active,
        },
    )
    return UserOut.model_validate(user)


@router.post("/{user_id}/password", status_code=204)
def reset_password(user_id: int, body: PasswordResetIn, admin: Admin, db: Db, now: Now) -> Response:
    user = _lock_actor_and_target(db, admin, user_id)
    _check_policy(body.temporary_password, user.username)
    user.password_hash = passwords.hash_password(body.temporary_password)
    user.must_change_password = True
    user.password_changed_at = now
    # A reset also lifts a lock: it is how an admin helps a locked-out user.
    user.failed_logins = 0
    user.locked_until = None
    sessions.end_all_for(db, user.id)
    db.commit()
    audit.info("password reset", extra={"actorId": admin.id, "targetId": user.id})
    return Response(status_code=204)
