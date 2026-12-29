"""Live talk's face moves with the clip's own loudness."""

from __future__ import annotations

import io

import numpy as np
import pytest
import soundfile

from app.modules.speech.voice_levels import voice_levels

_RATE = 24_000


def _tone(amplitude: float, seconds: float) -> np.ndarray:
    return amplitude * np.sin(np.arange(int(_RATE * seconds)) / 10)


@pytest.mark.parametrize("kind", ["WAV", "MP3"])
def test_voice_levels_follow_the_words_and_rest_in_the_pause(kind: str) -> None:
    clip = io.BytesIO()
    sound = np.concatenate([_tone(0.5, 0.5), _tone(0, 0.5), _tone(0.03, 0.5)])
    soundfile.write(clip, sound, _RATE, format=kind)
    levels = voice_levels(clip.getvalue())
    assert len(levels) == pytest.approx(30, abs=2)
    loud, pause, soft = levels[2:8], levels[12:18], levels[22:28]
    assert min(loud) > 90
    assert max(pause) == 0
    assert 0 < min(soft) <= max(soft) < min(loud)


@pytest.mark.parametrize("audio", [b"", b"not audio", b"\0" * 5_000])
def test_voice_levels_of_what_cannot_be_read_are_none(audio: bytes) -> None:
    assert voice_levels(audio) == []
