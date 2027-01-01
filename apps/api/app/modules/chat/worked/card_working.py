"""The value the working above an answer card reached, unrounded: what a card's number is a
rounding of (``card_numbers``, ``rounded_end``, ``evaluated_end``)."""

from __future__ import annotations

import re

from app.services.stem.answer_check import Number, read_verified_value
from app.services.stem.rounding_rule import LOG_QUANTITY
from app.services.stem.school_rounding import round_places

_INLINE_MATHS = re.compile(r"\$([^$\n]+)\$")
# The rounding a line of working may end on: "t = 4.82488 s \approx 4.82 s".
ROUNDED_TO = re.compile(r"\\approx(?![A-Za-z])|≈")


def measured(unit: str) -> bool:
    """A unit of measure (N, m/s, g, kPa): a value in it is no count of things."""
    from app.services.law_binding.units import dimension_of

    kind = dimension_of(unit) if unit else None
    return kind is not None and kind != "dimensionless"


def _last_result(above: str) -> tuple[re.Match[str], Number] | None:
    """Skip rounding rows and comments that reach no value of their own."""
    for match in reversed(list(_INLINE_MATHS.finditer(above))):
        if value := line_value(match[1]):
            return match, value
    return None


def worked_value(above: str) -> Number | None:
    """The value of the last equation, before its rounding."""
    result = _last_result(above)
    return result[1] if result else None


def _in_prose(match: re.Match[str]) -> bool:
    text = match.string
    start = text.rfind("\n", 0, match.start()) + 1
    end = text.find("\n", match.end())
    before = text[start : match.start()]
    after = text[match.end() : end if end != -1 else len(text)]
    return any(c.isalpha() for c in _INLINE_MATHS.sub("", before + " " + after))


def _result_before_comparison(
    last: re.Match[str], card: Number, label: str | None
) -> Number | None:
    """A calculation in an explanation can round to the same card by coincidence.

    Prefer the preceding result row when it already accounts for the measured
    answer. A later equation explicitly naming that answer can refine it.
    """
    if not card.unit or not _in_prose(last):
        return None
    inline = read_verified_value(last[1])
    if label and inline and inline.label == label:
        return None
    # The comparison can give several figures in one sentence. Look above its line.
    start = last.string.rfind("\n", 0, last.start()) + 1
    previous = _last_result(last.string[:start])
    if not previous:
        return None
    row, value = previous
    if _in_prose(row) or value.unit != card.unit:
        return None
    named = read_verified_value(row[1])
    if label and (not named or named.label != label):
        return None
    if value.value == card.value or _rounds_to(card, value):
        return value
    return None


# A card of one bare number: "11.78".
_BARE = re.compile(r"-?[\d.]+")
# A name set upright: "\mathrm{pH}", "\text{pH}", "\operatorname{pK_a}" (review of #3116).
_UPRIGHT = re.compile(r"\\(?:mathrm|text|textrm|operatorname|rm)[ \t]*\{([^{}]*)\}")


def log_quantity(value: str, above: str) -> str:
    """The log-scale quantity (``LOG_QUANTITY``) a card's bare ``value`` is: the one the
    working's lowest line naming such a quantity and rounding to the card's value names
    ("pH = 11.778" over a card of 11.78), "" for any other. A bare 11.78 under a pH
    working was graded by the data's figures as a concentration and carded 12 (STEM live QA,
    2026-12-17); a card of [H+] = 0.0017 under a closing check "pH = 2.77" is no pH."""
    read = read_verified_value(value) if _BARE.fullmatch(value.strip()) else None
    if read is None or len(read.numbers) != 1 or read.numbers[0].places is None:
        return ""
    card, places = read.numbers[0], read.numbers[0].places
    lines: list[str] = _INLINE_MATHS.findall(above)
    for line in reversed(lines):
        named = line.partition("=")[0].strip()
        quantity = _UPRIGHT.sub(r"\1", named).replace(" ", "")
        worked = line_value(line) if LOG_QUANTITY.fullmatch(quantity) else None
        if worked is not None and round_places(worked.value, places) == round_places(
            card.value, places
        ):
            return quantity
    return ""


def line_value(line: str) -> Number | None:
    """The one value a line of maths reaches: the side after its last "=", before the
    rounding a line may end on ("4.82488 s \\approx 4.82 s" reaches 4.82488 s)."""
    if "=" not in line:
        return None
    reached = ROUNDED_TO.split(line.rsplit("=", 1)[1], maxsplit=1)[0]
    read = read_verified_value(reached)
    return None if read is None or len(read.numbers) != 1 else read.numbers[0]


