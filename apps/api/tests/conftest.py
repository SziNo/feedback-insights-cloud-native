"""Shared test fixtures.

Database tests run against a real MySQL, the same version as production (the
lesson of the helpdesk project: the tests that found real bugs used a real
database). Start one with:

    docker run -d --name feedback-insights-test-mysql -p 3307:3306 \\
      -e MYSQL_ROOT_PASSWORD=test-only-password -e MYSQL_DATABASE=feedback_test mysql:9.7
    export TEST_DATABASE_URL='mysql+pymysql://root:test-only-password@127.0.0.1:3307/feedback_test'
"""

import os
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

import pytest
from argon2 import PasswordHasher
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, make_url, text
from sqlalchemy.orm import Session

from feedback_insights import migrate
from feedback_insights.app import create_app
from feedback_insights.auth import passwords
from feedback_insights.auth.deps import get_now
from feedback_insights.db import create_db_engine
from feedback_insights.models import User
from feedback_insights.settings import Settings, WorkerSettings
from feedback_insights.vocabulary import Role

# The base environment of a valid configuration; tests override single values.
BASE_ENV = {
    "DB_HOST": "127.0.0.1",
    "DB_PORT": "3306",
    "DB_NAME": "feedback",
    "DB_USER": "app",
    "DB_PASSWORD": "not-a-real-password",
}


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: pytest.MonkeyPatch) -> None:
    # A developer's own DB_* variables must not leak into the tests.
    for name in list(os.environ):
        if name.startswith(
            (
                "DB_",
                "TRUSTED_PROXY_",
                "LOG_LEVEL",
                "PORT",
                "COOKIE_",
                "SESSION_",
                "IMPORT_",
                "AI_",
                "MASK_PII",
                "SQS_",
                "QUEUE_",
                "DISPATCH_",
                # Also the developer's AWS profile and keys: no test may reach
                # real AWS by accident.
                "AWS_",
            )
        ):
            monkeypatch.delenv(name)


# The queue settings the worker needs on top of BASE_ENV.
WORKER_ENV = {
    "SQS_QUEUE_URL": "http://127.0.0.1:9324/000000000000/feedback",
    "SQS_DLQ_URL": "http://127.0.0.1:9324/000000000000/feedback-dlq",
    "AWS_REGION": "eu-west-1",
}


@pytest.fixture
def make_settings(monkeypatch: pytest.MonkeyPatch) -> Callable[..., Settings]:
    def _make(**overrides: str) -> Settings:
        for key, value in {**BASE_ENV, **overrides}.items():
            monkeypatch.setenv(key, value)
        return Settings()  # type: ignore[call-arg]

    return _make


@pytest.fixture
def make_worker_settings(monkeypatch: pytest.MonkeyPatch) -> Callable[..., WorkerSettings]:
    def _make(**overrides: str) -> WorkerSettings:
        for key, value in {**BASE_ENV, **WORKER_ENV, **overrides}.items():
            monkeypatch.setenv(key, value)
        return WorkerSettings()  # type: ignore[call-arg]

    return _make


@pytest.fixture
def mysql_env() -> dict[str, str]:
    raw = os.environ.get("TEST_DATABASE_URL")
    if not raw:
        if os.environ.get("CI"):
            # In CI a missing database is an error, never a silent skip.
            pytest.fail("TEST_DATABASE_URL is not set in CI")
        pytest.skip("TEST_DATABASE_URL is not set (see tests/conftest.py)")
    url = make_url(raw)
    return {
        "DB_HOST": url.host or "127.0.0.1",
        "DB_PORT": str(url.port or 3306),
        "DB_NAME": url.database or "",
        "DB_USER": url.username or "",
        "DB_PASSWORD": url.password or "",
    }


