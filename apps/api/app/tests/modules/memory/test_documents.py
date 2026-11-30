from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

from app.modules.memory.documents import build_documents

_BASE = datetime(2026, 9, 1, tzinfo=UTC)


def _fact(topic: str, text: str, *, day: int, memory_type: str = "fact", edited_day: int = 0):
    created = _BASE + timedelta(days=day)
    return SimpleNamespace(
        id=uuid4(),
        type=memory_type,
        topic=topic,
        text=text,
        created_at=created,
        updated_at=_BASE + timedelta(days=max(day, edited_day)),
    )


def test_documents_group_facts_by_topic_in_reading_order():
    facts = [
        _fact("tech-stack", "Uses Expo", day=3),
        _fact("profile", "Name is Sam", day=1, memory_type="profile"),
        _fact("tech-stack", "Uses FastAPI", day=1, edited_day=9),
        _fact("preferences", "Likes short answers", day=5, memory_type="preference"),
    ]

    documents = build_documents(facts)

    assert [(doc.group, doc.key) for doc in documents] == [
        ("you", "preferences"),
        ("you", "profile"),
        ("topics", "tech-stack"),
    ]
    stack = documents[2]
    assert (stack.title, stack.summary) == ("Tech stack", "Tools and technologies you use")
    # Oldest first; updated is the latest change to any fact.
    assert [fact.text for fact in stack.facts] == ["Uses FastAPI", "Uses Expo"]
    assert stack.updated_at == _BASE + timedelta(days=9)


def test_an_old_area_is_no_page_its_facts_read_under_other():
    """The owner's "Lake Tana" page (2026-11-28): no page per subject, ever again."""
    facts = [
        _fact(
            "area:lake-tana", "Plans a fishing company on Lake Tana", day=2, memory_type="project"
        ),
        _fact("area:lunch", "Eats injera for lunch", day=3, memory_type="project"),
        _fact("notes", "Has a red bike", day=1),
    ]

    documents = build_documents(facts)

    assert [(doc.group, doc.key, doc.title) for doc in documents] == [("topics", "notes", "Other")]
    assert [fact.text for fact in documents[0].facts] == [
        "Has a red bike",
        "Plans a fishing company on Lake Tana",
        "Eats injera for lunch",
    ]


def test_documents_skip_empty_topics():
    assert build_documents([]) == []
