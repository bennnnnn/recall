"""A photo the turn's read says was asked for, which no lookup answered, opens the reply
(``chat.photo_asked``)."""

from __future__ import annotations

from typing import Any

import pytest

from app.modules.chat.decision.decided_turn import decide_from_the_read
from app.modules.chat.prompt_constants.visuals import PHOTO_ASKED_NOTE
from app.tests.fakes import isolated_settings
from app.tests.modules.chat.test_decided_photo_and_draft import _read, _turn

_SETTINGS = isolated_settings(image_search_enabled=True)
# aisha#51 (500-turn chat test, 2026-12-03): the read said photo, the words found no lookup,
# and the reply said "I can't draw or show you a picture here".
_ASKED = (
    "ok 185 it is. random q, can you show me a picture of the Entoto mountains near addis? "
    "i miss home lol"
)


def _noted(ctx: Any) -> bool:
    return any(PHOTO_ASKED_NOTE in str(m.get("content")) for m in ctx.prompt_messages)


@pytest.mark.asyncio
async def test_a_photo_the_read_says_was_asked_opens_the_reply() -> None:
    ctx = _turn(_ASKED, _read(picture="photo", seen=True), "rules", [])
    ctx.no_answer_photo = True
    await decide_from_the_read(ctx, _SETTINGS)
    assert _noted(ctx)
    assert ctx.no_answer_photo is False


@pytest.mark.parametrize("picture", ["none", "image", "graph"])
@pytest.mark.asyncio
async def test_no_photo_asked_adds_no_note(picture: str) -> None:
    ctx = _turn(_ASKED, _read(picture=picture), "rules", [])
    await decide_from_the_read(ctx, _SETTINGS)
    assert not _noted(ctx)


@pytest.mark.asyncio
async def test_a_lookup_that_found_none_is_not_asked_again() -> None:
    ctx = _turn(_ASKED, _read(picture="photo"), "rules", [])
    ctx.photo_missed = True
    await decide_from_the_read(ctx, _SETTINGS)
    assert not _noted(ctx)


@pytest.mark.asyncio
async def test_a_message_of_several_requests_keeps_its_own_contract() -> None:
    line = "Show me a photo of Marie Curie and calculate the molar mass of NaCl."
    ctx = _turn(line, _read(picture="photo"), "rules", [])
    await decide_from_the_read(ctx, _SETTINGS)
    assert not _noted(ctx)
