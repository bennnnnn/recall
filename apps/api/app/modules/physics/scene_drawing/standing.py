"""A standing wave's harmonics, asked to be seen: on a string, an open pipe or a closed pipe.

"can you draw the third harmonic on the string?" after "A guitar string 1.2 m long is fixed
at both ends ..." and "can you draw the first three harmonics?" after a question about why a
guitar string sounds only certain notes each got "I couldn't draw this diagram" (STEM round,
2026-12-03), though a solve of the same string draws its harmonic. The physics reader does
not tell a string from a pipe, so a standing wave is no scene; here the asked read names the
holder and the harmonics,

    {"kind": "standing_wave", "holder": "string", "length": "1.2 m", "harmonics": [3]}

and the server holds each to the words: the holder to what they name (a string, a pipe open
at both ends, a pipe closed at one end), read the way the solver reads the ends of the same
words, drawn only when the two agree; the length to the one length they state; the
harmonics to the ones they name, and a closed pipe's to odd ones. A question that states no
length gets the harmonics on a 1 m string or pipe, titled an illustration. One harmonic a
picture, at most three.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.modules.physics.scene_drawing.illustration import states_values, titled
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
# top", "one open end", "half-open", "open at its upper end" (review of #2782: read as open
# at both ends, λ 1.20 m for 2.4 m).
_ONE_END_OPEN = re.compile(
    r"\bopen\s+(?:at|on)\s+(?:one|only\s+one|the\s+top|the\s+bottom)\b|\bone\s+end\s+open\b"
    r"|\b(?:one|an)\s+open\s+end\b|\bhalf[-\s]?open\b"
    r"|\bopen\s+(?:at|on)\s+(?:its|the)\s+(?:\w+\s+)?end\b",
    re.IGNORECASE,
)
# A pipe closed at both ends: no pipe this draws.
_BOTH_CLOSED = re.compile(
    r"\bclosed\s+(?:at|on)\s+both\b|\bboth\s+ends\s+closed\b|\bclosed[-\u2013\s]closed\b", re.I
)
# A string free at one end: no string this draws. Any "free" a few words from "end": "free
# at the other end", "the other end free", "one free end" (review of #2782).
_FREE_END = re.compile(
    r"\bfree\b(?:\W+\w+){0,3}?\W+ends?\b|\bends?\b(?:\W+\w+){0,3}?\W+free\b"
    r"|\bfixed\s+(?:at|on)\s+(?:only\s+)?one\s+end\b",
    re.IGNORECASE,
)
# The harmonics the words name: "the third harmonic", "the 2nd and 3rd harmonics", "the
# fundamental". A count ("the first three harmonics") names none.
_ORDINAL = r"(?:first|second|third|fourth|fifth|sixth|\d+(?:st|nd|rd|th))"
_NAMED_HARMONICS = re.compile(
    rf"\b({_ORDINAL}(?:\s*,?\s*(?:and|or)?\s*{_ORDINAL})*)\s+harmonics?\b", re.IGNORECASE
)
_ORDINAL_WORDS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6}
_FUNDAMENTAL = re.compile(r"\bfundamental\b", re.IGNORECASE)
# A count of harmonics from the first: "the first three harmonics".
_COUNTED = re.compile(
    r"\bfirst\s+(two|three|four|five|six|[2-6])\s+(?:harmonics|modes)\b", re.IGNORECASE
)
_COUNTS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
# An overtone counts allowed modes above the fundamental, not harmonics.
_NAMED_OVERTONE = re.compile(rf"\b((?!0){_ORDINAL})\s+overtone\b", re.I)
_OVERTONE = re.compile(r"\bovertones?\b", re.IGNORECASE)
# "A fundamental frequency of 100 Hz": a mode given with its frequency, not one to draw.
_GIVEN_MODE = re.compile(
    rf"\b(?:fundamental|{_ORDINAL}\s+(?:harmonic|overtone))(?:\s+(?:frequency|mode|note))?"
    r"\s*(?:is|of|at|=|has|:)\s*(?:(?:a\s+)?frequency\s+of\s+)?(?:about\s+)?\d[\d.,]*\s*k?hz\b",
    re.IGNORECASE,
)
# A harmonic's ordinal: "the 2nd and 3rd harmonics" states no value (review of #2782).
_ORDINAL_NUMBER = re.compile(r"\b\d+(?:st|nd|rd|th)\b", re.IGNORECASE)
# The illustration's own length, when the words give none.
_TYPICAL_LENGTH = 1.0

Holder = Literal["string", "open_pipe", "closed_pipe"]


class _Standing(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["standing_wave"]
    holder: Holder
    length: str | None = Field(default=None, max_length=30)
    harmonics: list[int] = Field(min_length=1, max_length=_MOST_PICTURES)


def _holder(words: str) -> Holder | None:
    """What holds the wave, as the words name it and as the solver reads the same words'
    ends (``_solved_holder``); None when the two differ, or the words name both or neither,
    or a pipe without saying how its ends are (review of #2782: a string "free" at one end
    the solver read as fixed at both)."""
    named = _named_holder(words)
    return named if named is not None and named == _solved_holder(words) else None


def _solved_holder(words: str) -> Holder | None:
    """The holder the solver's one reading of the ends gives (``catalog.waves.
    standing_mode_factor``, the resonance law's ``pipe``); None when it reads none, or a
    string free at one end."""
    from app.modules.physics.catalog import formula_spec
    from app.modules.physics.catalog.waves import standing_mode_factor
    from app.services.law_binding.words import implied_value

    spec = formula_spec("resonance_frequency")
    lower = words.lower()
    factor = standing_mode_factor(lower)
    if spec is None or factor is None:
        return None
    variables = {variable.name: variable for variable in spec.variables}
    quarter = factor == 4.0
    if implied_value(variables["pipe"], lower) is not None:
        return "closed_pipe" if quarter else "open_pipe"
    return None if quarter else "string"


def _ordinal(word: str) -> int:
    # No scene draws more than ten loops.
    return _ORDINAL_WORDS.get(word.lower()) or (int(word[:-2]) if len(word) <= 4 else 0)


def _named_harmonics(words: str, holder: Holder) -> set[int]:
    """The harmonics the words ask for, else the ones they give; empty when they name none."""
    others = _GIVEN_MODE.sub(" ", words)
    return _harmonics_in(others, holder) or _harmonics_in(words, holder)


def _harmonics_in(words: str, holder: Holder) -> set[int]:
    named = {1} if _FUNDAMENTAL.search(words) else set()
    for counted in _COUNTED.finditer(words):
        word = counted.group(1).lower()
        named |= set(range(1, (_COUNTS.get(word) or int(word)) + 1))
    for found in _NAMED_HARMONICS.finditer(words):
        for ordinal in re.findall(_ORDINAL, found.group(1), re.IGNORECASE):
            named.add(_ordinal(ordinal))
    for match in _NAMED_OVERTONE.finditer(words):
        n = _ordinal(match[1])
        if n > 0:
            named.add(1 + n * (2 if holder == "closed_pipe" else 1))
    return named


def _named_holder(words: str) -> Holder | None:
    """What holds the wave, as the words name it."""
    string, pipe = _STRING.search(words) is not None, _PIPE.search(words) is not None
    if string == pipe:
        return None
    if string:
        return None if _FREE_END.search(words) else "string"
    if _BOTH_CLOSED.search(words) is not None:
        return None
    if _CLOSED.search(words) is not None or _ONE_END_OPEN.search(words) is not None:
        return "closed_pipe"
    return "open_pipe" if _OPEN.search(words) is not None else None


def described_standing(body: str, texts: Sequence[str]) -> list[SimulationBlockSpec]:
    """The harmonics one block describes, each held to the problem (every one of ``texts``:
    a question in parts reads its statement first, and its parts may state the length; review
    of #2782); none when the block is no standing wave or does not check. A block with no
    length is drawn on a typical one only when the words state no value."""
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
    words = "\n".join(text for text in texts if text)
    if _holder(words) != described.holder:
        logger.info("described standing wave not drawn: its holder")
        return []
    # The harmonics the message names, else the problem's: "can you draw the first three
    # harmonics?" after a question about the 1st and the 3rd (review of #2782).
    latest = texts[-1] if texts else ""
    named = _named_harmonics(latest, described.holder) or _named_harmonics(words, described.holder)
    if _OVERTONE.search(_NAMED_OVERTONE.sub(" ", words)) or re.search(r"\bpressure\b", words, re.I):
        return []
    if named and not named.issuperset(described.harmonics):
        logger.info("described standing wave not drawn: its harmonics")
        return []
    length = _length(described, Stated.of(words))
    if length == 0.0 and states_values([_ORDINAL_NUMBER.sub(" ", text or "") for text in texts]):
        # Typical values never stand in for a problem's own (review of #2782: a 1 m string
        # under the 1.2 m one, and under "a guitar string vibrates at 440 Hz").
        length = None
    if length is None:
        logger.info("described standing wave not drawn: its length")
        return []
    closed = described.holder == "closed_pipe"
    specs = []
    for harmonic in dict.fromkeys(described.harmonics):
        scene = standing_scene(
            length or _TYPICAL_LENGTH,
            harmonic,
            4.0 if closed else 2.0,
            pipe=described.holder != "string",
        )
        if scene is None:
            return []  # a pipe closed at one end has odd harmonics only
        specs.append(scene if length else titled(scene, unmeasured=True))
    return specs


def stated_standing(stated: Stated) -> SimulationBlockSpec | None:
    """One displacement mode for a resonator with known length and wave speed."""
    words = stated.text
    holder = _holder(words)
    if holder is None or re.search(r"\b(?:pressure|overtones|harmonics)\b", words, re.I):
        return None
    modes = _named_harmonics(words, holder)
    if len(modes) != 1:
        return None
    length = next((g for g in stated.left if g.dimension == _LENGTH), None)
    if length is None or length.si is None:
        return None
    # A diameter, amplitude or distance to a listener is not the resonator's length.
    before = words[: length.start]
    after = words[stated.after_at(length) :]
    if not (
        re.search(r"\b(?:length|pipe|tube|string|wire)\s*(?:is|of|=)?\s*$", before, re.I)
        or re.match(r"\s*(?:long|(?:organ )?pipe|tube|string|wire)\b", after, re.I)
    ):
        return None
    return standing_scene(
        length.si, modes.pop(), 4.0 if holder == "closed_pipe" else 2.0, pipe=holder != "string"
    )


def _length(described: _Standing, stated: Stated) -> float | None:
    """The wave's length in metres: the one length the words state, as described; 0.0 for
    an illustration (no length described, and none stated); None when it does not check."""
    lengths = {round(given.si or 0.0, 9) for given in stated.left if given.dimension == _LENGTH}
    if described.length is None:
        # Typical values only when the words state no value of any kind the picture shows.
        return 0.0 if not lengths else None
    given = stated.take(described.length, "m")
    # One length, said once or again (a question's statement and its parts).
    if given is None or len(lengths) != 1 or given.si is None or given.si <= 0:
        return None
    return given.si
