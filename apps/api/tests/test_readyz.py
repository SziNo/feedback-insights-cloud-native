"""/readyz against a real MySQL 9.7, and against a database that does not answer."""

import socket
from collections.abc import Callable

import pytest

from feedback_insights.app import create_app
from feedback_insights.settings import Settings
from tests.conftest import make_client


@pytest.mark.mysql
def test_ready_when_the_database_answers(
    make_settings: Callable[..., Settings], mysql_env: dict[str, str]
) -> None:
    # This also proves the driver can log in to MySQL 9.x, which only offers
    # caching_sha2_password (it needs the cryptography package).
    with make_client(create_app(make_settings(**mysql_env))) as client:
        response = client.get("/readyz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


def test_not_ready_when_the_database_is_down(make_settings: Callable[..., Settings]) -> None:
    settings = make_settings(DB_HOST="127.0.0.1", DB_PORT=str(_free_port()))
    with make_client(create_app(settings)) as client:
        response = client.get("/readyz")
        # The process itself is still alive: a database outage must not make
        # Kubernetes restart the pods.
        alive = client.get("/healthz")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
    assert alive.status_code == 200


@pytest.mark.mysql
def test_wrong_password_is_not_ready_and_not_leaked(
    make_settings: Callable[..., Settings], mysql_env: dict[str, str]
) -> None:
    env = {**mysql_env, "DB_PASSWORD": "wrong-password"}
    with make_client(create_app(make_settings(**env))) as client:
        response = client.get("/readyz")
    assert response.status_code == 503
    assert "wrong-password" not in response.text
