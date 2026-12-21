import json
from collections.abc import Callable
from ipaddress import ip_network
from pathlib import Path

import pytest
from pydantic import ValidationError

from feedback_insights.cli import load_settings
from feedback_insights.settings import AiSettings, Settings, WorkerSettings


def test_valid_environment_gives_defaults(make_settings: Callable[..., Settings]) -> None:
    settings = make_settings()
    assert settings.port == 8080
    assert settings.db_tls is False
    assert ip_network("10.0.0.0/8") in settings.trusted_proxy_cidrs


def test_wrong_type_is_an_error(make_settings: Callable[..., Settings]) -> None:
    with pytest.raises(ValidationError) as excinfo:
        make_settings(DB_PORT="not-a-number")
    assert {err["loc"][0] for err in excinfo.value.errors()} == {"db_port"}


def test_trusted_proxies_from_a_comma_list(make_settings: Callable[..., Settings]) -> None:
    settings = make_settings(TRUSTED_PROXY_CIDRS="10.1.0.0/16, 2001:db8::/32")
    assert settings.trusted_proxy_cidrs == (ip_network("10.1.0.0/16"), ip_network("2001:db8::/32"))


def test_invalid_cidr_is_an_error(make_settings: Callable[..., Settings]) -> None:
    with pytest.raises(ValidationError):
        make_settings(TRUSTED_PROXY_CIDRS="10.0.0.0/33")


def test_missing_ca_bundle_fails_at_start(make_settings: Callable[..., Settings]) -> None:
    with pytest.raises(ValidationError, match="file not found"):
        make_settings(DB_TLS="true", DB_TLS_CA_PATH="/nonexistent/rds-ca.pem")


def test_existing_ca_bundle_is_accepted(
    make_settings: Callable[..., Settings], tmp_path: Path
) -> None:
    bundle = tmp_path / "ca.pem"
    bundle.write_text("placeholder")
    assert make_settings(DB_TLS_CA_PATH=str(bundle)).db_tls_ca_path == bundle


def test_password_is_never_shown(make_settings: Callable[..., Settings]) -> None:
    settings = make_settings(DB_PASSWORD="s3cr3t-value")
    assert "s3cr3t-value" not in repr(settings)
    assert "s3cr3t-value" not in str(settings.model_dump())


def test_password_with_special_characters_survives_the_url(
    make_settings: Callable[..., Settings],
) -> None:
    settings = make_settings(DB_PASSWORD="p@ss:w/rd#?")
    assert settings.database_url.password == "p@ss:w/rd#?"


def test_invalid_configuration_exits_with_readable_json(
    make_settings: Callable[..., Settings],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    make_settings(DB_PASSWORD="s3cr3t-value")
    monkeypatch.setenv("DB_PORT", "99999")
    monkeypatch.delenv("DB_HOST")

    with pytest.raises(SystemExit) as excinfo:
        load_settings(Settings)

    assert excinfo.value.code == 1
    err = capsys.readouterr().err
    assert "s3cr3t-value" not in err
    report = json.loads(err)
    assert {p["variable"] for p in report["errors"]} == {"DB_HOST", "DB_PORT"}


def test_session_cookie_is_secure_unless_turned_off(make_settings: Callable[..., Settings]) -> None:
    # Secure by default: forgetting the variable on the platform must not send the
    # session cookie over plain http.
    assert make_settings().cookie_secure is True
    assert make_settings(COOKIE_SECURE="false").cookie_secure is False


def test_session_lifetimes(make_settings: Callable[..., Settings]) -> None:
    settings = make_settings()
    assert (settings.session_idle_minutes, settings.session_max_hours) == (120, 12)
    with pytest.raises(ValidationError):
        make_settings(SESSION_IDLE_MINUTES="1")  # below 5 minutes


def test_import_limits_have_defaults_and_bounds(make_settings: Callable[..., Settings]) -> None:
    settings = make_settings()
    assert settings.import_max_bytes == 10 * 1024 * 1024
    assert settings.import_max_rows == 50_000
    with pytest.raises(ValidationError):
        make_settings(IMPORT_MAX_BYTES="0")


def test_ai_settings_have_safe_defaults(make_settings: Callable[..., Settings]) -> None:
    settings = make_settings()
    assert settings.ai_provider == "fake"
    assert settings.mask_pii is True  # masking is on unless turned off on purpose
    assert settings.ai_batch_size == 10


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("AI_PROVIDER", "openai"),
        ("AI_BATCH_SIZE", "0"),
        ("AI_BATCH_SIZE", "21"),
        ("BEDROCK_READ_TIMEOUT_SECONDS", "1"),
        ("BEDROCK_PRICE_INPUT_PER_MTOK", "-1"),
    ],
)
def test_ai_settings_are_checked(
    make_settings: Callable[..., Settings], name: str, value: str
) -> None:
    # An unknown provider is refused, not silently replaced by the fake one.
    with pytest.raises(ValidationError):
        make_settings(**{name: value})


