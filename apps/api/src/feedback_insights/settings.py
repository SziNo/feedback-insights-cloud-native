"""Configuration, only from environment variables.

The platform injects every value (the database password from Secrets Manager) as an
environment variable, so the app reads nothing else: no .env file, no config file.
Locally, `uv run --env-file .env` or compose's `env_file` fill the environment.
"""

from ipaddress import IPv4Network, IPv6Network, ip_network
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy import URL

type Network = IPv4Network | IPv6Network

# Private and loopback ranges: in the cluster the load balancer and the ingress
# have such addresses; a public address never sits in front of the app.
DEFAULT_TRUSTED_PROXIES = "10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,127.0.0.0/8,fc00::/7,::1/128"

# The Bedrock client's connect timeout; part of the call budget's arithmetic.
CONNECT_TIMEOUT_SECONDS = 5
# What a worker round needs besides the provider call: the claim, the write,
# the deletes. The provider's budget plus this must fit into the visibility.
WORKER_ROUND_MARGIN_SECONDS = 30


class AiSettings(BaseSettings):
    """The AI part alone: the eval command needs it, and no database."""

    model_config = SettingsConfigDict(
        # Environment variables only; unknown variables are ignored because the
        # pod's environment also holds Kubernetes' own variables.
        env_file=None,
        extra="ignore",
        frozen=True,
    )

    # Which provider tags the items: "fake" (keywords, free; local runs and
    # tests) or "bedrock" (Claude on Amazon Bedrock, paid).
    ai_provider: Literal["fake", "bedrock"] = "fake"
    # E-mail addresses and phone numbers become [email] and [phone] before a
    # text goes to the provider. On unless someone turns it off on purpose.
    mask_pii: bool = True
    # Items per provider call: fewer calls, a lower cost per item with Bedrock;
    # small enough that one bad answer does not waste much.
    ai_batch_size: int = Field(default=10, ge=1, le=20)

    # Here, not in Settings, because every command logs, the eval too.
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"

    # Given to boto3 explicitly, so a missing region fails at start. Needed by
    # the worker (SQS) and by the bedrock provider; the fake eval runs without it.
    aws_region: str | None = Field(default=None, min_length=1)

    # The model, as a geographic inference profile: "eu." keeps the requests in
    # EU Regions. Amazon Nova Lite by default: Anthropic models on Bedrock first
    # need a use case form the account owner submits, and the student account
    # used here is not Szino's. A setting, so another model (Nova Micro, Claude
    # Haiku 4.5) is a configuration change, and the eval shows which tags better.
    bedrock_model_id: str = Field(default="eu.amazon.nova-lite-v1:0", min_length=1)
    # One attempt may wait this long for the answer. A batch of 10 needs about
    # 1,000 output tokens, a few seconds for Haiku.
    bedrock_read_timeout_seconds: int = Field(default=30, ge=5, le=300)
    # The whole provider call, every retry and backoff included, ends within
    # this; the worker requires it to fit into the visibility timeout, so a
    # message is never delivered again while its first call still runs.
    bedrock_call_budget_seconds: int = Field(default=90, ge=10, le=3600)
    # USD per million tokens, used only for the eval's cost estimate, never for
    # billing. Amazon Nova Lite through the "eu." profile: AWS's pricing page
    # could not be read by a program; these are the EU rates a third-party
    # tracker lists (about 1.3 x the US list price of $0.06 / $0.24), the higher
    # of the figures found (checked 2026-12-20). The real cost is in Cost
    # Explorer. For Claude Haiku 4.5 ("eu." profile) set 1.10 / 5.50.
    bedrock_price_input_per_mtok: float = Field(default=0.078, ge=0)
    bedrock_price_output_per_mtok: float = Field(default=0.312, ge=0)

    @model_validator(mode="after")
    def _bedrock_needs_region(self) -> AiSettings:
        if self.ai_provider == "bedrock" and self.aws_region is None:
            raise ValueError("AWS_REGION is required when AI_PROVIDER is bedrock")
        # An attempt must fit into the budget at least once.
        if self.bedrock_read_timeout_seconds + CONNECT_TIMEOUT_SECONDS > (
            self.bedrock_call_budget_seconds
        ):
            raise ValueError(
                "BEDROCK_CALL_BUDGET_SECONDS must be at least"
                f" BEDROCK_READ_TIMEOUT_SECONDS + {CONNECT_TIMEOUT_SECONDS}"
            )
        return self


