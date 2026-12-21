"""User management (admins only) and the temporary-password flow, against MySQL 9.7."""

import threading
from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from feedback_insights.models import User
from feedback_insights.vocabulary import Role
from tests.conftest import PASSWORD, add_user, log_in

pytestmark = pytest.mark.mysql

NewClient = Callable[..., TestClient]
TEMPORARY = "temporary-pass-0042"


class Browser:
    """A logged-in client that sends its CSRF token on every change."""

    def __init__(self, client: TestClient, username: str, password: str = PASSWORD) -> None:
        self.client = client
        self.csrf = log_in(client, username, password)

    def get(self, path: str) -> Any:
        return self.client.get(path)

    def send(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        return self.client.request(method, path, json=body, headers={"X-CSRF-Token": self.csrf})


@pytest.fixture
def admin(db: Engine, new_client: NewClient) -> Browser:
    add_user(db, "boss", role=Role.ADMIN)
    return Browser(new_client(), "boss")


def _code(response: Any) -> str:
    code: str = response.json()["error"]["code"]
    return code


def test_admin_creates_a_user_who_must_change_the_password(
    admin: Browser, new_client: NewClient
) -> None:
    created = admin.send(
        "POST",
        "/api/users",
        {"username": "anna", "role": "analyst", "temporaryPassword": TEMPORARY},
    )
    assert created.status_code == 201
    assert created.json()["mustChangePassword"] is True

    anna = Browser(new_client(), "anna", TEMPORARY)
    # Until the temporary password is replaced, only me, logout and password work.
    assert anna.get("/api/auth/me").status_code == 200
    blocked = anna.get("/api/users")
    assert blocked.status_code == 403
    assert _code(blocked) == "password_change_required"
    changed = anna.send(
        "POST",
        "/api/auth/password",
        {"currentPassword": TEMPORARY, "newPassword": "annas-own-passphrase"},
    )
    assert changed.status_code == 200
    assert changed.json()["user"]["mustChangePassword"] is False
    # Now a normal analyst: the admin pages are closed for the role, not the password.
    anna.csrf = changed.json()["csrfToken"]
    assert _code(anna.get("/api/users")) == "forbidden"


def test_admin_with_a_temporary_password_is_held_back_too(
    db: Engine, new_client: NewClient
) -> None:
    add_user(db, "newboss", role=Role.ADMIN, must_change_password=True)
    response = Browser(new_client(), "newboss").get("/api/users")
    assert _code(response) == "password_change_required"


def test_list_users(admin: Browser, db: Engine) -> None:
    add_user(db, "anna")
    response = admin.get("/api/users")
    assert response.status_code == 200
    users = response.json()
    assert [u["username"] for u in users] == ["anna", "boss"]
    assert "passwordHash" not in users[0]
    assert set(users[0]) == {
        "id",
        "username",
        "role",
        "isActive",
        "mustChangePassword",
        "lastLoginAt",
        "lockedUntil",
        "createdAt",
    }


def test_analyst_cannot_use_any_admin_route(db: Engine, new_client: NewClient) -> None:
    add_user(db, "anna")
    other = add_user(db, "ben")
    anna = Browser(new_client(), "anna")
    answers = [
        anna.get("/api/users"),
        anna.send(
            "POST",
            "/api/users",
            {"username": "x1x", "role": "admin", "temporaryPassword": TEMPORARY},
        ),
        anna.send("PATCH", f"/api/users/{other}", {"role": "admin"}),
        anna.send("POST", f"/api/users/{other}/password", {"temporaryPassword": TEMPORARY}),
    ]
    assert [a.status_code for a in answers] == [403] * 4
    assert {_code(a) for a in answers} == {"forbidden"}


def test_without_login_admin_routes_are_401(new_client: NewClient) -> None:
    assert new_client().get("/api/users").status_code == 401


def test_duplicate_username_is_a_conflict(admin: Browser, db: Engine) -> None:
    add_user(db, "anna")
    response = admin.send(
        "POST",
        "/api/users",
        {"username": "ANNA", "role": "analyst", "temporaryPassword": TEMPORARY},
    )
    # The collation is case-insensitive: "ANNA" is the same name as "anna".
    assert response.status_code == 409


@pytest.mark.parametrize(
    "body",
    [
        {"username": "a", "role": "analyst", "temporaryPassword": TEMPORARY},
        {"username": "has space", "role": "analyst", "temporaryPassword": TEMPORARY},
        {"username": "anna", "role": "owner", "temporaryPassword": TEMPORARY},
        {"username": "anna", "role": "analyst", "temporaryPassword": "short"},
        {"username": "anna", "role": "analyst", "temporaryPassword": TEMPORARY, "isAdmin": True},
    ],
)
def test_invalid_new_user_is_refused(admin: Browser, body: dict[str, Any]) -> None:
    assert admin.send("POST", "/api/users", body).status_code == 422


def test_disabling_a_user_ends_their_session_at_once(
    admin: Browser, db: Engine, new_client: NewClient
) -> None:
    anna_id = add_user(db, "anna")
    anna = Browser(new_client(), "anna")
    assert anna.get("/api/auth/me").status_code == 200
    response = admin.send("PATCH", f"/api/users/{anna_id}", {"isActive": False})
    assert response.status_code == 200
    assert response.json()["isActive"] is False
    assert anna.get("/api/auth/me").status_code == 401
    with db.connect() as conn:
        count = conn.execute(
            text("SELECT COUNT(*) FROM user_session WHERE user_id = :id"), {"id": anna_id}
        ).scalar()
    assert count == 0


def test_role_change_applies_to_the_open_session(
    admin: Browser, db: Engine, new_client: NewClient
) -> None:
    anna_id = add_user(db, "anna")
    anna = Browser(new_client(), "anna")
    assert anna.get("/api/users").status_code == 403
    admin.send("PATCH", f"/api/users/{anna_id}", {"role": "admin"})
    # Checked on every request, so no new login is needed.
    assert anna.get("/api/users").status_code == 200


@pytest.mark.parametrize("change", [{"role": "analyst"}, {"isActive": False}])
def test_admin_cannot_demote_or_disable_themselves(
    admin: Browser, db: Engine, change: dict[str, Any]
) -> None:
    with Session(db) as session:
        boss_id = session.scalars(select(User.id).where(User.username == "boss")).one()
    response = admin.send("PATCH", f"/api/users/{boss_id}", change)
    assert response.status_code == 409


def test_two_admins_demoting_each_other_leave_one_admin(db: Engine, new_client: NewClient) -> None:
    # The race the row locks are for: without them both requests would pass
    # their checks and no admin would be left.
    a_id = add_user(db, "admin-a", role=Role.ADMIN)
    b_id = add_user(db, "admin-b", role=Role.ADMIN)
    a, b = Browser(new_client(), "admin-a"), Browser(new_client(), "admin-b")
    barrier = threading.Barrier(2)
    results: dict[str, int] = {}

    def demote(name: str, browser: Browser, target: int) -> None:
        barrier.wait()
        results[name] = browser.send(
            "PATCH", f"/api/users/{target}", {"role": "analyst"}
        ).status_code

    threads = [
        threading.Thread(target=demote, args=("a", a, b_id)),
        threading.Thread(target=demote, args=("b", b, a_id)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results.values()) == [200, 403]
    with Session(db) as session:
        admins = session.scalars(select(User.username).where(User.role == Role.ADMIN)).all()
    assert len(admins) == 1


def test_password_reset_unlocks_ends_sessions_and_requires_a_change(
    admin: Browser, db: Engine, new_client: NewClient
) -> None:
    anna_id = add_user(db, "anna")
    anna = Browser(new_client(), "anna")
    with db.begin() as conn:
        conn.execute(
            text(
                "UPDATE app_user SET failed_logins = 3, locked_until = '2030-01-01' WHERE id = :id"
            ),
            {"id": anna_id},
        )
    response = admin.send(
        "POST", f"/api/users/{anna_id}/password", {"temporaryPassword": TEMPORARY}
    )
    assert response.status_code == 204
    assert anna.get("/api/auth/me").status_code == 401
    again = Browser(new_client(), "anna", TEMPORARY)
    assert again.get("/api/auth/me").json()["user"]["mustChangePassword"] is True


def test_unknown_user_is_404(admin: Browser) -> None:
    assert admin.send("PATCH", "/api/users/999999", {"role": "admin"}).status_code == 404
