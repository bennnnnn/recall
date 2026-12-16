"""Build equations from named relationships and bound inputs."""

from __future__ import annotations

import math
import re
import unicodedata
from typing import Any

from app.services.formal.maths import Setup, unit_registry
from app.services.formal.problem import (
    AverageMotion,
    FormalProblem,
    FormalRelation,
    PercentageChange,
)
from app.services.stem.question_parts import part_labels
from app.services.stem.school_rounding import without_asked_rounding
from app.services.text.number_text import fold_scientific

_NUMBER = re.compile(r"\d+(?:[.,]\d+)*(?:\s*[eE]\s*[+-]?\d+)?")


def _folded(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", fold_scientific(text)).casefold().split())


def _quote_pattern(quote: str) -> re.Pattern[str]:
    """Match the quote without taking a suffix or prefix of a longer number."""
    start = r"(?<!\d)(?<!\d[.,])" if quote[:1].isdigit() else ""
    end = r"(?!\d|[.,]\d)" if quote[-1:].isdigit() else ""
    return re.compile(f"{start}{re.escape(quote)}{end}")


def _source_quotes(problem: FormalProblem, question: str) -> dict[str, str]:
    """Ensure a structured plan accounts for the numeric givens in the question."""
    source = _folded(without_asked_rounding(question))
    quotes = {given.symbol: _folded(given.quote) for given in problem.givens}
    remainder = source
    for quote in sorted(quotes.values(), key=len, reverse=True):
        if not quote or len(_NUMBER.findall(quote)) != 1:
            raise ValueError("each given must quote one source number")
        match = _quote_pattern(quote).search(remainder)
        if match is None:
            raise ValueError("each given needs its own source occurrence")
        remainder = (
            remainder[: match.start()]
            + " " * (match.end() - match.start())
            + remainder[match.end() :]
        )
    if _NUMBER.search(remainder):
        raise ValueError("the plan omitted a source number")
    return quotes


def _percentage_equation(
    relation: PercentageChange, setup: Setup, quote: str, givens: dict[str, str]
) -> tuple[Any, Any]:
    names = (relation.before, relation.after, relation.rate)
    if len(set(names)) != len(names) or not all(name in setup.symbols for name in names):
        raise ValueError("declare three distinct percentage-change quantities")
    before, after, rate = (setup.symbols[name] for name in names)
    registry = unit_registry()
    if setup.written_units[rate] != registry.percent:
        raise ValueError("the change rate must be in percent")
    rate_source = givens.get(relation.rate)
    if rate_source is not None and not _quote_pattern(rate_source).search(quote):
        raise ValueError("quote the stated percentage in its change")
    for amount in (before, after):
        zero = registry.Quantity(0, setup.written_units[amount]).to_base_units().magnitude
        if zero != 0:
            raise ValueError("percentage changes need a unit with an absolute zero")
    multiplier = 1 + rate if relation.direction == "increase" else 1 - rate
    return after, before * multiplier


def _average_motion_equation(relation: AverageMotion, setup: Setup) -> tuple[Any, Any]:
    from sympy import Add, Mul, Pow

    registry = unit_registry()
    lengths = [setup.symbols[leg.distance] for leg in relation.legs]
    times = [setup.symbols[name] for name in relation.durations]
    result = setup.symbols[relation.result]
    if any(setup.units[symbol] != registry.meter for symbol in lengths):
        raise ValueError("motion legs must be lengths")
    if any(setup.units[symbol] != registry.second for symbol in times):
        raise ValueError("elapsed durations must be times")
    if setup.units[result] != registry.meter / registry.second:
        raise ValueError("the motion result must be a speed or velocity")
    signs = [leg.sign if relation.quantity == "velocity" else 1 for leg in relation.legs]
    # Keep opposite equal legs visible in the equation, even when their sum is zero.
    distance = Add(
        *(sign * length for sign, length in zip(signs, lengths, strict=True)), evaluate=False
    )
    elapsed = Add(*times, evaluate=False)
    return result, Mul(distance, Pow(elapsed, -1, evaluate=False), evaluate=False)


def _validate_parts(problem: FormalProblem, question: str) -> None:
    parts = part_labels(question, inline=True)
    if len(parts) < 2 and len(problem.asked) == 1 and not problem.asked[0].part:
        return
    labels = [part.name for part in parts]
    by_part = {asked.part: asked for asked in problem.asked}
    if len(labels) < 2 or len(set(labels)) != len(labels) or labels != list(by_part):
        raise ValueError("the plan must name every source part in order")
    if len(by_part) != len(problem.asked):
        raise ValueError("each source part needs one requested quantity")
    motion_asks = {
        relation.result: _folded(relation.quote)
        for relation in problem.relations
        if isinstance(relation, AverageMotion)
    }
    ends = [*(part.start for part in parts[1:]), len(question)]
    for part, end in zip(parts, ends, strict=True):
        asked = by_part[part.name]
        part_text = _folded(question[part.end : end])
        quote = _folded(asked.quote)
        if (
            not quote
            or quote not in part_text
            or motion_asks.get(asked.symbol, quote) not in part_text
        ):
            raise ValueError("each target must quote the request in its own part")


def relation_equations(
    problem: FormalProblem, question: str, setup: Setup
) -> list[tuple[Any, Any]]:
    """Compile the full plan without taking equations from the model."""
    if problem.equations or problem.checks or any(given.constant for given in problem.givens):
        raise ValueError("named relations must supply the complete calculation")
    _validate_parts(problem, question)
    source = _folded(question)
    givens = _source_quotes(problem, question)
    equations = []
    for relation in problem.relations:
        quote = _folded(relation.quote)
        if not quote or quote not in source:
            raise ValueError("quote the relationship or requested quantity in the question")
        if isinstance(relation, PercentageChange):
            equations.append(_percentage_equation(relation, setup, quote, givens))
        else:
            equations.append(_average_motion_equation(relation, setup))
    used = set().union(*(left.free_symbols | right.free_symbols for left, right in equations))
    if used != set(setup.symbols.values()):
        raise ValueError("every declared quantity must be used in the calculation")
    return equations


def _solution_is_in_domain(
    relations: list[FormalRelation], setup: Setup, solution: dict[Any, Any]
) -> bool:
    values = setup.values | solution
    try:
        for relation in relations:
            if isinstance(relation, AverageMotion):
                legs = [float(values[setup.symbols[leg.distance]]) for leg in relation.legs]
                times = [float(values[setup.symbols[name]]) for name in relation.durations]
                if not _nonnegative(legs) or not _nonnegative(times) or not sum(times) > 0:
                    return False
            else:
                before, after, rate = (
                    float(values[setup.symbols[name]])
                    for name in (relation.before, relation.after, relation.rate)
                )
                if not _nonnegative((before, after, rate)):
                    return False
                if relation.direction == "decrease" and rate > 1:
                    return False
    except (KeyError, TypeError, ValueError, OverflowError):
        return False
    return True


def _nonnegative(values: list[float] | tuple[float, ...]) -> bool:
    return all(math.isfinite(value) and value >= 0 for value in values)


def solutions_in_domain(
    relations: list[FormalRelation], setup: Setup, solutions: list[dict[Any, Any]]
) -> list[dict[Any, Any]]:
    return [
        solution for solution in solutions if _solution_is_in_domain(relations, setup, solution)
    ]