class Settings(AiSettings):
    db_host: str
    db_port: int = Field(default=3306, ge=1, le=65535)
    db_name: str
    db_user: str
    db_password: SecretStr
    # RDS requires TLS; the local MySQL container has no certificate set up.
    db_tls: bool = False
    # Path to the CA bundle (e.g. the RDS bundle mounted into the pod). Without
    # it, the system's CA store is used.
    db_tls_ca_path: Path | None = None

    # Comma-separated CIDRs whose X-Forwarded-For header is believed.
    # NoDecode: the value is a plain comma list, not JSON.
    trusted_proxy_cidrs: Annotated[tuple[Network, ...], NoDecode] = Field(
        default=tuple(ip_network(c) for c in DEFAULT_TRUSTED_PROXIES.split(","))
    )

    # The session cookie is sent only over HTTPS. Only the local compose turns it
    # off, because it serves plain http on localhost.
    cookie_secure: bool = True
    # A session ends after this long without a request, and in any case this long
    # after the login.
    session_idle_minutes: int = Field(default=120, ge=5, le=24 * 60)
    session_max_hours: int = Field(default=12, ge=1, le=7 * 24)

    # The largest CSV an import accepts, in bytes and in data rows. The whole file
    # is held in memory during the import (it is parsed twice: checked, then
    # written), so the byte limit is also the memory bound per import. The
    # sample's 4,000 rows are about 0.6 MB.
    import_max_bytes: int = Field(default=10 * 1024 * 1024, ge=1024, le=100 * 1024 * 1024)
    import_max_rows: int = Field(default=50_000, ge=1, le=500_000)
    # The most items one reprocessing may put back. With Bedrock every ten items
    # are a paid call (about $0.04 per 1,000 with Nova Lite); a filter left empty
    # by mistake must not send the whole table. Also bounds the dry run's
    # estimate, which reads the selected texts.
    reprocess_max_items: int = Field(default=5_000, ge=1, le=100_000)

    port: int = Field(default=8080, ge=1, le=65535)

    @field_validator("trusted_proxy_cidrs", mode="before")
    @classmethod
    def _split_cidrs(cls, value: object) -> object:
        if isinstance(value, str):
            return tuple(ip_network(part.strip()) for part in value.split(",") if part.strip())
        return value

    @field_validator("db_tls_ca_path")
    @classmethod
    def _ca_must_exist(cls, value: Path | None) -> Path | None:
        # Fail at start, not at the first query, if the mounted bundle is missing.
        if value is not None and not value.is_file():
            raise ValueError(f"file not found: {value}")
        return value

    @property
    def database_url(self) -> URL:
        # URL.create escapes the password itself, so special characters from a
        # generated secret cannot break the URL.
        return URL.create(
            "mysql+pymysql",
            username=self.db_user,
            password=self.db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
            query={"charset": "utf8mb4"},
        )


class WorkerSettings(Settings):
    """The worker's settings: the database, the AI part, and the queues.

    A class of its own so that only the worker needs the SQS variables: the api
    never touches a queue (the worker's dispatcher sends the messages), so on the
    platform the api's role has no SQS permission at all.
    """

    # Full queue URLs, as Terraform outputs them. Locally the ElasticMQ URLs; the
    # endpoint itself comes from botocore's own AWS_ENDPOINT_URL_SQS variable.
    sqs_queue_url: str = Field(min_length=1)
    sqs_dlq_url: str = Field(min_length=1)
    # Required here (optional in AiSettings): the worker always talks to SQS.
    aws_region: str = Field(min_length=1)

    # How long a received message stays hidden from other workers. Passed on
    # every receive, so this value counts, not the queue's default. The whole
    # batch (the provider call included) must finish within it.
    sqs_visibility_seconds: int = Field(default=120, ge=10, le=12 * 3600)
    # Deliveries before SQS moves a message to the dead-letter queue. Must equal
    # the queue's maxReceiveCount; the worker checks that at start.
    sqs_max_receives: int = Field(default=5, ge=1, le=1000)
    # An item queued or processing for longer than this gets a new message. Must
    # be longer than any message can live in the queue (see the validator).
    queue_stale_minutes: int = Field(default=30, ge=1, le=7 * 24 * 60)
    # How often the dispatcher looks for new items.
    dispatch_interval_seconds: int = Field(default=5, ge=1, le=3600)

    @model_validator(mode="after")
    def _stale_after_last_delivery(self) -> WorkerSettings:
        # While the first message can still be delivered, a second one only
        # risks paying the provider twice. After the last delivery the message
        # is in the dead-letter queue and the item becomes "failed", so a stuck
        # item older than this has truly lost its message.
        last_delivery = self.sqs_visibility_seconds * self.sqs_max_receives
        if self.queue_stale_minutes * 60 <= last_delivery:
            raise ValueError(
                "QUEUE_STALE_MINUTES must be longer than"
                f" SQS_VISIBILITY_SECONDS x SQS_MAX_RECEIVES ({last_delivery} s)"
            )
        return self

    @model_validator(mode="after")
    def _provider_call_within_visibility(self) -> WorkerSettings:
        # If the call (retries included) outlived the visibility timeout, SQS
        # would deliver the message again while the first call still runs, and
        # the second worker would pay Bedrock for the same items. The fake
        # provider answers at once, so only bedrock is checked.
        needed = self.bedrock_call_budget_seconds + WORKER_ROUND_MARGIN_SECONDS
        if self.ai_provider == "bedrock" and needed > self.sqs_visibility_seconds:
            raise ValueError(
                f"SQS_VISIBILITY_SECONDS must be at least BEDROCK_CALL_BUDGET_SECONDS"
                f" + {WORKER_ROUND_MARGIN_SECONDS} ({needed} s)"
            )
        return self
