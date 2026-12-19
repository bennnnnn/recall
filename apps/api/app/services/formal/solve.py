"""Check a model's written-down setup and solve it: the server does the arithmetic.

``solve_formal`` takes a ``FormalProblem`` (as JSON, so it crosses into the SymPy pool) and
the question, and answers with a ``FormalResult``. In order, a setup is refused when:

1. a given's words are not in the question, or its number is not in those words: the
   setup used a value the student never gave; or its words are a time of day ("3 pm",
   "15:30"), which is no amount of time: an answer worked from it is a clock reading that
   a card would show as hours;
2. a constant the question does not state is not a standard one (``formal.constants``);
3. an equation does not parse as plain arithmetic in the declared symbols (the tree is
   walked, never executed: ``law_binding.expression.parse``);
4. an equation's two sides are not the same kind of quantity (pint), or a sine's argument
   has a unit: the physics is wrong whatever the numbers;
5. SymPy finds no real solution, or several the setup cannot tell apart;
6. the solution does not satisfy every equation when put back.

Steps 5 and 6 are held to each asked part on its own: a part they refuse is left out and
the others are answered. Each answer is in the unit the question asked for, with the range
the standard constants it uses allow (g as 9.8, 9.81 or 10) and the question's numbers it
is worked from, so a reply can be held to it (``chat.formal_turn``). The setup's checks
the question's own values break are reported too (``formal.checks``). Whether an answer
agrees with the model's own is reported, not decided here: the caller chooses what a
student sees.
"""

from __future__ import annotations

import ast
import copy
import json
import keyword
import logging
import math
import re
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any

from app.services.formal.answer import FormalValue, FormalWorking, StatedConflict
from app.services.formal.asked_end import chain_end
from app.services.formal.checks import broken_checks
from app.services.formal.constants import (
    TOLERANCE,
    is_named_standard,
    is_standard,
    standard_value,
)
from app.services.formal.doubts import reading_doubts
from app.services.formal.evidence import fold_evidence, number_tokens, parse_number
from app.services.formal.maths import (
    Setup,
    as_quantity,
    in_unit,
    infer_units,
    kind_of,
    sympy_tree,
    unit_registry,
)
from app.services.formal.ordinals import written_as_ordinal
from app.services.formal.problem import (
    Asked,
    AverageMotion,
    FormalProblem,
    FormalRelation,
    PercentageChange,
)
from app.services.formal.quotes import folded, with_held_quotes
from app.services.formal.relations import relation_equations, solutions_in_domain
from app.services.formal.spoken_values import spoken_numbers
from app.services.formal.working import solved_working

logger = logging.getLogger(__name__)

