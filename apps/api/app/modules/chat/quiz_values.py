# ruff: noqa: RUF001, RUF002, RUF003 -- the module reads the minus, micro and times signs as cards write them.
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

import math
import re
from dataclasses import dataclass, field

from app.modules.chat.worked.tex_arithmetic import evaluate, improper, is_unit_word, plain_branches
from app.modules.chat.worked.working_numbers import rounds_to

# What a value is written with that is no part of it: maths dollars, a thin space, a sign
# that it is near ("≈ 0.68 V" is 0.68 V).
_DECOR = re.compile(r"\$|\\[,;!]|\\approx|≈|~|\\quad")
# A unit set as TeX: "\mathrm{V}" is "V".
_TEX_UNIT = re.compile(r"\\(?:mathrm|text|operatorname)\s*\{([^{}]*)\}")
# A value's name before it: "x = 4", "V_C = 0.68 V", "λ = 3" (``_named``): its run of letters,
# a subscript's braces and commas, then its argument and its "=".
_NAME_RUN = re.compile(r"[\w'{},]*+")
_NAME_START = re.compile(r"[^\W\d]")
_NAME_LETTERS = re.compile(r"[\w']*+")
_SUBSCRIPT = re.compile(r"[\w,]")
_NAME_END = re.compile(r"(\([^()]*\))?\s*=\s*")
# Several values in one answer: "x = 4 and x = -2", "x = -3 or x = 4". Blanks are read from
# where their run opens, a ";" right after a match's own too: a search from each blank of a
# long run read the rest of it again (quadratic, the regex scan of 2026-12-14).
_SEVERAL = re.compile(
    r"(?<!\s)\s+(?:and|or)\s+|(?:(?<!\s)\s*|(?<=\s));\s*|,\s+(?=[^\W\d][\w']*\s*=)",
    re.IGNORECASE,
)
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
# A semicolon and its blanks, read from where they open (quadratic from each blank of a long
# run, the regex scan of 2026-12-14).
_SEMICOLONS = re.compile(r"(?:(?<!\s)\s*|(?<=\s)(?!\s));\s*")
# A number written to decimal places: one a value may be rounded to. A whole number is
# exact: 3 is no rounding of √14 - 1 (2.74), the root a card keyed x = 3 missed. From a
# number's first digit (quadratic from each of a long run, the regex scan of 2026-12-14).
_DECIMAL = re.compile(r"[-+]?(?<!\d)\d+\.\d+")
_WHOLE = re.compile(r"[-+]?\d+")
# A measured value this close to an option, held by none, may be that option written to fewer
# figures, or worked with g as 9.8 for 9.81: no verdict, never a dropped card. Wider, it held
# "19.6 m/s" (the speed after a 20 m drop is 19.80) as the server's 19.81 (p-a#58, 2026-12-03).
_NEAR = 0.005
# Two values this close are one, whatever either is written to.
_SAME = 1e-9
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


def unit_spelling(word: str) -> str:
    """A unit as one spelling: the micro sign and the Greek mu are one letter."""
    return word.replace("μ", "µ").replace("ohms", "Ω").replace("ohm", "Ω").rstrip(".,")


def _named(text: str) -> tuple[str, int] | None:
    """The name a value is given ("x", "V_C", "f(2)") and where its "=" and blanks end, or
    None: what ``^\\s*([^\\W\\d][\\w']*(?:_\\{?[\\w,]+\\}?)?(?:\\([^()]*\\))?)\\s*=\\s*``
    matches, read in one pass. The pattern split a long run of letters between the name and
    its subscript every way, reading the rest each time (quadratic, the regex scan of
    2026-12-14).

    A name is its whole run of letters, braces and commas: none of them is a bracket, a
    blank or an "=", which come next."""
    start = len(text) - len(text.lstrip())
    run = _run_end(_NAME_RUN, text, start)
    if not _is_name(text[start:run]):
        return None
    end = _NAME_END.match(text, run)
    if end is None:
        return None
    return text[start : end.end(1) if end[1] else run], end.end()


def _run_end(run: re.Pattern[str], text: str, start: int) -> int:
    """Where ``run``, a pattern that may match nothing, stops from ``start``."""
    found = run.match(text, start)
    return found.end() if found is not None else start


