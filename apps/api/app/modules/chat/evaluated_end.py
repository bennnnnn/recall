r"""The working reaches the card's value before the card: its last line is a number.

A textbook's working ends on the value its card gives; ours stopped one step short now and
then: ``v_a = \\sqrt{784}`` over a card of 28 m/s, ``x_m = \\frac{2}{2}`` over x_m = 1,
``b = \\frac{10 \\sin 60^\\circ}{\\sin 40^\\circ}`` over ≈ 13.47 (physics and maths rounds,
2026-12-02: "the working stops at the unevaluated expression"). The student is left to work
out the last step, and to trust that it gives the card.

So, once the cards are final, each value a card gives is followed back to the working's
last line for it: the last line naming the card's name (one card of several values has a
name for each), or for a card with no name the working's last maths with only headings
between it and the card. When that line ends on a sum of numbers it never works out, and
the sum's value is the card's (equal, or rounding to it at the card's places), a line
follows it with the name and that value, unrounded, in the card's unit:
``$v_a = 28\\,\\mathrm{m/s}$``, ``$b = 13.47296$`` (``rounded_end`` then ends it on the
card's rounding). A sum whose value is not the card's is another pass's: nothing is added
over working that disagrees with its card. Only a line that is maths alone is followed, so
the added line sits under it as its next row. In maths an exact root or multiple of π
(``c = \sqrt{34}``, ``V = \frac{32}{3}\pi``) is the working's last line by design, the
card rounding it once (docs/math.md), so it gets no decimal row; a whole value it reaches
(``\sqrt{784}`` is 28) still does.
"""

from __future__ import annotations

import math
import re
from fractions import Fraction
from typing import TYPE_CHECKING

from app.modules.chat.worked.card_numbers import plain_numbers
from app.modules.chat.worked.card_walk import answer_cards
from app.modules.chat.worked.card_working import rounding_of
from app.modules.chat.worked.tex_arithmetic import (
    DISPLAY_MATH,
    INLINE_MATH,
    evaluate,
    plain_arithmetic,
)
from app.modules.chat.worked.working_cards import only_headings, without_closing_headings
from app.modules.chat.worked.working_check import NAME, OPERATOR
from app.modules.chat.written_numbers import WRITTEN_NUMBER
from app.services.stem.answer_check import Number, read_verified_value
from app.services.stem.answer_fence import answer_header_and_value

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState

# Where a card's values part: a \quad, a semicolon, a comma before a name and its "=".
_PARTS = re.compile(r"\\q?quad|;|,\s*(?=[A-Za-z\\][^,;=]{0,30}=)")
# A line that goes on from the one before it: "$= 1$", "$\\approx 3.17$".
_CONTINUED = re.compile(r"\s*(?:=|\\approx|≈)")
# What follows a line of maths alone: spaces (its hard break), then the newline.
_LINE_END = re.compile(r"[ \t]*\n")
# An exact root or multiple of π of whole numbers: sqrt(34), ((32)/(3))*pi, 3*sqrt(2).
_EXACT_FORM = re.compile(r"[\d()*/+\-]*(?:sqrt\(\d+\)|pi)[\d()*/+\-]*")
_POWER_OF_TEN = re.compile(r"^[-+]?\(?-?\d+(?:\.\d+)?e[-+]?\d+\)?$|^[-+]")
_ROUNDED = re.compile(r"\\approx|≈")
# A letter a card's name holds (``_name_head``).
_LETTER = re.compile(r"[A-Za-z]")
# What may follow it: a unit, wrapped or spaced as TeX writes it.
_UNIT_TAIL = re.compile(
    # Its blanks and TeX spaces read once, whole (with the blanks after, a long run split every
    # way: quadratic, the regex scan of 2026-12-14).
    r"(?:\\[,;! ]|\s)*+(?:\\(?:mathrm|text)\s*\{[^{}]*\}(?:\^\{?-?\d\}?)?|[A-Za-z°%/²³]+)?\s*"
)
# Values past these are written in powers of ten, which this pass does not write.
_LARGEST, _SMALLEST = 1e9, 1e-4


def end_on_values(state: FinalizeState) -> str:
    return evaluated_ends(state.text, exact_forms_end=_maths_turn(state.ctx))


