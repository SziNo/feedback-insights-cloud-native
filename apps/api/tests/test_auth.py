"""Login, sessions and CSRF, against a real MySQL 9.7."""

import hashlib
import threading
from collections.abc import Callable
from typing import Any

import pytest
from argon2 import PasswordHasher
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session

from feedback_insights.auth import login, passwords
from feedback_insights.models import User, UserSession
from tests.conftest import PASSWORD, START, Clock, add_user, log_in

pytestmark = pytest.mark.mysql

NewClient = Callable[..., TestClient]


def _login(client: TestClient, username: str, password: str = PASSWORD) -> Any:
    return client.post("/api/auth/login", json={"username": username, "password": password})


def _error(response: Any) -> dict[str, Any]:
    error: dict[str, Any] = response.json()["error"]
    error.pop("requestId")
    return error


def _user(db: Engine, username: str) -> User:
    with Session(db) as session:
        return session.scalars(select(User).where(User.username == username)).one()


# --- login -----------------------------------------------------------------------


def test_login_sets_a_safe_cookie_and_returns_the_csrf_token(
    db: Engine, new_client: NewClient
) -> None:
    add_user(db, "anna")
    client = new_client()
    response = _login(client, "anna")
    assert response.status_code == 200
    body = response.json()
    assert body["user"]["username"] == "anna"
    assert body["user"]["role"] == "analyst"
    assert len(body["csrfToken"]) >= 40
    cookie = response.headers["set-cookie"]
    for flag in ("HttpOnly", "Secure", "SameSite=lax", "Path=/api"):
        assert flag in cookie


def test_only_the_hash_of_the_token_is_stored(db: Engine, new_client: NewClient) -> None:
    add_user(db, "anna")
    client = new_client()
    _login(client, "anna")
    token = client.cookies["fi_session"]
    with db.connect() as conn:
        ids = conn.execute(text("SELECT id FROM user_session")).scalars().all()
    assert ids == [hashlib.sha256(token.encode()).hexdigest()]
    assert token not in ids


def test_every_failure_looks_the_same(db: Engine, new_client: NewClient, clock: Clock) -> None:
    add_user(db, "anna")
    add_user(db, "disabled", is_active=False)
    add_user(db, "locked", locked_until=START.replace(hour=23))
    client = new_client()
    answers = [
        _login(client, "anna", "wrong-password-123"),
        _login(client, "nobody", PASSWORD),
        _login(client, "disabled", PASSWORD),
        _login(client, "locked", PASSWORD),
    ]
    assert {a.status_code for a in answers} == {401}
    assert all(_error(a) == _error(answers[0]) for a in answers)
    assert _error(answers[0])["code"] == "invalid_credentials"


def test_five_wrong_passwords_lock_the_account_for_15_minutes(
    db: Engine, new_client: NewClient, clock: Clock
) -> None:
    add_user(db, "anna")
    client = new_client()
    for _ in range(login.MAX_FAILURES):
        assert _login(client, "anna", "wrong-password-123").status_code == 401
    # Locked: even the right password is refused now.
    assert _login(client, "anna").status_code == 401
    clock.advance(minutes=14)
    assert _login(client, "anna").status_code == 401
    clock.advance(minutes=2)
    assert _login(client, "anna").status_code == 200
    user = _user(db, "anna")
    assert user.failed_logins == 0
    assert user.locked_until is None


def test_a_success_resets_the_counter(db: Engine, new_client: NewClient) -> None:
    add_user(db, "anna")
    client = new_client()
    for _ in range(login.MAX_FAILURES - 1):
        _login(client, "anna", "wrong-password-123")
    assert _login(client, "anna").status_code == 200
    for _ in range(login.MAX_FAILURES - 1):
        _login(client, "anna", "wrong-password-123")
    assert _login(client, "anna").status_code == 200


