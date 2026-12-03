"""A forget drops only the user's past-chat lines that say what it names.

The review of #2777 (text-embedding-3-small on real lines): whole lines and a 0.4 bar
deleted "I got promoted to shift lead" for "forget the wifi thing", "my laptop battery dies
fast" for "my laptop wifi keeps dropping", "hotel wifi" for "my wifi password" and "I like
this stuff" for "forget about that stuff". A line goes only at erase's 0.5 bar and with every
content word of a phrase the user said; measured on the reviewer's cases and the 590-turn
personas' 564 user lines: no line about anything else deleted, misses kept.
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.modules.memory import forget_lines
from app.tests.fakes import FakeSessionCM, fake_session

_ON = Settings(chat_history_rag_enabled=True)


@pytest.mark.parametrize(
    ("line", "model_words", "named"),
    [
        (
            "forget that my laptop wifi keeps dropping",
            "laptop wifi keeps dropping",
            ["laptop wifi keeps dropping", "my laptop wifi keeps dropping"],
        ),
        # The line itself is never the phrase, and words it does not hold are not taken.
        ("ok. also forget the thing about my niece doing physics", "", []),
        ("ok. also forget the thing about my niece doing physics", "niece's homework", []),
        # A pointer names nothing to look for.
        ("forget about that stuff", "that stuff", []),
        ("delete that from your memory pls", "", []),
    ],
)
def test_a_forget_names_only_a_phrase_of_its_own_words(line, model_words, named) -> None:
    assert forget_lines.named_phrases(line, model_words) == named


_NEAR = [
    (uuid4(), "User: ok. random q, my wifi keeps dropping on my laptop but my phone is fine"),
    (uuid4(), "User: my laptop battery dies fast"),
    (uuid4(), "User: we stayed somewhere with terrible hotel wifi"),
]


async def _purge(phrases: list[str], near: list, settings: Settings = _ON) -> tuple[int, AsyncMock]:
    drop = AsyncMock()
    reads = AsyncMock(return_value=near)
    with (
        patch.object(forget_lines, "SessionLocal", lambda: FakeSessionCM(fake_session())),
        patch("app.gateways.embedding_gateway.embed_text", AsyncMock(return_value=[0.1, 0.2])),
        patch("app.modules.conversation.history_rag.user_lines_near", reads),
        patch("app.modules.conversation.history_rag.forget_snippets", drop),
    ):
        removed = await forget_lines.forget_said_lines(settings, uuid4(), phrases)
    if reads.await_args is not None:
        assert reads.await_args.kwargs["min_similarity"] == forget_lines.MIN_SIMILARITY == 0.5
    return removed, drop


async def test_a_near_line_goes_only_when_it_says_every_word_of_the_phrase() -> None:
    removed, drop = await _purge(["laptop wifi keeps dropping"], _NEAR)
    assert removed == 1
    assert drop.await_args is not None
    assert drop.await_args.args[2] == [_NEAR[0][0]]


async def test_nothing_goes_with_recall_off_or_no_phrase() -> None:
    assert (await _purge(["laptop wifi"], _NEAR, Settings(chat_history_rag_enabled=False)))[0] == 0
    assert (await _purge([], _NEAR))[0] == 0


async def test_a_failed_embed_drops_nothing_and_never_raises() -> None:
    drop = AsyncMock()
    with (
        patch("app.gateways.embedding_gateway.embed_text", AsyncMock(side_effect=RuntimeError)),
        patch("app.modules.conversation.history_rag.forget_snippets", drop),
    ):
        assert await forget_lines.forget_said_lines(_ON, uuid4(), ["laptop wifi"]) == 0
    drop.assert_not_awaited()
