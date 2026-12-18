"""A number as working writes it: read with its rounding, and written back the same way.

The working check (``working_check``) reads each result a step shows with how far its own
rounding reaches, and the fix it makes (``working_fix``) writes the right value to the same
places.
"""

from __future__ import annotations

import math
import re
from decimal import InvalidOperation

from app.modules.chat.worked.tex_arithmetic import MAX_EXPONENT, evaluate, plain_arithmetic
from app.services.stem.school_rounding import round_places

# A written result: 14.8, -3, or 1.204 * 10^24 once it is plain text.
_SHOWN = re.compile(
    r"\(?(?P<mantissa>-?\d+(?:\.(?P<decimals>\d+))?)"
    r"(?:(?:\*10\*\*\(?|e)(?P<power>[-+]?\d+)\)?)?\)?"
)
# A whole number with this many figures before its zeros reads as rounded to them.
_ROUNDED_FIGURES = 3


# A float's own error at the edge of a rounding: 14.35 for 14.3 or 14.4 is held both ways.
ROUNDING_EDGE = 1 + 1e-9


def half_last_place(places: int) -> float:
    """Half the last place of a number written to ``places`` decimals: 2 → 0.005, -2 → 50."""
    return 0.5 * 10.0**-places


def within_rounding(value: float, number: float, places: int, *, noise: float = 0.0) -> bool:
    """``number`` is ``value`` rounded to ``places`` decimals: within half its last place,
    plus ``noise`` (an absolute allowance for a value worked in floats)."""
    return abs(value - number) <= half_last_place(places) * ROUNDING_EDGE + noise


def rounds_to(value: float, written: str, *, noise: float = 0.0) -> bool:
    """``written`` is ``value`` rounded to its own places: 14.34 for 14.339, never 49 for 50,
    and signed: "4.8" is no rounding of -4.8 (structure audit S1-1). A check that holds a size
    (a vector's component, whose sign the card writes apart; a cosine's size under a minus
    written elsewhere) passes ``abs(value)`` itself. The caller strips what the number is
    written with (spaces, a thousands comma; a Unicode minus to "-") first."""
    places = len(written.partition(".")[2])
    return within_rounding(value, float(written), places, noise=noise)


def shown_number(plain: str, *, coarse: bool = False) -> tuple[float, float] | None:
    """A written result and half its last place: ``14.8`` → (14.8, 0.05). ``coarse``: said
    to be near ("≈ 1000" for 2^10), so any whole number's zeros are its rounding."""
    match = _SHOWN.fullmatch(plain)
    if match is None:
        return None
    power = int(match.group("power") or 0)
    if abs(power) > MAX_EXPONENT:
        return None
    mantissa = match.group("mantissa")
    places = len(match.group("decimals") or "")
    digits = mantissa.lstrip("-").rstrip("0")
    if not places and digits and (coarse or len(digits) >= _ROUNDED_FIGURES):
        # A large whole number's trailing zeros are its rounding: 1670 is 1666.67 to three
        # figures, its last place the tens (review, #2520). A short one is held as written:
        # "120 * 0.3 = 40" is a slip for 36.
        places = -(len(mantissa.lstrip("-")) - len(digits))
    value = float(mantissa) * 10.0**power
    return value, half_last_place(places - power)


def shown_like(value: float, shown: str) -> str:
    """``value`` written the way ``shown`` was: same places, or the same power of ten."""
    plain = plain_arithmetic(shown) or ""
    match = _SHOWN.fullmatch(plain)
    # An exact value shown ("\\frac{\\sqrt{3}}{2}") has no places of its own: two, or three
    # figures for a small one, never a whole number (review, #2520).
    places = len(match.group("decimals") or "") if match else _places_for(value)
    if match and match.group("power") is not None:
        power = math.floor(math.log10(abs(value))) if value else 0
        mantissa = value / 10.0**power
        return f"{mantissa:.{places}f} \\times 10^{{{power}}}"
    unit = (
        shown[len(match.group("mantissa")) :]
        if match and shown.startswith(match.group("mantissa"))
        else ""
    )
    try:
        number = str(round_places(value, places))
    except InvalidOperation:
        number = f"{value:.{places}f}"
    return _grouped(number, shown) + unit


