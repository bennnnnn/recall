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
from app.modules.chat.prompt_constants.visuals import (
    PAINTING_NOT_NOW_NOTE,
    PAINTING_UNDER_WAY_NOTE,
)
from app.modules.chat.turn_prep.context import StreamContext
from app.modules.images.reply_picture import ReplyPicture
from app.services import quota as quota_service
from app.services.quota import counters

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
        "no_answer_photo": False,
    }
    fields.update(extra)
    return SimpleNamespace(**fields)


async def _paint(
    ctx: SimpleNamespace,
    written: str | None,
    *,
    label: str = "",
    not_now: str | None = None,
    shape: str | None = "none",
) -> list[dict[str, Any]]:
    started: list[dict[str, Any]] = []

    def start(_settings: Settings, **kwargs: Any) -> str:
        started.append(kwargs)
        return "picture"

    answer = (
        None
        if written is None
        else painted_ask.PaintingPrompt.model_validate(
            {"prompt": written, "label": label, "shape": shape}
        )
    )
    with (
        patch.object(painted_ask, "ask_read", AsyncMock(return_value=answer)),
        patch.object(ReplyPicture, "start", side_effect=start),
        patch.object(painted_ask, "can_use", lambda *_a: True),
        patch.object(painted_ask, "not_now", AsyncMock(return_value=not_now)),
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


@pytest.mark.parametrize(
    ("line", "shape", "expected"),
    [
        # Another language names the screen: the reading's shape (review 2 of #3042).
        ("dibújame un gato para mi pantalla de bloqueo", "tall", "9:16"),
        ("нарисуй кота для обоев на рабочий стол", "wide", "16:9"),
        # The reading decides: it names the shape the picture's own words ask for.
        ("paint a cat for my lock screen", "tall", "9:16"),
        ("dibújame un gato", "none", None),
        # Portrait is its own frame in every language; a shape worded the model's own way
        # costs only the shape (review of #3045).
        ("pinta a mi abuela en formato retrato", "portrait", "3:4"),
        ("hazlo vertical", "Tall", "9:16"),
        ("hazlo otra vez", "vertical", None),
        ("hazlo otra vez", None, None),
        # Another question's screen is no shape for the picture (review 2 of #3045).
        ("Can you whip up a dragon? Also, how do I change my lock screen?", "none", None),
    ],
)
async def test_a_painting_takes_the_shape_its_message_asks_for(
    line: str, shape: str | None, expected: str | None
) -> None:
    started = await _paint(_ctx(line, _read("everyday", "image")), "A cat.", shape=shape)
    assert [call["aspect_ratio"] for call in started] == [expected]
    # The prompt the reading wrote is kept, whatever the shape said.
    assert [call["prompt"] for call in started] == ["A cat."]


async def test_with_no_reading_the_english_words_name_the_shape() -> None:
    """No reading came back: the English reader names the shape (review 2 of #3045)."""
    started = await _paint(_ctx("paint a cat for my lock screen", _read("everyday", "image")), None)
    assert [call["aspect_ratio"] for call in started] == ["9:16"]


async def test_with_no_written_prompt_the_message_is_painted() -> None:
    started = await _paint(_ctx(_SOFIA_128, _read("everyday", "image")), None)
    assert [call["prompt"] for call in started] == [_SOFIA_128]
    assert [call["subject"] for call in started] == [_SOFIA_128]


@pytest.mark.asyncio
async def test_a_message_that_names_nothing_to_paint_paints_nothing() -> None:
    """ "can you make images?" used one of the day's pictures (live, 2026-12-28)."""
    ctx = _ctx("can you make images?", _read("everyday", "image"))
    before = list(ctx.prompt_messages)
    assert await _paint(ctx, "") == []
    assert ctx.reply_picture is None and ctx.prompt_messages == before


async def test_the_line_under_a_missed_picture_names_it_in_the_user_s_words() -> None:
    """The refusal line names the picture, never the English prompt (review of #2875)."""
    started = await _paint(
        _ctx(_SOFIA_127, _read("everyday", "image")),
        "A comic-style nurse superhero in a flowing red cape.",
        label="enfermera superheroína con capa",
    )
    assert [call["subject"] for call in started] == ["enfermera superheroína con capa"]


async def test_a_day_whose_pictures_are_used_says_so_and_paints_nothing() -> None:
    """Free's fourth picture of the day: no "here it is" over a refusal (review of #2875)."""
    ctx = _ctx(_SOFIA_128, _read("everyday", "image"))
    started = await _paint(ctx, "a nurse", label="enfermera con capa", not_now="daily_limit")
    assert started == []
    notes = [m["content"] for m in ctx.prompt_messages if m["role"] == "system"]
    assert PAINTING_NOT_NOW_NOTE in notes and PAINTING_UNDER_WAY_NOTE not in notes
    text, pictures = await ctx.reply_picture.attach("Vale.")
    assert pictures == [] and "enfermera con capa" in text and text.startswith("Vale.")


@pytest.mark.parametrize(
    ("subject", "picture", "extra"),
    [
        ("everyday", "photo", {}),  # a photo is looked up, never painted
        ("everyday", "none", {}),
        ("maths", "diagram", {}),  # the app draws a maths figure itself
        ("everyday", "image", {"picture_declined": True}),
        ("everyday", "image", {"reply_picture": "multi-part"}),
        ("everyday", "image", {"user": None}),
        # A selfie an earlier turn sent, put back into its own message (review of #2875).
        (
            "everyday",
            "image",
            {
                "prompt_messages": [
                    {"role": "system", "content": "Rules."},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "aquí estoy"},
                            {"type": "image_url", "image_url": {"url": "data:image/png;base64,"}},
                        ],
                    },
                    {"role": "assistant", "content": "¡Hola!"},
                    {"role": "user", "content": "ahora conviérteme en un superhéroe"},
                ]
            },
        ),
        # A selfie sent with "conviérteme en un superhéroe" (review of #2875).
        (
            "everyday",
            "image",
            {
                "prompt_messages": [
                    {"role": "system", "content": "Rules."},
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": "conviérteme en un superhéroe"},
                            {"type": "image_url", "image_url": {"url": "data:image/png;base64,"}},
                        ],
                    },
                ]
            },
        ),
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


