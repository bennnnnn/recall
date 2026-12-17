"""Identify whose work a vertical motion asks for."""

import re

from app.modules.physics.ask import ask_clause
from app.modules.physics.force_mentions import force_set_aside
from app.modules.physics.motion import read_motion

_WORK = re.compile(r"\bwork\b", re.IGNORECASE)
_NET = re.compile(r"\bnet\s+work\b|\bwork\b[^.?!]{0,35}\bby all forces\b", re.I)
_TOTAL = re.compile(r"\btotal\s+work\b", re.I)
_GRAVITY = re.compile(
    r"\b(?:by|of|due to|does)\s+(?:the\s+)?(?:force of\s+)?"
    r"(?:gravity|weight|gravitational\s+force)\b"
    r"|\bgravitational\s+work\b",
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
# Which way the body moves, read only from words that move it; a word that may say something else
# (a place, an instruction, a force on a rope) never sets a sign, and up and down together are
# unread (`vertical_work_unread`), so an unclear question gets no checked answer, never a wrong
# sign.
_DOWN = re.compile(
    r"\blower(?:s|ed|ing)\b"
    r"|\bdescen(?:d|ds|ded|ding|t)\b|\bdownwards?\b|\bdownstairs\b|\bdownhill\b"
    r"|\b(?:fall|falls|fell|fallen|falling)\b|\b(?:drop|drops|dropped|dropping)\b"
    r"|\bdown\b",
    re.I,
)
_UP = re.compile(
    r"\blift(?:s|ed|ing)?\b|\brais(?:e|es|ed|ing)\b|\bupwards?\b|\bupstairs\b|\buphill\b"
    r"|\bclimb(?:s|ed|ing)?\b(?!\s+down)|\bascen(?:d|ds|ded|ding|t)\b"
    r"|\b(?:rise|rises|rose|risen|rising)\b|\bhoist(?:s|ed|ing)?\b"
    r"|\b(?:pull|pulls|pulled|pulling|haul|hauls|hauled|hauling)\s+(?:\w+\s+){0,3}?out\b"
    r"|\bto\s+the\s+(?:surface|top)\b"
    r"|\bup\b",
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
# Up or down that is no travel of the body: a phrasal verb ("speeds up", "round down", "look
# up g"), a force on a rope ("pulls down on"), a position ("from 10 m down").
_NOT_TRAVEL = re.compile(
    r"\b(?:speed|speeds|sped|speeding|slow|slows|slowed|slowing|calm|calms|calmed|break|breaks|"
    r"broke|broken|shut|shuts|count|counts|counted|cool|cools|cooled|settle|settles|settled|"
    r"warm|warms|warmed|end|ends|ended|set|sets|add|adds|added|sum|sums|summed|use|uses|used|"
    r"made|make|makes|show|shows|showed|catch|catches|caught|fill|fills|filled|"
    r"round|rounds|rounded|rounding|look|looks|looked|looking|write|writes|wrote|written|"
    r"note|notes|noted|turn|turns|turned|back|backs|backed|give|gives|gave|given|keep|keeps|"
    r"kept|narrow|narrows|narrowed|sign|signs|signed|"
    r"upside|line|lines|lined|wind|winds|wound|let|lets)\s+(?:up|down)\b"
    r"|\bpick(?:s|ed|ing)?\s+up\s+speed\b"
    r"|\b(?:pull|pulls|pulled|pulling|push|pushes|pushed|pushing|press|presses|pressed|"
    r"pressing)\s+(?:up|down)\s+on\b"
    r"|\b\d+(?:\.\d+)?\s*(?:m|cm|km|ft|metres?|meters?|feet)\s+(?:down|up)\b"
    r"(?!\s+(?:the|a|an|to|into|onto)\b)",
    re.I,
)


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
    travel = _NOT_TRAVEL.sub(" ", text)
    return pattern.search(travel) is not None or (pattern is _DOWN and _lowers(travel))


def downward_displacement(text: str, _start: int, _end: int) -> bool:
    """The body moves down, and nothing says it moves up (both: `vertical_work_unread`)."""
    return _moves(_DOWN, text) and not _moves(_UP, text)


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
