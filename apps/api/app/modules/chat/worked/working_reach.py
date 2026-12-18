# ruff: noqa: RUF002, RUF003 -- the module reads × and − as replies write them.
"""Whether a reply's own working reaches a value: the arithmetic of its last line of
working, on numbers the reply writes, comes to the value within its rounding
(``formal_cards.ReplyCard.worked``; the owner's rule keeps a worked answer, never a slip)."""

from __future__ import annotations

import math
import re
from collections.abc import Sequence

from app.modules.chat.worked.card_walk import is_card
from app.services.text.md_fence_scan import iter_fences

# Beyond the card's own rounding (half its last digit), what a working that rounded along
# the way drifts by: 0.273 A carried into R = 220/0.273 is 805.9 Ω for 806.7. A value
# rounded too soon (R = 220/0.27 = 814.8 Ω, live G8 t42) is 1% off and no rounding of it.
ROUNDING = 0.005
# A number the working writes: "1,200", "0.32", "2.4 \times 10^{3}".
# It opens on a number's first digit: a later one finds no match the first does not
# (``tex_arithmetic._SCIENTIFIC``).
_POWER = re.compile(
    r"(?<!\d)(\d(?:[\d.]*\d)?)\s*(?:\\times|\\cdot|\u00d7|\*)\s*10\s*\^\s*\{?\s*([-+]?\d+)\s*\}?"
)
_NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*(?:e[-+]?\d+)?")
_TIGHT_SPACE = re.compile(r"(?<=\d)(?:\\,|\\ |\{,\}| )(?=\d{3}(?!\d))")

# The sides of a line of working: "a = \\frac{8.04}{0.2} \\approx 40.2 m/s^2" has three.
SIDES = re.compile(r"=|\\approx(?![A-Za-z])|≈")
# A number on its own once read, a power of ten included: "40.2", "(3e-6)". It works nothing.
# "\\d*\\.?\\d+" split a run of digits every way (quadratic, the regex scan of 2026-12-14).
_ONE_NUMBER = re.compile(r"\(*[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:e[-+]?\d+)?\)*")
# A decimal the arithmetic puts in, which may be an earlier value rounded too soon.
_DECIMAL = re.compile(r"(?<![\d.])\d+\.\d+(?![\d.])")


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


def _arithmetic(line: str) -> list[tuple[str, float]]:
    """Each side of a line that works something out, as plain arithmetic, with its value."""
    from app.modules.chat.worked.tex_arithmetic import evaluate, plain_arithmetic

    sides = []
    for side in SIDES.split(line):
        plain = plain_arithmetic(side.strip())
        if plain is None or _ONE_NUMBER.fullmatch(plain):
            continue
        reached = evaluate(plain)
        if reached is not None:
            sides.append((plain, reached))
    return sides


def works_out(value: float, rounding: float, above: str, text: str) -> bool:
    """The working ``above`` a card of ``value`` (``rounding``: half its last digit) works
    that value out, and right: its last line of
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
        slack = max(rounding, ROUNDING * abs(reached))
        if abs(abs(reached) - abs(value)) > slack:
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
        return unrounded is None or abs(abs(unrounded) - abs(value)) <= slack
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
    return any(abs(value - reached) > ROUNDING * max(abs(reached), 1.0) for value in values)


def _converts_units(line: str) -> bool:
    """The line's last statement writes a unit after its first "=": one quantity in two
    units ("= 6\\,\\text{kWh} = 6 \\times 3.6 \\times 10^{6}\\,\\text{J}")."""
    sides = SIDES.split(_STATEMENT_BREAK.split(line)[-1])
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
