"""The HTTP behaviour every endpoint shares: request log, request id, errors, metrics."""

import logging
from collections.abc import Callable

import pytest
from fastapi import APIRouter, FastAPI
from prometheus_client import REGISTRY

from feedback_insights.app import create_app
from feedback_insights.settings import Settings
from tests.conftest import make_client


@pytest.fixture
def app_with_test_routes(make_settings: Callable[..., Settings]) -> FastAPI:
    app = create_app(make_settings())

    @app.get("/api/items/{item_id}")
    async def get_item(item_id: int) -> dict[str, int]:
        return {"id": item_id}

    @app.get("/api/boom")
    async def boom() -> None:
        raise RuntimeError("database password is hunter2")

    return app


def _request_records(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [r for r in caplog.records if r.name == "http.request"]


def test_healthz(app_with_test_routes: FastAPI) -> None:
    with make_client(app_with_test_routes) as client:
        response = client.get("/healthz")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_request_log_has_the_contract_fields(
    app_with_test_routes: FastAPI, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    with make_client(app_with_test_routes, client=("10.0.0.5", 40000)) as client:
        client.get("/api/items/7", headers={"X-Forwarded-For": "203.0.113.10"})

    [record] = _request_records(caplog)
    fields = vars(record)
    assert fields["method"] == "GET"
    assert fields["path"] == "/api/items/7"
    assert fields["status"] == 200
    assert isinstance(fields["durationMs"], float)
    assert fields["ip"] == "203.0.113.10"
    assert fields["requestId"]


def test_probes_and_scrapes_are_not_logged(
    app_with_test_routes: FastAPI, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    with make_client(app_with_test_routes) as client:
        client.get("/healthz")
        client.get("/metrics")
    assert _request_records(caplog) == []


def test_valid_request_id_is_kept(app_with_test_routes: FastAPI) -> None:
    with make_client(app_with_test_routes) as client:
        response = client.get("/healthz", headers={"X-Request-ID": "abc-123"})
    assert response.headers["x-request-id"] == "abc-123"


def test_unsafe_request_id_is_replaced(app_with_test_routes: FastAPI) -> None:
    with make_client(app_with_test_routes) as client:
        response = client.get("/healthz", headers={"X-Request-ID": "x" * 200})
    assert response.headers["x-request-id"] != "x" * 200
    assert len(response.headers["x-request-id"]) == 32


def test_not_found_has_the_error_format(app_with_test_routes: FastAPI) -> None:
    with make_client(app_with_test_routes) as client:
        response = client.get("/api/nothing-here")
    assert response.status_code == 404
    error = response.json()["error"]
    assert error["code"] == "not_found"
    assert error["requestId"] == response.headers["x-request-id"]


def test_method_not_allowed_has_the_error_format(app_with_test_routes: FastAPI) -> None:
    with make_client(app_with_test_routes) as client:
        response = client.post("/healthz")
    assert response.status_code == 405
    assert response.json()["error"]["code"] == "method_not_allowed"


def test_validation_error_does_not_echo_the_input(app_with_test_routes: FastAPI) -> None:
    with make_client(app_with_test_routes) as client:
        response = client.get("/api/items/secret-text")
    assert response.status_code == 422
    body = response.json()
    assert body["error"]["code"] == "validation_error"
    assert body["error"]["details"][0]["loc"] == ["path", "item_id"]
    assert "secret-text" not in response.text


def test_unhandled_error_is_a_plain_500(
    app_with_test_routes: FastAPI, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    with make_client(app_with_test_routes) as client:
        response = client.get("/api/boom")

    assert response.status_code == 500
    error = response.json()["error"]
    assert error == {
        "code": "internal_error",
        "message": "Internal server error.",
        "requestId": response.headers["x-request-id"],
    }
    # The details stay in the log, never in the response.
    assert "hunter2" not in response.text
    assert any(r.name == "http.error" and r.exc_info for r in caplog.records)
    [record] = _request_records(caplog)
    assert vars(record)["status"] == 500


def _sample(name: str, labels: dict[str, str]) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


def test_metrics_use_the_route_template(app_with_test_routes: FastAPI) -> None:
    labels = {"method": "GET", "route": "/api/items/{item_id}", "status": "200"}
    unmatched = {"method": "GET", "route": "unmatched", "status": "404"}
    before, before_unmatched = (
        _sample("http_requests_total", labels),
        _sample("http_requests_total", unmatched),
    )

    with make_client(app_with_test_routes) as client:
        client.get("/api/items/1")
        client.get("/api/items/2")
        client.get("/api/random-path-123")
        body = client.get("/metrics").text

    assert _sample("http_requests_total", labels) == before + 2
    assert _sample("http_requests_total", unmatched) == before_unmatched + 1
    assert "/api/items/1" not in body
    assert "http_request_duration_seconds_bucket" in body


def test_metrics_use_the_template_of_an_included_router(
    make_settings: Callable[..., Settings],
) -> None:
    # The app's real routes come from routers included with a prefix (/api): their
    # template must include it. The routes above are added to the app directly,
    # which hid that every real route was labelled "unmatched" (live test H5).
    router = APIRouter(prefix="/api")

    @router.get("/things/{thing_id}")
    async def get_thing(thing_id: int) -> dict[str, int]:
        return {"id": thing_id}

    app = create_app(make_settings())
    app.include_router(router)
    labels = {"method": "GET", "route": "/api/things/{thing_id}", "status": "200"}
    health = {"method": "GET", "route": "/healthz", "status": "200"}
    before, before_health = (
        _sample("http_requests_total", labels),
        _sample("http_requests_total", health),
    )

    with make_client(app) as client:
        client.get("/api/things/7")
        client.get("/healthz")

    assert _sample("http_requests_total", labels) == before + 1
    assert _sample("http_requests_total", health) == before_health + 1