def _is_name(word: str) -> bool:
    """``word`` is ``[^\\W\\d][\\w']*(?:_\\{?[\\w,]+\\}?)?``: a letter, letters, then
    perhaps a subscript; read without splitting the letters every way."""
    if not word or _NAME_START.match(word) is None:
        return False
    rest = word[1:]
    letters = _run_end(_NAME_LETTERS, rest, 0)
    if letters == len(rest):
        return True
    core = rest[:-1] if rest.endswith("}") else rest
    if not core:
        return False
    # Where the subscript's letters and commas run on to the end: the subscript is all or
    # part of that run, opened by "_{" just before it, or by a "_" inside it.
    tail = len(core)
    while tail > 0 and _SUBSCRIPT.match(core, tail - 1):
        tail -= 1
    if tail == len(core):
        return False
    braced = tail >= 2 and core[tail - 2 : tail] == "_{" and letters >= tail - 2
    return braced or "_" in core[max(tail - 1, 0) : min(letters, len(core) - 1)]


def _one(text: str) -> tuple[list[float], list[str], str, str] | None:
    """One value, its unit and its name ("0.68 V", "x = 1 + \\sqrt{13}", "1 \\pm 2"), or
    None."""
    named = _named(text)
    name = named[0].replace(" ", "") if named else ""
    text = text[named[1] :].strip() if named else text.strip()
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
        unit = unit_spelling(tokens[cut]) if cut < len(tokens) else ""
        if unit and not _UNIT_WORD.fullmatch(unit):
            return None
        if len(unit) == 1 and unit not in _ONE_LETTER_UNITS:
            return None  # "6x + 2": a variable, not a unit
        if any(_GOES_ON.search(token) for token in tokens[cut + 1 :]):
            return None
        written = [branch.replace("−", "-") for branch in branches]
        return [n for n in numbers if n is not None], written, unit, name
    return None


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


def plain_units(text: str) -> str:
    """``text`` with its units as words and its maths decor gone: "17.0\\,\\mathrm{g}" is
    "17.0  g", "42.6\\%" is "42.6%"."""
    for tex, letter in _TEX_LETTERS.items():
        text = text.replace(tex, letter)
    return _TEX_UNIT.sub(lambda unit: f" {unit[1].strip()}", _DECOR.sub(" ", text))


def read_value(text: str) -> Value | None:
    """``text`` as a value, or None when it is not one: words, a letter, a matrix."""
    plain = plain_units(improper(text).replace("\\text{ or }", " or "))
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
    rounded_a = _DECIMAL.fullmatch(a_text) or (measured and _rounded_whole(a_text))
    rounded_b = _DECIMAL.fullmatch(b_text) or (measured and _rounded_whole(b_text))
    return bool(
        (rounded_b and rounds_to(a, b_text.lstrip("+")))
        or (rounded_a and rounds_to(b, a_text.lstrip("+")))
    )


def _rounded_whole(text: str) -> bool:
    """A whole number a measured value may be rounded to: "54 g" for 53.6 g. Never a bare
    zero: "0 g" of a reactant used up is none at all, not 0.31 g rounded (review of #2953);
    a zero to places ("0.0 g") is a rounding like any decimal."""
    return _WHOLE.fullmatch(text) is not None and float(text) != 0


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
        for piece in _SEMICOLONS.split(canonical)
        if (value := read_value(piece)) is not None and value.unit in units
    ]
    return found[0] if len(found) == 1 else None


@dataclass(frozen=True)
class Verdict:
    """The server's word on a card: the option that is right, or that none is; ``worked``,
    what each option works out to where the subject can say (``option_workings``), for the
    grade of a wrong pick. No part of the word's equality."""

    right: int | None
    worked: tuple[str | None, ...] = field(default=(), compare=False)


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


def as_the_card_rounds(canonical: str, options: list[str]) -> Verdict | None:
    """The one option written as the solver's own card rounds its answer ("130 g" for the
    132 g of 3.0 mol of CO2). One with more figures than the card ("54.1 g" beside a card of
    54 g, worked to 53.6 g) is another value, not this rounding."""
    values = [read_value(option) for option in options]
    server = server_value(canonical, [value for value in values if value is not None])
    if server is None or None in values:
        return None
    same = [
        i
        for i, value in enumerate(values)
        if value is not None
        and value.unit == server.unit
        and len(value.numbers) == len(server.numbers)
        and all(
            math.isclose(a, b, rel_tol=1e-9)
            for a, b in zip(value.numbers, server.numbers, strict=True)
        )
    ]
    return Verdict(same[0]) if len(same) == 1 else None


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
            and stated_as(explanation, number, value)
        ]
        if len(holding) == 1:
            if first:
                return holding[0]
            last = holding[0]
        elif holding:
            last = None
    return last


