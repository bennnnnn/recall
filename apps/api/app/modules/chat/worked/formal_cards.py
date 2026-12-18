# ruff: noqa: RUF002, RUF003 -- the module reads × and − as replies write them.
"""The reply's own answer cards held to the server's values, card to card.

Each ```answer card the reply ends a part on is read as a quantity (its number and unit,
in any unit of its kind: 0.01 m² and 100 cm² are one area, 50 Ω is a resistance) and paired
with the server's value for the part it answers: by the part's letter when both have one,
otherwise within each kind: the one card of a kind, or each card by the name it gives its
value. Cards of one kind with no names are never paired by order, so never corrected. A card stands when the server's value, in the card's
unit and size, is within the card's rounding of it, anywhere in the range the standard
constants allow (g as 9.8 or 10: the book's g is an assumption, not an error), and when
the reply never wrote one of the question's numbers the server's value is worked from, it
read the question another way and is not held to that reading. A card its own working
reaches (the working above it ends on the card's value) stands too: the reply worked the
question out its own way, and the server never stamps its value over a worked answer it
contradicts (owner's rule; a rocket's 40.2 m/s², thrust less weight over mass, was carded
the formal reading's 10 N / 0.2 kg = 50 m/s², textbook round 2026-11-26). Any other card,
one no working reaches, is the server's: its value replaces the card's, with one line
saying where it comes from. No card is ever added: a part the reply did not card keeps
what it wrote.
"""

from __future__ import annotations

import logging
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from typing import Any

from app.modules.chat.worked.bracket_form import other_form
from app.modules.chat.worked.card_walk import answer_cards, is_card
from app.modules.chat.worked.working_numbers import half_last_place
from app.services.formal.answer import FormalValue
from app.services.part.answer_cards import PART_ANSWER_HEADING
from app.services.stem.answer_check import read_verified_value
from app.services.stem.answer_fence import (
    UNCHECKED_ANSWER_MARKER,
    answer_fence_value,
)
from app.services.stem.latex_markup import without_markup
from app.services.stem.rounding_rule import RULE, Precision, for_card
from app.services.text.md_fence_scan import iter_fences

logger = logging.getLogger(__name__)

# Beyond the card's own rounding (half its last digit), what a working that rounded along
# the way drifts by: 0.273 A carried into R = 220/0.273 is 805.9 Ω for 806.7. A value
# rounded too soon (R = 220/0.27 = 814.8 Ω, live G8 t42) is 1% off and no rounding of it.
_ROUNDING = 0.005
# "**(b) Current through the lamp**": a part's own heading above its working.
# Its blanks are its own line's: blanks across blank lines found the heading below them from
# each line's start again (quadratic on a run of them, the regex scan of 2026-12-14); that
# line's own start finds it once.
_PART_HEADING = re.compile(r"^[^\S\n]*(?:#{1,4}\s+)?\*\*\((?P<letter>[a-h])\)", re.MULTILINE)
# A number the working writes: "1,200", "0.32", "2.4 \times 10^{3}".
# It opens on a number's first digit: a later one finds no match the first does not
# (``tex_arithmetic._SCIENTIFIC``).
_POWER = re.compile(
    r"(?<!\d)(\d(?:[\d.]*\d)?)\s*(?:\\times|\\cdot|\u00d7|\*)\s*10\s*\^\s*\{?\s*([-+]?\d+)\s*\}?"
)
_NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*(?:e[-+]?\d+)?")
_TIGHT_SPACE = re.compile(r"(?<=\d)(?:\\,|\\ |\{,\}| )(?=\d{3}(?!\d))")


@dataclass(frozen=True)
class ReplyCard:
    """One card: the part it answers ("" when no heading names one), where its body is,
    and its value as a number, the unit written, and the digits after the point."""

    letter: str
    body_start: int
    body_end: int
    value: float
    unit: str
    places: int | None
    # The card's own name for its value ("T2" from "T_2 = 30 N"), "" for none.
    label: str = ""
    # The working above the card ends on the card's value: the reply worked it out.
    worked: bool = False

    def shown_quantity(self, text: str) -> str:
        """The digits and unit as displayed, without a label or directional note."""
        body = _plain_value(_one_form(text[self.body_start : self.body_end]))
        shown = without_markup(answer_fence_value(body))
        return _SIDES.split(shown)[-1].strip()


