"""What tagging some items would cost, without calling anything.

One estimate for the eval command and the admin's reprocessing, so both show the
same number for the same items. The texts are masked first when masking is on,
as the provider would receive them.
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from feedback_insights.ai.masking import mask_pii
from feedback_insights.ai.schema import ItemIn, Usage
from feedback_insights.settings import AiSettings

FAKE_MODEL_ID = "fake"


@dataclass(frozen=True)
class Estimate:
    items: int
    calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: float
    model_id: str

    def as_json(self) -> dict[str, object]:
        return {
            "items": self.items,
            "calls": self.calls,
            "inputTokens": self.input_tokens,
            "outputTokens": self.output_tokens,
            "costUsd": self.cost_usd,
            "modelId": self.model_id,
        }


def cost_usd(usage: Usage, settings: AiSettings) -> float:
    return round(
        usage.input_tokens / 1e6 * settings.bedrock_price_input_per_mtok
        + usage.output_tokens / 1e6 * settings.bedrock_price_output_per_mtok,
        4,
    )


def estimate(items: Sequence[ItemIn], settings: AiSettings) -> Estimate:
    if settings.ai_provider == "fake":
        # The fake provider uses no tokens and costs nothing; the calls are
        # still counted, so the shape of the answer is the same.
        return Estimate(
            items=len(items),
            calls=math.ceil(len(items) / settings.ai_batch_size),
            input_tokens=0,
            output_tokens=0,
            cost_usd=0.0,
            model_id=FAKE_MODEL_ID,
        )
    # Imported here: the bedrock module pulls in botocore, which the fake
    # provider's processes never need.
    from feedback_insights.ai.bedrock import estimate_usage

    sent = (
        [i.model_copy(update={"text": mask_pii(i.text)}) for i in items]
        if settings.mask_pii
        else list(items)
    )
    usage = estimate_usage(sent, settings.ai_batch_size, settings.bedrock_model_id)
    return Estimate(
        items=len(items),
        calls=usage.calls,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cost_usd=cost_usd(usage, settings),
        model_id=settings.bedrock_model_id,
    )