def test_parallel_failures_are_all_counted(db: Engine) -> None:
    # Several api copies may count failures for the same account at the same
    # moment; a read-add-write in Python would lose some of them.
    user_id = add_user(db, "anna")
    workers = 20
    barrier = threading.Barrier(workers)

    def fail(n: int) -> None:
        with Session(db) as session:
            barrier.wait()
            # A different IP per attempt (a spread-out guessing attack): with one
            # IP, the delete of that IP's old rows would queue the transactions
            # behind each other and hide a lost update.
            ip = f"198.51.100.{n}"
            login.record_failure(session, ip, START, user_id=user_id, max_failures=1000)
            session.commit()

    threads = [threading.Thread(target=fail, args=(n,)) for n in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert _user(db, "anna").failed_logins == workers


def test_one_ip_is_limited_after_20_failures(
    db: Engine, new_client: NewClient, clock: Clock
) -> None:
    add_user(db, "anna")
    attacker = new_client(ip="198.51.100.7")
    for n in range(login.IP_MAX_FAILURES):
        # Unknown usernames: no account lock, only the IP limit can stop this.
        assert _login(attacker, f"guess{n}").status_code == 401
    blocked = _login(attacker, "anna")
    assert blocked.status_code == 429
    assert _error(blocked)["code"] == "too_many_attempts"
    assert 0 < int(blocked.headers["retry-after"]) <= 15 * 60
    # Another address is not affected.
    assert _login(new_client(ip="203.0.113.20"), "anna").status_code == 200
    clock.advance(minutes=16)
    assert _login(attacker, "anna").status_code == 200


@pytest.mark.parametrize(
    ("content_type", "body"),
    [
        ("text/plain", '{"username": "anna", "password": "correct-horse-battery"}'),
        ("application/x-www-form-urlencoded", "username=anna&password=correct-horse-battery"),
        ("multipart/form-data; boundary=x", "--x--"),
    ],
)
def test_login_accepts_only_json(
    db: Engine, new_client: NewClient, content_type: str, body: str
) -> None:
    # A page on another site can send these without a CORS preflight (a plain
    # HTML form can); refusing them is what protects the login from CSRF.
    add_user(db, "anna")
    client = new_client()
    response = client.post("/api/auth/login", content=body, headers={"content-type": content_type})
    assert response.status_code == 415
    assert _error(response)["code"] == "unsupported_media_type"
    assert "fi_session" not in client.cookies


def test_an_old_hash_is_upgraded_at_login(db: Engine, new_client: NewClient) -> None:
    old = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1, salt_len=8)
    with Session(db) as session:
        session.add(
            User(
                username="anna",
                password_hash=old.hash(PASSWORD),
                role="analyst",
                password_changed_at=START,
            )
        )
        session.commit()
    assert passwords.needs_rehash(_user(db, "anna").password_hash)
    assert _login(new_client(), "anna").status_code == 200
    new_hash = _user(db, "anna").password_hash
    assert not passwords.needs_rehash(new_hash)
    assert passwords.verify_password(new_hash, PASSWORD)


def test_login_deletes_the_users_expired_sessions(
    db: Engine, new_client: NewClient, clock: Clock
) -> None:
    add_user(db, "anna")
    log_in(new_client(), "anna")
    clock.advance(hours=13)
    log_in(new_client(), "anna")
    with db.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM user_session")).scalar() == 1


# --- sessions -----------------------------------------------------------------------


def test_me_returns_the_user_and_the_same_csrf_token(db: Engine, new_client: NewClient) -> None:
    add_user(db, "anna")
    client = new_client()
    csrf = log_in(client, "anna")
    response = client.get("/api/auth/me")
    assert response.status_code == 200
    assert response.json()["csrfToken"] == csrf
    assert response.json()["user"]["lastLoginAt"].endswith("Z")


def test_without_a_session_it_is_401(new_client: NewClient) -> None:
    response = new_client().get("/api/auth/me")
    assert response.status_code == 401
    assert _error(response)["code"] == "not_authenticated"


def test_logout_ends_the_session_on_the_server(db: Engine, new_client: NewClient) -> None:
    add_user(db, "anna")
    client = new_client()
    csrf = log_in(client, "anna")
    # A copy of the cookie (stolen, or a second tab): it works before the logout...
    replay = new_client()
    replay.cookies.set("fi_session", client.cookies["fi_session"])
    assert replay.get("/api/auth/me").status_code == 200
    response = client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf})
    assert response.status_code == 204
    assert "fi_session" not in client.cookies
    # ...and not after it: the session ended on the server, not only in the browser.
    assert replay.get("/api/auth/me").status_code == 401
    with db.connect() as conn:
        assert conn.execute(text("SELECT COUNT(*) FROM user_session")).scalar() == 0


def test_idle_session_ends_after_two_hours(db: Engine, new_client: NewClient, clock: Clock) -> None:
    add_user(db, "anna")
    client = new_client()
    log_in(client, "anna")
    clock.advance(minutes=119)
    assert client.get("/api/auth/me").status_code == 200  # this request counts as activity
    clock.advance(minutes=119)
    assert client.get("/api/auth/me").status_code == 200
    clock.advance(minutes=121)
    assert client.get("/api/auth/me").status_code == 401


