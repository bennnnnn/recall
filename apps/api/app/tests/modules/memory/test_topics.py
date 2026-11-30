from types import SimpleNamespace

import pytest

from app.modules.memory.topics import (
    STANDARD_TOPICS,
    TYPE_DEFAULT_TOPIC,
    fact_topic,
    parse_topic,
    topic_memory_type,
)


@pytest.mark.parametrize(
    "raw,expected",
    [
        ("tech-stack", "tech-stack"),
        ("  Preferences ", "preferences"),
        # Areas are gone: a page per subject is no topic (2026-11-28).
        ("area:recall", None),
        ("area:My Big App!", None),
        ("area:", None),
        ("hobbies", None),
        ("", None),
        (None, None),
    ],
)
def test_parse_topic_accepts_the_fixed_topics_only(raw, expected):
    assert parse_topic(raw) == expected


@pytest.mark.parametrize(
    "topic,memory_type",
    [
        ("profile", "profile"),
        ("preferences", "preference"),
        ("tech-stack", "fact"),
        ("recent-work", "focus"),
        ("side-projects", "project"),
    ],
)
def test_topic_decides_type(topic, memory_type):
    assert topic_memory_type(topic) == memory_type


def test_every_type_default_is_a_standard_topic_of_that_type():
    keys = {spec.key for spec in STANDARD_TOPICS}
    for memory_type, topic in TYPE_DEFAULT_TOPIC.items():
        assert topic in keys
        assert topic_memory_type(topic) == memory_type


def test_fact_topic_uses_the_stored_topic_or_the_type_default():
    assert fact_topic(SimpleNamespace(topic="side-projects", type="project")) == "side-projects"
    # An old area's fact reads under Other until recheck files it.
    assert fact_topic(SimpleNamespace(topic="area:recall", type="project")) == "notes"
    assert fact_topic(SimpleNamespace(topic=None, type="preference")) == "preferences"
