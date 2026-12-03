# ruff: noqa: RUF001 -- the module reads the minus signs and micro signs as cards write them.
"""A quiz card's options as values, held to a server solve of its question.

Live (2026-12-03, 500-turn chat): a practice card asked "Solve log base 3 of (x + 1) + log
base 3 of (x - 3) = 2" and keyed x = 4, which none of its options was right about (the root
is 1 + √13); a card on a capacitor discharging for two time constants keyed 1.84 V, the value
after one, while its own explanation worked out 0.68 V. So an option is read as a value here
(a number or a few, with its unit), the server's answer to the card's question likewise, and
the two compared at the places each is written to. A card whose options are not all values of
the server's kind (words, a matrix, an expression with a letter, another unit) is not judged.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.modules.chat.worked.tex_arithmetic import evaluate, plain_branches
from app.modules.chat.worked.working_numbers import rounds_to

# What a value is written with that is no part of it: maths dollars, a thin space, a sign
# that it is near ("≈ 0.68 V" is 0.68 V).
_DECOR = re.compile(r"\$|\\[,;!]|\\approx|≈|~|\\quad")
# A unit set as TeX: "\mathrm{V}" is "V".
_TEX_UNIT = re.compile(r"\\(?:mathrm|text|operatorname)\s*\{([^{}]*)\}")
# A value's name before it: "x = 4", "V_C = 0.68 V", "λ = 3".
_NAMED = re.compile(r"^\s*[^\W\d][\w']*(?:_\{?[\w,]+\}?)?(?:\([^()]*\))?\s*=\s*")
# Several values in one answer: "x = 4 and x = -2", "x = -3 or x = 4".
_SEVERAL = re.compile(r"\s+(?:and|or)\s+|\s*;\s*|,\s+(?=[^\W\d][\w']*\s*=)", re.IGNORECASE)
# A unit run on to its number ("54.1g"): spaced, so the number reads alone.
_RUN_ON = re.compile(r"(?<=\d)(?=[A-Za-zµμΩ°%])")
# A word that may be a unit: letters, with powers, a slash or a dot between them ("m/s^2",
# "kJ/mol", "°C"); never an operator ("3 ± i√3" is no 3 in units of ±).
_UNIT_WORD = re.compile(r"[A-Za-zµΩ°%][A-Za-z0-9µΩ°%/·^²³⁻¹*-]*")
# TeX's names for the letters units use.
_TEX_LETTERS = {"^\\circ": "°", "\\circ": "°", "\\Omega": "Ω", "\\mu": "µ", "\\%": "%"}
_NUMBER = re.compile(r"(?<![\w.])[-−]?\d+(?:\.\d+)?(?![\w.]*\d)")
# A number written to decimal places: one a value may be rounded to. A whole number is
# exact: 3 is no rounding of √14 - 1 (2.74), the root a card keyed x = 3 missed.
_DECIMAL = re.compile(r"-?\d+\.\d+")
# Two values this close are one, whatever either is written to.
_SAME = 1e-9


@dataclass(frozen=True)
class Value:
    """One answer as numbers: its values (one, or each of several roots), as written, and
    its unit ("" for a pure number)."""

    numbers: tuple[float, ...]
    written: tuple[str, ...]
    unit: str


def _unit(word: str) -> str:
    """A unit as one spelling: the micro sign and the Greek mu are one letter."""
    return word.replace("μ", "µ").replace("ohms", "Ω").replace("ohm", "Ω").rstrip(".,")


def _one(text: str) -> tuple[list[float], list[str], str] | None:
    """One value and its unit ("0.68 V", "1 + \\sqrt{13}", "1 \\pm 2"), or None."""
    text = _NAMED.sub("", text, count=1).strip()
    tokens = _RUN_ON.sub(" ", text).split()
    for cut in range(len(tokens), 0, -1):
        expression = " ".join(tokens[:cut])
        branches = plain_branches(expression)
        if not branches:
            continue
        numbers = [evaluate(branch) for branch in branches]
        if any(number is None for number in numbers):
            continue
        # A unit is one word after the number ("13.2 g FeS" is grams): what follows names
        # the substance.
        unit = _unit(tokens[cut]) if cut < len(tokens) else ""
        if unit and not _UNIT_WORD.fullmatch(unit):
            return None
        written = [branch.replace("−", "-") for branch in branches]
        return [n for n in numbers if n is not None], written, unit
    return None


def read_value(text: str) -> Value | None:
    """``text`` as a value, or None when it is not one: words, a letter, a matrix."""
    for tex, letter in _TEX_LETTERS.items():
        text = text.replace(tex, letter)
    plain = _TEX_UNIT.sub(
        lambda unit: f" {unit[1].strip()}", _DECOR.sub(" ", text.replace("\\text{ or }", " or "))
    )
    plain = plain.replace("−", "-").strip().rstrip(".")
    numbers: list[float] = []
    written: list[str] = []
    units: set[str] = set()
    for piece in _SEVERAL.split(plain):
        if not piece.strip():
            continue
        found = _one(piece)
        if found is None:
            return None
        numbers += found[0]
        written += found[1]
        units.add(found[2])
    if not numbers or len(units) != 1:
        return None
    return Value(tuple(numbers), tuple(written), units.pop())


def _close(a: float, a_text: str, b: float, b_text: str) -> bool:
    """Two numbers are one: equal, or either the other rounded to the decimal places it is
    written to."""
    if abs(a - b) <= _SAME * max(1.0, abs(a), abs(b)):
        return True
    return bool(
        (_DECIMAL.fullmatch(b_text) and rounds_to(a, b_text))
        or (_DECIMAL.fullmatch(a_text) and rounds_to(b, a_text))
    )


def same_value(a: Value, b: Value) -> bool:
    """One answer: the same unit, and each number of one the other's, in any order."""
    if a.unit != b.unit or len(set(a.numbers)) != len(set(b.numbers)):
        return False
    pairs_a = sorted(zip(a.numbers, a.written, strict=True))
    pairs_b = sorted(zip(b.numbers, b.written, strict=True))
    return all(
        _close(x, x_text, y, y_text)
        for (x, x_text), (y, y_text) in zip(pairs_a, pairs_b, strict=False)
    )


