"""Reprocessing against MySQL 9.7: the selection, the dry run and its estimate, the
recount, the cap, the lock, and the way back through the worker."""

import json
from collections.abc import Callable, Iterator
from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from feedback_insights.ai.bedrock import estimate_usage
from feedback_insights.ai.masking import mask_pii
from feedback_insights.ai.schema import ItemIn
from feedback_insights.app import create_app
from feedback_insights.auth.deps import get_now
from feedback_insights.feedback.corrections import NewTags, correct_tags
from feedback_insights.feedback.reprocess import LOCK_NAME
from feedback_insights.settings import Settings
from feedback_insights.vocabulary import Channel, Role, Sentiment, TopicCode, Urgency
from feedback_insights.worker.dispatch import dispatch
from feedback_insights.worker.process import process_batch
from tests.conftest import Clock, add_user, log_in, make_client
from tests.memory_queue import RecordingQueue
from tests.worker_support import NOW, CountingProvider, add_item, row, statuses, topics

pytestmark = pytest.mark.mysql

NewClient = Callable[..., TestClient]
Admin = tuple[TestClient, dict[str, str]]


def logged_in(new_client: NewClient, db: Engine, role: Role = Role.ADMIN) -> Admin:
    add_user(db, role.value, role=role)
    client = new_client()
    return client, {"X-CSRF-Token": log_in(client, role.value)}


@pytest.fixture
def admin(db: Engine, new_client: NewClient) -> Admin:
    return logged_in(new_client, db)


def tag(db: Engine, item_id: int, prompt_version: str = "fake-1") -> None:
    with db.begin() as conn:
        conn.execute(
            text(
                "UPDATE feedback SET sentiment = 'negative', urgency = 'medium',"
                " model_id = 'fake', prompt_version = :pv WHERE id = :id"
            ),
            {"id": item_id, "pv": prompt_version},
        )


def mixed_items(db: Engine) -> dict[str, int]:
    """One item of every kind a selection must tell apart."""
    items = {
        "done": add_item(db, status="done"),
        "done_old": add_item(db, status="done"),
        "failed": add_item(db, status="failed"),
        "reviewed": add_item(db, status="done", human_reviewed=True),
        "reviewed_failed": add_item(db, status="failed", human_reviewed=True),
        "queued": add_item(db, status="queued", changed=NOW),
        "processing": add_item(db, status="processing", changed=NOW),
        "new": add_item(db, status="new"),
    }
    for name in ("done", "reviewed", "queued", "processing"):
        tag(db, items[name])
    tag(db, items["done_old"], "fake-0")
    with db.begin() as conn:
        conn.execute(
            text("UPDATE feedback SET last_error = 'gave up' WHERE id = :id"),
            {"id": items["failed"]},
        )
    return items


def post(client: Admin, **body: Any) -> Any:
    test_client, headers = client
    return test_client.post("/api/reprocess", json=body, headers=headers)


def log_rows(db: Engine) -> list[tuple[Any, ...]]:
    with db.connect() as conn:
        return [
            (count, cost, json.loads(filters))
            for count, cost, filters in conn.execute(
                text("SELECT item_count, estimated_cost_usd, filters FROM reprocess_log")
            )
        ]


# --- access -------------------------------------------------------------------------


def test_reprocessing_needs_the_admin_role(db: Engine, new_client: NewClient) -> None:
    analyst = logged_in(new_client, db, Role.ANALYST)
    response = post(analyst, confirm=True)
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"
    assert new_client().post("/api/reprocess", json={}).status_code == 401


def test_reprocessing_needs_the_csrf_token(admin: Admin, db: Engine) -> None:
    item = add_item(db, status="done")
    client, _ = admin
    assert client.post("/api/reprocess", json={"confirm": True}).status_code == 403
    assert statuses(db, [item]) == ["done"]


@pytest.mark.parametrize(
    "body",
    [
        {"humanReviewed": True},  # reviewed items can never be asked for
        {"confirm": "yes please"},
        {"topics": ["shipping"]},
        {"q": "a"},  # no searchable word
    ],
)
def test_a_bad_body_is_refused(admin: Admin, db: Engine, body: dict[str, Any]) -> None:
    item = add_item(db, status="done")
    assert post(admin, **{"confirm": True, **body}).status_code == 422
    assert statuses(db, [item]) == ["done"]


# --- the selection and the dry run --------------------------------------------------


def test_the_dry_run_counts_only_done_and_failed_unreviewed_items(admin: Admin, db: Engine) -> None:
    items = mixed_items(db)
    before = {name: dict(row(db, i)) for name, i in items.items()}

    response = post(admin)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["confirmed"] is False
    assert body["count"] == 3  # done, done_old, failed
    assert body["maxItems"] == 5000
    # The estimate covers exactly the items counted.
    assert body["estimate"] == {
        "items": 3,
        "calls": 1,
        "inputTokens": 0,
        "outputTokens": 0,
        "costUsd": 0.0,
        "modelId": "fake",
    }
    # Nothing changed, not even a timestamp, and nothing was logged.
    assert {name: dict(row(db, i)) for name, i in items.items()} == before
    assert log_rows(db) == []


