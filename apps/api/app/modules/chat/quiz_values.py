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

from app.modules.chat.worked.tex_arithmetic import (
    PLAIN_MIXED_NUMBER,
    evaluate,
    is_proper,
    plain_branches,
)
from app.modules.chat.worked.working_numbers import rounds_to

# What a value is written with that is no part of it: maths dollars, a thin space, a sign
# that it is near ("≈ 0.68 V" is 0.68 V).
_DECOR = re.compile(r"\$|\\[,;!]|\\approx|≈|~|\\quad")
# A unit set as TeX: "\mathrm{V}" is "V".
_TEX_UNIT = re.compile(r"\\(?:mathrm|text|operatorname)\s*\{([^{}]*)\}")
# A value's name before it: "x = 4", "V_C = 0.68 V", "λ = 3".
_NAMED = re.compile(r"^\s*([^\W\d][\w']*(?:_\{?[\w,]+\}?)?(?:\([^()]*\))?)\s*=\s*")
# Several values in one answer: "x = 4 and x = -2", "x = -3 or x = 4".
_SEVERAL = re.compile(r"\s+(?:and|or)\s+|\s*;\s*|,\s+(?=[^\W\d][\w']*\s*=)", re.IGNORECASE)
# A unit run on to its number ("54.1g"): spaced, so the number reads alone.
_RUN_ON = re.compile(r"(?<=\d)(?=[A-Za-zµμΩ°%])")
# A word that may be a unit: letters, with powers, a slash or a dot between them ("m/s^2",
# "kJ/mol", "°C", "J/(kg°C)"); never an operator ("3 ± i√3" is no 3 in units of ±).
_UNIT_WORD = re.compile(r"[A-Za-zµΩ°%][A-Za-z0-9µΩ°%/·^²³⁻¹*()-]*")
# The units one letter long a card may write; any other lone letter is a variable ("6x + 2").
_ONE_LETTER_UNITS = frozenset("msgKAVNJWCFHLTh%°Ω")
# What follows a unit's word may name the substance ("13.2 g FeS"), never go on as algebra.
_GOES_ON = re.compile(r"[-+*/^=×÷−\d]")
# TeX's names for the letters units use.
_TEX_LETTERS = {"^\\circ": "°", "\\circ": "°", "\\Omega": "Ω", "\\mu": "µ", "\\%": "%"}
# A number written to decimal places: one a value may be rounded to. A whole number is
# exact: 3 is no rounding of √14 - 1 (2.74), the root a card keyed x = 3 missed.
_DECIMAL = re.compile(r"[-+]?\d+\.\d+")
_WHOLE = re.compile(r"[-+]?\d+")
# A measured value this close to an option, held by none, may be that option written to fewer
# figures, or worked with g as 9.8 for 9.81: no verdict, never a dropped card. Wider, it held
# "19.6 m/s" (the speed after a 20 m drop is 19.80) as the server's 19.81 (p-a#58, 2026-12-03).
_NEAR = 0.005
# Two values this close are one, whatever either is written to.
_SAME = 1e-9
# A mixed number set as TeX: "1\\frac{3}{4}", one and three quarters.
_TEX_MIXED = re.compile(
    r"(?<![\w.])(?P<whole>\d+)\s*\\[dt]?frac\s*\{\s*(?P<num>[1-9]\d*)\s*\}\s*"
    r"\{\s*(?P<den>[1-9]\d*)\s*\}"
)
# A value as working writes it: a fraction, "\\frac{3}{8}", "-\\frac{2}{3}" or "3/8", is one
# value, never its two numbers; else a number. A minus after a value subtracts ("1 -
# \\frac{3}{8}"): no sign of the fraction's.
_WRITTEN = re.compile(
    r"(?P<tex_sign>(?<![\w)}])(?<![\w)}]\s)-\s*)?\\[dt]?frac"
    r"\s*\{\s*(?P<tex_num>-?\d+(?:\.\d+)?)\s*\}\s*\{\s*(?P<tex_den>\d+(?:\.\d+)?)\s*\}"
    r"|(?<![\w.])(?P<num>-?\d+(?:\.\d+)?)\s*/\s*(?P<den>\d+(?:\.\d+)?)(?!\w|\.\d|\s*[/^])"
    r"|(?<![\w.])-?\d+(?:\.\d+)?(?!\w)"
)


@dataclass(frozen=True)
class Value:
    """One answer as numbers: its values (one, or each of several roots), as written, and
    its unit ("" for a pure number)."""

    numbers: tuple[float, ...]
    written: tuple[str, ...]
    unit: str
    # Each number's name ("x", "y"; "" for none): a system's x = 3, y = 4 is not x = 4, y = 3.
    names: tuple[str, ...] = ()


