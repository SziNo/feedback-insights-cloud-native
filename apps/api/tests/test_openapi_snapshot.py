"""The committed OpenAPI document must match the code: the frontend's types are
generated from it, so a stale file would let them drift from the real API."""

from feedback_insights import openapi_doc


def test_snapshot_matches_the_code() -> None:
    committed = openapi_doc.SNAPSHOT.read_text(encoding="utf-8")
    assert committed == openapi_doc.render(), (
        "apps/api/openapi.json is out of date: run "
        "`uv run python -m feedback_insights.openapi_doc`, then `npm run gen:api` "
        "in apps/frontend"
    )


def test_every_route_is_under_api_or_a_probe() -> None:
    # The frontend calls relative /api paths; CloudFront sends only /api/* to
    # the backend. Only the probes and /metrics live outside it.
    paths = set(openapi_doc.openapi_document()["paths"])
    outside = {p for p in paths if not p.startswith("/api/")}
    assert outside <= {"/healthz", "/readyz", "/metrics"}