def test_the_confirmed_run_puts_back_exactly_what_the_dry_run_counted(
    admin: Admin, db: Engine
) -> None:
    items = mixed_items(db)
    untouched = ("reviewed", "reviewed_failed", "queued", "processing", "new")
    before = {name: dict(row(db, items[name])) for name in untouched}

    dry = post(admin).json()
    response = post(admin, confirm=True)

    assert response.status_code == 200, response.text
    assert response.json()["count"] == dry["count"] == 3
    assert response.json()["estimate"] == dry["estimate"]
    assert statuses(db, [items["done"], items["done_old"], items["failed"]]) == ["new"] * 3
    back = row(db, items["failed"])
    assert (back["last_error"], back["status_changed_at"]) == (None, NOW.replace(day=1, hour=9))
    # The old tags stay visible until the worker writes new ones.
    assert row(db, items["done"])["sentiment"] == "negative"
    # Reviewed and in-flight items: not a single column changed.
    assert {name: dict(row(db, items[name])) for name in untouched} == before
    assert log_rows(db) == [(3, Decimal("0"), {})]


def test_a_filter_by_prompt_version_takes_only_that_version(admin: Admin, db: Engine) -> None:
    items = mixed_items(db)
    response = post(admin, promptVersions=["fake-0"], confirm=True)
    assert response.json()["count"] == 1
    assert statuses(db, [items["done_old"], items["done"]]) == ["new", "done"]
    assert log_rows(db)[0][2] == {"promptVersions": ["fake-0"]}


def test_a_filter_by_status_cannot_widen_the_selection(admin: Admin, db: Engine) -> None:
    items = mixed_items(db)
    assert post(admin, statuses=["queued", "new"]).json()["count"] == 0
    assert post(admin, statuses=["failed"], confirm=True).json()["count"] == 1
    assert statuses(db, [items["failed"]]) == ["new"]


def test_the_search_selects_through_the_fulltext_index(admin: Admin, db: Engine) -> None:
    battery = add_item(db, "The battery swells after the update.", status="done")
    other = add_item(db, "The parcel was late.", status="done")
    assert post(admin, q="battery", confirm=True).json()["count"] == 1
    assert statuses(db, [battery, other]) == ["new", "done"]


def test_the_confirmed_run_counts_again(admin: Admin, db: Engine) -> None:
    # Between the dry run and the confirmation a person corrects one item and
    # another is picked up: the answer is what really went back.
    items = mixed_items(db)
    user = add_user(db, "anna")
    assert post(admin).json()["count"] == 3

    correct_tags(
        db,
        items["done"],
        NewTags(Sentiment.POSITIVE, Urgency.LOW, frozenset({TopicCode.PRICE})),
        user_id=user,
        now=NOW,
    )
    with db.begin() as conn:
        conn.execute(
            text("UPDATE feedback SET status = 'processing' WHERE id = :id"),
            {"id": items["failed"]},
        )

    response = post(admin, confirm=True)

    assert response.json()["count"] == 1
    assert response.json()["estimate"]["items"] == 1
    assert statuses(db, [items["done"], items["failed"], items["done_old"]]) == [
        "done",
        "processing",
        "new",
    ]
    assert log_rows(db)[0][0] == 1


# --- the cap and the lock -----------------------------------------------------------


@pytest.fixture
def capped_admin(
    db: Engine,
    make_settings: Callable[..., Settings],
    mysql_env: dict[str, str],
    clock: Clock,
) -> Iterator[Admin]:
    app = create_app(make_settings(**mysql_env, REPROCESS_MAX_ITEMS="2"))
    app.dependency_overrides[get_now] = lambda: clock.now
    with make_client(app, base_url="https://testserver") as client:
        add_user(db, "admin", role=Role.ADMIN)
        yield client, {"X-CSRF-Token": log_in(client, "admin")}


def test_over_the_cap_the_dry_run_has_no_estimate_and_the_run_is_refused(
    capped_admin: Admin, db: Engine
) -> None:
    items = mixed_items(db)

    dry = post(capped_admin).json()
    assert (dry["count"], dry["maxItems"], dry["estimate"]) == (3, 2, None)

    response = post(capped_admin, confirm=True)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "too_many_items"
    assert statuses(db, [items["done"], items["done_old"], items["failed"]]) == [
        "done",
        "done",
        "failed",
    ]
    assert log_rows(db) == []

    # A narrower filter fits.
    assert post(capped_admin, promptVersions=["fake-1"], confirm=True).json()["count"] == 1