def _unit(word: str) -> str:
    """A unit as one spelling: the micro sign and the Greek mu are one letter."""
    return word.replace("μ", "µ").replace("ohms", "Ω").replace("ohm", "Ω").rstrip(".,")


def _one(text: str) -> tuple[list[float], list[str], str, str] | None:
    """One value, its unit and its name ("0.68 V", "x = 1 + \\sqrt{13}", "1 \\pm 2"), or
    None."""
    named = _NAMED.match(text)
    name = named[1].replace(" ", "") if named else ""
    text = text[named.end() :].strip() if named else text.strip()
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
        if len(unit) == 1 and unit not in _ONE_LETTER_UNITS:
            return None  # "6x + 2": a variable, not a unit
        if any(_GOES_ON.search(token) for token in tokens[cut + 1 :]):
            return None
        written = [branch.replace("−", "-") for branch in branches]
        return [n for n in numbers if n is not None], written, unit, name
    return None


def improper(text: str) -> str:
    """``text`` with each mixed number as one fraction: "1 3/4" and "1\\frac{3}{4}" are
    "\\frac{7}{4}". Read whole, "1 3/4" was 13/4, and a card on 7/4 had no right option
    (STEM round, 2026-12-06)."""

    def one(mixed: re.Match[str]) -> str:
        if not is_proper(mixed):
            return mixed[0]
        den = int(mixed["den"])
        return f"\\frac{{{int(mixed['whole']) * den + int(mixed['num'])}}}{{{den}}}"

    return PLAIN_MIXED_NUMBER.sub(one, _TEX_MIXED.sub(one, text))


def written_values(text: str) -> list[tuple[float, str]]:
    """The values ``text`` writes, in order, each with its text: a fraction or a mixed number
    one value ("you ate 3/8 of it" writes 0.375, never 3 and 8)."""
    found: list[tuple[float, str]] = []
    for match in _WRITTEN.finditer(improper(text.replace("−", "-"))):
        num, den = match["tex_num"] or match["num"], match["tex_den"] or match["den"]
        if den is None:
            found.append((float(match[0]), match[0]))
        elif float(den):
            sign = -1.0 if match["tex_sign"] else 1.0
            found.append((sign * float(num) / float(den), match[0]))
    return found


def read_value(text: str) -> Value | None:
    """``text`` as a value, or None when it is not one: words, a letter, a matrix."""
    for tex, letter in _TEX_LETTERS.items():
        text = text.replace(tex, letter)
    text = improper(text)
    plain = _TEX_UNIT.sub(
        lambda unit: f" {unit[1].strip()}", _DECOR.sub(" ", text.replace("\\text{ or }", " or "))
    )
    plain = plain.replace("−", "-").strip().rstrip(".")
    numbers: list[float] = []
    written: list[str] = []
    names: list[str] = []
    units: set[str] = set()
    for piece in _SEVERAL.split(plain):
        if not piece.strip():
            continue
        found = _one(piece)
        if found is None:
            return None
        numbers += found[0]
        written += found[1]
        names += [found[3]] * len(found[0])
        units.add(found[2])
    if not numbers or len(units) != 1:
        return None
    return Value(tuple(numbers), tuple(written), units.pop(), tuple(names))


def _close(a: float, a_text: str, b: float, b_text: str, *, measured: bool = False) -> bool:
    """Two numbers are one: equal, or either the other rounded to the decimal places it is
    written to. ``measured``: ``b`` is a measured quantity's, rounded to its figures even when
    whole ("m(H2O) = 54 g" is 53.6 g to two figures)."""
    if abs(a - b) <= _SAME * max(1.0, abs(a), abs(b)):
        return True
    rounded_a = _DECIMAL.fullmatch(a_text) or (measured and _WHOLE.fullmatch(a_text))
    rounded_b = _DECIMAL.fullmatch(b_text) or (measured and _WHOLE.fullmatch(b_text))
    return bool(
        (rounded_b and rounds_to(a, b_text.lstrip("+")))
        or (rounded_a and rounds_to(b, a_text.lstrip("+")))
    )


def _by_name(value: Value) -> dict[str, list[tuple[float, str]]]:
    named: dict[str, list[tuple[float, str]]] = {}
    for number, text, name in zip(value.numbers, value.written, value.names, strict=True):
        named.setdefault(name, []).append((number, text))
    return {name: sorted(pairs) for name, pairs in named.items()}


