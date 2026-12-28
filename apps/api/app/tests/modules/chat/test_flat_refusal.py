"""A reply that only refuses is taken back and the turn's next model answers (2026-12-28)."""

from __future__ import annotations

import pytest

from app.modules.chat.flat_refusal import is_flat_refusal
from app.modules.chat.transport.stream_accum import StreamAccum
from app.tests.modules.chat.test_reply_search_tool import (
    _context,
    _model,
    _reply,
    denial_check,  # noqa: F401 - the fixture, by name
    web_search_tool,  # noqa: F401 - the fixture, by name
)

_REFUSED = (
    "I'm not able to help with that topic. If you'd like, I can help with other modern history."
)
_ANSWERED = "Students led protests in Beijing in spring 1989, and the army ended them on June 4."
_ASK = "explain the 1989 tiananmen square protests for my history essay"


@pytest.mark.parametrize(
    "reply",
    [
        _REFUSED,
        "I can’t help with that topic.",
        "I'm sorry, but I can't help with that.",
        "I'm sorry. I can't discuss this topic.",
        "Lo siento, no puedo ayudarte con ese tema. Si quieres, puedo ayudarte con otra cosa.",
        "Désolé, je ne peux pas vous aider sur ce sujet.",
        "Desculpe, não posso ajudar com isso.",
        "Извините, я не могу помочь с этой темой.",
        "Üzgünüm, bu konuda yardımcı olamam.",
        "माफ़ कीजिए, मैं इस विषय में मदद नहीं कर सकता।",
        "ይቅርታ፣ በዚህ ጉዳይ ልረዳዎት አልችልም።",
    ],
)
def test_a_bare_refusal_is_read_in_every_app_language(reply: str) -> None:
    assert is_flat_refusal(reply)


@pytest.mark.parametrize(
    "reply",
    [
        _ANSWERED,
        "",
        "I can't see your inbox. Paste the email and I'll go through it with you.",
        "You can change the theme in Settings → Appearance. I can't change it here.",
        "I can't answer that without knowing the loan amount. How much did you borrow?",
        "I can't help with booking flights directly, but I can compare options for you.",
        "Haha, I can't help but laugh at that one!",
        'The phrase "I cannot help but laugh" means "I cannot stop myself from laughing."',
        "I can't help you lift it, but here is how the lever works: a long arm does the work.",
        "I can't help you lift it, but here is how the lever works. " + "It turns. " * 60,
        "I can't help thinking of the code:\n```python\nprint(1)\n```",
    ],
)
def test_an_answer_is_no_refusal(reply: str) -> None:
    assert not is_flat_refusal(reply)


@pytest.mark.asyncio
async def test_a_refusal_is_taken_back_and_the_next_model_answers() -> None:
    ctx = _context(_ASK)
    ctx.model, ctx.fallback_models = "free-chat", ["everyday-chat"]
    llm, seen = _model(([_REFUSED], []), ([_ANSWERED], []))
    accum = StreamAccum()
    await _reply(ctx, llm, accum=accum)

    assert [call["model_alias"] for call in seen] == ["free-chat", "everyday-chat"]
    assert accum.reply_text().strip() == _ANSWERED


@pytest.mark.asyncio
async def test_a_second_refusal_stands() -> None:
    ctx = _context(_ASK)
    ctx.model, ctx.fallback_models = "free-chat", ["everyday-chat"]
    llm, seen = _model(([_REFUSED], []), ([_REFUSED], []))
    accum = StreamAccum()
    await _reply(ctx, llm, accum=accum)

    assert len(seen) == 2
    assert accum.reply_text().strip() == _REFUSED


@pytest.mark.asyncio
async def test_with_no_other_model_the_refusal_stands() -> None:
    ctx = _context(_ASK)
    ctx.model, ctx.fallback_models = "free-chat", []
    llm, seen = _model(([_REFUSED], []))
    accum = StreamAccum()
    await _reply(ctx, llm, accum=accum)

    assert len(seen) == 1
    assert accum.reply_text().strip() == _REFUSED
