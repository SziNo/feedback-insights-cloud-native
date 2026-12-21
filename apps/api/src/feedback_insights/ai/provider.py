"""The provider interface, and the one way every caller runs it.

A provider tags a batch of items. The worker (A5b) and the eval both go through
`tag_items`, so both mask the same way and batch the same way; the eval's numbers
then describe what the worker really does.
"""

import logging
from collections.abc import Iterator, Sequence
from typing import Protocol

from feedback_insights.ai.masking import mask_pii
from feedback_insights.ai.schema import BatchResult, ItemIn
from feedback_insights.settings import AiSettings

logger = logging.getLogger("ai")


class ProviderError(Exception):
    """A whole batch failed (the service is down, throttling did not end). The
    caller retries the batch later; a single bad item is a BatchResult error.

    `retryable=False` means no retry can help until someone changes the
    configuration (access denied, an unknown model id)."""

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable


class Provider(Protocol):
    # Stored with every tag, so a reprocessing (A7) can pick exactly the items a
    # given model and prompt tagged.
    @property
    def model_id(self) -> str: ...

    @property
    def prompt_version(self) -> str: ...

    def tag(self, items: Sequence[ItemIn]) -> BatchResult:
        """Tag at most one batch. Raises ProviderError when the batch as a whole failed."""
        ...


def make_provider(settings: AiSettings) -> Provider:
    # Imported here: the fake provider and the tests that use it need no boto3
    # client, and the bedrock module builds one.
    match settings.ai_provider:
        case "fake":
            from feedback_insights.ai.fake import FakeProvider

            return FakeProvider()
        case "bedrock":
            from feedback_insights.ai.bedrock import BedrockProvider, make_bedrock_client

            if settings.aws_region is None:  # the settings validator prevents this
                raise ValueError("AWS_REGION is required for bedrock")
            return BedrockProvider(
                make_bedrock_client(settings.aws_region, settings.bedrock_read_timeout_seconds),
                model_id=settings.bedrock_model_id,
                budget_seconds=settings.bedrock_call_budget_seconds,
                read_timeout_seconds=settings.bedrock_read_timeout_seconds,
            )


def log_masking(settings: AiSettings) -> None:
    """Say at start when texts leave unmasked: that must be a visible choice."""
    if not settings.mask_pii:
        logger.warning("masking is off: texts go to the provider with e-mails and phone numbers")


def _chunks(items: Sequence[ItemIn], size: int) -> Iterator[Sequence[ItemIn]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


def tag_items(
    provider: Provider, items: Sequence[ItemIn], *, batch_size: int, mask: bool
) -> BatchResult:
    """Mask, split into batches, tag. A batch that raises ProviderError turns
    into an error for each of its items; the other batches still run, unless
    the error is one no retry can fix: then the rest are not even tried."""
    if mask:
        items = [item.model_copy(update={"text": mask_pii(item.text)}) for item in items]
    result = BatchResult()
    for batch in _chunks(items, batch_size):
        if result.unavailable is not None:
            result.errors.update({item.id: f"not_tried: {result.unavailable}" for item in batch})
            continue
        try:
            result.merge(provider.tag(batch))
        except ProviderError as exc:
            logger.warning(
                "batch failed",
                extra={"size": len(batch), "error": str(exc), "retryable": exc.retryable},
            )
            result.errors.update({item.id: f"batch_failed: {exc}" for item in batch})
            if not exc.retryable:
                result.unavailable = str(exc)
    return result
