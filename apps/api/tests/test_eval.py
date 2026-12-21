"""The eval: metrics on small hand-made cases, and the command on the real sample."""

import json
from collections.abc import Sequence
from pathlib import Path

import pytest

from feedback_insights import cli
from feedback_insights.ai import eval as ai_eval
from feedback_insights.ai.bedrock import SYSTEM_PROMPT
from feedback_insights.ai.schema import BatchResult, ItemIn, Tags, TopicTag, Usage
from feedback_insights.vocabulary import Channel, Sentiment, TopicCode, Urgency

SAMPLE = Path(__file__).parent.parent / "sample-data"
T = TopicCode


def truth(*topics: TopicCode, sentiment: str = "negative", urgency: str = "low") -> ai_eval.Truth:
    return ai_eval.Truth(
        topics=frozenset(topics),
        sentiment=Sentiment(sentiment),
        urgency=Urgency(urgency),
        kind="normal",
    )


def tags(*topics: TopicCode, sentiment: str = "negative", urgency: str = "low") -> Tags:
    return Tags(
        sentiment=Sentiment(sentiment),
        sentiment_score=0.0,
        urgency=Urgency(urgency),
        topics=[TopicTag(code=t, confidence=0.9) for t in topics],
        summary="x",
    )


def test_score_counts_topics_sentiment_urgency_and_errors() -> None:
    want = {
        "a": truth(T.DELIVERY, T.PRICE),
        "b": truth(T.DELIVERY, sentiment="positive"),
        "c": truth(T.BATTERY, urgency="high"),
        "d": truth(T.RETURNS),
    }
    got = BatchResult(
        tags={
            "a": tags(T.DELIVERY),  # price missed
            "b": tags(T.DELIVERY, T.QUALITY, sentiment="positive"),  # quality extra
            "c": tags(T.BATTERY, sentiment="neutral"),  # urgency and sentiment wrong
        },
        errors={"d": "missing_item"},
    )

    report = ai_eval.score(want, want, got)

    assert report["items"] == 4
    assert report["errors"] == 1
    delivery = report["topics"]["perTopic"]["delivery"]
    assert delivery == {"precision": 1.0, "recall": 1.0, "f1": 1.0, "support": 2}
    assert report["topics"]["perTopic"]["price"]["recall"] == 0.0
    assert report["topics"]["perTopic"]["quality"]["precision"] == 0.0
    # The failed item counts in no metric: returns has no support among tagged items.
    assert report["topics"]["perTopic"]["returns"]["support"] == 0
    assert report["topics"]["perTopic"]["warranty"]["f1"] is None
    micro = report["topics"]["micro"]  # tp 3, fp 1, fn 1
    assert (micro["precision"], micro["recall"], micro["f1"]) == (0.75, 0.75, 0.75)
    assert report["sentiment"]["accuracy"] == round(2 / 3, 3)
    assert report["sentiment"]["confusion"]["negative"] == {"negative": 1, "neutral": 1}
    assert report["urgency"]["accuracy"] == round(2 / 3, 3)


def test_score_with_nothing_tagged_is_none_not_zero() -> None:
    report = ai_eval.score(["a"], {"a": truth(T.PRICE)}, BatchResult(errors={"a": "x"}))
    assert report["sentiment"]["accuracy"] is None
    assert report["topics"]["macroF1"] is None


def test_choose_is_reproducible_and_keeps_file_order() -> None:
    items, _ = ai_eval.load_sample(SAMPLE)
    first = ai_eval.choose(items, 50, seed=7)
    assert first == ai_eval.choose(items, 50, seed=7)
    assert first != ai_eval.choose(items, 50, seed=8)
    assert [i.id for i in first] == sorted(i.id for i in first)
    assert ai_eval.choose(items, None, seed=7) == items


def test_load_sample_reads_both_files() -> None:
    items, want = ai_eval.load_sample(SAMPLE)
    assert len(items) == len(want) == 4000
    assert items[0].channel in set(Channel)
    assert {t.kind for t in want.values()} == {"normal", "mismatch", "injection", "pii"}
    assert any(len(t.topics) == 2 for t in want.values())


def test_load_sample_refuses_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ai_eval.EvalDataError, match="cannot read"):
        ai_eval.load_sample(tmp_path)


def test_eval_command_on_a_sample(capsys: pytest.CaptureFixture[str]) -> None:
    cli.main(["eval", "--data-dir", str(SAMPLE), "--sample", "300", "--seed", "3"])

    report = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert report["items"] == 300
    assert report["errors"] == 0
    assert report["masked"] is True
    assert report["provider"] == {"modelId": "fake", "promptVersion": "fake-1"}
    assert set(report["byKind"]) <= {"normal", "mismatch", "injection", "pii"}
    # The fake provider shares the generator's vocabulary: high, but not a benchmark.
    assert report["topics"]["micro"]["f1"] > 0.9