# A thousands mark: a comma, or LaTeX's {,}, before exactly three digits ("1,234", "1{,}234");
# "2{,}5" is a decimal comma, never one.
_THOUSANDS = re.compile(r"\d(?:,|\{,\})\d{3}(?!\d)")


def _grouped(number: str, shown: str) -> str:
    """``number`` with thousands commas when ``shown`` writes them, its sign kept ("-0.5")."""
    if _THOUSANDS.search(shown) is None:
        return number
    whole, _dot, decimals = number.partition(".")
    sign = "-" if whole.startswith("-") else ""
    return f"{sign}{int(whole.lstrip('-')):,}" + (f".{decimals}" if decimals else "")


# A decimal's places in an expression a step was written as.
_DECIMALS = re.compile(r"\d\.(\d+)")


def precise_like(value: float, shown: str) -> str:
    """``value`` written like ``shown``; for an expression ("\\frac{-3.198288}{2}"), with as
    many places as its most precise number, so the two differ where the slip is. A note said
    "= -1.60, not \\frac{-3.198288}{2}", two values that both round to -1.60 (QA chat,
    2026-12-09)."""
    written = shown_like(value, shown)
    plain = plain_arithmetic(shown) or ""
    if _SHOWN.fullmatch(plain) is not None or "10^" in shown:
        return written
    # Counted on the plain arithmetic, where a decimal comma ("3{,}198288") is a point.
    places = max((len(digits) for digits in _DECIMALS.findall(plain)), default=0)
    # Only past the usual places, and never on a huge value, which would run to twenty
    # figures (review).
    if places <= _places_for(value) or abs(value) >= 1e9:
        return written
    try:
        return _grouped(str(round_places(value, places)), shown)
    except InvalidOperation:
        return written


def right_values(value: float, shown: str) -> tuple[str, ...]:
    """How the right value may be written beside a slip: as the note writes it, and as the
    usual places write it when those already tell it from what the wrong side comes to. The
    ramp's "1.60" is both -1.604144 and the slip's -1.599144 rounded, so no right value; "1.73"
    beside a slip that comes to 1.23 is one (review of #2981)."""
    precise, usual = precise_like(value, shown), shown_like(value, shown)
    if usual == precise:
        return (precise,)
    plain = plain_arithmetic(shown)
    wrong = evaluate(plain) if plain else None
    if wrong is not None and shown_like(wrong, shown) == usual:
        return (precise,)
    return (precise, usual)


def _places_for(value: float) -> int:
    """Two decimal places, or three significant figures for a value under 0.01."""
    if value == 0 or abs(value) >= 0.01:
        return 2
    return 2 - math.floor(math.log10(abs(value)))


# A number, or a fraction of two whole numbers, its brackets dropped: "1/2", "0.5", "-8/4".
_PLAIN_VALUE = re.compile(r"(?P<top>-?\d+(?:\.\d+)?)(?:/(?P<bottom>-?\d+))?")


def reached_value(tex: str) -> bool:
    """The line ended on a value, a fraction included: the same name on the next line is
    another case. A quadratic's roots worked one after the other, "x = 2/4", "x = 1/2", then
    "x = (-3-5)/4", got "Check this step: 1/2 = 0.50, not (-3-5)/4" under a right lesson
    (QA chat, 2026-12-12)."""
    plain = plain_arithmetic(tex)
    value = _PLAIN_VALUE.fullmatch(re.sub(r"[()\s]", "", plain)) if plain is not None else None
    if value is None:
        return False
    if value["bottom"] is None:
        return True
    # A fraction is a value only in lowest terms: "45/9" then "4" is a slip to catch, and so
    # is "-8/4" then "-3" (review of #3026).
    top, bottom = value["top"], int(value["bottom"])
    return "." not in top and abs(bottom) > 1 and math.gcd(int(top), bottom) == 1