AGREEMENT = 0.01
_MAX_EQUATION_CHARS = 300
_RESIDUAL = 1e-6
# The factors an equation may write itself: small whole numbers, halves, quarters and thirds.
_PLAIN_NUMBERS = frozenset(
    {float(n) for n in range(13)} | {n / d for d in (2, 3, 4) for n in range(1, 13)}
)
_MAX_SYMBOL = 24
_KEYWORD = re.compile(rf"\b(?:{'|'.join(keyword.kwlist)})\b")
# Names the tree reads as functions or pi: a symbol may not shadow them. Symbols are built
# directly, never parsed from text, so I (a current) or E (a field) are plain symbols.
_RESERVED = frozenset(
    {"pi", "sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "exp", "log", "abs"}
)
_NUMBER = re.compile(
    "[-\u2212]?\\d[\\d\\s.,]*(?:\\s*(?:[eE]|[\u00d7x*]\\s*10\\s*\\^?\\*{0,2})\\s*[-\u2212+]?\\d+)?"
)


# A time of day: "3 pm", "4:30 a.m.", "15:30", "7 o'clock" (QA chat, 2026-12-12: trains
# leaving at 3 pm and 4 pm were read as 3 h and 4 h, and the server's 7, meaning 7 pm,
# replaced the reply's right 3 h as "t = 7 h").
_CLOCK_TIME = re.compile(
    r"\b\d{1,2}(?::\d{2})?\s*(?:[ap]\.?\s?m\b\.?|o['\u2019]?clock\b)|\b\d{1,2}:\d{2}\b"
    # In the app's other languages: "à 15 h", "a las 3", "às 15h", "3 de la tarde", "saat 15'te",
    # "в 15 часов", "3 बजे" (review of #3032).
    r"|\b(?:à|às)\s+\d{1,2}\s*(?:h(?:\d{2})?|heures?|horas?)\b|\ba\s+las?\s+\d{1,2}\b(?!\s*horas?\b)"
    # Amharic: the part of the day before the hour ("ከጠዋቱ 3 ሰዓት", 3 in the morning).
    r"|(?:ከጠዋቱ|ከቀኑ|ከሰዓት\s+በኋላ|ከምሽቱ|ከሌሊቱ)\s*\d{1,2}"
    r"|\b\d{1,2}\s*(?:de\s+la\s+(?:mañana|tarde|noche)|da\s+(?:manhã|tarde|noite)"
    r"|du\s+(?:matin|soir)|बजे|час(?:\u0430|ов)?\s+(?:утра|дня|вечера))"
    # Turkish "saat 15" and never a speed's "km/saat 2 saat boyunca" (review of #3032).
    # Turkish "saat 15'te", "saat 3'te": the hour with its case ending, never a duration's
    # "3 saat 60 km/h" or "2 saat 30 dakika" (review of #3032).
    r"|(?<!/)\bsaat\s+\d{1,2}['\u2019](?:de|da|te|ta|e|a)\b|\bв\s+\d{1,2}\s*час"
    # A bare hour after "at", with no unit after it ("leaves at 3 going 60 km/h"; "at 3 s" is
    # a time taken), one of the day's parts ("3 in the afternoon"), and French "vers 15 h"
    # (review of #3032).
    r"|\bat\s+\d{1,2}\b(?!\s*(?:[.,:]\d|[mnpµμu]?s\b|(?:milli|micro|nano|pico)?secs?\b"
    r"|(?:milli|micro|nano|pico)?seconds?\b|mins?\b|minutes?\b"
    r"|h\b|hrs?\b|hours?\b|days?\b|w(?:ee)?ks?\b|months?\b|mo\b|y(?:ea)?rs?\b|decades?\b"
    r"|centur(?:y|ies)\b|m\b|cm\b|mm\b|km\b|kg\b|g\b|mph\b|m/s|km/h|°|%))"
    r"|\b\d{1,2}\s+(?:in\s+the\s+(?:morning|afternoon|evening)|at\s+night)\b"
    r"|\b(?:vers|dès)\s+\d{1,2}\s*h\b",
    re.IGNORECASE,
)


def _a_time_of_day(quote: str, question: str) -> bool:
    """The quote, read with the question's words around it ("un train part à 15 h" quoted as
    "15 h"), is a time of day."""
    text, said = folded(question), folded(quote)
    # The quote where it stands whole, never inside a longer number ("5 h" in "à 15 h").
    found = re.search(rf"(?<![\d.,]){re.escape(said)}", text)
    if found is None:
        return _CLOCK_TIME.search(quote) is not None
    at = found.start()
    # Read over the whole question, so a long part of the day ("ከሰዓት በኋላ 3") is seen; the
    # time read must hold the quote: "pendant 3 h, arrive à 18 h" is no time for "3 h".
    end = at + len(said)
    return any(found.start() < end and found.end() > at for found in _CLOCK_TIME.finditer(text))


@dataclass
class FormalResult:
    solved: bool
    reason: str = ""
    # The server's value for each part it could work out, in the order asked.
    answers: list[FormalValue] = field(default_factory=list)
    # The checks the question's own values break.
    conflicts: list[StatedConflict] = field(default_factory=list)
    working: FormalWorking | None = None
    from_relations: bool = False
    # Why the reading is no independent second one (``_doubts``): a number the question
    # writes that no answer is worked out from, a percentage change in an equation.
    doubts: list[str] = field(default_factory=list)
    # What the question does not give that the answer needs (``FormalProblem.missing``).
    missing: list[str] = field(default_factory=list)
    # The asked quantity's unit beside ``missing``: a reply's card of that kind states a value
    # of it, one of another kind ("a = 40/m" read as 40 per metre) is a formula.
    asked_unit: str = ""


def _refused(reason: str, missing: list[str] | None = None, asked_unit: str = "") -> str:
    result = FormalResult(solved=False, reason=reason, missing=missing or [], asked_unit=asked_unit)
    return json.dumps(asdict(result))


def written_precision(text: str, number: float) -> float:
    """Half the last place ``text`` writes ``number`` to, over its size: "15" is 0.5/15,
    "9.80" 0.005/9.8, "3e8" 0.5e8/3e8; 0 for a number it cannot read that way."""
    digits = re.sub(r"\s+", "", text.replace("\u2212", "-"))
    digits = re.sub(r"[\u00d7xX*]10\^", "e", digits)
    try:
        exponent = Decimal(digits).as_tuple().exponent
    except (InvalidOperation, ValueError):
        return 0.0
    if not isinstance(exponent, int) or number == 0:
        return 0.0
    return 0.5 * 10.0**exponent / abs(number)


def grounded(value: float, quote: str, question: str, *, count: bool = False) -> bool:
    """The given's words are in the question and say its number. Words with no digits say
    only a state's zero ("from rest", "desde el reposo") or, for a pure number (``count``),
    a whole count up to twelve ("two resistors", "dos resistencias"): a time, a length or a
    speed takes its number from the question's digits, never from any words it holds."""
    if not quote.strip() or folded(quote) not in folded(question):
        return False
    numbers = [parse_number(match.group()) for match in _NUMBER.finditer(quote)]
    if any(n is not None and math.isclose(n, value, rel_tol=1e-9) for n in numbers):
        return True
    if numbers:
        return False
    spelled = [number for _, number in spoken_numbers(fold_evidence(quote))]
    if spelled:
        return (count or value == 0) and value in spelled
    return value == 0 or (count and float(value).is_integer() and 1 <= value <= 12)


def _structured_grounded(value: float, quote: str) -> bool:
    normalized = fold_evidence(quote)
    amounts = [
        *(parse_number(token.group()) for token in number_tokens(normalized)),
        *(number for _, number in spoken_numbers(normalized)),
    ]
    (amount,) = amounts if len(amounts) == 1 else (None,)
    return amount is not None and math.isclose(amount, value, rel_tol=1e-9)


def _plain(node: ast.AST) -> bool:
    """A number written into an equation is a plain factor (2 in v**2/2, 4 in 4*pi); a value
    the question gives is a given, held to the question's words."""
    if not isinstance(node, ast.Constant):
        return True
    value = node.value
    if isinstance(value, bool) or not isinstance(value, int | float):
        return True
    return float(value) in _PLAIN_NUMBERS


def _equation(
    text: str, symbols: dict[str, Any], *, degrees: frozenset[str] = frozenset()
) -> tuple[Any, Any]:
    from app.services.law_binding.expression import parse

    if len(text) > _MAX_EQUATION_CHARS or text.count("=") != 1:
        raise ValueError("one '=' per equation")
    left, right = (part.strip().replace("^", "**") for part in text.split("="))
    trees = [parse(left), parse(right)]
    if degrees:
        trees = [_in_radians(tree, degrees) for tree in trees]
    if any(isinstance(node, ast.IfExp | ast.Compare) for tree in trees for node in ast.walk(tree)):
        raise ValueError("no conditions")
    if not all(_plain(node) for tree in trees for node in ast.walk(tree)):
        raise ValueError("a value written into an equation, not given")
    return sympy_tree(trees[0], symbols), sympy_tree(trees[1], symbols)


_INVERSE_TRIG = frozenset({"asin", "acos", "atan"})


def _in_radians(tree: ast.expr, degrees: frozenset[str]) -> ast.expr:
    """A setup holds an angle in degrees in radians (pint's base): a side that converts one
    itself, ``sin(theta*pi/180)`` with ``theta`` in ``degrees``, or ``atan(r)*180/pi``, has
    its 180 read as the pi radians it is, so the conversion is 1 and the angle is converted
    once. Only a side that writes pi beside a symbol in degrees or an inverse function is
    read so; any other 180 stays a value it may not write (Haiku wrote ``theta*pi/180`` for
    the cliff question, refused, 2026-12-18)."""
    nodes = list(ast.walk(tree))
    names = {node.id for node in nodes if isinstance(node, ast.Name)}
    inverse = any(
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in _INVERSE_TRIG
        for node in nodes
    )
    if "pi" not in names or not (names & degrees or inverse):
        return tree

    class _HalfTurn(ast.NodeTransformer):
        def visit_Constant(self, node: ast.Constant) -> ast.AST:
            value = node.value
            if isinstance(value, int | float) and not isinstance(value, bool) and value == 180:
                return ast.copy_location(ast.Name(id="pi", ctx=ast.Load()), node)
            return node

    # A copy: ``parse`` caches its trees, which other setups read.
    return ast.fix_missing_locations(_HalfTurn().visit(copy.deepcopy(tree)))


def _dimensions_agree(sides: tuple[Any, Any], units: dict[Any, Any]) -> bool:
    """Both sides are the same kind of quantity; a side that is 0 is any kind."""
    try:
        kinds = [None if side == 0 else kind_of(side, units) for side in sides]
    except Exception as exc:  # pint: kinds that do not add, or a unit inside a function
        logger.info("formal setup: an equation mixes kinds (%s)", type(exc).__name__)
        return False
    left, right = kinds
    return left is None or right is None or bool(left.dimensionality == right.dimensionality)


def _target_values(
    solutions: list[dict[Any, Any]], target: Any, unknowns: list[Any]
) -> list[float]:
    """The target's real values over the solutions whose every unknown is real."""
    values: list[float] = []
    for solution in solutions:
        try:
            numbers = {s: complex(solution[s].evalf()) for s in unknowns if s in solution}
        except (TypeError, KeyError):
            continue
        if target not in numbers or any(
            abs(n.imag) > 1e-9 * max(1, abs(n.real)) for n in numbers.values()
        ):
            continue
        value = numbers[target].real
        if math.isfinite(value) and all(not math.isclose(value, v, rel_tol=1e-9) for v in values):
            values.append(value)
    return values


def _clean(text: str) -> str:
    """LaTeX marks a model may write in a name: ``\\theta`` is ``theta``, ``v_{0}`` is ``v_0``;
    a Python keyword used as a name (``lambda`` for a wavelength) is ``lambda_``."""
    text = text.replace("\\", "").replace("{", "").replace("}", "").strip()
    return _KEYWORD.sub(lambda match: f"{match.group()}_", text)


def _clean_relation(relation: FormalRelation) -> FormalRelation:
    if isinstance(relation, AverageMotion):
        return relation.model_copy(
            update={
                "legs": [
                    leg.model_copy(update={"distance": _clean(leg.distance)})
                    for leg in relation.legs
                ],
                "durations": [_clean(name) for name in relation.durations],
                "result": _clean(relation.result),
            }
        )
    roles = (
        ("before", "after", "rate")
        if isinstance(relation, PercentageChange)
        else ("base", "factor", "offset", "result")
    )
    return relation.model_copy(update={role: _clean(getattr(relation, role)) for role in roles})


def _cleaned(problem: FormalProblem) -> FormalProblem:
    return problem.model_copy(
        update={
            "givens": [g.model_copy(update={"symbol": _clean(g.symbol)}) for g in problem.givens],
            "unknowns": [
                u.model_copy(update={"symbol": _clean(u.symbol)}) for u in problem.unknowns
            ],
            "equations": [_clean(e) for e in problem.equations],
            "relations": [_clean_relation(relation) for relation in problem.relations],
            "asked": [a.model_copy(update={"symbol": _clean(a.symbol)}) for a in problem.asked],
            "checks": [
                c.model_copy(update={"relation": _clean(c.relation)}) for c in problem.checks
            ],
        }
    )


class _Refused(Exception):
    """The setup does not hold; its message is the reason."""


def _symbols(problem: FormalProblem) -> dict[str, Any]:
    import sympy

    names = [g.symbol for g in problem.givens] + [u.symbol for u in problem.unknowns]
    if len(set(names)) != len(names) or any(
        not n.isidentifier() or len(n) > _MAX_SYMBOL or n in _RESERVED for n in names
    ):
        raise _Refused("symbols")
    return {n: sympy.Symbol(n, real=True) for n in names}


def _given_base(given: Any, registry: Any) -> tuple[float | None, Any]:
    """The number the question writes and the value in base SI; a standard constant named
    with no value takes the table's, when only one is of its kind (water's specific heat)."""
    number = parse_number(given.value)
    if number is None and given.constant:
        written = as_quantity(1.0, given.unit)
        kind = written.to_base_units().units
        number = standard_value(kind, registry)
        if number is None:
            return None, None
        base = registry.Quantity(number, kind)
        return float(base.to(written.units).magnitude), base
    return number, None if number is None else as_quantity(number, given.unit).to_base_units()


def _held_currency(problem: FormalProblem) -> None:
    """Each sum of money is in the currency the question writes beside it, one for the
    whole setup, and every value in money (an unknown, an answer) is in that one
    (``formal.money``)."""
    from app.services.formal.money import currency_key, currency_mark

    def key(unit: str) -> str | None:
        mark = currency_mark(unit)
        return None if mark is None else currency_key(mark)

    given = {key(g.unit) for g in problem.givens if not g.constant} - {None}
    for g in problem.givens:
        mark = currency_mark(g.unit)
        if mark is not None and folded(mark) not in folded(g.quote):
            raise _Refused(f"currency of {g.symbol} is not in its words")
    used = given | {key(u.unit) for u in problem.unknowns}
    used |= {key(a.unit) for a in problem.asked}
    if len(given) > 1 or not (used - {None}) <= given:
        raise _Refused("currency")


def _read_givens(problem: FormalProblem, question: str, setup: Setup) -> None:
    registry = unit_registry()
    _held_currency(problem)
    for given in problem.givens:
        symbol = setup.symbols[given.symbol]
        number, base = _given_base(given, registry)
        if base is None or number is None:
            raise _Refused(f"value of {given.symbol}")
        if given.constant:
            if not is_standard(base.magnitude, base.units, registry):
                if not is_named_standard(base.magnitude, base.units, given.quote, question) or (
                    # One medium named per setup: two made-up indices of 1 answered any angle.
                    setup.named_constants
                ):
                    raise _Refused(f"constant {given.symbol} is no standard value")
                setup.named_constants.add(symbol)
            setup.constants.add(symbol)
        elif problem.relations and not _structured_grounded(number, given.quote):
            raise _Refused(f"{given.symbol} does not match its source value")
        elif not problem.relations and not grounded(
            number, given.quote, question, count=bool(base.dimensionless)
        ):
            raise _Refused(f"{given.symbol} is not in the question")
        elif base.check("[time]") and _a_time_of_day(given.quote, question):
            # A time only: "71 pm" may be picometres and "1:50" a scale (review of #3032).
            raise _Refused(f"{given.symbol} is a time of day")
        elif not base.dimensionless and written_as_ordinal(number, given.quote):
            raise _Refused(f"{given.symbol} is a position, not an amount")  # "3rd second"
        setup.values[symbol] = float(base.magnitude)
        setup.written[symbol] = number
        if not given.constant:
            setup.precision[symbol] = written_precision(given.value, number)
        setup.units[symbol] = base.units
        setup.written_units[symbol] = as_quantity(1.0, given.unit).units


def _read_setup(problem: FormalProblem, question: str) -> Setup:
    """Every check of the module docstring's steps 1 to 4, in order."""
    symbols = _symbols(problem)
    setup = Setup(symbols, {}, {}, {}, set(), [], [])
    try:
        _read_givens(problem, question, setup)
        for unknown in problem.unknowns:
            written = as_quantity(1.0, unknown.unit)
            setup.units[symbols[unknown.symbol]] = written.to_base_units().units
            setup.written_units[symbols[unknown.symbol]] = written.units
        if any(symbols.get(asked.symbol) in setup.values for asked in problem.asked):
            raise _Refused("an asked value is no unknown")
    except _Refused:
        raise
    except Exception as exc:  # pint: a unit it cannot read
        logger.info("formal setup: unit not read (%s)", type(exc).__name__)
        raise _Refused(f"unit ({type(exc).__name__})") from exc
    declared = set(symbols.values())
    try:
        setup.equations = (
            relation_equations(problem, question, setup)
            if problem.relations
            else [
                _equation(text, symbols, degrees=_in_degrees(setup)) for text in problem.equations
            ]
        )
    except Exception as exc:  # the tree refused it: not plain arithmetic
        logger.info("formal setup: equation refused (%s)", type(exc).__name__)
        raise _Refused(f"equation: {str(exc)[:60]}") from exc
    extra = set(symbols.values()) - declared
    if not infer_units(setup.equations, setup.units, extra):
        raise _Refused("a symbol no equation gives the kind of")
    setup.unknowns = [symbols[u.symbol] for u in problem.unknowns] + sorted(extra, key=str)
    setup.written_units |= {symbol: setup.units[symbol] for symbol in extra}
    _asked_units(problem, setup)
    if not all(_dimensions_agree(sides, setup.units) for sides in setup.equations):
        raise _Refused("units of an equation")
    return setup


def _asked_units(problem: FormalProblem, setup: Setup) -> None:
    """Each asked value the setup names, declared or only in an equation, is asked in a unit
    of its kind; one it names nowhere is left to ``_answerable``."""
    try:
        for asked in problem.asked:
            target = setup.symbols.get(asked.symbol)
            if target is None:
                continue
            kind = as_quantity(1.0, asked.unit).to_base_units().dimensionality
            if kind != setup.units[target].dimensionality:
                raise _Refused("asked unit")
    except _Refused:
        raise
    except Exception as exc:  # pint: a unit it cannot read
        logger.info("formal setup: asked unit not read (%s)", type(exc).__name__)
        raise _Refused(f"unit ({type(exc).__name__})") from exc


def _answerable(problem: FormalProblem, setup: Setup) -> FormalProblem:
    """The asked values less any the setup names nowhere ("rising or falling" read as a symbol
    no equation uses lost 2 of 6 whole readings, live 2026-12-18); relations answer all."""
    kept = [asked for asked in problem.asked if asked.symbol in setup.symbols]
    if not kept or (problem.relations and len(kept) != len(problem.asked)):
        raise _Refused("an asked value is no unknown")
    return problem.model_copy(update={"asked": kept})


def _in_degrees(setup: Setup) -> frozenset[str]:
    """The names of the setup's givens and unknowns written in degrees."""
    return frozenset(
        str(symbol) for symbol, unit in setup.written_units.items() if str(unit) == "degree"
    )


def _solutions(setup: Setup, values: dict[Any, float]) -> tuple[list[Any], list[dict[Any, Any]]]:
    import sympy

    system = []
    for left, right in setup.equations:
        equation = sympy.Eq(left.subs(values), right.subs(values), evaluate=False)
        if equation.free_symbols:
            system.append(equation)
        elif not _equation_holds(equation, {}):
            raise _Refused("a stated relation does not hold")

    try:
        solutions = sympy.solve(system, setup.unknowns, dict=True)
    except Exception as exc:  # SymPy found no closed form
        logger.info("formal setup: not solved (%s)", type(exc).__name__)
        raise _Refused(f"solve ({type(exc).__name__})") from exc
    return system, solutions if isinstance(solutions, list) else []


def _uses(setup: Setup, target: Any) -> set[Any]:
    """The givens ``target`` is worked out from: those in the equations that reach it
    through unknowns. A value the question adds and no equation joins to it is not one."""
    reached: set[Any] = {target}
    used: set[Any] = set()
    grew = True
    while grew:
        grew = False
        for left, right in setup.equations:
            symbols = left.free_symbols | right.free_symbols
            if symbols & reached and not symbols <= reached | used:
                used |= {s for s in symbols if s in setup.values}
                reached |= {s for s in symbols if s not in setup.values}
                grew = True
    return used


def _band(setup: Setup, target: Any, unit: str, value: float, uses: set[Any]) -> list[float]:
    """The asked value with each standard constant it uses at either end of its tolerance:
    g as 9.8 or 10 gives a value just as right as 9.81's (an assumption, not an error)."""
    found = [value]
    for constant in sorted(uses & (setup.constants - setup.named_constants), key=str):
        for factor in (1 - TOLERANCE, 1 + TOLERANCE):
            changed = setup.values | {constant: setup.values[constant] * factor}
            try:
                _system, solutions = _solutions(setup, changed)
            except _Refused:
                continue
            candidates = _target_values(solutions, target, setup.unknowns)
            shown = in_unit(candidates, unit)
            if shown:
                found.append(min(shown, key=lambda v: abs(v - value)))
    return found


def _answer(
    setup: Setup, asked: Asked, system: list[Any], solutions: list[dict[Any, Any]]
) -> tuple[FormalValue, list[dict[Any, Any]]] | str:
    """The server's value, the solutions that support it, or why none was accepted."""
    target = setup.symbols[asked.symbol]
    candidates = _target_values(solutions, target, setup.unknowns)
    if not candidates:
        return "no real solution"
    shown = in_unit(candidates, asked.unit)
    chosen = _choose(shown, asked.answer)
    if chosen is None:
        return "several solutions"
    matching = _matching_solutions(system, solutions, target, candidates[shown.index(chosen)])
    if not matching:
        return "solution does not satisfy the equations"
    uses = _uses(setup, target)
    band = _band(setup, target, asked.unit, chosen, uses)
    low, high = min(band), max(band)
    agrees = None
    if asked.answer is not None:
        agrees = _close(asked.answer, chosen) or low <= asked.answer <= high
    axis, axis_sign = setup.motion_axes.get(asked.symbol, ("", 1))
    if asked.symbol in setup.motion_axes and not axis and chosen != 0:
        return "the velocity needs a grounded direction"
    answer = FormalValue(
        part=asked.part,
        symbol=asked.symbol,
        value=chosen,
        unit=asked.unit,
        low=low,
        high=high,
        uses=tuple(sorted(setup.written[s] for s in uses - setup.constants)),
        agrees=agrees,
        axis_label=axis,
        axis_sign=axis_sign,
    )
    return answer, matching


def solve_formal(problem_json: str, question: str) -> str:
    """The checked solution of the setup, as ``FormalResult`` JSON. Runs in the SymPy pool."""
    problem = FormalProblem.model_validate_json(problem_json)
    if not problem.solvable and problem.missing and len(problem.asked) == 1:
        # Said only of a question asking one value: in parts, one part may lack it alone.
        missing = [item.strip() for item in problem.missing if item.strip()]
        return _refused("missing", missing, problem.asked[0].unit)
    if not problem.solvable or not (problem.equations or problem.relations) or not problem.asked:
        return _refused("no setup")
    problem = with_held_quotes(_cleaned(problem), question)
    try:
        setup = _read_setup(problem, question)
        problem = _answerable(problem, setup)
        system, solutions = _solutions(setup, setup.values)
        if problem.relations:
            solutions = solutions_in_domain(problem.relations, setup, solutions)
            if len(solutions) != 1:
                return _refused("the named relations need one complete solution")
        problem = _asked_at_the_end(setup, problem, solutions)
    except _Refused as refused:
        return _refused(str(refused))
    answers, reasons = [], []
    matching: list[dict[Any, Any]] | None = None
    for asked in problem.asked:
        resolved = _answer(setup, asked, system, solutions)
        if isinstance(resolved, str):
            reasons.append(resolved)
        else:
            answer, supports = resolved
            answers.append(answer)
            # One solution must support every answer: "15 m high at t = 3, and how fast then"
            # took t from one branch and the speed from the other (review of #3119).
            matching = (
                supports
                if matching is None
                else [one for one in matching if any(one is two for two in supports)]
            )
    if problem.relations and len(answers) != len(problem.asked):
        return _refused("the named relations did not answer every requested quantity")
    conflicts = broken_checks(problem.checks, setup, solutions, answers)
    if not answers and not conflicts:
        return _refused(reasons[0] if reasons else "no real solution")
    working = (
        solved_working(setup, problem, matching, answers)
        if not conflicts
        and matching
        and (
            problem.relations
            or (
                len(problem.asked) == len(answers)
                and all(answer.agrees is True for answer in answers)
            )
        )
        else None
    )
    result = FormalResult(
        solved=True,
        answers=answers,
        conflicts=conflicts,
        working=working,
        from_relations=bool(problem.relations),
        doubts=reading_doubts(
            setup,
            problem,
            answers,
            [_uses(setup, setup.symbols[answer.symbol]) for answer in answers],
            question,
        )
        + ["a broken check"] * bool(conflicts),
    )
    return json.dumps(asdict(result), default=str)


def _asked_at_the_end(
    setup: Setup, problem: FormalProblem, solutions: list[dict[Any, Any]]
) -> FormalProblem:
    """The setup asking the value it ends on, when it works one out past the asked one
    (``formal.asked_end``): renamed only when the setup's own answer is that value (it named
    the wrong unknown), refused when it is not (the setup is no reading of one question)."""
    if len(problem.asked) != 1 or problem.asked[0].part:
        return problem
    asked = problem.asked[0]
    end = chain_end(setup, setup.symbols[asked.symbol])
    if end is None:
        return problem
    kind = as_quantity(1.0, asked.unit).to_base_units().dimensionality
    if (
        asked.answer is None
        or setup.symbols.get(str(end)) is not end
        or setup.units[end].dimensionality != kind
    ):
        raise _Refused("a value is worked out past the asked one")
    values = in_unit(_target_values(solutions, end, setup.unknowns), asked.unit)
    if not any(_close(asked.answer, value) for value in values):
        raise _Refused("a value is worked out past the asked one")
    return problem.model_copy(update={"asked": [asked.model_copy(update={"symbol": str(end)})]})


def _close(a: float, b: float) -> bool:
    return math.isclose(a, b, rel_tol=AGREEMENT, abs_tol=1e-12)


def _choose(candidates: list[float], answer: float | None) -> float | None:
    """One value: the only one, the only positive one, or the one the model's answer names."""
    if len(candidates) == 1:
        return candidates[0]
    positive = [c for c in candidates if c > 0]
    if len(positive) == 1:
        return positive[0]
    if answer is not None:
        named = [c for c in candidates if _close(answer, c)]
        if len(named) == 1:
            return named[0]
    return None


def _matching_solutions(
    system: list[Any], solutions: list[dict[Any, Any]], target: Any, value: float
) -> list[dict[Any, Any]]:
    matching = []
    for solution in solutions:
        try:
            if not math.isclose(
                float(solution[target].evalf()), value, rel_tol=1e-9, abs_tol=1e-15
            ):
                continue
            if all(_equation_holds(equation, solution) for equation in system):
                matching.append(solution)
        except (TypeError, ValueError, KeyError):
            continue
    return matching


def _equation_holds(equation: Any, solution: dict[Any, Any]) -> bool:
    left = complex(equation.lhs.subs(solution).evalf())
    right = complex(equation.rhs.subs(solution).evalf())
    return abs(left - right) <= _RESIDUAL * max(1.0, abs(left))
