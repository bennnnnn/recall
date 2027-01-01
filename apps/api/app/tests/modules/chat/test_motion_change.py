"""The read selects an operation. Only a checked exchange supplies the data."""

import asyncio
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.core.readings import begin_turn
from app.modules.chat.decision import motion_change
from app.modules.chat.decision.motion_change import MotionPick, changed_motion
from app.modules.chat.turn_prep import augment
from app.modules.chat.turn_prep.augment import _turn_followup
from app.modules.chat.turn_prep.reading import read_turn_message
from app.modules.chat.turn_prep.request import TurnRequest
from app.services.subjects.registry import motion_change_options

_PROBLEM = (
    "A cart of mass 2 kg moving right at 6 m/s collides with a stationary cart of mass 4 kg. "
    "They stick together. What is their velocity after impact?"
)
_CHANGE = "Reverse the incoming motion while retaining all other data. Show it again."
_SAVED = "```answer\nverified: true\n" + r"2\,\mathrm{m/s}\ \text{right}" + "\n```"
_CHAT = [("user", _PROBLEM), ("assistant", _SAVED)]


async def _read(line: str) -> TurnRequest:
    """The turn's request, its message read in the pool as a turn reads it."""
    request = TurnRequest(
        user_id=uuid4(),
        chat_id=uuid4(),
        content=line,
        model="test",
        client_timezone=None,
        client_location=None,
        client_latitude=None,
        client_longitude=None,
        recent_messages=[*_CHAT, ("user", line)],
    )
    await read_turn_message(line, request.recent_messages or [], Settings())
    return request


@pytest.mark.asyncio
async def test_motion_edit_goes_back_through_the_subject_as_a_complete_problem() -> None:
    begin_turn()
    request = await _read(_CHANGE)
    pick = AsyncMock(return_value=MotionPick(change="reverse", animate=True))
    with patch.object(motion_change, "ask_read", pick):
        followup, _ = await _turn_followup(
            request, Settings(referent_read_enabled=True), [], small_talk=False
        )
    pick.assert_awaited_once()
    assert followup.asked == _PROBLEM.replace("right", "left") + " Animate the collision."


@pytest.mark.asyncio
async def test_a_new_number_or_unchecked_reply_cannot_reuse_the_old_motion() -> None:
    begin_turn()
    settings = Settings(referent_read_enabled=True)
    with patch.object(motion_change, "ask_read", new_callable=AsyncMock) as read:
        assert await changed_motion(settings, "Now reverse it with a 7 kg cart", _CHAT) is None
        for reply in (
            "",
            _SAVED.replace("true", "false"),
            _SAVED.replace("2", "5"),
            _SAVED + _SAVED,
        ):
            assert motion_change_options([("user", _PROBLEM), ("assistant", reply)]) is None
        assert motion_change_options([*_CHAT, ("user", "hi"), ("assistant", "Hi!")]) is None
        read.assert_not_awaited()
        read.return_value = MotionPick(change="other", animate=True)
        assert await changed_motion(settings, "Reverse the video playback", _CHAT) is None
        read.assert_awaited_once()


@pytest.mark.asyncio
async def test_the_change_read_holds_up_no_other_follow_up() -> None:
    begin_turn()
    started = asyncio.Event()

    async def change(*_: object) -> None:
        # Done only once the next read has started: one after the other would never end.
        await asyncio.wait_for(started.wait(), 5)

    async def referent(*_: object, **__: object) -> None:
        started.set()

    settings = Settings(referent_read_enabled=True)
    request = await _read("and then?")
    with (
        patch.object(augment, "changed_motion", change),
        patch.object(augment, "referent_for_turn", referent),
    ):
        followup, _ = await _turn_followup(request, settings, [], small_talk=False)
    assert followup.asked is None