def test_eval_command_needs_no_database_settings(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # clean_env removed every DB_* variable; the eval must still run.
    monkeypatch.setenv("MASK_PII", "false")
    cli.main(["eval", "--data-dir", str(SAMPLE), "--sample", "10"])
    out = capsys.readouterr().out
    assert "masking is off" in out
    assert json.loads(out.strip().splitlines()[-1])["masked"] is False


def test_eval_command_bad_data_dir_exits_1(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["eval", "--data-dir", str(tmp_path)])
    assert excinfo.value.code == 1


def test_eval_command_refuses_a_zero_sample() -> None:
    with pytest.raises(SystemExit) as excinfo:
        cli.main(["eval", "--sample", "0"])
    assert excinfo.value.code == 2


# --- the split, and the guards of a paid run ----------------------------------------


def test_the_split_halves_are_disjoint_stable_and_complete() -> None:
    items, _ = ai_eval.load_sample(SAMPLE)
    dev, test = ai_eval.split(items, "dev"), ai_eval.split(items, "test")

    assert len(dev) == len(test) == 2000
    assert not {i.id for i in dev} & {i.id for i in test}
    assert {i.id for i in dev} | {i.id for i in test} == {i.id for i in items}
    # The halves depend on the ids only, not on the file's order.
    assert ai_eval.split(list(reversed(items)), "dev") == list(reversed(dev))
    # Each kind lands in both halves (the injection rows matter most).
    kinds = {t.kind for t in ai_eval.load_sample(SAMPLE)[1].values()}
    _, truth = ai_eval.load_sample(SAMPLE)
    for half in (dev, test):
        assert {truth[i.id].kind for i in half} == kinds


def test_samples_from_the_two_halves_never_overlap() -> None:
    items, _ = ai_eval.load_sample(SAMPLE)
    dev = ai_eval.choose(ai_eval.split(items, "dev"), 500, seed=1)
    test = ai_eval.choose(ai_eval.split(items, "test"), 500, seed=2)
    assert not {i.id for i in dev} & {i.id for i in test}


def bedrock_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AI_PROVIDER", "bedrock")
    monkeypatch.setenv("AWS_REGION", "eu-west-1")


def no_provider(_settings: object) -> object:
    raise AssertionError("the provider must not be built")


@pytest.mark.parametrize("sample", [None, "1001"])
def test_a_paid_eval_needs_a_capped_sample(
    monkeypatch: pytest.MonkeyPatch, sample: str | None
) -> None:
    bedrock_env(monkeypatch)
    monkeypatch.setattr(cli, "make_provider", no_provider)
    argv = ["eval", "--data-dir", str(SAMPLE), "--yes"]
    if sample is not None:
        argv += ["--sample", sample]
    with pytest.raises(SystemExit) as excinfo:
        cli.main(argv)
    assert excinfo.value.code == 2


def test_without_yes_a_paid_eval_only_estimates(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    bedrock_env(monkeypatch)
    monkeypatch.setattr(cli, "make_provider", no_provider)

    cli.main(["eval", "--data-dir", str(SAMPLE), "--split", "dev", "--sample", "50"])

    out = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert out["confirmed"] is False
    assert (out["split"], out["sample"], out["seed"]) == ("dev", 50, 1)
    estimate = out["estimate"]
    assert (estimate["items"], estimate["calls"]) == (50, 5)
    assert estimate["modelId"] == "eu.amazon.nova-lite-v1:0"
    # This is the sample of the first paid run (Nova Lite, prompt bedrock-2,
    # whose system prompt had 2,228 characters), which used 8,648 input and
    # 3,810 output tokens. The calibrated estimate must stay close to that,
    # once the prompt's growth since then is added (five calls).
    grown = 5 * (len(SYSTEM_PROMPT) - 2228) // 4
    assert abs(estimate["inputTokens"] - (8648 + grown)) < 8648 * 0.05
    assert estimate["outputTokens"] == 50 * 80
    # Nova Lite: well under a cent for 50 items.
    assert 0.0005 < estimate["costUsd"] < 0.01


class PaidStub:
    """Stands in for Bedrock in a confirmed run: the fake tags, made-up tokens."""

    model_id = "eu.example-model-v1:0"
    prompt_version = "bedrock-3"

    def tag(self, items: Sequence[ItemIn]) -> BatchResult:
        from feedback_insights.ai.fake import FakeProvider

        result = FakeProvider().tag(items)
        result.usage = Usage(calls=1, input_tokens=100_000, output_tokens=20_000)
        return result


def test_a_confirmed_paid_eval_reports_tokens_and_cost(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    bedrock_env(monkeypatch)
    monkeypatch.setattr(cli, "make_provider", lambda _s: PaidStub())

    cli.main(["eval", "--data-dir", str(SAMPLE), "--split", "test", "--sample", "20", "--yes"])

    report = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert report["split"] == "test"
    assert report["items"] == 20
    assert report["usage"] == {"calls": 2, "inputTokens": 200_000, "outputTokens": 40_000}
    # 0.2 M x $0.078 + 0.04 M x $0.312
    assert report["costUsd"] == round(0.2 * 0.078 + 0.04 * 0.312, 4)


class OneBadItem:
    """Tags every item with the fake provider, but fails the first one."""

    model_id = "stub"
    prompt_version = "stub-1"

    def tag(self, items: Sequence[ItemIn]) -> BatchResult:
        from feedback_insights.ai.fake import FakeProvider

        result = FakeProvider().tag(items[1:]) if len(items) > 1 else BatchResult()
        result.errors[items[0].id] = "extra_field: priority"
        return result


def test_the_report_lists_failed_items_by_kind_without_text() -> None:
    items, truth = ai_eval.load_sample(SAMPLE)
    chosen = items[:25]

    report = ai_eval.run_eval(OneBadItem(), chosen, truth, batch_size=10, mask=True)

    # One failure per batch of ten: the first item of each.
    assert report["errorKinds"] == {"extra_field": 3}
    assert [f["id"] for f in report["failedItems"]] == [chosen[0].id, chosen[10].id, chosen[20].id]
    first = report["failedItems"][0]
    assert first == {
        "id": chosen[0].id,
        "kind": truth[chosen[0].id].kind,
        "reason": "extra_field: priority",
    }
    assert chosen[0].text not in json.dumps(report)