def _maths_turn(ctx: object) -> bool:
    """The turn's read calls its message maths, else the pool's reading does."""
    from app.core.aio import settled_result
    from app.modules.turn_reading.turn import current_turn_reading

    read = getattr(ctx, "live_read", None)
    decision = settled_result(read) if read is not None and read.done() else None
    subject = getattr(decision, "subject", None)
    if subject is None:
        reading = current_turn_reading()
        subject = reading.subject if reading is not None else None
    return subject in ("maths", "math")


def evaluated_ends(text: str, *, exact_forms_end: bool = False) -> str:
    """``text`` with each card's working ending on the card's value (module docstring)."""
    inserts: list[tuple[int, str]] = []
    for card in answer_cards(text):
        _headers, value = answer_header_and_value(card.body(text))
        if not value or "\n" in value:
            continue
        pieces = [piece for piece in _PARTS.split(value) if piece.strip()]
        above_start = card.since_fence
        above = text[above_start : card.fence.start]
        for piece in pieces:
            rounds = len(pieces) == 1 and plain_numbers(card.body(text)) is not None
            insert = _evaluated(
                piece, above, alone=len(pieces) == 1, exact=exact_forms_end, rounds=rounds
            )
            if insert is not None:
                inserts.append((above_start + insert[0], insert[1]))
    for at, line in sorted(set(inserts), reverse=True):
        text = text[:at] + line + text[at:]
    return text


def _evaluated(
    piece: str, above: str, *, alone: bool, exact: bool, rounds: bool
) -> tuple[int, str] | None:
    """Where to add the line that works out ``piece``'s value, and the line; None to add
    nothing."""
    read = read_verified_value(piece)
    written = WRITTEN_NUMBER.search(piece)
    if read is None or len(read.numbers) != 1 or written is None:
        return None
    card = read.numbers[0]
    if card.places is None:
        return None  # an exact fraction is its own last step
    found = _line_for(above, read.label, alone=alone)
    if found is None:
        return None
    name, side, line_end = found
    plain = plain_arithmetic(side)
    worked = evaluate(plain) if plain is not None else None
    # A number in powers of ten (1.2 \\times 10^{-4}) is a value already, not a sum to work out.
    if plain is None or worked is None or not OPERATOR.search(_POWER_OF_TEN.sub("1", plain)):
        return None
    shown = Number(Fraction(worked).limit_denominator(10**9), card.places + 3, card.unit)
    # For an unnamed continuation, only an exact match to a bare number
    # justifies a new equality. A rounded or labelled answer needs its own name.
    if not name and (card.unit or not _equal(worked, float(card.value))):
        return None
    # A value the card only rounds is written where ``rounded_end`` ends it on the card's
    # rounding: a card of one plain value (review of #2720).
    if not (_equal(worked, float(card.value)) or (rounds and rounding_of(card, shown))):
        return None
    whole = math.isclose(worked, round(worked), rel_tol=0, abs_tol=1e-9)
    if exact and not whole and _EXACT_FORM.fullmatch(plain):
        return None
    number = _unrounded(worked, card.places)
    unit = _plain_unit(piece, written)
    if number is None or unit is None:
        return None
    if _LINE_END.match(above, line_end) is None:
        return None
    # A row of its own under the line, after a hard break ("  " then the newline).
    prefix = f"{name} " if name else ""
    return line_end, f"  \n${prefix}= {number}{unit}$"


def _line_for(above: str, label: str | None, *, alone: bool) -> tuple[str, str, int] | None:
    """The working's last line for a card value: its name, its last side and where the line's
    maths closes. A compound left side can continue with an unnamed equality."""
    lines = [match for match in INLINE_MATH.finditer(above) if _alone_on_line(above, match)]
    if label is not None:
        named = [match for match in lines if _name(match.group(1)) == _plain_name(label)]
        if not named:
            return None
        last = named[-1]
    elif alone and lines:
        last = lines[-1]
        if not only_headings(without_closing_headings(above[last.end() :])):
            return None
    else:
        return None
    statement = last.group(1)
    if "=" not in statement:
        return None
    if _name(statement) is None:
        # A standalone calculation (including f(x), a determinant or a continuation)
        # can supply a bare card. Never attach it to a different named quantity.
        if label is not None or not alone or _ROUNDED.search(statement):
            return None
        if any(sign in statement for sign in ("<", ">", "!=")):
            return None
        return "", statement.rsplit("=", 1)[1], last.end()
    following = _next_maths(above, last.end())
    # Already worked further: "$= 1$", or "$b \\approx 13.47$" under "$b = …$".
    if (
        _CONTINUED.match(following)
        or _name(following) == _name(statement)
        or _rounds_name(following, statement)
    ):
        return None
    side = statement.rsplit("=", 1)[1]
    return statement.split("=", 1)[0].strip(), side, last.end()


