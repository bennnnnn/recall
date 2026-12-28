"""The search eval answers a regenerated turn at the app's pace for it (``regenerate_pace``):
the reply's call is asked only when no read answered, so on Auto an unclaimed line runs on the
quick model with thinking off, and a claimed one escalates. It measured every regenerate
escalated, a call the app no longer makes (review 2 of #3063)."""

from __future__ import annotations

from typing import Any
from unittest.mock import patch

import pytest

from app.models.routing_lanes import ROUTING
from app.tests.behavior import search_need_eval
from app.tests.behavior.search_need_eval import Turn

_AUTO = "everyday-chat"


async def _calls(
    mode: str, *, claimed: bool, regenerate: bool = True, model: str | None = None
) -> list[tuple[str, bool]]:
    turn = Turn(
        id="t", area="a", live=False, prompt="How to check battery health?", regenerate=regenerate
    )
    calls: list[tuple[str, bool]] = []

    async def prompts(*_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"t": (_AUTO, [], [], claimed)}

    async def no_read(*_args: Any) -> tuple[bool, str, float, Any]:
        return False, "", 0.1, None

    async def searches(_settings: Any, used: str, *_args: Any, again: bool) -> tuple[bool, str]:
        calls.append((used, again))
        return False, ""

    with (
        patch.object(search_need_eval, "reply_prompts", prompts),
        patch.object(search_need_eval, "read_once", no_read),
        patch.object(search_need_eval, "reply_searches", searches),
    ):
        await search_need_eval.measure(mode, [turn], 1, model)
    return calls


@pytest.mark.parametrize("mode", ["reply", "turn"])
@pytest.mark.asyncio
async def test_an_unclaimed_regenerate_runs_quick(mode: str) -> None:
    assert await _calls(mode, claimed=False) == [(ROUTING.regenerate_everyday, False)]


@pytest.mark.parametrize("mode", ["reply", "turn"])
@pytest.mark.asyncio
async def test_a_claimed_regenerate_escalates_on_its_own_model(mode: str) -> None:
    assert await _calls(mode, claimed=True) == [(_AUTO, True)]


@pytest.mark.asyncio
async def test_a_first_answer_and_a_picked_model_are_never_paced() -> None:
    assert await _calls("reply", claimed=False, regenerate=False) == [(_AUTO, False)]
    assert await _calls("reply", claimed=False, model="smart-chat") == [("smart-chat", True)]