def reply_cards(text: str, marks: Sequence[str] = ()) -> list[ReplyCard]:
    """Each card holding one plain value, with the part its heading names. A card is
    ``card_walk``'s: closed, or the last left open to the reply's end, which the closer
    closes after this pass (a reply cut off at the length limit). ``marks``: the currencies
    the server's values are in ("$", "ETB"), read off a card as a sum of money's unit."""
    cards: list[ReplyCard] = []
    for card in answer_cards(text):
        fence = card.fence
        above, body = text[card.since_card : fence.start], card.body(text)
        read = read_verified_value(_plain_value(_one_form(_without_marks(body, marks))))
        if read is None or len(read.numbers) != 1:
            continue
        number = read.numbers[0]
        card_read = ReplyCard(
            letter=_letter(above),
            body_start=fence.body_start,
            body_end=fence.body_end,
            value=float(number.value),
            unit=number.unit,
            places=number.places,
            label=read.label or "",
        )
        cards.append(replace(card_read, worked=_worked_to(card_read, above, text)))
    return cards


def _without_marks(body: str, marks: Sequence[str]) -> str:
    """``body`` with each currency in ``marks`` taken off its amount: "\\$4.00", "€36",
    "650\\ \\text{ETB}" read as 4.00, 36 and 650, the money's kind the server's value says."""
    for mark in marks:
        escaped = re.escape(mark)
        body = re.sub(rf"\\(?:text|mathrm)\s*\{{\s*\\?{escaped}\s*\}}", " ", body)
        body = re.sub(r"\\\$" if mark == "$" else escaped, " ", body)
        if mark == "$":
            body = re.sub(r"\$(?=\s*\d)", " ", body)
    return body


# The sides of a line of working: "a = \\frac{8.04}{0.2} \\approx 40.2 m/s^2" has three.
_SIDES = re.compile(r"=|\\approx(?![A-Za-z])|≈")
# A number on its own once read, a power of ten included: "40.2", "(3e-6)". It works nothing.
# "\\d*\\.?\\d+" split a long run of digits every way (quadratic, the regex scan of
# 2026-12-14): the same numbers, read one way.
_ONE_NUMBER = re.compile(r"\(*[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:e[-+]?\d+)?\)*")
# A decimal the arithmetic puts in, which may be an earlier value rounded too soon.
_DECIMAL = re.compile(r"(?<![\d.])\d+\.\d+(?![\d.])")


def working_reaches_its_answer(text: str, values: Sequence[FormalValue]) -> bool:
    """The reply's answer, its last card, is one its own working works out
    (``ReplyCard.worked``): a worked answer, which the owner's rule keeps over any server value.
    A worked step carded earlier says nothing of a slip after it, and a last card that holds no
    one value (``100 m = 0.1 km``, a sentence) is no worked answer either. ``values``: the
    server's, whose currencies a card's sum of money is read in, as ``held_to_server`` reads it."""
    every = list(answer_cards(text))
    if not every:
        return False
    last = every[-1]
    from app.services.formal.money import currency_mark

    marks = [mark for value in values if (mark := currency_mark(value.unit)) is not None]
    cards = reply_cards(text, marks)
    return bool(cards) and cards[-1].body_start == last.fence.body_start and cards[-1].worked


def _arithmetic(line: str) -> list[tuple[str, float]]:
    """Each side of a line that works something out, as plain arithmetic, with its value."""
    from app.modules.chat.worked.tex_arithmetic import evaluate, plain_arithmetic

    sides = []
    for side in _SIDES.split(line):
        plain = plain_arithmetic(side.strip())
        if plain is None or _ONE_NUMBER.fullmatch(plain):
            continue
        reached = evaluate(plain)
        if reached is not None:
            sides.append((plain, reached))
    return sides