def server_value(canonical: str, options: list[Value]) -> Value | None:
    """The server's answer of the options' kind: "Limiting reagent = S; 13.2 g FeS" holds
    one value in grams. None when it holds none, or more than one, of their unit."""
    units = {option.unit for option in options}
    found = [
        value
        for piece in re.split(r"\s*;\s*", canonical)
        if (value := read_value(piece)) is not None and value.unit in units
    ]
    return found[0] if len(found) == 1 else None


@dataclass(frozen=True)
class Verdict:
    """The server's word on a card: the option that is right, or that none (or several)
    is."""

    right: int | None


def verdict(canonical: str, options: list[str]) -> Verdict | None:
    """Which option the server's answer is, when every option is a value of its unit: one
    option (``right``), or none or several (``right`` None, the card cannot stand). None when
    the card is not judged: an option that is no value, units that differ from the server's,
    or a server answer of another kind ("M(H2) = 2.02 g/mol" beside options in grams)."""
    values = [read_value(option) for option in options]
    if len(values) < 2 or any(value is None for value in values):
        return None
    read = [value for value in values if value is not None]
    if len({value.unit for value in read}) != 1:
        return None
    server = server_value(canonical, read)
    if server is None:
        return None
    holding = [index for index, value in enumerate(read) if same_value(value, server)]
    return Verdict(holding[0] if len(holding) == 1 else None)


def reached_option(explanation: str, options: list[str]) -> int | None:
    """The option the explanation's working ends on: of the numbers it writes, the last
    that is an option's value, when it is that one option's alone."""
    values = [read_value(option) for option in options]
    last: int | None = None
    for match in _NUMBER.finditer(explanation.replace("−", "-")):
        written = match.group(0).replace("−", "-")
        number = float(written)
        holding = [
            index
            for index, value in enumerate(values)
            if value is not None
            and len(value.numbers) == 1
            and _close(number, written, value.numbers[0], value.written[0])
        ]
        if len(holding) == 1:
            last = holding[0]
        elif holding:
            last = None
    return last
