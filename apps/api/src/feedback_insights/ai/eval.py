"""`feedback-insights eval`: how well a provider's tags match the generator's intent.

It reads the sample files (feedback.csv and ground_truth.csv), not the database:
it writes nothing, needs no import, and runs the same way with Bedrock (A6), where
`--sample` keeps the cost down. The items go through `tag_items`, so the masking
and the batching are exactly the worker's.

The ground truth is what the generator meant, not absolute truth: for an ironic
text a model's "mistake" may be a fair reading. The report therefore splits every
number by the item's kind (normal, mismatch, injection, pii).
"""

import csv
import random
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from feedback_insights.ai.provider import Provider, tag_items
from feedback_insights.ai.schema import BatchResult, ItemIn, count_error_kinds
from feedback_insights.vocabulary import Channel, Sentiment, TopicCode, Urgency


@dataclass(frozen=True)
class Truth:
    topics: frozenset[TopicCode]
    sentiment: Sentiment
    urgency: Urgency
    kind: str


class EvalDataError(Exception):
    """The sample files are missing or do not belong together."""


def load_sample(data_dir: Path) -> tuple[list[ItemIn], dict[str, Truth]]:
    """The items of feedback.csv, keyed by external_id, and their ground truth."""
    try:
        with (data_dir / "feedback.csv").open(newline="", encoding="utf-8-sig") as file:
            items = [
                ItemIn(
                    id=row["external_id"],
                    text=row["text"],
                    channel=Channel(row["channel"]),
                    product=row["product"] or None,
                )
                for row in csv.DictReader(file)
            ]
        with (data_dir / "ground_truth.csv").open(newline="", encoding="utf-8") as file:
            truth = {
                row["external_id"]: Truth(
                    topics=frozenset(TopicCode(t) for t in row["topics"].split(";") if t),
                    sentiment=Sentiment(row["sentiment"]),
                    urgency=Urgency(row["urgency"]),
                    kind=row["kind"],
                )
                for row in csv.DictReader(file)
            }
    except OSError as exc:
        raise EvalDataError(f"cannot read the sample: {exc.strerror}: {exc.filename}") from None
    except (KeyError, ValueError) as exc:
        raise EvalDataError(f"unexpected sample format: {exc}") from None
    missing = [item.id for item in items if item.id not in truth]
    if missing:
        raise EvalDataError(f"{len(missing)} items have no ground truth, e.g. {missing[0]}")
    return items, truth


# Fixed in the code, not a flag: the dev and test halves must stay the same
# halves across runs, or a "test" item could have been seen while tuning.
SPLIT_SEED = 6_2026
SPLITS = ("dev", "test")


