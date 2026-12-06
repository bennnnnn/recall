"""A live dictation's recorded clip is paid for by its take, never twice.

The phone records from the tap, before the take's call is up, and uploads that clip with
the take's id (owner, 2026-12-05: nothing said while the call connects is lost). The clip
takes the take's own voice input (``dictation.claim_slot``): one take, one of the day's
voice inputs, whether its words came over the call, from the clip, or both.
"""

from __future__ import annotations

import base64
from collections.abc import Callable, Iterator
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import Settings
from app.core.deps import get_current_user
from app.modules.speech import dictation
from app.services.quota import counters
from app.tests.api_support import api_user
from app.tests.modules.speech.test_dictation import _HEADERS, _SETTINGS, Dictation, _harness

_CLIP = base64.b64encode(b"fake-m4a-audio").decode("ascii")
_CLIP_USD = 0.0021


@pytest.fixture
def dic() -> Iterator[Dictation]:
    yield from _clip_harness(_SETTINGS)


def _clip_harness(settings: Settings) -> Iterator[Dictation]:
    for state in _harness("pro", settings):

        async def transcribe(
            *_args: Any,
            on_call: Callable[[], None] | None = None,
            on_spend: Callable[[float], None] | None = None,
            **_kwargs: Any,
        ) -> str:
            if on_call is not None:
                on_call()
            if on_spend is not None:
                on_spend(_CLIP_USD)
            return "hello there"

        with (
            patch("app.modules.speech.api.get_redis_client", return_value=state.redis),
            patch("app.modules.speech.api.speech_service.transcribe_audio", transcribe),
        ):
            yield state


def _clip(dic: Dictation, call_id: str | None) -> Any:
    body: dict[str, Any] = {"audio_base64": _CLIP, "filename": "speech.m4a", "language": "en"}
    if call_id is not None:
        body["dictation_call_id"] = call_id
    return dic.client.post("/speech/transcribe", headers=_HEADERS, json=body)


def test_the_takes_clip_is_transcribed_under_the_takes_own_voice_input(dic):
    session = dic.session()
    dic.connect(session)

    r = _clip(dic, session)

    assert r.status_code == 200
    assert r.json()["text"] == "hello there"
    assert dic.used() == 1


def test_a_take_whose_clip_took_its_voice_input_is_never_refunded(dic):
    """The call heard nothing after the clip: the phone says so, and the take still paid once."""
    session = dic.session()
    dic.connect(session)
    _clip(dic, session)

    dic.end(session, heard=False)

    assert dic.used() == 1
    assert dic.hangups == ["rtc_dict123"]


def test_a_short_take_stopped_while_its_call_connects_pays_once_for_its_clip(dic):
    """Tap, "hi", stop: the call never opened, and the clip is the whole take. The phone ends
    the take saying its recording heard speech, so the end gives nothing back."""
    session = dic.session()

    assert _clip(dic, session).status_code == 200
    dic.end(session, heard=True)

    assert dic.used() == 1


def test_a_takes_clip_that_failed_before_any_transcriber_gives_the_take_back(dic):
    """The call never opened and no transcriber was asked: the user heard nothing, pays nothing,
    and the take can no longer open a call on the voice input it was given back."""
    session = dic.session()

    with patch(
        "app.modules.speech.api.speech_service.transcribe_audio", AsyncMock(return_value=None)
    ):
        assert _clip(dic, session).status_code == 502

    assert dic.used() == 0
    assert dic.connect(session).status_code == 403
    assert dic.used() == 0


def test_a_takes_clip_that_failed_after_its_call_opened_keeps_the_take(dic):
    """The call may have heard the rest of the take: its voice input stays spent."""
    session = dic.session()
    dic.connect(session)

    with patch(
        "app.modules.speech.api.speech_service.transcribe_audio", AsyncMock(return_value=None)
    ):
        assert _clip(dic, session).status_code == 502

    assert dic.used() == 1


def test_the_takes_clip_still_meets_the_spend_gate_and_gives_an_unopened_take_back(dic):
    """A stop before the call is up ends the take saying its recording heard speech; the clip
    is then refused: the user got no words and pays nothing."""
    session = dic.session()
    dic.end(session, heard=True)

    with patch(
        "app.modules.speech.gates.quota_service.global_spend_exceeded", AsyncMock(return_value=True)
    ):
        r = _clip(dic, session)

    assert r.status_code == 429
    assert r.json()["detail"]["code"] == "voice_spend_cap"
    assert dic.used() == 0


def test_a_take_whose_connect_took_its_secret_keeps_its_slot_when_its_clip_fails(dic):
    """The call may be opening as the clip goes up: its voice input stays spent."""
    session = dic.session()
    # A connect in flight has taken the secret and not yet stored its call.
    dic.run(dic.redis.delete(dictation._secret_key(dic.user.id, session)))

    with patch(
        "app.modules.speech.api.speech_service.transcribe_audio", AsyncMock(return_value=None)
    ):
        assert _clip(dic, session).status_code == 502

    assert dic.used() == 1


def test_a_take_past_the_days_empty_refunds_keeps_its_slot_for_its_clip(dic):
    """The call dropped before the handoff and the phone's word refunds nothing more today:
    the take's slot stays, so its clip takes it instead of a second voice input."""
    refunds = dictation._refunds_key(dic.user.id, counters.utc_today())
    dic.run(dic.redis.set(refunds, dictation.EMPTY_REFUNDS_PER_DAY))
    session = dic.session()
    dic.connect(session)
    dic.end(session, heard=False)

    assert _clip(dic, session).status_code == 200

    assert dic.used() == 1


def test_a_clip_after_its_take_was_refunded_pays_for_itself(dic):
    """The connect failed and gave the voice input back: the recorded fallback is one upload."""
    dic.call = None
    session = dic.session()
    assert dic.connect(session).status_code == 502
    assert dic.used() == 0

    assert _clip(dic, session).status_code == 200

    assert dic.used() == 1


def test_a_take_pays_for_one_clip_only(dic):
    session = dic.session()
    dic.connect(session)

    _clip(dic, session)
    _clip(dic, session)

    assert dic.used() == 2


def test_another_users_take_pays_for_nothing(dic):
    session = dic.session()
    other = api_user(plan="pro")
    overrides = dic.client.app.dependency_overrides
    overrides[get_current_user] = lambda: other

    assert _clip(dic, session).status_code == 200

    assert int(dic.run(dic.redis.get(counters.daily_key("speech", other.id))) or 0) == 1
    # A's take still holds its voice input, and its stop may still give it back.
    overrides[get_current_user] = lambda: dic.user
    dic.end(session, heard=False)
    assert dic.used() == 0


def test_the_takes_clip_passes_the_days_cap_the_take_was_admitted_under(dic):
    session = dic.session()
    cap = counters.limit("speech_transcription", dic.user, _SETTINGS)
    dic.run(dic.redis.set(counters.daily_key("speech", dic.user.id), cap))

    assert _clip(dic, session).status_code == 200
    r = _clip(dic, None)
    assert r.status_code == 429
    assert r.json()["detail"]["code"] == "daily_limit"


def test_the_takes_clip_records_what_its_transcription_cost(dic):
    session = dic.session()

    with patch("app.modules.speech.api.quota_service.record_voice_spend", AsyncMock()) as spend:
        _clip(dic, session)

    spend.assert_awaited_once()
    assert spend.await_args.args[1] == pytest.approx(_CLIP_USD)


def test_a_clip_without_a_take_is_charged_as_before(dic):
    assert _clip(dic, None).status_code == 200
    assert dic.used() == 1
