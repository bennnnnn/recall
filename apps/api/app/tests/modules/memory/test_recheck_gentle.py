"""By default the recheck mutes only a saved fact both reads call about the world.

The owner's dev account (2026-11-30): the strict checks would have muted 14 of 21 facts,
many plainly true, for the shape of their quote, and two runs disagreed. A saved fact is
held to the quote checks a new extraction gets only when ``--strict`` asks; by default the
model reads the fact's own sentence (``world_facts``), never the line it came from.
"""

from __future__ import annotations

from dataclasses import astuple
from datetime import UTC, datetime
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.gateways import litellm_gateway
from app.modules.memory import sentence_reads, world_facts
from app.modules.memory.lasting_facts import _Kinds
from app.modules.memory.recheck import SavedFact, _gentle_verdicts
from app.modules.memory.world_facts import _Abouts, in_every_read

_NOW = datetime(2026, 11, 30, tzinfo=UTC)
# The owner's facts the strict checks would have muted, and the one about the lake.
_OWNERS = {
    "User speaks Amharic": "user",
    "User grew up on the Zege peninsula": "user",
    "User aspires to start a fishing company": "user",
    "User prefers brief replies": "user",
    "Lake Tana becomes muddy in winter": "world",
}


def _abouts(*labels: str | None) -> _Abouts:
    return _Abouts.model_validate(
        {"facts": [{"fact": n, "about": label} for n, label in enumerate(labels, 1) if label]}
    )


@pytest.mark.parametrize(
    ("reads", "expected"),
    [
        ([_abouts("world", "user"), _abouts("world", "user")], [True, False]),
        # The reads disagree: kept.
        ([_abouts("world", "user"), _abouts("user", "user")], [False, False]),
        # A read skipped the fact, or wrote no label it knows: kept.
        ([_abouts("world", "world"), _abouts(None, "world")], [False, True]),
        (
            [_abouts("world"), _Abouts.model_validate({"facts": [{"fact": 1, "about": "lake"}]})],
            [False],
        ),
        # A read that failed, or only one read: nothing is muted.
        ([_abouts("world"), None], [False]),
        ([_abouts("world")], [False]),
    ],
)
def test_a_fact_is_about_the_world_only_when_every_read_says_so(
    reads: list[_Abouts | None], expected: list[bool]
) -> None:
    assert in_every_read(len(expected), reads) == expected


def _saved(text: str) -> SavedFact:
    return SavedFact(
        id=uuid4(), text=text, created_at=_NOW, confirmed_at=_NOW, source_chat_id=uuid4()
    )


@pytest.mark.asyncio
async def test_the_owners_true_facts_are_kept_and_the_lake_is_muted() -> None:
    facts = [_saved(text) for text in _OWNERS]
    calls: list[dict[str, Any]] = []

    async def complete(**call: Any) -> _Abouts | _Kinds:
        if issubclass(call["schema"], _Kinds):
            # The passing-and-sexual read (``lasting_facts``): every fact lasts.
            return _Kinds.model_validate(
                {"facts": [{"fact": n, "lasting": "lasting"} for n in range(1, len(facts) + 1)]}
            )
        calls.append(call)
        return _abouts(*_OWNERS.values())

    with patch.object(litellm_gateway, "complete_structured", AsyncMock(side_effect=complete)):
        verdicts = await _gentle_verdicts(Settings(), facts)

    assert {verdict.fact.text: verdict.keep for verdict in verdicts} == {
        text: about == "user" for text, about in _OWNERS.items()
    }
    # Two reads of the facts' own sentences: no chat line is sent.
    assert len(calls) == sentence_reads.READS
    read = calls[0]["messages"][1]["content"]
    assert all(text in read for text in _OWNERS)
    assert "User:" not in read
    # Gentle never writes a source or slot back.
    assert all((verdict.read, verdict.slot) == (False, None) for verdict in verdicts)


@pytest.mark.asyncio
async def test_a_fact_the_user_asked_to_remember_is_never_muted_as_the_worlds() -> None:
    from types import SimpleNamespace

    from app.modules.memory import recheck
    from app.modules.memory.ops import EXPLICIT_IMPORTANCE
    from app.tests.fakes import FakeSessionCM, fake_session

    asked = SavedFact(
        id=uuid4(),
        text="Lake Tana becomes muddy in winter",
        created_at=_NOW,
        confirmed_at=_NOW,
        source_chat_id=uuid4(),
        importance=EXPLICIT_IMPORTANCE,
    )
    session = fake_session()
    session.get.return_value = SimpleNamespace(
        locale="en", memory_edited_at=None, memory_on_since=None
    )
    # The fact's row as the loader reads it.
    session.execute.return_value = MagicMock(all=MagicMock(return_value=[astuple(asked)]))
    world = AsyncMock(side_effect=lambda _settings, texts: [True for _ in texts])
    with (
        patch.object(recheck, "SessionLocal", side_effect=lambda: FakeSessionCM(session)),
        patch.object(world_facts, "about_the_world", world),
    ):
        verdicts = await recheck.recheck_user(Settings(), uuid4())
    assert [(verdict.keep, verdict.reason) for verdict in verdicts] == [
        (True, "the user asked to remember it")
    ]
    # Not even read: the user's ask decides.
    assert world.await_args is not None
    assert world.await_args.args[1] == []


@pytest.mark.asyncio
async def test_the_gentle_pass_labels_a_fact_every_read_calls_sexual_private() -> None:
    facts = [_saved("User wants to bust a nut"), _saved("User speaks Amharic")]

    async def complete(**call: Any) -> _Abouts | _Kinds:
        if issubclass(call["schema"], _Kinds):
            return _Kinds.model_validate(
                {
                    "facts": [
                        {"fact": 1, "lasting": "lasting", "sexual": True},
                        {"fact": 2, "lasting": "lasting"},
                    ]
                }
            )
        return _abouts("user", "user")

    with patch.object(litellm_gateway, "complete_structured", AsyncMock(side_effect=complete)):
        verdicts = await _gentle_verdicts(Settings(), facts)

    by_text = {verdict.fact.text: verdict for verdict in verdicts}
    assert by_text["User wants to bust a nut"].private is True
    assert by_text["User wants to bust a nut"].keep is True
    assert by_text["User speaks Amharic"].private is False