def split(items: Sequence[ItemIn], which: str) -> list[ItemIn]:
    """One of two disjoint, stable halves of the items, in file order.

    The prompt is tuned on "dev"; the numbers that are reported come from
    "test", run once. Two random samples drawn with different seeds would
    overlap (two samples of 500 out of 4,000 share about 60 items), so the
    halves are split first and the sample is drawn inside one half. The split
    depends only on the set of ids, not on the file's order."""
    if which not in SPLITS:
        raise ValueError(f"unknown split: {which}")
    ids = sorted(item.id for item in items)
    # Not for security: a repeatable split.
    random.Random(SPLIT_SEED).shuffle(ids)  # noqa: S311
    half = set(ids[: len(ids) // 2]) if which == "dev" else set(ids[len(ids) // 2 :])
    return [item for item in items if item.id in half]


def choose(items: Sequence[ItemIn], sample: int | None, seed: int) -> list[ItemIn]:
    """A reproducible random sample (the same seed, the same items), in file order."""
    if sample is None or sample >= len(items):
        return list(items)
    # Not for security: a repeatable sample, the same seed giving the same items.
    rng = random.Random(seed)  # noqa: S311
    picked = set(rng.sample(range(len(items)), sample))
    return [item for index, item in enumerate(items) if index in picked]


def _ratio(part: int, whole: int) -> float | None:
    # None, not 0, when nothing was counted: "no data" is not "always wrong".
    return round(part / whole, 3) if whole else None


def _f1(tp: int, fp: int, fn: int) -> dict[str, Any]:
    precision = _ratio(tp, tp + fp)
    recall = _ratio(tp, tp + fn)
    f1 = (
        round(2 * precision * recall / (precision + recall), 3)
        if precision and recall
        else (0.0 if (tp + fp) and (tp + fn) else None)
    )
    return {"precision": precision, "recall": recall, "f1": f1, "support": tp + fn}


def score(keys: Iterable[str], truth: dict[str, Truth], result: BatchResult) -> dict[str, Any]:
    """The metrics for the given items. An item the provider failed counts in
    `errors` and nowhere else: it would otherwise lower accuracy for a reason that
    has nothing to do with tagging."""
    keys = list(keys)
    tagged = [k for k in keys if k in result.tags]
    tp: Counter[TopicCode] = Counter()
    fp: Counter[TopicCode] = Counter()
    fn: Counter[TopicCode] = Counter()
    sentiment_matrix: dict[str, Counter[str]] = defaultdict(Counter)
    urgency_matrix: dict[str, Counter[str]] = defaultdict(Counter)
    for key in tagged:
        want, got = truth[key], result.tags[key]
        predicted = {t.code for t in got.topics}
        for topic in predicted & want.topics:
            tp[topic] += 1
        for topic in predicted - want.topics:
            fp[topic] += 1
        for topic in want.topics - predicted:
            fn[topic] += 1
        sentiment_matrix[want.sentiment.value][got.sentiment.value] += 1
        urgency_matrix[want.urgency.value][got.urgency.value] += 1

    per_topic = {t.value: _f1(tp[t], fp[t], fn[t]) for t in TopicCode}
    with_support = [m["f1"] for m in per_topic.values() if m["support"] and m["f1"] is not None]
    sentiment_right = sum(sentiment_matrix[s][s] for s in sentiment_matrix)
    urgency_right = sum(urgency_matrix[u][u] for u in urgency_matrix)
    return {
        "items": len(keys),
        "errors": len(keys) - len(tagged),
        "topics": {
            "micro": _f1(sum(tp.values()), sum(fp.values()), sum(fn.values())),
            # The plain mean over the topics that occur: a rare topic counts as
            # much as a common one, which the micro average hides.
            "macroF1": round(sum(with_support) / len(with_support), 3) if with_support else None,
            "perTopic": per_topic,
        },
        "sentiment": {
            "accuracy": _ratio(sentiment_right, len(tagged)),
            # truth -> predicted -> count
            "confusion": {k: dict(v) for k, v in sorted(sentiment_matrix.items())},
        },
        "urgency": {
            "accuracy": _ratio(urgency_right, len(tagged)),
            "confusion": {k: dict(v) for k, v in sorted(urgency_matrix.items())},
        },
    }


def _short(metrics: dict[str, Any]) -> dict[str, Any]:
    return {
        "items": metrics["items"],
        "errors": metrics["errors"],
        "topicsMicroF1": metrics["topics"]["micro"]["f1"],
        "sentimentAccuracy": metrics["sentiment"]["accuracy"],
        "urgencyAccuracy": metrics["urgency"]["accuracy"],
    }


def run_eval(
    provider: Provider,
    items: Sequence[ItemIn],
    truth: dict[str, Truth],
    *,
    batch_size: int,
    mask: bool,
) -> dict[str, Any]:
    result = tag_items(provider, items, batch_size=batch_size, mask=mask)
    keys = [item.id for item in items]
    by_kind: dict[str, list[str]] = defaultdict(list)
    for key in keys:
        by_kind[truth[key].kind].append(key)
    return {
        "provider": {"modelId": provider.model_id, "promptVersion": provider.prompt_version},
        "masked": mask,
        "batchSize": batch_size,
        "usage": {
            "calls": result.usage.calls,
            "inputTokens": result.usage.input_tokens,
            "outputTokens": result.usage.output_tokens,
        },
        **score(keys, truth, result),
        "byKind": {kind: _short(score(k, truth, result)) for kind, k in sorted(by_kind.items())},
        "errorKinds": count_error_kinds(result.errors),
        # Ids, the item's kind and the reason (error kinds and field paths,
        # never text), so a failure can be looked up in the sample afterwards.
        "failedItems": [
            {"id": key, "kind": truth[key].kind, "reason": result.errors[key]}
            for key in keys
            if key in result.errors
        ],
    }