@pytest.fixture
def sqs_endpoint(monkeypatch: pytest.MonkeyPatch) -> str:
    """A real ElasticMQ for the queue behaviour (visibility, redelivery, the
    dead-letter queue). Start one with:

        docker run -d --name feedback-insights-test-elasticmq -p 9325:9324 \\
          softwaremill/elasticmq-native:1.7.1
        export TEST_SQS_ENDPOINT=http://127.0.0.1:9325
    """
    endpoint = os.environ.get("TEST_SQS_ENDPOINT")
    if not endpoint:
        if os.environ.get("CI"):
            pytest.fail("TEST_SQS_ENDPOINT is not set in CI")
        pytest.skip("TEST_SQS_ENDPOINT is not set (see tests/conftest.py)")
    # botocore reads the endpoint itself, as in the image. ElasticMQ ignores the
    # signature, but boto3 signs every request, so it needs some credentials:
    # dummy ones, for the local queue only.
    monkeypatch.setenv("AWS_ENDPOINT_URL_SQS", endpoint)
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "local")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "local")
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    return endpoint


def make_client(app: FastAPI, **kwargs: Any) -> TestClient:
    # raise_server_exceptions=False: we want to see the 500 response the client
    # would get, not the exception itself.
    return TestClient(app, raise_server_exceptions=False, **kwargs)


@pytest.fixture
def app(make_settings: Callable[..., Settings]) -> FastAPI:
    return create_app(make_settings())


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with make_client(app) as test_client:
        yield test_client


@pytest.fixture
def mysql_engine(
    make_settings: Callable[..., Settings], mysql_env: dict[str, str]
) -> Iterator[Engine]:
    engine = create_db_engine(make_settings(**mysql_env))
    yield engine
    engine.dispose()


@pytest.fixture
def db(mysql_engine: Engine) -> Iterator[Engine]:
    """A database at the newest schema, with no data rows before and after the test
    (the topic list stays: the migration wrote it)."""
    migrate.upgrade(mysql_engine)
    _clear(mysql_engine)
    yield mysql_engine
    _clear(mysql_engine)


def _clear(engine: Engine) -> None:
    with engine.begin() as conn:
        # Sessions go with their users (ON DELETE CASCADE), links and corrections
        # with their items.
        for table in (
            "feedback",
            "import_job",
            "export_log",
            "reprocess_log",
            "weekly_digest",
            "app_user",
            "login_failure",
        ):
            conn.execute(text(f"DELETE FROM {table}"))  # noqa: S608  # fixed names


# --- login and sessions ------------------------------------------------------------

# Cheap argon2 parameters: the default (64 MiB, 3 passes) would make the hundreds
# of logins in the tests slow. test_passwords.py checks the defaults themselves.
CHEAP_HASHER = PasswordHasher(time_cost=1, memory_cost=8, parallelism=1)
PASSWORD = "correct-horse-battery"
START = datetime(2026, 12, 1, 9, 0)


@pytest.fixture(autouse=True)
def cheap_hasher() -> Iterator[None]:
    passwords.set_hasher(CHEAP_HASHER)
    yield
    passwords.set_hasher(PasswordHasher())


@dataclass
class Clock:
    """The app's clock in the tests: moved by hand over idle and lock times."""

    now: datetime = START

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def auth_app(
    db: Engine,
    make_settings: Callable[..., Settings],
    mysql_env: dict[str, str],
    clock: Clock,
) -> FastAPI:
    app = create_app(make_settings(**mysql_env, COOKIE_SECURE="true"))
    app.dependency_overrides[get_now] = lambda: clock.now
    return app


@pytest.fixture
def new_client(auth_app: FastAPI) -> Iterator[Callable[..., TestClient]]:
    """Each call gives a separate browser (its own cookies), over https so the
    Secure cookie is sent back as a real browser would."""
    opened: list[TestClient] = []

    def _new(ip: str = "203.0.113.10") -> TestClient:
        client = make_client(auth_app, base_url="https://testserver", client=(ip, 50000))
        client.__enter__()
        opened.append(client)
        return client

    yield _new
    for client in opened:
        client.__exit__(None, None, None)


def add_user(
    engine: Engine,
    username: str,
    role: Role = Role.ANALYST,
    password: str = PASSWORD,
    **fields: Any,
) -> int:
    with Session(engine) as session:
        user = User(
            username=username,
            password_hash=passwords.hash_password(password),
            role=role,
            password_changed_at=START,
            created_at=START,
            **fields,
        )
        session.add(user)
        session.commit()
        return user.id


def log_in(client: TestClient, username: str, password: str = PASSWORD) -> str:
    """Log in and return the CSRF token."""
    response = client.post("/api/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    token: str = response.json()["csrfToken"]
    return token
