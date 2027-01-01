"""The read selects an operation. Only a checked exchange supplies the data."""

from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.core.readings import begin_turn
from app.modules.chat.decision import motion_change
from app.modules.chat.decision.motion_change import MotionPick, changed_motion
from app.modules.chat.turn_prep.augment import _turn_followup
from app.modules.chat.turn_prep.request import TurnRequest
from app.services.subjects.registry import motion_change_options

_PROBLEM = (
    "A cart of mass 2 kg moving right at 6 m/s collides with a stationary cart of mass 4 kg. "
    "They stick together. What is their velocity after impact?"
)
_CHANGE = "Reverse the incoming motion while retaining all other data. Show it again."
_SAVED = "```answer\nverified: true\n" + r"2\,\mathrm{m/s}\ \text{right}" + "\n```"
_CHAT = [("user", _PROBLEM), ("assistant", _SAVED)]


@pytest.mark.asyncio
async def test_motion_edit_goes_back_through_the_subject_as_a_complete_problem() -> None:
    begin_turn()
    request = TurnRequest(
        user_id=uuid4(),
        chat_id=uuid4(),
        content=_CHANGE,
        model="test",
        client_timezone=None,
        client_location=None,
        client_latitude=None,
        client_longitude=None,
        recent_messages=[*_CHAT, ("user", _CHANGE)],
    )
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