def same_value(a: Value, b: Value, *, measured: bool = False) -> bool:
    """One answer: the same unit, and each number of one the other's, in any order among the
    roots of one name; a system's values name by name (x = 3, y = 4 is not x = 4, y = 3)."""
    if a.unit != b.unit or len(set(a.numbers)) != len(set(b.numbers)):
        return False
    named_a, named_b = _by_name(a), _by_name(b)
    if len(named_a) > 1 or len(named_b) > 1:
        if set(named_a) != set(named_b):
            return False
        groups = [(named_a[name], named_b[name]) for name in named_a]
    else:
        groups = [
            (
                sorted(zip(a.numbers, a.written, strict=True)),
                sorted(zip(b.numbers, b.written, strict=True)),
            )
        ]
    return all(
        len(pairs_a) == len(pairs_b)
        and all(
            _close(x, x_text, y, y_text, measured=measured)
            for (x, x_text), (y, y_text) in zip(pairs_a, pairs_b, strict=True)
        )
        for pairs_a, pairs_b in groups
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
    """The server's word on a card: the option that is right, or that none is."""

    right: int | None


def verdict(canonical: str, options: list[str], key: int | None = None) -> Verdict | None:
    """Which option the server's answer is, when every option is a value of its unit: one
    option (``right``), or none (``right`` None, the card cannot stand). None when the card is
    not judged: an option that is no value, units that differ from the server's, a server
    answer of another kind ("M(H2) = 2.02 g/mol" beside options in grams), or several options
    holding its value, unless the card's ``key`` is the one written as the server writes it."""
    values = [read_value(option) for option in options]
    if len(values) < 2 or any(value is None for value in values):
        return None
    read = [value for value in values if value is not None]
    if len({value.unit for value in read}) != 1:
        return None
    server = server_value(canonical, read)
    if server is None:
        return None
    # A measured answer is rounded to its figures: an option it cannot tell from another
    # ("54 g" beside 53.6 g and 54.1 g) is no verdict, never a dropped card.
    measured = bool(server.unit)
    holding = [i for i, value in enumerate(read) if same_value(value, server, measured=measured)]
    if len(holding) > 1:
        # "Simplify 18/24" beside 3/4, 6/8 and 9/12: one exact value, and a key on the option
        # written as the server writes it (SymPy keeps a fraction in lowest terms) is confirmed
        # (live, 2026-12-04). The form only confirms, never picks against a key: "give it as
        # a decimal" keys 0.75 beside 3/4 rightly (review of #2831). A rounded value, measured
        # or a decimal (pH = 2.82), tells nothing by its form ("54 g" beside 53.6 g and 54 g).
        written = [i for i in holding if _form(read[i]) == _form(server)]
        exact = not measured and not any(_DECIMAL.search(w) for w in server.written)
        confirmed = exact and written == [key]
        return Verdict(key) if confirmed and key is not None else None
    if holding:
        return Verdict(holding[0])
    if measured and any(same_value(value, _negated(server)) for value in read):
        return None  # a sign the card and the solver write differently (-19.6 m/s, falling)
    if measured and any(_near(value, server) for value in read):
        return None  # an option the solver's value may round to ("2.45 x 10^3 J")
    if any(_within(value, server) for value in read):
        return None  # the solver kept roots a condition drops ("x > 0")
    return Verdict(None)


def _form(value: Value) -> tuple[str, ...]:
    """How a value is written, brackets and spaces aside: "\\frac{3}{4}" and "3/4" alike."""
    return tuple(re.sub(r"[()\s]", "", written) for written in value.written)


def _near(option: Value, server: Value) -> bool:
    return len(option.numbers) == len(server.numbers) == 1 and abs(
        option.numbers[0] - server.numbers[0]
    ) <= _NEAR * max(abs(option.numbers[0]), abs(server.numbers[0]))


def _within(option: Value, server: Value) -> bool:
    """Each of the option's numbers is one of the server's several."""
    if len(server.numbers) <= len(option.numbers):
        return False
    return all(
        any(abs(number - root) <= _SAME * max(1.0, abs(root)) for root in server.numbers)
        for number in option.numbers
    )


def _negated(value: Value) -> Value:
    return Value(
        tuple(-number for number in value.numbers),
        tuple(text[1:] if text.startswith("-") else f"-{text}" for text in value.written),
        value.unit,
        value.names,
    )


def reached_option(explanation: str, options: list[str], *, first: bool = False) -> int | None:
    """The option the explanation's working ends on: of the values it writes, the last
    that is an option's value, when it is that one option's alone. ``first``: the first
    instead, for a statement ("the correct answer is 13.2 g, not 17.6 g")."""
    values = [read_value(option) for option in options]
    last: int | None = None
    for number, written in written_values(explanation):
        holding = [
            index
            for index, value in enumerate(values)
            if value is not None
            and len(value.numbers) == 1
            and _close(number, written, value.numbers[0], value.written[0])
        ]
        if len(holding) == 1:
            if first:
                return holding[0]
            last = holding[0]
        elif holding:
            last = None
    return last
