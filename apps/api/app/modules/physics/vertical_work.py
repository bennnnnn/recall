"""Identify whose work a vertical motion asks for."""

import re

from app.modules.physics.ask import ask_clause
from app.modules.physics.force_mentions import force_set_aside
from app.modules.physics.motion import read_motion

_WORK = re.compile(r"\bwork\b", re.IGNORECASE)
_NET = re.compile(r"\bnet\s+work\b|\bwork\b[^.?!]{0,35}\bby all forces\b", re.I)
_TOTAL = re.compile(r"\btotal\s+work\b", re.I)
# Gravity's own work, however the ask names its doer: "by gravity", "does gravity do", the
# possessive "gravity's work" and "the work gravity does". Unread, "find gravity's work" for a
# lift was the lift's +60 J, verified, for -60 J (QA, 2026-12-17).
_GRAVITY = re.compile(
    r"\b(?:by|of|due to|does)\s+(?:the\s+)?(?:force of\s+)?"
    r"(?:gravity|weight|gravitational\s+force)\b"
    r"|\bgravitational\s+work\b"
    r"|\b(?:gravity|weight)(?:'s|\u2019s)\s+(?:own\s+)?work\b"
    r"|\b(?:gravity|weight)\s+(?:does|did|do|has\s+done)\b",
    re.I,
)
_ACTOR = re.compile(r"\b(?:by|does|did)\s+(?!it\b|this\b)[a-z]", re.I)
_STEADY = re.compile(
    r"\b(?:at|with)\s+(?:a\s+)?(?:constant|steady|uniform)\s+(?:speed|velocity)\b"
    r"|\bwithout\s+(?:changing speed|accelerating)\b",
    re.I,
)
_NO_ACCELERATION = re.compile(r"\bwithout\s+(?:changing speed|accelerating)\b", re.I)
_OTHER_WORK = re.compile(r"\b(?:friction|air\s+resistance|drag|buoyancy|counterweight|spring)\b")
_UNSTEADY = re.compile(
    r"\b(?:not|never)\s+(?:moving\s+)?(?:at|with)\s+(?:a\s+)?"
    r"(?:constant|steady|uniform)\s+(?:speed|velocity)\b",
    re.I,
)
# Which way the body moves, read only from verbs that move it. A bare "up" or "down" counts only as
# the particle of a motion verb in the same sentence, within four words ("carries the 2.5 kg box
# down", "climbs back down"), never on its own:
# "break it down", "round down", "from 10 m down" and "pulls down on the rope" move no body
# (review of #3108: a word list of the exceptions kept missing one, and a missed one flipped a
# checked sign). Up and down together are unread (`vertical_work_unread`), so an unclear question
# gets no checked answer, never a wrong sign; no direction at all is the lift the law assumes.
_MOTION_VERB = (
    r"(?:go|goes|went|gone|going|walk(?:s|ed|ing)?|come|comes|came|coming|climb(?:s|ed|ing)?"
    r"|carr(?:y|ies|ied|ying)|bring(?:s|ing)?|brought|mov(?:e|es|ed|ing)|slid(?:e|es|ing)?"
    r"|roll(?:s|ed|ing)?|run(?:s|ning)?|ran|rid(?:e|es|ing)|rode|tak(?:e|es|ing)|took|taken"
    r"|send(?:s|ing)?|sent|haul(?:s|ed|ing)?|pull(?:s|ed|ing)?|push(?:es|ed|ing)?|let(?:s|ting)?"
    r"|step(?:s|ped|ping)?|swing(?:s|ing)?|swung|slip(?:s|ped|ping)?|sink(?:s|ing)?|sank|sunk"
    r"|travel(?:s|led|ed|ing|ling)?|jump(?:s|ed|ing)?|float(?:s|ed|ing)?|fly|flies|flew|flown"
    r"|flying|winch(?:es|ed|ing)?|reel(?:s|ed|ing)?|ship(?:s|ped|ping)?|head(?:s|ed|ing)?)"
)
_PARTICLE = (
    r"\b" + _MOTION_VERB + r"\s+(?:(?:\d+\.\d+|[\w'-]+),?\s+){{0,4}}?(?:back\s+)?{0}\b(?!\s+on\b)"
)
_DOWN = re.compile(
    r"\blower(?:s|ed|ing)\b"
    r"|\bdescen(?:d|ds|ded|ding|t)\b|\bdownwards?\b|\bdownstairs\b|\bdownhill\b"
    r"|\b(?:fall|falls|fell|fallen|falling)\b|\b(?:drop|drops|dropped|dropping)\b"
    r"|" + _PARTICLE.format("down"),
    re.I,
)
_UP = re.compile(
    r"\blift(?:s|ed|ing)?\b|\brais(?:e|es|ed|ing)\b|\bupwards?\b|\bupstairs\b|\buphill\b"
    r"|\bascen(?:d|ds|ded|ding|t)\b|\bhoist(?:s|ed|ing)?\b"
    r"|\b(?:pull|pulls|pulled|pulling|haul|hauls|hauled|hauling)\s+(?:\w+\s+){0,3}?out\b"
    r"|\bto\s+the\s+(?:surface|top)\b"
    r"|" + _PARTICLE.format("up"),
    re.I,
)
# "Lower" in adjective position ("the lower deck", "from lower camp") or a comparison ("lower
# than") is a place; anywhere else it is the verb ("to lower 15 kg", "Lower the box").
_LOWER = re.compile(r"\blower\b(?!\s+than\b)", re.I)
_PLACE_BEFORE_LOWER = frozenset(
    "the a an its his her their our my your this that these those from on at in into onto of "
    "off above below near by".split()
)
_WORD_BEFORE = re.compile(r"([a-z]+)\W*$", re.I)


