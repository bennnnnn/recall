"""A painting the turn's read asks for is painted whatever language asks (``chat.painted_ask``).

Round 2 (sofia, 2026-12-06): "hazme un dibujo de una enfermera superheroína con capa" and
"genera una imagen de una enfermera superheroína con capa" were read as asking for a picture,
the intercept's words found none, and the reply said "No puedo generar imágenes" (#127, #128);
the same ask in English was painted (#129).
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.modules.chat import painted_ask
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.prompt_constants.visuals import PAINTING_UNDER_WAY_NOTE
from app.modules.chat.turn_prep.context import StreamContext
from app.modules.images.reply_picture import ReplyPicture

_SOFIA_127 = (
    "vale gracias. ahora una tontería: hazme un dibujo de una enfermera superheroína con capa, "
    "para ponerlo en la taquilla 😂"
)
_SOFIA_128 = "genera una imagen de una enfermera superheroína con capa"


def _read(subject: str, picture: str) -> asyncio.Future[TurnDecision | None]:
    future: asyncio.Future[TurnDecision | None] = asyncio.get_running_loop().create_future()
    future.set_result(
        TurnDecision.model_validate({"live": False, "subject": subject, "picture": picture})
    )
    return future


def _ctx(line: str, read: asyncio.Future[TurnDecision | None], **extra: Any) -> SimpleNamespace:
    fields: dict[str, Any] = {
        "live_read": read,
        "user_message_content": line,
        "recent_messages": [],
        "prompt_messages": [
            {"role": "system", "content": "Rules."},
            {"role": "user", "content": line},
        ],
        "user": SimpleNamespace(id=uuid4(), plan="pro", locale="en"),
        "chat_id": uuid4(),
        "verified_subject": None,
        "reply_picture": None,
        "picture_declined": False,
        "instant_reply": None,
        "no_answer_photo": False,
    }
    fields.update(extra)
    return SimpleNamespace(**fields)


async def _paint(ctx: SimpleNamespace, written: str | None) -> list[dict[str, Any]]:
    started: list[dict[str, Any]] = []

    def start(_settings: Settings, **kwargs: Any) -> str:
        started.append(kwargs)
        return "picture"

    answer = None if written is None else painted_ask.PaintingPrompt(prompt=written)
    with (
        patch.object(painted_ask, "ask_read", AsyncMock(return_value=answer)),
        patch.object(ReplyPicture, "start", side_effect=start),
        patch.object(painted_ask, "can_use", lambda *_a: True),
    ):
        await painted_ask.paint_what_the_read_asks(cast(StreamContext, ctx), Settings())
    return started


@pytest.mark.parametrize("line", [_SOFIA_127, _SOFIA_128])
async def test_a_picture_the_read_asks_for_is_painted_in_any_language(line: str) -> None:
    ctx = _ctx(line, _read("everyday", "image"))
    prompt = "A comic-style nurse superhero in a flowing red cape."
    started = await _paint(ctx, prompt)
    assert [call["prompt"] for call in started] == [prompt]
    assert ctx.reply_picture == "picture" and ctx.no_answer_photo is True
    notes = [m["content"] for m in ctx.prompt_messages if m["role"] == "system"]
    assert PAINTING_UNDER_WAY_NOTE in notes
    assert ctx.prompt_messages[-1] == {"role": "user", "content": line}


async def test_with_no_written_prompt_the_message_is_painted() -> None:
    started = await _paint(_ctx(_SOFIA_128, _read("everyday", "image")), None)
    assert [call["prompt"] for call in started] == [_SOFIA_128]


@pytest.mark.parametrize(
    ("subject", "picture", "extra"),
    [
        ("everyday", "photo", {}),  # a photo is looked up, never painted
        ("everyday", "none", {}),
        ("maths", "diagram", {}),  # the app draws a maths figure itself
        ("everyday", "image", {"picture_declined": True}),
        ("everyday", "image", {"reply_picture": "multi-part"}),
        ("everyday", "image", {"instant_reply": "Done."}),
        ("everyday", "image", {"user": None}),
    ],
)
async def test_nothing_else_is_painted(subject: str, picture: str, extra: dict[str, Any]) -> None:
    ctx = _ctx(_SOFIA_128, _read(subject, picture), **extra)
    before = list(ctx.prompt_messages)
    assert await _paint(ctx, "a nurse") == []
    assert ctx.prompt_messages == before


async def test_no_read_paints_nothing() -> None:
    ctx = _ctx(_SOFIA_128, None)  # type: ignore[arg-type]
    assert await _paint(ctx, "a nurse") == []


async def test_painting_switched_off_paints_nothing() -> None:
    ctx = _ctx(_SOFIA_128, _read("everyday", "image"))
    settings = Settings(image_generation_enabled=False)
    with patch.object(ReplyPicture, "start") as start:
        await painted_ask.paint_what_the_read_asks(cast(StreamContext, ctx), settings)
    start.assert_not_called()