def _rounds_name(following: str, statement: str) -> bool:
    head = re.split(r"\\approx|≈", following, maxsplit=1)
    return len(head) == 2 and _plain_name(head[0]) == _name(statement)


def _next_maths(above: str, after: int) -> str:
    """The maths after ``after`` in ``above``, or ""."""
    found = [m for m in (INLINE_MATH.search(above, after), DISPLAY_MATH.search(above, after)) if m]
    if not found:
        return ""
    first = min(found, key=lambda match: match.start())
    body = next(group for group in first.groups() if group is not None)
    return body.strip()


def _alone_on_line(text: str, match: re.Match[str]) -> bool:
    line_start = text.rfind("\n", 0, match.start()) + 1
    line_end = text.find("\n", match.end())
    rest = text[match.end() : line_end if line_end >= 0 else len(text)]
    return not text[line_start : match.start()].strip() and not rest.strip()


def _name(statement: str) -> str | None:
    head = statement.split("=", 1)[0].strip()
    return _plain_name(head) if NAME.fullmatch(head.replace(" ", "")) else None


def _plain_name(name: str) -> str:
    """A name as a card's label reads it: "x_m" and "x_{m}" are "xm"."""
    return re.sub(r"[\s{}_]", "", name)


def _equal(worked: float, card: float) -> bool:
    return math.isclose(worked, card, rel_tol=1e-12, abs_tol=1e-12)


def _name_head(head: str) -> bool:
    """What may stand before a card's number: its name and "=", or nothing, then a sign: the
    strings ``\\s*(?:[^=\\\\]*?[A-Za-z][^=]*?(?:=\\s*)?)?[-\\u2212]?`` matches whole. Read
    once: the pattern's blanks and its lazy name split a long run every way (quadratic, the
    regex scan of 2026-12-14). A name holds a letter before any "=" or backslash, and only
    blanks follow its one "="."""
    bodies = [head]
    if head[-1:] in ("-", "\u2212"):
        bodies.append(head[:-1])
    return any(_named_or_blank(body) for body in bodies)


def _named_or_blank(body: str) -> bool:
    if not body.strip():
        return True
    equals = body.find("=")
    if equals >= 0 and body[equals + 1 :].strip():
        return False
    stops = [at for at in (equals, body.find("\\")) if at >= 0]
    return _LETTER.search(body, 0, min(stops, default=len(body))) is not None


def _plain_unit(piece: str, written: re.Match[str]) -> str | None:
    """The card's unit as it writes it after its one number, or "" for none; None when the
    piece holds more than a name, a number and a unit (``6.25\\pi \\approx 19.63``,
    ``1{,}500``): a row copied from it would not be its value."""
    head, tail = _ROUNDED.sub("", piece[: written.start()]), piece[written.end() :]
    if "=" in head and not _name_head(head):
        return None
    if not _name_head(head) and head.strip():
        return None
    if tail.strip() and not _UNIT_TAIL.fullmatch(tail):
        return None
    return tail.rstrip()


def _unrounded(value: float, places: int) -> str | None:
    """The value as the working's last line writes it: whole when it is whole, else three
    places past the card's, its trailing zeros off. None past what a line writes plainly."""
    if value and not _SMALLEST <= abs(value) < _LARGEST:
        return None
    if math.isclose(value, round(value), rel_tol=0, abs_tol=1e-9):
        return str(round(value))
    return f"{value:.{max(places, 0) + 3}f}".rstrip("0").rstrip(".")