def test_session_ends_after_12_hours_even_when_active(
    db: Engine, new_client: NewClient, clock: Clock
) -> None:
    add_user(db, "anna")
    client = new_client()
    log_in(client, "anna")
    for _ in range(11):
        clock.advance(hours=1)
        assert client.get("/api/auth/me").status_code == 200
    clock.advance(hours=1)
    assert client.get("/api/auth/me").status_code == 401


def test_last_seen_is_written_at_most_once_a_minute(
    db: Engine, new_client: NewClient, clock: Clock
) -> None:
    add_user(db, "anna")
    client = new_client()
    log_in(client, "anna")

    def last_seen() -> Any:
        with Session(db) as session:
            return session.scalars(select(UserSession.last_seen_at)).one()

    clock.advance(seconds=30)
    client.get("/api/auth/me")
    assert last_seen() == START
    clock.advance(seconds=31)
    client.get("/api/auth/me")
    assert last_seen() == clock.now


# --- CSRF -----------------------------------------------------------------------------


def test_a_change_without_the_csrf_token_is_refused(db: Engine, new_client: NewClient) -> None:
    add_user(db, "anna")
    client = new_client()
    log_in(client, "anna")
    response = client.post("/api/auth/logout")
    assert response.status_code == 403
    assert _error(response)["code"] == "csrf_failed"
    assert client.get("/api/auth/me").status_code == 200  # still logged in


def test_another_sessions_csrf_token_is_refused(db: Engine, new_client: NewClient) -> None:
    add_user(db, "anna")
    add_user(db, "ben")
    anna, ben = new_client(), new_client()
    log_in(anna, "anna")
    ben_csrf = log_in(ben, "ben")
    response = anna.post("/api/auth/logout", headers={"X-CSRF-Token": ben_csrf})
    assert response.status_code == 403


# --- changing the password -----------------------------------------------------------


def test_password_change_ends_the_other_sessions(db: Engine, new_client: NewClient) -> None:
    add_user(db, "anna")
    laptop, phone = new_client(), new_client()
    csrf = log_in(laptop, "anna")
    log_in(phone, "anna")
    old_token = laptop.cookies["fi_session"]
    response = laptop.post(
        "/api/auth/password",
        json={"currentPassword": PASSWORD, "newPassword": "a-much-better-passphrase"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 200
    assert laptop.cookies["fi_session"] != old_token  # a fresh session here
    assert response.json()["csrfToken"] != csrf
    assert laptop.get("/api/auth/me").status_code == 200
    assert phone.get("/api/auth/me").status_code == 401
    assert _login(new_client(), "anna", PASSWORD).status_code == 401
    assert _login(new_client(), "anna", "a-much-better-passphrase").status_code == 200


def test_wrong_current_password_is_refused_and_counted(db: Engine, new_client: NewClient) -> None:
    add_user(db, "anna")
    client = new_client()
    csrf = log_in(client, "anna")
    response = client.post(
        "/api/auth/password",
        json={"currentPassword": "not-my-password", "newPassword": "a-much-better-passphrase"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 400
    assert _error(response)["code"] == "wrong_password"
    assert _user(db, "anna").failed_logins == 1


@pytest.mark.parametrize(
    ("new_password", "reason"),
    [
        ("short", "at least 12"),
        ("x" * 129, "at most 128"),
        ("ANNA", "at least 12"),
        (PASSWORD, "differ"),
    ],
)
def test_password_policy(db: Engine, new_client: NewClient, new_password: str, reason: str) -> None:
    add_user(db, "anna")
    client = new_client()
    csrf = log_in(client, "anna")
    response = client.post(
        "/api/auth/password",
        json={"currentPassword": PASSWORD, "newPassword": new_password},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 422
    if response.json()["error"]["code"] == "password_policy":
        assert reason in response.json()["error"]["message"]


def test_password_equal_to_the_username_is_refused(db: Engine, new_client: NewClient) -> None:
    add_user(db, "anna.longname")
    client = new_client()
    csrf = log_in(client, "anna.longname")
    response = client.post(
        "/api/auth/password",
        json={"currentPassword": PASSWORD, "newPassword": "Anna.Longname"},
        headers={"X-CSRF-Token": csrf},
    )
    assert response.status_code == 422
    assert "username" in response.json()["error"]["message"]