def test_only_one_reprocessing_runs_at_a_time(admin: Admin, db: Engine) -> None:
    item = add_item(db, status="done")
    with db.connect() as holder:
        holder.execute(text("SELECT GET_LOCK(:name, 0)"), {"name": LOCK_NAME})
        try:
            busy = post(admin, confirm=True)
            # The dry run changes nothing, so it needs no lock.
            dry = post(admin)
        finally:
            holder.execute(text("SELECT RELEASE_LOCK(:name)"), {"name": LOCK_NAME})

    assert busy.status_code == 409
    assert busy.json()["error"]["code"] == "reprocess_busy"
    assert dry.json()["count"] == 1
    assert statuses(db, [item]) == ["done"]
    # Released after a run: the next one gets the lock.
    assert post(admin, confirm=True).json()["count"] == 1


# --- the estimate with bedrock ------------------------------------------------------


@pytest.fixture
def bedrock_app(
    db: Engine, make_settings: Callable[..., Settings], mysql_env: dict[str, str]
) -> FastAPI:
    # The api only estimates; it never calls Bedrock (no credentials are set).
    return create_app(make_settings(**mysql_env, AI_PROVIDER="bedrock", AWS_REGION="eu-west-1"))


def test_with_bedrock_the_estimate_is_the_evals_for_the_masked_texts(
    bedrock_app: FastAPI, db: Engine
) -> None:
    texts = ["Call me on +36 30 123 4567, the parcel is late.", "Write to a@example.com."]
    ids = [add_item(db, t, status="done") for t in texts]
    with make_client(bedrock_app, base_url="https://testserver") as client:
        add_user(db, "admin", role=Role.ADMIN)
        headers = {"X-CSRF-Token": log_in(client, "admin")}
        estimate = client.post("/api/reprocess", json={}, headers=headers).json()["estimate"]

    expected = estimate_usage(
        [
            ItemIn(id=str(i), text=mask_pii(t), channel=Channel.EMAIL)
            for i, t in zip(ids, texts, strict=True)
        ],
        10,
        "eu.amazon.nova-lite-v1:0",
    )
    assert estimate["modelId"] == "eu.amazon.nova-lite-v1:0"
    assert (estimate["calls"], estimate["inputTokens"], estimate["outputTokens"]) == (
        expected.calls,
        expected.input_tokens,
        expected.output_tokens,
    )
    assert estimate["costUsd"] > 0


# --- the way back -------------------------------------------------------------------


def test_reprocessed_items_go_through_the_worker_and_reviewed_ones_stay(
    admin: Admin, db: Engine
) -> None:
    items = mixed_items(db)
    post(admin, confirm=True)

    queue = RecordingQueue()
    dispatch(db, queue, now=NOW, stale_minutes=30)
    sent = queue.sent_ids()
    assert sorted(sent) == sorted([items["done"], items["done_old"], items["failed"], items["new"]])

    outcome = process_batch(
        db,
        queue,
        CountingProvider(),
        queue.deliver(*sent),
        received_at=NOW,
        clock=lambda: NOW,
        visibility_seconds=120,
        batch_size=10,
        mask=True,
    )
    assert outcome.done == 4
    assert row(db, items["done_old"])["prompt_version"] == "fake-1"
    assert row(db, items["failed"])["last_error"] is None
    reviewed = row(db, items["reviewed"])
    assert (reviewed["status"], reviewed["sentiment"]) == ("done", "negative")
    assert topics(db, items["reviewed"]) == set()


# --- what an admin can choose from --------------------------------------------------


def test_the_list_filters_by_model_and_prompt_version(admin: Admin, db: Engine) -> None:
    items = mixed_items(db)
    client, _ = admin
    found = client.get("/api/feedback", params={"promptVersion": "fake-0"}).json()["items"]
    assert [i["id"] for i in found] == [items["done_old"]]
    both = client.get(
        "/api/feedback", params={"modelId": "fake", "promptVersion": ["fake-0", "fake-1"]}
    ).json()["total"]
    assert both == 5
    too_long = client.get("/api/feedback", params={"promptVersion": "x" * 33})
    assert too_long.status_code == 422


def test_tag_versions_count_items_and_what_a_reprocessing_would_take(
    admin: Admin, db: Engine
) -> None:
    mixed_items(db)
    client, _ = admin
    assert client.get("/api/tag-versions").json() == [
        {"modelId": "fake", "promptVersion": "fake-0", "items": 1, "reprocessable": 1},
        # done, reviewed, queued, processing: only "done" would be taken.
        {"modelId": "fake", "promptVersion": "fake-1", "items": 4, "reprocessable": 1},
    ]


def test_tag_versions_are_open_to_analysts(new_client: NewClient, db: Engine) -> None:
    # The dashboard's "Tagged by" line reads them for every user, not only for
    # the admin's reprocessing page.
    mixed_items(db)
    client, _ = logged_in(new_client, db, Role.ANALYST)
    response = client.get("/api/tag-versions")
    assert response.status_code == 200, response.text
    assert [v["promptVersion"] for v in response.json()] == ["fake-0", "fake-1"]