def _worked_to(card: ReplyCard, above: str, text: str) -> bool:
    """The working above the card works its value out, and right: its last line of
    arithmetic, the numbers put into a formula ("2 × 20 × 0.1", "\\frac{10 - 0.2 × 9.8}{0.2}
    ≈ 40.2"), inline or in display maths, comes to the card's value within the card's
    rounding, on numbers the reply holds (``_held``), and still does with every earlier value
    it rounded put back unrounded, and every side of that line comes to the same value. A
    formula in symbols, a value stated alone and a power of
    ten work nothing out ("R = \\frac{v^2 \\sin 2θ}{g}" over "R = 32.4 m"); "I = 60/220 ≈
    0.27", then "R = 220/0.27 = 814.8" is a slip, 806.67 unrounded (review of #2604). The
    owner's rule keeps a right working; it never keeps a slip."""
    from app.modules.chat.worked.tex_arithmetic import evaluate, maths_lines

    lines = maths_lines(above)
    for index in range(len(lines) - 1, -1, -1):
        sides = _arithmetic(lines[index])
        if not sides:
            continue
        plain, reached = sides[-1]
        slack = max(_rounding(card), _ROUNDING * abs(reached))
        if abs(abs(reached) - abs(card.value)) > slack:
            return False
        if _broken_chain(lines[index], reached):
            return False
        # A chain that changes unit holds its data in its first side ("2 kW x 3 h"); its
        # factors after ("x 3.6 x 10^6") are the units', which no reply writes twice.
        held = sides[0][0] if _converts_units(lines[index]) else plain
        if not _held(held, written_numbers(text.replace(lines[index], " ", 1))):
            return False
        earlier = [value for line in lines[:index] for _plain, value in _arithmetic(line)]
        unrounded = evaluate(_unrounded_inputs(plain, earlier))
        return unrounded is None or abs(abs(unrounded) - abs(card.value)) <= slack
    return False


# Two statements in one line ("l_{maj} = 2(10) = 20, l_{min} = 2(6) = 12"): each its own chain.
_STATEMENT_BREAK = re.compile(r"(?:(?<!\\),\s+|;\s*|\\q?quad\s*)(?=[A-Za-z\\][^,;=]{0,40}=)")
# A TeX command's name ("\times", "\frac"), never a unit's letters.
_TEX_COMMAND = re.compile(r"\\[A-Za-z]+")


def _broken_chain(line: str, reached: float) -> bool:
    """A line whose last statement equates sides that differ is a slip, not a working:
    "4 / 0.40 = 10 \\times 2 = 20" reaches no 20 (live, 2026-11-30). A chain that changes
    unit on the way ("6\\,\\text{kWh} = 6 \\times 3.6 \\times 10^{6}\\,\\text{J}", "60 km/h
    = 60 × 1000/3600 = 16.67 m/s") states one quantity in two units, and is no slip."""
    statement = _STATEMENT_BREAK.split(line)[-1]
    if _converts_units(statement):
        return False
    values = [value for _plain, value in _arithmetic(statement)]
    return any(abs(value - reached) > _ROUNDING * max(abs(reached), 1.0) for value in values)


def _converts_units(line: str) -> bool:
    """The line's last statement writes a unit after its first "=": one quantity in two
    units ("= 6\\,\\text{kWh} = 6 \\times 3.6 \\times 10^{6}\\,\\text{J}")."""
    sides = _SIDES.split(_STATEMENT_BREAK.split(line)[-1])
    return any(re.search(r"[A-Za-z]", _TEX_COMMAND.sub(" ", side)) for side in sides[1:])


def _unrounded_inputs(plain: str, earlier: Sequence[float]) -> str:
    """The arithmetic with each decimal that rounds an earlier value put back as that value:
    0.27 after "60/220" is 0.272727."""

    def unrounded(match: re.Match[str]) -> str:
        written = match.group()
        places = len(written.partition(".")[2])
        number = float(written)
        for value in reversed(earlier):
            if value != number and round(abs(value), places) == number:
                return repr(abs(value))
        return written

    return _DECIMAL.sub(unrounded, plain)


_PLAIN_NUMBER = re.compile(r"\d*\.?\d+(?:e[-+]?\d+)?")
# A small whole number is a count or a factor of a formula ("2 × F × r", "½"): held anywhere.
_FACTOR = 12
_SCALES = tuple(10.0**power for power in range(-9, 10))


