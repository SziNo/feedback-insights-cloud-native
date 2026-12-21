"""The fixed lists agree with each other and with the frozen copy in the migration."""

import importlib

from feedback_insights.vocabulary import RATED_CHANNELS, TOPIC_LABELS, Channel, TopicCode


def test_every_topic_has_a_label() -> None:
    assert list(TOPIC_LABELS) == list(TopicCode)


def test_the_migration_seeds_exactly_the_vocabulary() -> None:
    # The migration keeps its own frozen copy (it must not change when the code
    # does); this test makes sure the two start out equal. A new topic needs a
    # new migration, and this test points at it.
    migration = importlib.import_module("feedback_insights.migrations.versions.0001_core_tables")
    expected = [(i, code.value, label) for i, (code, label) in enumerate(TOPIC_LABELS.items(), 1)]
    assert expected == migration.TOPICS


def test_only_reviews_and_surveys_are_rated() -> None:
    assert {Channel.APP_REVIEW, Channel.SURVEY} == RATED_CHANNELS


def test_values_are_lowercase_identifiers() -> None:
    # They go into CSV files, URLs and the model's JSON schema as they are.
    for value in [*Channel, *TopicCode]:
        assert value.value.isidentifier()
        assert value.value == value.value.lower()
