"""A standing wave's harmonics, asked to be seen: on a string, an open pipe or a closed pipe.

"can you draw the third harmonic on the string?" after "A guitar string 1.2 m long is fixed
at both ends ..." and "can you draw the first three harmonics?" after a question about why a
guitar string sounds only certain notes each got "I couldn't draw this diagram" (STEM round,
2026-12-03), though a solve of the same string draws its harmonic. The physics reader does
not tell a string from a pipe, so a standing wave is no scene; here the asked read names the
holder and the harmonics,

    {"kind": "standing_wave", "holder": "string", "length": "1.2 m", "harmonics": [3]}

and the server holds each to the words: the holder to what they name (a string, a pipe open
at both ends, a pipe closed at one end), the length to the one length they state, and a
closed pipe's harmonics to odd ones. A question that states no length gets the harmonics on
a 1 m string or pipe, titled an illustration. One harmonic a picture, at most three.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.modules.physics.scene_drawing.illustration import states_values
from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.modules.physics.schemas import SimulationBlockSpec
from app.modules.physics.solvers.wave_scenes import standing_scene

logger = logging.getLogger(__name__)

_LENGTH = dimension_of("m")
_MOST_PICTURES = 3
_STRING = re.compile(r"\b(?:string|wire|cord|guitar|violin|cello|piano)s?\b", re.IGNORECASE)
_PIPE = re.compile(r"\b(?:pipe|tube|column|flute|organ)s?\b", re.IGNORECASE)
_CLOSED = re.compile(r"\bclosed\b|\bstopped\b", re.IGNORECASE)
_OPEN = re.compile(r"\bopen\b", re.IGNORECASE)
# One end open is the other closed: "a tube open at one end", "one end open", "open at the
# top" (review of #2782: read as open at both ends, λ 1.20 m for 2.4 m).
_ONE_END_OPEN = re.compile(
    r"\bopen\s+(?:at|on)\s+(?:one|only\s+one|the\s+top|the\s+bottom)\b|\bone\s+end\s+open\b",
    re.IGNORECASE,
)
# A pipe closed at both ends: no pipe this draws.
_BOTH_CLOSED = re.compile(r"\bclosed\s+(?:at|on)\s+both\b|\bboth\s+ends\s+closed\b", re.I)
# The illustration's own length, when the words give none.
_TYPICAL_LENGTH = 1.0
_ILLUSTRATION_KEY = "illustration"
_ILLUSTRATION_TITLE = "Illustration (no values given)"

Holder = Literal["string", "open_pipe", "closed_pipe"]


class _Standing(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["standing_wave"]
    holder: Holder
    length: str | None = Field(default=None, max_length=30)
    harmonics: list[int] = Field(min_length=1, max_length=_MOST_PICTURES)


def _holder(words: str) -> Holder | None:
    """What holds the wave, as the words name it; None when they name both or neither, or
    a pipe without saying how its ends are."""
    string, pipe = _STRING.search(words) is not None, _PIPE.search(words) is not None
    if string == pipe:
        return None
    if string:
        return "string"
    if _BOTH_CLOSED.search(words) is not None:
        return None
    if _CLOSED.search(words) is not None or _ONE_END_OPEN.search(words) is not None:
        return "closed_pipe"
    return "open_pipe" if _OPEN.search(words) is not None else None


def described_standing(
    body: str, texts: Sequence[str], *, illustrate: bool = True
) -> list[SimulationBlockSpec]:
    """The harmonics one block describes, each held to the problem (``texts[0]``); none
    when the block is no standing wave or does not check. ``illustrate``: a block with no
    length may be drawn on a typical one, when the words state no value at all."""
    try:
        data: Any = json.loads(body)
    except ValueError:
        return []
    if not isinstance(data, dict) or data.get("kind") != "standing_wave":
        return []
    try:
        described = _Standing.model_validate(data)
    except ValidationError as exc:
        logger.info("described standing wave not read: %s", exc.errors()[0].get("loc"))
        return []
    words = texts[0] if texts else ""
    if _holder(words) != described.holder:
        logger.info("described standing wave not drawn: its holder")
        return []
    length = _length(described, Stated.of(words))
    if length == 0.0 and (not illustrate or states_values([words])):
        # Typical values never stand in for a problem's own (review of #2782: a 1 m string
        # under the 1.2 m one, and under "a guitar string vibrates at 440 Hz").
        length = None
    if length is None:
        logger.info("described standing wave not drawn: its length")
        return []
    closed = described.holder == "closed_pipe"
    if closed and any(n % 2 == 0 for n in described.harmonics):
        return []  # a pipe closed at one end has odd harmonics only
    specs = []
    for harmonic in dict.fromkeys(described.harmonics):
        scene = standing_scene(
            length or _TYPICAL_LENGTH,
            harmonic,
            4.0 if closed else 2.0,
            pipe=described.holder != "string",
        )
        if scene is None:
            return []
        specs.append(scene if length else _illustrated(scene))
    return specs


def _length(described: _Standing, stated: Stated) -> float | None:
    """The wave's length in metres: the one length the words state, as described; 0.0 for
    an illustration (no length described, and none stated); None when it does not check."""
    lengths = [given for given in stated.left if given.dimension == _LENGTH]
    if described.length is None:
        # Typical values only when the words state no value of any kind the picture shows.
        return 0.0 if not lengths else None
    given = stated.take(described.length, "m")
    if given is None or len(lengths) != 1 or given.si is None or given.si <= 0:
        return None
    return given.si


def _illustrated(spec: SimulationBlockSpec) -> SimulationBlockSpec:
    alt = f"An illustration, with typical values: {spec.alt}" if spec.alt else None
    return spec.model_copy(
        update={
            "title": _ILLUSTRATION_TITLE,
            "title_key": _ILLUSTRATION_KEY,
            "alt": alt[:300] if alt else None,
            # A typical length is no value of the question's: no "L = 1 m" on it.
            "vectors": [],
        }
    )