def _held(plain: str, elsewhere: Sequence[float]) -> bool:
    """Each number of the arithmetic is one the reply writes elsewhere, in any unit of ten
    (200 g is 0.2 kg, 10 cm 0.1 m), or a small whole factor."""
    for spelling in _PLAIN_NUMBER.findall(plain):
        number = float(spelling)
        if number == int(number) and abs(number) <= _FACTOR:
            continue
        if not any(
            math.isclose(number, other * scale, rel_tol=1e-9)
            for other in elsewhere
            for scale in _SCALES
        ):
            return False
    return True


_PERCENT_WORD = re.compile(r"\\text\{\s*per\s*cent\s*\}|\bper\s*cent\b", re.IGNORECASE)


def _one_form(body: str) -> str:
    """The card with a second form of its value dropped, when the bracket states the same
    value another way: "0.840 (84.0 percent)" is 0.840 once, so a wrong "0.79 (79%)" is
    still held to the server's 84 % (the review of #2491's merge, owner's phone 2026-11-17).
    A bracket that states another value leaves the card unread: it says two things."""
    lines = body.rstrip("\n").split("\n")
    match = other_form(lines[-1])
    if match is None:
        return body
    first, other = (
        read_verified_value(_plain_value(_PERCENT_WORD.sub(r"\\%", part))) for part in match
    )
    if first is None or other is None or len(first.numbers) != 1 or len(other.numbers) != 1:
        return body
    if not _same_value(first.numbers[0], other.numbers[0]):
        return body
    return "\n".join([*lines[:-1], match[0]])


def _same_value(one: Any, two: Any) -> bool:
    """Two written values are one quantity: 0.84 and 84 %, 1.5 kJ and 1500 J."""
    from app.services.formal.maths import as_quantity

    try:
        left = as_quantity(float(one.value), one.unit or "dimensionless")
        right = as_quantity(float(two.value), two.unit or "dimensionless").to(left.units)
    except Exception as exc:  # pint: kinds that do not convert are two values
        logger.info("formal answer: a card's two forms not compared (%s)", type(exc).__name__)
        return False
    return math.isclose(left.magnitude, right.magnitude, rel_tol=_ROUNDING * 2)


# A note in brackets after the value, "(clockwise)", "(ratio)", brackets inside it too.
# Blanks from where their run opens (quadratic from each blank of a long run, the regex scan of
# 2026-12-14).
_NOTE = re.compile(r"(?<!\s)\s*\((?:[^()\d\n]|\([^()\d\n]*\))*\)\s*$")
# A direction or a label in words after the maths: "$10\,\mathrm{m/s}$ east".
_WORDS_AFTER = re.compile(r"^(.*[}$])\s+[A-Za-z][A-Za-z ]*$")
_UNIT_GROUP = re.compile(r"\\(?:text|mathrm)\s*\{([^{}]*)\}")
# Two unit letters a space or a thin space joins are a product: "N m", "N\,m" is N·m.
_JOINED_UNITS = re.compile(r"(?<=[A-Za-zΩ])(?:\s+|\\,|\\ )(?=[A-Za-zΩ])")


def _plain_value(body: str) -> str:
    """The card's body with a note after its value dropped and a product of units kept
    whole ("N m" read as one N·m, not nanometres)."""
    lines = body.rstrip("\n").split("\n")
    value = lines[-1]
    for _ in range(3):
        value = _NOTE.sub("", value).strip()
        value = _WORDS_AFTER.sub(r"\1", value).strip().strip("$").strip()
    value = _UNIT_GROUP.sub(lambda m: "\\mathrm{" + _JOINED_UNITS.sub("·", m.group(1)) + "}", value)
    value = _JOINED_UNITS.sub("·", value) if "\\mathrm" not in value else value
    return "\n".join([*lines[:-1], value])


def _letter(above: str) -> str:
    """The part the text since the last card names: its last Answer (b) heading, else its
    last part heading; "" for none."""
    answers = [
        match.group("letter")
        for line in above.split("\n")
        if (match := PART_ANSWER_HEADING.match(line)) is not None
    ]
    if answers:
        return answers[-1]
    parts = [match.group("letter") for match in _PART_HEADING.finditer(above)]
    return parts[-1] if parts else ""


