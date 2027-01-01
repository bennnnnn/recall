# ruff: noqa: RUF001 -- mathematical signs in the input include Unicode minus and times.
"""Read an answer that states one number, possibly repeated in a second unit."""

import math
import re
from dataclasses import dataclass

from app.modules.chat.worked.tex_arithmetic import plain_arithmetic
from app.modules.chat.worked.working_cards import card_value
from app.modules.chat.worked.working_numbers import shown_number
from app.modules.chat.worked.working_units import converted, quantity_unit, unit_after
from app.services.stem.answer_fence import VERIFIED_ANSWER_MARKER

# The number a card states, its power of ten with it: 0.241, 2.41 \times 10^{-4}, -3.
_CARD_NUMBER = re.compile(
    r"^[-−]?\d+(?:\.\d+)?(?:\s*(?:\\times|\\cdot|×)\s*10\s*\^\s*(?:\{\s*[-−]?\d+\s*\}|[-−]?\d))?"
)
# What may follow the number on a card: spacing and one unit group.
_ONLY_UNIT = re.compile(
    # Each run of blanks and TeX spaces read once, whole (two side by side split a long one
    # every way: quadratic, the regex scan of 2026-12-14).
    r"^(?:\\[,; !]|\s|~)*+(?:\^\s*\{?\s*\\circ\s*\}?|°)?\s*+"
    r"(?:\\(?:mathrm|text|textrm|rm)\s*\{[^{}]*\}(?:\s*\^\s*(?:\{[^{}]*\}|-?\d))?)?\s*$"
)

# A parenthesized measurement after a card, outside any inline math delimiters.
_REPEAT = re.compile(r"\((?P<measure>[^()\n]{1,120})\)\Z")
_PLAIN_UNIT = re.compile(r"[a-zA-ZµμΩ]+(?:/[a-zA-ZµμΩ]+)?")


@dataclass(frozen=True)
class NumericCard:
    symbol: str
    number: str
    unit_tex: str
    approximate: bool
    offset: int
    repeat: tuple[int, int] | None


def _same_measure(number: str, tex: str, other: str) -> bool:
    """Accept only a complete second measurement equal after conversion."""
    value = other.strip()
    if value.startswith("$") and value.endswith("$"):
        value = value[1:-1].strip()
    second = _CARD_NUMBER.match(value)
    if second is None:
        return False
    unit = value[second.end() :].strip()
    if _PLAIN_UNIT.fullmatch(unit):
        unit = rf"\mathrm{{{unit}}}"
    if not _ONLY_UNIT.fullmatch(unit):
        return False
    source = quantity_unit(unit_after(tex))
    target = quantity_unit(unit_after(unit))
    if source is None or target is None or source == target:
        return False
    first_value = shown_number(plain_arithmetic(number.replace("−", "-")) or "")
    second_value = shown_number(plain_arithmetic(second[0].replace("−", "-")) or "")
    if first_value is None or second_value is None:
        return False
    result = converted(first_value[0], source, target)
    return result is not None and math.isclose(result, second_value[0], rel_tol=1e-12)


def numeric_card(body: str) -> NumericCard | None:
    """Offsets refer to the original card body, including its header."""
    if VERIFIED_ANSWER_MARKER in body:
        return None
    # Locate only a possible suffix, so a parenthesis within a formula is untouched.
    end = len(body.rstrip())
    suffix = _REPEAT.search(body, max(0, end - 160), end)
    # Locate the opening delimiter first, then trim its padding just once.
    start = len(body[: suffix.start()].rstrip(" \t")) if suffix else end
    primary = body[:start]
    if suffix and primary.endswith(("\n", "\r")):
        return None
    read = card_value(primary)
    if read is None:
        return None
    symbol, number_tex, approximate = read
    number = _CARD_NUMBER.match(number_tex)
    if number is None:
        return None
    tex = number_tex[number.end() :]
    if not _ONLY_UNIT.fullmatch(tex):
        return None
    if suffix and not _same_measure(number[0], tex, suffix["measure"]):
        return None
    return NumericCard(
        symbol,
        number[0],
        tex,
        approximate,
        primary.rfind(number_tex),
        (start, end) if suffix else None,
    )
