"""Which way a magnetic picture turns, as the question's words set it: a charge's circle in a
field and a wire's field circles, seen with the page.

These are picture facts no law's equation holds, so they ride on the intent's
``scene_setup`` (``request_context``), never as a value of the law: a hidden value there
was bound by the counts and sizes the question states (review of #3126).

Every reading here is conservative. A direction it does not read, a charge of no known
sign, or a page direction it cannot tie to the current or the field gives no sense, and no
picture: a circle turning the wrong way beside a checked radius is worse than none.
"""

from __future__ import annotations

import re
from typing import Literal

# A page direction: into it, or out of it toward whoever looks at it.
_PAGE = r"(?:the\s+)?(?:page|paper|screen|plane|board|diagram)"
_LOOKER = r"(?:the\s+)?(?:viewer|reader|observer|you|us)"
_INTO = re.compile(
    rf"\binto\s+{_PAGE}\b|\baway\s+from\s+{_LOOKER}\b|(?<![\w+])-\s?z\b"
    r"|\bnegative\s+z\b",
    re.IGNORECASE,
)
_OUT_OF = re.compile(
    rf"\bout\s+of\s+{_PAGE}\b|\btowards?\s+{_LOOKER}\b|(?<![\w-])\+\s?z\b|\bpositive\s+z\b",
    re.IGNORECASE,
)
# Another direction a field may be said to have: no page direction, so no picture.
_OTHER_WAY = re.compile(
    r"\b(?:directions?|directed|pointing|points?|upwards?|downwards?|north\w*|south\w*|east\w*"
    r"|west\w*|left|right|horizontal\w*|vertical\w*|[xy]\s*-?\s*(?:axis|direction))\b"
    r"|(?<![\w+-])[+-]\s?[xy]\b",
    re.IGNORECASE,
)
# A sentence ends at a stop followed by a space or the end: never a decimal point.
_SENTENCE = re.compile(r"[.?!;](?=\s|$)")
# A charge's sign: a named particle or a sign word decides; else a signed value in coulombs.
_NEGATIVE_WORD = re.compile(r"\belectrons?\b|\bnegative(?:ly)?\b|\banti-?protons?\b", re.I)
_POSITIVE_WORD = re.compile(r"\bprotons?\b|\balpha\b|\bpositrons?\b|\bpositive(?:ly)?\b", re.I)
_COULOMBS = (
    r"\d[\d.]*(?:\s*(?:[\u00d7x*]\s*10\s*\^?|e)\s*[-+\u2212]?\d+)?\s*(?:[μµunpm]?c|coulombs?)\b"
)
_SIGNED_NEGATIVE = re.compile(rf"(?<![\w.^])[-\u2212]\s*{_COULOMBS}", re.IGNORECASE)
_SIGNED_POSITIVE = re.compile(rf"(?<![\w.^])\+\s*{_COULOMBS}", re.IGNORECASE)
_UNSIGNED = re.compile(rf"(?<![\w.^+\u2212-])(?<![+\u2212-]\s){_COULOMBS}", re.IGNORECASE)
# What a page direction is said of, the nearest such word before it in its sentence.
_CURRENT_CUE = re.compile(
    r"\bcurrents?\b|\bcarr(?:y|ies|ying|ied)\b|\bflow\w*|\bruns?\b|\brunning\b|\bgoing\b"
    r"|\bgoes\b|\d\s*(?:[mkμµ]?a|amps?|amperes?)\b",
    re.IGNORECASE,
)
# A field's own verbs count as the field: "the field … carrying 3 A points into the page".
_FIELD_CUE = re.compile(
    r"\bfields?\b|\bB\b|\blines?\b|\bflux\b|\bpoints?\b|\bpointing\b|\bdirected\b",
    re.IGNORECASE,
)

Turning = Literal["turns_clockwise", "turns_anticlockwise"]
Running = Literal["current_out_of_page", "current_into_page"]


def charge_sign(text: str) -> int | None:
    """+1 or -1 as the words give the charge's sign; None when they give both or none."""
    negative = _NEGATIVE_WORD.search(text) is not None
    positive = _POSITIVE_WORD.search(text) is not None
    if negative or positive:
        return None if negative == positive else (-1 if negative else 1)
    signed_negative = _SIGNED_NEGATIVE.search(text) is not None
    signed_positive = _SIGNED_POSITIVE.search(text) is not None
    if signed_negative or signed_positive:
        return None if signed_negative == signed_positive else (-1 if signed_negative else 1)
    return 1 if _UNSIGNED.search(text) else None


def turning(text: str) -> Turning | None:
    """Which way a charge goes round in a field, as the page sees it. A positive charge in a
    field into the page turns anticlockwise (F = qv cross B); a negative one, or a field out of
    it, the other way. With no direction of the field stated, any sense is some field's and
    the picture turns anticlockwise; a direction it does not read, or a stated one with a
    charge of no known sign, has none."""
    into, out = _INTO.search(text) is not None, _OUT_OF.search(text) is not None
    if not into and not out:
        return None if _OTHER_WAY.search(text) else "turns_anticlockwise"
    sign = charge_sign(text)
    if into == out or sign is None:
        return None
    return "turns_anticlockwise" if into == (sign > 0) else "turns_clockwise"


def running(text: str) -> Running | None:
    """Which way a wire's current runs as its picture sees it end-on. A page direction the
    nearest cue before it in its sentence ties to the current ("carrying 20 A into the page")
    sets it; one tied to the field, or to nothing, or two that disagree, gives no picture.
    With none stated, the picture shows it out of the page."""
    senses: set[Running] = set()
    start = 0
    for end in [*(m.end() for m in _SENTENCE.finditer(text)), len(text)]:
        sentence = text[start:end]
        start = end
        ways: tuple[tuple[re.Pattern[str], Running], ...] = (
            (_INTO, "current_into_page"),
            (_OUT_OF, "current_out_of_page"),
        )
        for pattern, sense in ways:
            for match in pattern.finditer(sentence):
                if _said_of(sentence[: match.start()]) != "current":
                    return None
                senses.add(sense)
    if len(senses) > 1:
        return None
    return senses.pop() if senses else "current_out_of_page"


def _said_of(before: str) -> str | None:
    """What the words before a page direction say it of: the nearer of a current cue and a
    field cue, or None with neither."""
    current = [m.end() for m in _CURRENT_CUE.finditer(before)]
    field = [m.end() for m in _FIELD_CUE.finditer(before)]
    if not current and not field:
        return None
    return "current" if max(current, default=-1) > max(field, default=-1) else "field"