def written_numbers(text: str) -> list[float]:
    """Every number the reply writes outside its cards, powers of ten included."""
    from app.services.formal.solve import parse_number

    outside = text
    for fence in reversed(list(iter_fences(text))):
        if is_card(fence, text):
            outside = outside[: fence.start] + "\n" + outside[fence.end :]
    numbers: list[float] = []
    # "20\,000" is one number, and "40 120" two: each spelling is read, the union kept.
    for spelling in {outside, _TIGHT_SPACE.sub("", outside)}:
        numbers += [float(m.group(1)) * 10.0 ** int(m.group(2)) for m in _POWER.finditer(spelling)]
        for match in _NUMBER.finditer(_POWER.sub(" ", spelling)):
            number = parse_number(match.group())
            if number is not None:
                numbers.append(number)
    return numbers


def _read_it_so(value: FormalValue, numbers: Sequence[float]) -> bool:
    """The reply wrote every number of the question the server's value is worked from."""
    return all(
        any(math.isclose(used, n, rel_tol=1e-6, abs_tol=1e-12) for n in numbers)
        for used in value.uses
    )


def _kind(unit: str) -> Any | None:
    from app.services.formal.maths import as_quantity

    try:
        return as_quantity(1.0, unit).dimensionality
    except Exception as exc:  # pint: a unit it cannot read, so no kind to pair by
        logger.info("formal answer: a card's unit not read (%s)", type(exc).__name__)
        return None


def _in_card_unit(server: float, value: FormalValue, card: ReplyCard) -> list[float]:
    """The server's ``server`` (in its asked unit) as the card would write it: in the
    card's unit, or, for a card with no unit, both the bare number and the pure number."""
    from app.services.formal.maths import as_quantity

    quantity = as_quantity(server, value.unit)
    if not card.unit or quantity.dimensionless:
        # A card with no unit, or a count a card names in words ("4000 turns": pint reads
        # a turn as an angle): the bare number, and the pure number (90% is 0.9).
        bare = [server]
        if quantity.dimensionless:
            bare.append(float(quantity.to("dimensionless").magnitude))
            if card.unit:
                bare += _in_unit_if_pure(quantity, card.unit)
        return bare
    return [float(quantity.to(as_quantity(1.0, card.unit).units).magnitude)]


def _card_label(body: str) -> str:
    """The card's own "T_2 = " before its value, kept when the value is replaced."""
    value = body.rstrip("\n").split("\n")[-1].strip().strip("$")
    left, equals, _right = value.rpartition("=")
    return f"{left.strip()} = " if equals and left.strip() else ""


def _asked_slack(card: ReplyCard, asked: Precision) -> float:
    """The rounding the question asked of the card's value (one of a unit, its cards')."""
    asked = for_card(asked, card.unit)
    if asked.places >= 0:
        return half_last_place(asked.places)
    if asked.figures > 0 and card.value:
        return 0.5 * 10.0 ** (math.floor(math.log10(abs(card.value))) - asked.figures + 1)
    return 0.0


def _rounding(card: ReplyCard) -> float:
    """Half the card's last digit, when it shows two significant figures or more: 0.27 may
    round 0.2727, but a lone "2" is no rounding of 1.5."""
    if card.places is None:
        return 0.0
    # A card in powers of ten has places below 0: 1.5 x 10^6 is to the hundred thousand.
    shown = f"{abs(card.value):.{max(card.places, 0)}f}".replace(".", "")
    digits = shown.lstrip("0").rstrip("0") if card.places < 0 else shown.lstrip("0")
    return half_last_place(card.places) if len(digits) >= 2 else 0.0


def _in_unit_if_pure(quantity: Any, unit: str) -> list[float]:
    """A pure number as a card's percent ("0.9" as "90 %"); nothing for any other unit."""
    from app.services.formal.maths import as_quantity

    try:
        target = as_quantity(1.0, unit)
        if "percent" not in str(target.units):
            return []
        return [float(quantity.to(target.units).magnitude)]
    except Exception as exc:  # pint: no such unit
        logger.info("formal answer: no percent unit (%s)", type(exc).__name__)
        return []