# A thousands separator inside a number: "15,400", "54 000", "18\\,000".
GROUPED = re.compile(r"(?<=\d)(?:,|\\,|\{,\}| )(?=\d{3}(?!\d))")
_NUMBER_AT = re.compile(r"(?<![\w.])(-?\d+(?:\.\d+)?)(?!\d)")
# An operator beside a number, or after its unit, makes it a factor: "× 17.031", "17.031 ×",
# "12.0/28.2", "9.81 m/s² × 0.5279".
_OPERATOR_BEFORE = re.compile(r"(?:[×*·/÷+^]|\\times|\\cdot|\\div)\s*+[({]?\s*$")
_OPERATOR_AFTER = re.compile(
    r"\s*+(?:[A-Za-zµμΩ°%][A-Za-z0-9µμΩ°%/·^²³⁻¹-]*+\s*+)?[)}]?\s*(?:[×*·/÷+^]|\\times|\\cdot|\\div)"
)
# A unit after a number, a spaced one with negative powers too ("m s^-2").
_UNIT_AFTER = re.compile(r"\s*([A-Za-zµμΩ°%][A-Za-z0-9µμΩ°%/·^²³⁻¹*()-]*(?:\s+[A-Za-zµΩ]+\^-\d)*)")
_UNIT_SIGNS = re.compile(r"[/°%Ωµμ^²³·]")
# The same unit as working spells it: "hr" is h, "deg" °, "sec" s; "m s^-2" is m/s^2.
_SPELLINGS = (
    (re.compile(r"\b(?:hrs?|hours?)\b"), "h"),
    (re.compile(r"\b(?:secs?|seconds?)\b"), "s"),
    (re.compile(r"\bmins?\b|\bminutes?\b"), "min"),
    (re.compile(r"\bdeg(?:rees?)?\b"), "°"),
)
_NEGATIVE_POWER = re.compile(r"(?<!\s)\s+([A-Za-zµΩ]+)\^-(\d)")


def _one_spelling(unit: str) -> str:
    """A unit as one spelling, to compare: "m/s²", "m/s^2", "m/s^{2}" and "m s^-2" are one,
    as are "J/kg°C" and "J/(kg°C)", "ohm" and "Ω", "hr" and "h"."""
    unit = unit_spelling(unit)
    for spelling, symbol in _SPELLINGS:
        unit = spelling.sub(symbol, unit)
    unit = _NEGATIVE_POWER.sub(r"/\1^\2", unit.replace("²", "^2").replace("³", "^3"))
    return re.sub(r"[{}()\s]", "", unit)


def _a_unit(word: str) -> bool:
    """``word`` reads as a unit, not a word of the sentence ("so", "and"): a unit's own name,
    or written with a unit's signs ("g/mol", "°C", "%")."""
    return bool(word) and (is_unit_word(word) or _UNIT_SIGNS.search(word) is not None)


def _another_kind(written: str, unit: str) -> bool:
    """Two units, one spelling each, that are plainly not one: a rate against an amount
    ("g/mol" against "g"), a percent against a quantity, or two units' own names ("g" and
    "mol"). Spellings this cannot tell apart are read as one."""
    if written == unit:
        return False
    return (
        ("/" in written) != ("/" in unit)
        or ("%" in written) != ("%" in unit)
        or (is_unit_word(written) and is_unit_word(unit))
    )


def stated_as(working: str, number: float, option: Value) -> bool:
    """A working's number holds an option it only rounds to where the working states it: not
    as a factor of more arithmetic, and not in another kind of unit. The molar mass 17.031 in
    "1.654 × 17.031 = 28.2 g" is no yield of "17.0%" (live, 2026-12-07), nor is "M = 58.44
    g/mol" a mass of "58.4 g". A number equal to the option, or one no written number holds
    (a fraction's value, "x = 2/3 m"), is read as before."""
    if len(option.numbers) != 1:
        return True
    if abs(number - option.numbers[0]) <= _SAME * max(1.0, abs(option.numbers[0])):
        return True
    plain = re.sub(r"°\s+(?=[CFK]\b)", "°", plain_units(GROUPED.sub("", working)))
    plain = plain.replace("−", "-")
    unit = _one_spelling(option.unit) if option.unit else ""
    held = False
    for found in _NUMBER_AT.finditer(plain):
        if abs(float(found[1]) - number) > _SAME * max(1.0, abs(number)):
            continue
        held = True
        before, after = plain[: found.start()], plain[found.end() :]
        if _OPERATOR_BEFORE.search(before) or _OPERATOR_AFTER.match(after):
            continue  # a factor of more arithmetic
        word = _UNIT_AFTER.match(after)
        spelled = unit_spelling(word[1].rstrip(".,:;")) if word else ""
        written = _one_spelling(spelled) if _a_unit(spelled) else ""
        if not written or not unit or not _another_kind(written, unit):
            return True
    return not held
