"""Who Recall says it is: a learning app's AI, never "the one who remembers your stuff".

From the round-2 live chats (2026-12-06): "who's ur gf" got "I'm way too busy being the one
who remembers your stuff" (jordan#2) and "bet that ur dumber than chatgpt" got "the guy who
remembers your calculus drama" (jordan#51); the owner's rule (2026-11-30) is that Recall is a
learning app that helps with everything, memory one feature. And asked about a problem set in
another chat, a reply said "yo no tengo conversaciones anteriores a esta" (sofia#100): the
prompt said nothing of the user's other chats. The identity rides the first system message of
every turn, so every model on every path reads both.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.modules.chat.prompt_constants.capabilities import CAPABILITIES_FORMAT_HINT
from app.modules.chat.prompt_constants.conversation import ASSISTANT_IDENTITY
from app.modules.chat.prompt_constants.privacy import PRIVACY_HINT
from app.modules.chat.prompt_constants.voice import VOICE_TURN_NOTE
from app.tests.modules.chat.test_prompt_cache_layout import _real_prompt


def test_the_identity_is_a_learning_app_with_memory_one_feature() -> None:
    assert ASSISTANT_IDENTITY.startswith("You are ")
    assert "learning app" in ASSISTANT_IDENTITY
    assert "personal AI assistant" not in ASSISTANT_IDENTITY
    assert "small extra" in ASSISTANT_IDENTITY
    assert "remembering them" in ASSISTANT_IDENTITY


def test_the_identity_says_other_chats_are_kept_though_unseen() -> None:
    assert "other chats" in ASSISTANT_IDENTITY
    assert "never that chats aren't kept or there are none" in ASSISTANT_IDENTITY  # safety phrase
    assert "never guess" in ASSISTANT_IDENTITY


def test_who_are_you_and_what_can_you_do_lead_with_learning() -> None:
    assert "persistent memory" not in CAPABILITIES_FORMAT_HINT
    assert "Lead with learning" in CAPABILITIES_FORMAT_HINT
    assert "learning app" in PRIVACY_HINT


def test_live_talk_is_the_same_learning_app() -> None:
    """Live talk runs the chat's own turn: its note names no other assistant."""
    assert "You are" not in VOICE_TURN_NOTE
    assert "personal voice assistant" not in VOICE_TURN_NOTE


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "history"),
    [
        (
            "lol ok customer service mode. who's ur gf",
            (("user", "yo"), ("assistant", "Hey Jordan! What can I help you with today? 😊")),
        ),
        ("bet that ur dumber than chatgpt", ()),
        (
            "vaya. en el turno 6 de otro chat me pusiste problemas con amoxicilina mg/kg y "
            "ahora no? bueno da igual, 15 mg/kg de paracetamol, 19 kg son 285 mg, con jarabe "
            "de 100 mg/mL cuántos mL son?",
            (),
        ),
    ],
)
async def test_the_failing_turns_open_on_the_identity(text: str, history: Any) -> None:
    messages: list[dict[str, Any]] = await _real_prompt(text, history)
    assert messages[0]["content"].startswith(ASSISTANT_IDENTITY)