def _on_a_scale(value: FormalValue, card: ReplyCard) -> bool:
    """A temperature on a scale (°C, °F) whose sign is its value, not a direction: -10 °C
    is no +10 °C, where a velocity's sign is the reply's own convention (review)."""
    from app.services.formal.maths import as_quantity

    try:
        units = [value.unit, *([card.unit] if card.unit else [])]
        return any(not as_quantity(1.0, unit)._is_multiplicative for unit in units)
    except Exception as exc:  # pint: a unit it cannot read is no temperature scale
        logger.info("formal answer: a unit not read (%s)", type(exc).__name__)
        return False


def _signed_by_definition(value: FormalValue, card: ReplyCard) -> bool:
    """An energy the setup's own formula made negative (heat given out, Q = mcΔT with ΔT =
    final - initial), carded as that same quantity: unlabelled or under the setup's own
    symbol. Its sign is its definition's, so a card that flips it to a size is no
    agreement: "7700 J (heat lost)" against the setup's -7700 J (owner, 2026-11-20). A card
    that names another quantity ("Q_{lost} = 7700 J", "E_{photon} = 1.89 eV" for a setup's
    ΔE) states a size, and a positive setup value may have named the heat released, so
    both compare sizes."""
    if value.value >= 0 or _kind(value.unit) != _kind("J"):
        return False
    return not card.label or _plain_label(card.label) == _plain_label(value.symbol)


def agrees(
    card: ReplyCard, value: FormalValue, asked: Precision = RULE, *, signed: bool = False
) -> bool | None:
    """The card states the server's value, within its rounding and the constants' range;
    None when the two cannot be compared (kinds that do not convert). ``signed``: the sign
    is the value's own (maths), never a direction a reply may flip."""
    try:
        ends = [_in_card_unit(end, value, card) for end in (value.low, value.high)]
    except Exception as exc:  # pint: kinds that do not convert
        logger.info("formal answer: kinds that do not convert (%s)", type(exc).__name__)
        return None
    rounding = max(_rounding(card), _asked_slack(card, asked))
    signed = signed or _on_a_scale(value, card) or _signed_by_definition(value, card)
    shown = card.value if signed else abs(card.value)
    for low, high in zip(*ends, strict=True):
        lowest, highest = sorted((low, high) if signed else (abs(low), abs(high)))
        slack = max(rounding, _ROUNDING * max(abs(lowest), abs(highest), abs(shown)))
        if lowest - slack <= shown <= highest + slack:
            return True
    return False


def _pairs(
    cards: list[ReplyCard], values: Sequence[FormalValue], *, every_card: int | None = None
) -> list[tuple[ReplyCard, FormalValue]]:
    """Each server value with the card that answers its part: by letter when both name
    parts and every lettered pair is of one kind, then the values no letter paired among
    the cards left, by kind, when they are as many: one with one, several by the cards' own
    names. A reply that letters its parts its own way (a part asked in words left out, so
    (b) is the resistance the setup calls (c)) pairs that part by kind (Claude on #2501)."""
    lettered = _by_letter(cards, values) or []
    paired_cards = {id(card) for card, _ in lettered}
    paired_values = {id(value) for _, value in lettered}
    rest = [value for value in values if id(value) not in paired_values]
    if not rest:
        return lettered
    left = [card for card in cards if id(card) not in paired_cards]
    # The cards a letter paired are no longer in play: what is left is counted alone.
    unpaired = None if every_card is None else every_card - len(paired_cards)
    return lettered + _by_kind(left, rest, every_card=unpaired)


def _by_kind(
    cards: list[ReplyCard], values: Sequence[FormalValue], *, every_card: int | None = None
) -> list[tuple[ReplyCard, FormalValue]]:
    """The cards and values of each kind, when they are as many: one with one, several by
    the cards' own names (``_by_label``). ``every_card``: the reply's answer cards, those
    no card reader parsed included; one card is the answer alone only when it is the only
    one."""
    pairs: list[tuple[ReplyCard, FormalValue]] = []
    kinds = {str(_kind(value.unit)) for value in values}
    # A mean and a median carded (a) and (b), the mean's "\bar{x} = 79.80" no card the
    # reader parsed: the median's card was taken for the only one, and the server's mean
    # written into it, "M = 79.80" under working that reaches 85 (QA chat, 2026-12-12).
    only = len(cards) == 1 and (every_card is None or every_card <= 1)
    for kind in kinds:
        own = [value for value in values if str(_kind(value.unit)) == kind]
        of_kind = [card for card in cards if card.unit and str(_kind(card.unit)) == kind]
        alone = len(own) == 1 and only
        if not of_kind and alone and (not cards[0].unit or _kind(cards[0].unit) is None):
            # The card left its unit off, or names what it counts ("10 pencils").
            of_kind = cards
        if len(of_kind) == len(own) == 1:
            pairs.append((of_kind[0], own[0]))
        elif len(of_kind) == len(own):
            pairs += _by_label(of_kind, own)
    return pairs