def vertical_work_target(text: str) -> float | None:
    """The implicit projection for gravity, or zero for constant-speed net work."""
    ask = ask_clause(text) or ""
    if not _WORK.search(ask):
        return None
    if _NET.search(ask):
        return 0.0
    if _GRAVITY.search(ask):
        return -1.0
    if _TOTAL.search(ask) and not _ACTOR.search(ask):
        return 0.0
    return None


def _lowers(text: str) -> bool:
    for found in _LOWER.finditer(text):
        before = _WORD_BEFORE.search(text[: found.start()])
        if before is None or before.group(1).lower() not in _PLACE_BEFORE_LOWER:
            return True
    return False


def _moves(pattern: re.Pattern[str], text: str) -> bool:
    return pattern.search(text) is not None or (pattern is _DOWN and _lowers(text))


# Leaving a height: "thrown horizontally from a 20 m cliff", "rolls off the table". A level
# launch from a height still falls that height. Landing ("by the time it hits the ground") moves
# it vertically too, but says nothing of where it started: a ball kicked from the ground lands
# where it left.
_FROM_A_HEIGHT = re.compile(
    r"\bfrom\s+(?:the\s+top\s+of\s+)?(?:a|an|the)\s+(?:[\w.-]+\s+){0,3}?"
    r"(?:cliff|ledge|table|roof|tower|building|bridge|window|balcony|platform|wall)\b"
    r"|\brolls?\s+off\b",
    re.I,
)
_LANDS = re.compile(
    r"\b(?:hits?|reach(?:es)?|strikes?)\s+the\s+(?:ground|floor|water)\b|\blands?\b", re.I
)


# A rise is upward travel, the height it states a change of height: "pulled aside until it
# rises 0.2 m", "the bob rose 5 cm", "it gains 3 m of height". Read for vertical travel only,
# never as a direction of the work (``_UP``): "the temperature rises" moves nothing.
_RISES = re.compile(
    r"\b(?:rise|rises|rose|risen|rising|climb|climbs|climbed|climbing)\b"
    r"|\b(?:gain|gains|gained|gaining)\s+(?:[\w.]+\s+){0,3}?(?:height|altitude|elevation)\b",
    re.I,
)


def travels_vertically(text: str) -> bool:
    """The words move the body up or down: "lowers", "falls", "climbs", "up the stairs", or it
    leaves a height ("thrown horizontally from a cliff") or lands."""
    return (
        _moves(_DOWN, text)
        or _moves(_UP, text)
        or _FROM_A_HEIGHT.search(text) is not None
        or _LANDS.search(text) is not None
        or _RISES.search(text) is not None
    )


def downward_displacement(text: str, _start: int, _end: int) -> bool:
    """The body moves down, and nothing says it moves up (both: `vertical_work_unread`)."""
    return _moves(_DOWN, text) and not _moves(_UP, text)


def ends_lower(text: str) -> bool:
    """The body ends below where it started: it moves down or leaves a height ("rolls off a
    1.5 m table", "thrown horizontally from a 20 m cliff"), and nothing moves it up."""
    return (
        (_moves(_DOWN, text) or _FROM_A_HEIGHT.search(text) is not None)
        and not _moves(_UP, text)
        and _RISES.search(text) is None
    )


# A signed change: "the change in", "ΔU". "Gains" and "loses" name their sign in words, and a
# "magnitude" asks for the size.
_ASKS_A_SIGNED_CHANGE = re.compile(r"\bchang\w*\b|Δ|\\Delta")
_MAGNITUDE = re.compile(r"\bmagnitudes?\b|\bsize\b|\bhow\s+much\b", re.I)


def signed_height_change(text: str) -> float | None:
    """-1 when the ask is the height energy's signed change and the body ends lower: a 2 kg
    ball rolling off a 1.5 m table changes it by -29.43 J, which mgh gives positive."""
    ask = ask_clause(text) or ""
    signed = _ASKS_A_SIGNED_CHANGE.search(ask) is not None and _MAGNITUDE.search(ask) is None
    return -1.0 if signed and ends_lower(text) else None


def vertical_work_unread(text: str) -> bool:
    ask = ask_clause(text) or ""
    target = vertical_work_target(text)
    if _moves(_DOWN, text) and _moves(_UP, text):
        return True
    if target == -1:
        return False
    changing = (
        _UNSTEADY.search(text) is not None
        or read_motion(_NO_ACCELERATION.sub("", text)).changes_speed
    )
    steady = not changing and _STEADY.search(text) is not None
    if target == 0:
        return not steady
    # An explicitly named lifting agent needs a supported energy balance.
    lower = text.lower()
    return (
        changing
        or any(not force_set_aside(lower, found) for found in _OTHER_WORK.finditer(lower))
        or ("against gravity" not in ask.lower() and _ACTOR.search(ask) is not None and not steady)
    )
