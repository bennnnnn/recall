"""How loud a spoken clip is, moment to moment: live talk's face moves with it.

Measured here from the clip's own sound, not on the phone: Android scales every sample it hands
over to full loudness, so a pause looked as loud as a word, and a phone that handed none over
swelled the face at a made-up pace (owner, 2026-12-29: "no fake animation").
"""

from __future__ import annotations

import io
import logging

import numpy as np
import soundfile

logger = logging.getLogger(__name__)

LEVEL_MS = 50
# Below this the voice is quiet: a pause, a breath, the clip's silent edges.
_QUIET_DB = -45.0
# At this and above, the face is at its fullest.
_LOUD_DB = -12.0


def voice_levels(audio: bytes) -> list[int]:
    """A WAV or MP3 clip's loudness, 0 (quiet) to 100 (loud), one for each ``LEVEL_MS``; empty
    when it cannot be read: the clip still plays, over a still face."""
    try:
        sound, rate = soundfile.read(io.BytesIO(audio), dtype="float32", always_2d=True)
    except (soundfile.SoundFileError, RuntimeError):
        logger.warning("live talk: a clip's loudness could not be read bytes=%s", len(audio))
        return []
    size = rate * LEVEL_MS // 1000
    mono = sound[:, 0]
    whole = np.pad(mono, (0, -len(mono) % size)).reshape(-1, size)
    loudness = 10 * np.log10(np.maximum(np.mean(whole**2, axis=1), 1e-10))
    share = np.clip((loudness - _QUIET_DB) / (_LOUD_DB - _QUIET_DB), 0, 1)
    return [int(level) for level in np.rint(share * 100)]