# A Greek letter a card writes, by the name a setup's symbol spells it with.
_GREEK_NAMES = {
    "\u0394": "Delta", "\u03b1": "alpha", "\u03b2": "beta", "\u03b3": "gamma",
    "\u03b8": "theta", "\u03bb": "lambda", "\u03bc": "mu", "\u03c1": "rho",
    "\u03c3": "sigma", "\u03c4": "tau", "\u03b7": "eta", "\u03c9": "omega",
    "\u03c6": "phi", "\u03b5": "epsilon",
}  # fmt: skip


def _plain_label(text: str) -> str:
    """A name as one key: "\\tau_{cw}", "τcw" and "tau_cw" alike."""
    spelled = "".join(_GREEK_NAMES.get(char, char) for char in text)
    return re.sub(r"[\s{}_\\]", "", spelled).lower()


def _by_label(
    cards: list[ReplyCard], values: list[FormalValue]
) -> list[tuple[ReplyCard, FormalValue]]:
    """Several values of one kind (two tensions): each card with the value its own label
    names, never by order: "T_2 = 30 N" written first is not the first asked (review)."""
    named = {_plain_label(value.symbol): value for value in values}
    return [
        (card, named[_plain_label(card.label)])
        for card in cards
        if card.label and _plain_label(card.label) in named
    ]


def _by_letter(
    cards: list[ReplyCard], values: Sequence[FormalValue]
) -> list[tuple[ReplyCard, FormalValue]] | None:
    if not (all(value.part for value in values) and any(card.letter for card in cards)):
        return None
    by_letter: dict[str, list[ReplyCard]] = {}
    for card in cards:
        by_letter.setdefault(card.letter, []).append(card)
    pairs = [
        (by_letter[value.part][0], value)
        for value in values
        if len(by_letter.get(value.part, [])) == 1
    ]
    if any(_kind(card.unit) != _kind(value.unit) for card, value in pairs if card.unit):
        return None
    return pairs


def held_to_server(
    text: str,
    values: Sequence[FormalValue],
    line: str,
    asked: Precision = RULE,
    *,
    check: bool = False,
) -> str:
    """``text`` with each card that disagrees with the server's value replaced by it, as
    the module docstring says; ``line`` goes directly above each replaced card. A card the
    question asked rounded (``asked``) is held to that rounding: "to 1 d.p." makes 0.3 A
    the server's 0.2727 A, not a slip. ``check``: a card that agrees with the server's
    value stays unverified, with monetary values formatted in the source currency."""
    from app.services.formal.money import currency_mark

    numbers = written_numbers(text)
    marks = [mark for value in values if (mark := currency_mark(value.unit)) is not None]
    cards = reply_cards(text, marks)
    every_card = sum(1 for _ in answer_cards(text))
    pairs = _pairs(cards, values, every_card=every_card)
    if check and not pairs and len(values) == len(cards) == every_card == 1 and _in_words(cards[0]):
        # One value asked, one card that names what it counts or measures in words of its
        # own ("24 years", "7.50 cups", "4 dollars"): it answers it. A card in a unit of
        # another kind ("60 km" for a speed) answers something else.
        pairs = [(cards[0], values[0])]
    elif check and not pairs and len(values) == 1:
        # Several cards (a step's value carded, then the answer): only the one card that
        # states the value exactly is checked; no card is replaced by order.
        stating = [card for card in cards if _in_words(card) and _exactly(card, values[0], asked)]
        pairs = [(stating[0], values[0])] if len(stating) == 1 else []
    changes: list[tuple[ReplyCard, FormalValue, bool]] = []
    for card, value in pairs:
        if not _read_it_so(value, numbers):
            logger.info("formal answer: the reply read a part another way")
            continue
        # A maths answer's sign is its own, never a direction (-5 is no 5).
        verdict = agrees(card, value, asked, signed=check)
        if verdict is None and check and _in_words(card):
            verdict = _same_number(card, value, asked, exact=False)
        # Format a matching maths value within its stated rounding and sign.
        # Physics tolerances can still let a small difference stand.
        exact = check and _exactly(card, value, asked)
        logger.info("formal answer: a card agrees=%s exactly=%s", verdict is True, exact)
        if exact:
            changes.append((card, value, True))
        elif card.worked:
            logger.info("formal answer: the reply's working reaches its card, which stands")
        elif verdict is False:
            changes.append((card, value, False))
    for card, value, agreed in sorted(changes, key=lambda change: -change[0].body_start):
        written = text[card.body_start : card.body_end]
        if agreed:
            body = f"{UNCHECKED_ANSWER_MARKER}\n{_checked_value(written, value)}\n"
            text = f"{text[: card.body_start]}{body}{text[card.body_end :]}"
            continue
        opener = text.rfind("\n", 0, card.body_start - 1) + 1
        named = f"{_card_label(written)}{value.card_value}"
        body = f"{UNCHECKED_ANSWER_MARKER}\n{named}\n"
        text = f"{text[:opener]}{line}\n\n{text[opener : card.body_start]}{body}{text[card.body_end :]}"
    return text


