"""`create-admin` and `cleanup`, against MySQL 9.7."""

import io
from collections.abc import Callable
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from feedback_insights import admin_cli
from feedback_insights.cli import main
from feedback_insights.db import utc_now
from feedback_insights.models import LoginFailure, User, UserSession
from feedback_insights.settings import Settings
from feedback_insights.vocabulary import Role
from tests.conftest import add_user

pytestmark = pytest.mark.mysql

SECRET = "first-admin-passphrase"


def test_create_admin_from_stdin(
    db: Engine,
    make_settings: Callable[..., Settings],
    mysql_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    make_settings(**mysql_env)
    monkeypatch.setattr("sys.stdin", io.StringIO(SECRET + "\n"))
    main(["create-admin", "--username", "boss", "--password-stdin"])
    with Session(db) as session:
        user = session.scalars(select(User).where(User.username == "boss")).one()
    assert user.role is Role.ADMIN
    assert user.is_active
    assert not user.must_change_password
    output = capsys.readouterr()
    assert SECRET not in output.out + output.err


def test_the_new_admin_can_log_in(db: Engine, new_client: Callable[..., TestClient]) -> None:
    admin_cli.create_admin(db, "boss", SECRET)
    response = new_client().post("/api/auth/login", json={"username": "boss", "password": SECRET})
    assert response.status_code == 200
    assert response.json()["user"]["role"] == "admin"


def test_an_existing_username_is_refused_not_overwritten(
    db: Engine,
    make_settings: Callable[..., Settings],
    mysql_env: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    add_user(db, "boss", role=Role.ADMIN)
    with Session(db) as session:
        before = session.scalars(select(User.password_hash)).one()
    make_settings(**mysql_env)
    monkeypatch.setattr("sys.stdin", io.StringIO(SECRET + "\n"))
    with pytest.raises(SystemExit) as exc:
        main(["create-admin", "--username", "boss", "--password-stdin"])
    assert exc.value.code == 1
    with Session(db) as session:
        assert session.scalars(select(User.password_hash)).one() == before


@pytest.mark.parametrize(
    ("username", "password"), [("boss", "short"), ("b", SECRET), ("has space", SECRET)]
)
def test_bad_input_is_refused(db: Engine, username: str, password: str) -> None:
    with pytest.raises(admin_cli.AdminError):
        admin_cli.create_admin(db, username, password)


def test_cleanup_deletes_only_what_is_expired(
    db: Engine, make_settings: Callable[..., Settings], mysql_env: dict[str, str]
) -> None:
    user_id = add_user(db, "anna")
    now = utc_now()
    hour = timedelta(hours=1)

    def session_row(sid: str, created_hours_ago: int, seen_hours_ago: int) -> UserSession:
        created = now - created_hours_ago * hour
        return UserSession(
            id=sid.ljust(64, "0"),
            user_id=user_id,
            csrf_token="x",
            created_at=created,
            last_seen_at=now - seen_hours_ago * hour,
            expires_at=created + 12 * hour,
            ip="203.0.113.10",
            user_agent="test",
        )

    with Session(db) as session:
        session.add_all(
            [
                session_row("live", 1, 0),
                session_row("idle", 4, 3),  # idle for more than 2 hours
                session_row("old", 13, 0),  # past the absolute 12 hours
                LoginFailure(ip="203.0.113.10", created_at=now - 2 * hour),
                LoginFailure(ip="203.0.113.10", created_at=now),
            ]
        )
        session.commit()
    deleted = admin_cli.cleanup(db, make_settings(**mysql_env))
    assert deleted == {"sessions": 2, "loginFailures": 1}
    with db.connect() as conn:
        assert conn.execute(text("SELECT id FROM user_session")).scalars().all() == [
            "live".ljust(64, "0")
        ]


def test_cleanup_command_runs(
    db: Engine, make_settings: Callable[..., Settings], mysql_env: dict[str, str]
) -> None:
    make_settings(**mysql_env)
    main(["cleanup"])