def test_bedrock_needs_a_region(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "bedrock")
    with pytest.raises(ValidationError, match="AWS_REGION is required"):
        AiSettings()
    monkeypatch.setenv("AWS_REGION", "eu-west-1")
    settings = AiSettings()
    assert settings.bedrock_model_id == "eu.amazon.nova-lite-v1:0"
    assert (settings.bedrock_read_timeout_seconds, settings.bedrock_call_budget_seconds) == (30, 90)


def test_the_call_budget_must_hold_one_attempt(monkeypatch: pytest.MonkeyPatch) -> None:
    # read 30 + connect 5 = 35 > 30: not even one attempt would fit.
    monkeypatch.setenv("BEDROCK_CALL_BUDGET_SECONDS", "30")
    with pytest.raises(ValidationError, match="BEDROCK_CALL_BUDGET_SECONDS must be at least"):
        AiSettings()


def test_the_bedrock_call_must_fit_into_the_visibility_timeout(
    make_worker_settings: Callable[..., WorkerSettings],
) -> None:
    # The defaults fit exactly: 90 + 30 = 120.
    assert make_worker_settings(AI_PROVIDER="bedrock").sqs_visibility_seconds == 120
    with pytest.raises(ValidationError, match="SQS_VISIBILITY_SECONDS must be at least"):
        make_worker_settings(AI_PROVIDER="bedrock", SQS_VISIBILITY_SECONDS="119")
    # Longer calls need a longer visibility timeout, and the stale threshold
    # must still be above visibility x receives (300 x 5 = 25 min < 30 min).
    settings = make_worker_settings(
        AI_PROVIDER="bedrock", BEDROCK_CALL_BUDGET_SECONDS="270", SQS_VISIBILITY_SECONDS="300"
    )
    assert settings.bedrock_call_budget_seconds == 270
    # The fake provider answers at once: no such rule. (The environment of
    # this test still holds the variables set above.)
    fake = make_worker_settings(AI_PROVIDER="fake", SQS_VISIBILITY_SECONDS="60")
    assert fake.sqs_visibility_seconds == 60


def test_ai_settings_alone_need_no_database(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_BATCH_SIZE", "5")
    settings = load_settings(AiSettings)
    assert settings.ai_batch_size == 5
    assert not isinstance(settings, Settings)


def test_worker_settings_have_defaults(
    make_worker_settings: Callable[..., WorkerSettings],
) -> None:
    settings = make_worker_settings()
    assert settings.sqs_visibility_seconds == 120
    assert settings.sqs_max_receives == 5
    assert settings.queue_stale_minutes == 30
    assert settings.dispatch_interval_seconds == 5


def test_the_api_needs_no_queue_variables(make_settings: Callable[..., Settings]) -> None:
    # The api never touches a queue: its role on the platform has no SQS permission.
    assert not hasattr(make_settings(), "sqs_queue_url")


@pytest.mark.parametrize("missing", ["SQS_QUEUE_URL", "SQS_DLQ_URL", "AWS_REGION"])
def test_worker_needs_the_queues_and_the_region(
    make_worker_settings: Callable[..., WorkerSettings],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    missing: str,
) -> None:
    make_worker_settings()
    monkeypatch.delenv(missing)
    with pytest.raises(SystemExit):
        load_settings(WorkerSettings)
    report = json.loads(capsys.readouterr().err)
    assert {p["variable"] for p in report["errors"]} == {missing}


@pytest.mark.parametrize(
    ("visibility", "receives", "stale", "ok"),
    [
        ("120", "5", "30", True),  # 10 minutes of deliveries, 30 minutes to stale
        ("120", "5", "11", True),
        ("120", "5", "10", False),  # equal is not enough: the last delivery may still run
        ("600", "5", "30", False),
    ],
)
def test_stale_threshold_must_outlive_every_delivery(
    make_worker_settings: Callable[..., WorkerSettings],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    visibility: str,
    receives: str,
    stale: str,
    ok: bool,
) -> None:
    make_worker_settings()  # sets the base environment
    monkeypatch.setenv("SQS_VISIBILITY_SECONDS", visibility)
    monkeypatch.setenv("SQS_MAX_RECEIVES", receives)
    monkeypatch.setenv("QUEUE_STALE_MINUTES", stale)
    if ok:
        assert load_settings(WorkerSettings).queue_stale_minutes == int(stale)
        return
    with pytest.raises(SystemExit):
        load_settings(WorkerSettings)
    report = json.loads(capsys.readouterr().err)
    assert report["errors"][0]["variable"] is None
    assert "QUEUE_STALE_MINUTES" in report["errors"][0]["problem"]