def _in_words(card: ReplyCard) -> bool:
    """The card names its unit in words pint does not read ("pencils", "dollars"), or none."""
    return not card.unit or _kind(card.unit) is None


def _exact_slack(card: ReplyCard, asked: Precision) -> float:
    """What a card checked as the server's value may differ by: the rounding the question
    asked, else half the last place of a card written to two places or more, else nothing."""
    asked_slack = _asked_slack(card, asked)
    if asked_slack:
        return asked_slack
    places = card.places if card.places is not None else 0
    own = half_last_place(places) if places >= 2 else 0.0
    return max(own, 1e-9 * max(1.0, abs(card.value)))


def _same_number(card: ReplyCard, value: FormalValue, asked: Precision, *, exact: bool) -> bool:
    """The card's number is the server's, signed, a unit the card writes in its own words
    ("dollars", "USD") read as the server's: within the exact slack, or within the card's
    rounding and a working's drift."""
    if exact:
        slack = _exact_slack(card, asked)
    else:
        slack = max(_rounding(card), _asked_slack(card, asked), _ROUNDING * abs(card.value))
    low, high = sorted((value.low, value.high))
    return low - slack <= card.value <= high + slack


def _exactly(card: ReplyCard, value: FormalValue, asked: Precision) -> bool:
    """The card states the server's value to its own places, signed (``_exact_slack``)."""
    if _in_words(card):
        return _same_number(card, value, asked, exact=True)
    try:
        ends = [_in_card_unit(end, value, card) for end in (value.low, value.high)]
    except Exception as exc:  # pint: kinds that do not convert
        logger.info("formal answer: kinds that do not convert (%s)", type(exc).__name__)
        return False
    slack = _exact_slack(card, asked)
    return any(
        min(low, high) - slack <= card.value <= max(low, high) + slack
        for low, high in zip(*ends, strict=True)
    )


def _checked_value(written: str, value: FormalValue) -> str:
    """The card's own value, checked, as the reply wrote it; a sum of money of whole cents,
    or any from ten cents up, is written in its currency to the cent
    (``formal.money``) under the card's own label: "$4" is "$4.00". A card of less than a
    cent ("$0.004") or one rounded as asked ("$36" to the nearest dollar) keeps its own."""
    from app.services.formal.money import currency_mark, whole_cents
    from app.services.stem.rounding_rule import SMALL_BELOW

    # From ten cents up every sum is the server's to the cent ($10,440.125 is ≈ $10,440.13;
    # owner, 2026-12-02); below, only whole cents ($0.004 keeps its own).
    money = currency_mark(value.unit) is not None
    if money and (whole_cents(value.value) or abs(value.value) >= SMALL_BELOW):
        return f"{_card_label(written)}{value.card_value}"
    return answer_fence_value(written)