@pytest.mark.parametrize(
    ("taken", "spend", "code"),
    [(3, False, "daily_limit"), (2, True, "spend_cap"), (2, False, None)],
)
async def test_not_now_reads_the_day_s_pictures_and_the_spend_cap(
    taken: int, spend: bool, code: str | None
) -> None:
    user = SimpleNamespace(id=uuid4(), plan="free", locale="es")
    with (
        patch.object(counters, "unlimited", lambda *_a: False),
        patch.object(counters, "limit", lambda *_a: 3),
        patch.object(counters, "used", AsyncMock(return_value=taken)),
        patch.object(quota_service, "global_spend_exceeded", AsyncMock(return_value=spend)),
        patch.object(quota_service, "user_spend_reached", lambda: False),
    ):
        assert await painted_ask.not_now(Settings(), cast(Any, user), cast(Any, object())) == code


@pytest.mark.parametrize("instant", [None, "4"])
async def test_the_reply_path_paints_only_a_reply_still_to_write(
    monkeypatch: pytest.MonkeyPatch, instant: str | None
) -> None:
    """``stream_pipeline._produce_reply`` asks for the painting after the read is applied,
    and an instant reply asks for none (review of #2875)."""
    from redis.asyncio import Redis

    from app.modules.chat.transport import stream_pipeline
    from app.modules.chat.transport.stream_accum import StreamAccum
    from app.tests.modules.chat.chat_test_support import turn_deps
    from app.tests.modules.chat.test_decided_photo_and_draft import _read as _settled
    from app.tests.modules.chat.test_decided_photo_and_draft import _turn

    painted: list[StreamContext] = []

    async def no_tool_loop(*_args: Any, **_kwargs: Any) -> None:
        return None

    async def reply(*_args: Any, **_kwargs: Any) -> Any:
        yield "Aquí la tienes."

    async def paint(ctx: StreamContext, _settings: Settings) -> None:
        painted.append(ctx)

    monkeypatch.setattr(stream_pipeline, "run_tool_loop_path", no_tool_loop)
    monkeypatch.setattr(stream_pipeline, "run_llm_token_stream", reply)
    monkeypatch.setattr(stream_pipeline, "paint_what_the_read_asks", paint)
    ctx = _turn("hazme un dibujo de un gato astronauta", _settled(picture="image"), "Rules.", [])
    ctx.instant_reply = instant
    settings = Settings(image_search_enabled=False)
    tokens = [
        token
        async for token in stream_pipeline._produce_reply(
            turn_deps(), cast(Redis, None), settings, ctx, usage={}, accum=StreamAccum(),
            should_cancel=None, outcome=None, on_status=None, on_reasoning=None,
        )
    ]  # fmt: skip
    assert tokens
    assert painted == ([] if instant else [ctx])


async def test_an_outage_paints_nothing_and_leaves_the_reply_alone() -> None:
    """The day's pictures or the spend can't be read: no painting, no note, the reply as
    before (``test_spend_cap_outages``)."""
    from app.exceptions import RedisUnavailableError

    ctx = _ctx("hazme un dibujo de un gato astronauta", _read("everyday", "image"))
    before = list(ctx.prompt_messages)
    with (
        patch.object(painted_ask, "ask_read", AsyncMock(return_value=None)),
        patch.object(painted_ask, "not_now", AsyncMock(side_effect=RedisUnavailableError())),
        patch.object(painted_ask, "can_use", lambda *_a: True),
        patch.object(painted_ask, "get_redis_client", lambda: object()),
    ):
        await painted_ask.paint_what_the_read_asks(cast(StreamContext, ctx), Settings())
    assert ctx.reply_picture is None and not ctx.no_answer_photo
    assert ctx.prompt_messages == before
