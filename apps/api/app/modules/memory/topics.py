"""Memory documents: which document ("topic") each fact belongs to.

Facts stay atomic rows; a document is every active fact with the same topic, one of a
fixed list. "You" holds who the user is and how they like replies; "Topics" are the
standard themes. There are no pages per subject: a page the model named for each thing
("Lake Tana", "Lunch", "My car") split memory into pages of one fact (owner, 2026-11-28).
A fact once filed under such an area (``area:<slug>``, the old scheme) reads as ``notes``
until ``recheck`` files it under a fixed topic (``refile``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

TopicGroup = Literal["you", "topics"]


@dataclass(frozen=True)
class TopicSpec:
    key: str
    group: TopicGroup
    title: str
    summary: str
    # The fact type stored for this topic: it drives prompt priority and decay.
    memory_type: str


STANDARD_TOPICS: tuple[TopicSpec, ...] = (
    TopicSpec("profile", "you", "Profile", "Who you are: role, background, location", "profile"),
    TopicSpec("preferences", "you", "Preferences", "How you want Recall to respond", "preference"),
    TopicSpec("interests", "topics", "Interests", "Hobbies and interests outside work", "fact"),
    TopicSpec("tech-stack", "topics", "Tech stack", "Tools and technologies you use", "fact"),
    TopicSpec("schedule", "topics", "Schedule", "Routines and how you plan your time", "fact"),
    TopicSpec(
        "recent-work", "topics", "Recent work", "What you've been working on lately", "focus"
    ),
    TopicSpec("goals", "topics", "Goals", "What you're working toward", "focus"),
    TopicSpec(
        "side-projects",
        "topics",
        "Side projects",
        "Ideas and smaller things you're building",
        "project",
    ),
    TopicSpec("notes", "topics", "Other", "Other things worth remembering", "fact"),
)
STANDARD_BY_KEY = {spec.key: spec for spec in STANDARD_TOPICS}

# The old per-subject pages' keys, still on facts saved before they went.
LEGACY_AREA_PREFIX = "area:"
# Column widths of the stored rows (``models``): the topic, and the old area title rows.
TOPIC_KEY_MAX = len(LEGACY_AREA_PREFIX) + 40
AREA_TITLE_MAX = 80
AREA_SUMMARY_MAX = 240
FALLBACK_TOPIC = "notes"

# Where a fact saved before documents existed belongs, by its type.
TYPE_DEFAULT_TOPIC = {
    "profile": "profile",
    "preference": "preferences",
    "project": "side-projects",
    "fact": "notes",
    "focus": "recent-work",
}


def parse_topic(raw: str | None) -> str | None:
    """A fixed topic's key, or None when the model named none (an area included): the
    fact then keeps its document, or gets its type's."""
    key = (raw or "").strip().casefold()
    return key if key in STANDARD_BY_KEY else None


def topic_memory_type(topic: str) -> str:
    spec = STANDARD_BY_KEY.get(topic)
    return spec.memory_type if spec else "fact"


def fact_topic(memory: Any) -> str:
    """The document a fact reads under: its stored topic, ``notes`` for an old area's
    (or any key no longer offered), the type's default on a row not saved yet."""
    topic = getattr(memory, "topic", None)
    if topic:
        return str(topic) if str(topic) in STANDARD_BY_KEY else FALLBACK_TOPIC
    return TYPE_DEFAULT_TOPIC.get(str(getattr(memory, "type", "")), FALLBACK_TOPIC)