def unrounded_each(
    numbers: list[Number], above: str, label: str | None = None
) -> list[Number | None]:
    """Each card number's value as the working above reached it, unrounded, or None.

    One number: the working's result (``unrounded``). Several ("2.34 s; 6.71 m; 38.3
    m"): each the nearest line above that reached it, in the card's order, each line once. A card of three
    values padded 38.3 to 38.30 where its working had reached 38.3157 (2026-11-21)."""
    if len(numbers) == 1:
        return [unrounded(numbers[0], above, label)]
    lines = [value for line in _INLINE_MATHS.findall(above) if (value := line_value(line))]
    # The card's last number takes the lowest line that reached it, and each number before
    # it a line above that one: card and working run in one order, so two values rounding
    # alike (H 23.22 and R 23.16, both 23.2) never swap (review, #2525).
    found: list[Number | None] = [None] * len(numbers)
    below = len(lines)
    for index in range(len(numbers) - 1, -1, -1):
        number = numbers[index]
        match = next(
            (at for at in range(below - 1, -1, -1) if rounding_of(number, lines[at])), None
        )
        if match is not None:
            found[index] = _signed_as(number, lines[match])
            below = match
    return found


def unrounded(card: Number, above: str, label: str | None = None) -> Number | None:
    """The value the working above the card reached, when the card's value is a rounding
    of it in the same unit."""
    result = _last_result(above)
    if result and _rounds_to(card, result[1]):
        alternative = _result_before_comparison(result[0], card, label)
        if alternative is not None:
            return _signed_as(card, alternative) if _rounds_to(card, alternative) else None
        return _signed_as(card, result[1])
    # A card of an earlier line's quantity: "r = 4.22515e7 m" carded 4.23e7 m under a
    # last line of the height, and was shown 42300000 m (physics round, 2026-12-17). The
    # lowest line in the card's own unit that it rounds, the card to three figures at least:
    # a card of 1 ohm rounds a resistor's 0.5 ohm above it, and is no rounding of it (sweep).
    shown = _unpadded(card)
    if not card.unit or _figures(shown) < _SCAN_FIGURES:
        return None
    lines = _valued_lines(above)
    found = next(
        (line for line in reversed(lines) if rounding_of(card, line) or rounding_of(shown, line)),
        None,
    )
    return None if found is None else _signed_as(card, found)


# The figures a card needs before an earlier line can be the value it rounds.
_SCAN_FIGURES = 3


def _figures(number: Number) -> int:
    """The significant figures ``number`` is written to."""
    places = number.places or 0
    return (
        len(round_places(number.value, places).normalize().as_tuple().digits) if number.value else 0
    )


def _valued_lines(above: str) -> list[Number]:
    """The value each line of the working reaches, a line written with no unit taking the
    unit of the rounding row under it that names it ("T_f = 27.77" over "T_f \\approx 27.8
    °C" is 27.77 °C)."""
    values: list[Number] = []
    named = ""
    for line in _INLINE_MATHS.findall(above):
        value = line_value(line)
        if value is not None:
            values.append(value)
            named = line.partition("=")[0].strip()
            continue
        unit = _row_unit(line, named) if values and not values[-1].unit else ""
        if unit:
            values[-1] = Number(values[-1].value, values[-1].places, unit)
        named = ""
    return values


def _row_unit(line: str, named: str) -> str:
    """The unit a rounding row on its own writes ("T_f \\approx 27.8 °C"), when it names
    ``named``, the line above it; "" for any other line."""
    parts = ROUNDED_TO.split(line, maxsplit=1)
    if not named or len(parts) != 2 or parts[0].strip() != named:
        return ""
    row = read_verified_value(parts[1])
    return row.numbers[0].unit if row is not None and len(row.numbers) == 1 else ""


def _rounds_to(card: Number, worked: Number) -> bool:
    """The card is a rounding of the working's last value: in its unit, or with no unit
    written ("a_c/g = 1006.08" over a card of 1.01e3 g, shown 1010 g), and with zeros
    the working never reached left out ("T_f = 27.77" over a card of 27.80 °C, padded from
    27.8; physics round, 2026-12-17)."""
    if not worked.unit:
        worked = Number(worked.value, worked.places, card.unit)
    return rounding_of(card, worked) or rounding_of(_unpadded(card), worked)


def _unpadded(card: Number) -> Number:
    """The card to the places its digits carry: 27.80 is 27.8, to one place."""
    places = card.places
    while places is not None and places > 0 and (card.value * 10 ** (places - 1)).denominator == 1:
        places -= 1
    return Number(card.value, places, card.unit)


def _signed_as(card: Number, worked: Number) -> Number:
    sign = -1 if card.value < 0 else 1
    return Number(abs(worked.value) * sign, worked.places, card.unit)


def rounding_of(card: Number, worked: Number) -> bool:
    """The card's value is a rounding of the working's, in the same unit."""
    # A whole card ("3" buses for 2.67) may be a count rounded up or down as the question
    # needs (review); a whole card in a unit of measure is a rounding of its working: the
    # tension at the bottom carded 104 N beside the top's 45.57 N (2026-11-20).
    if worked.places is None or worked.unit != card.unit or card.places is None:
        return False
    if card.places == 0 and not measured(card.unit):
        return False
    if round_places(worked.value, card.places) != round_places(card.value, card.places):
        return False
    # The working says no more than the card: nothing to take back.
    return worked.places > card.places
