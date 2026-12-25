"""The memory model takes a saved fact away only on the user's own words, never in a told
story, and names it exactly (pre-launch review, memory mediums); the model reads no
private fact the user keeps out (B2)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.modules.memory.grounding import SourceLine
from app.modules.memory.pass_writes import (
    Asks,
    MemorySnapshot,
    compose_writes,
    told_as_story,
    writes_from_ops,
)
from app.modules.memory.schemas import MemoryFactOp, MemoryFactUpdateResult
from app.tests.fakes import fake_session


def _op(op: str, match: str, quote: str | None) -> MemoryFactOp:
    return MemoryFactOp.model_validate(
        {"op": op, "confidence": 0.9, "match_text": match, "quote": quote}
    )


def _lines(*texts: str) -> list[SourceLine]:
    return [SourceLine(text=text, message_id=uuid4()) for text in texts]


@pytest.mark.parametrize(
    ("said", "quote", "kept"),
    [
        ("forget that I use React", "forget that I use React", True),
        ("I sold my car last week", "I sold my car", True),
        # No quote, or words the user never wrote: the model's own idea.
        ("what's a good pasta recipe", None, False),
        ("what's a good pasta recipe", "forget that I use React", False),
    ],
)
# A model's "mute" is read as a delete (owner, 2026-12-05): it needs the user's words too.
@pytest.mark.parametrize("op", ["delete", "mute"])
def test_a_model_removal_needs_the_users_words(said, quote, kept, op):
    writes, skipped = writes_from_ops(
        [_op(op, "User uses React", quote)],
        chat_id=uuid4(),
        explicit_remember=False,
        include_sensitive=True,
        min_confidence=0.5,
        transcript=f"User: {said}",
        sources=_lines(said),
    )
    assert bool(writes) is kept
    assert skipped == (0 if kept else 1)


def test_a_plain_words_edit_needs_no_quote():
    """On the Memory page the instruction is the user's own (``sources`` None)."""
    writes, _ = writes_from_ops(
        [_op("delete", "User uses React", None)],
        chat_id=None,
        explicit_remember=True,
        include_sensitive=True,
        min_confidence=0.0,
        transcript="User: remove the React fact",
    )
    assert [write.op for write in writes] == ["delete"]


def test_a_told_story_takes_no_saved_fact_away():
    """A story's delete, and its "mute" (read as a delete), are both dropped."""
    result = MemoryFactUpdateResult(
        conversation="story",
        ops=[
            _op("delete", "User works as a nurse", "my character quit her job"),
            _op("mute", "User lives in Denver", "she left Denver"),
            MemoryFactOp.model_validate(
                {"op": "add", "confidence": 0.9, "text": "User is a pilot", "quote": "a pilot"}
            ),
        ],
    )
    ops = told_as_story(result)
    assert [op.op for op in ops] == ["add"]
    assert ops[0].stated_as == "story"


def test_a_real_forget_in_a_story_chat_still_forgets_by_the_users_words():
    said = "Forget that I use React"
    snapshot = MemorySnapshot(
        memory_enabled=True,
        include_sensitive=True,
        existing_facts={uuid4(): "User uses React", uuid4(): "User uses React Native"},
        prompt_facts=[],
    )
    lines = f"User: {said}"
    writes, _ = compose_writes(
        snapshot,
        lines,
        Asks.of(lines),
        [],
        chat_id=uuid4(),
        from_history=False,
        min_confidence=0.5,
        sources=_lines(said),
        told_story=True,
    )
    assert [(write.op, write.match_text) for write in writes] == [("delete", "User uses React")]


def _row(text: str, *, sensitivity: str = "normal", importance: float = 0.5) -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid4(),
        type="fact",
        topic="notes",
        text=text,
        slot=None,
        sensitivity=sensitivity,
        importance=importance,
        last_confirmed_at=None,
    )


_ROWS = [
    _row("User works as a nurse"),
    _row("User is allergic to peanuts", sensitivity="health"),
    _row("User has type 1 diabetes", sensitivity="health", importance=1.0),
]


@pytest.mark.parametrize(
    ("sensitive", "all_to_model", "shown"),
    [
        (False, False, {"User works as a nurse", "User has type 1 diabetes"}),
        (True, False, {row.text for row in _ROWS}),
        # The Memory page's own edit shows every fact the page does.
        (False, True, {row.text for row in _ROWS}),
    ],
)
async def test_the_memory_model_reads_no_private_fact_the_switch_keeps_out(
    sensitive, all_to_model, shown
):
    from app.modules.memory.extraction_workflow import _snapshot

    user = MagicMock(
        memory_enabled=True,
        memory_include_sensitive=sensitive,
        memory_edited_at=None,
        memory_on_since=None,
    )
    with patch(
        "app.modules.memory.extraction_workflow.memories_repo.list_for_user",
        AsyncMock(return_value=_ROWS),
    ):
        snapshot = await _snapshot(fake_session(), user, all_to_model=all_to_model)

    assert {fact["text"] for fact in snapshot.prompt_facts} == shown
    # Every fact stays nameable: "forget my allergy" still finds the row.
    assert set(snapshot.existing_facts.values()) == {row.text for row in _ROWS}
    assert snapshot.include_sensitive is sensitive


@pytest.mark.parametrize(
    ("lines", "forget", "remember"),
    [
        # A forget beside a "remember …" drops only what it names (review, #2866).
        ("remember that my blood type is O+, and stop mentioning my job again", True, True),
        ("stop mentioning my job", True, False),
        ("forget my job", True, False),
        ("remember I like tea", False, True),
    ],
)
def test_a_forget_beside_a_remember_keeps_the_remember(lines, forget, remember):
    asks = Asks.of(lines)
    assert (asks.forget, asks.remember) == (forget, remember)
