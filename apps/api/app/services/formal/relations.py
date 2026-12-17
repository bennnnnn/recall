"""Build equations from named relationships and bound inputs."""

from __future__ import annotations

import math
import re
from typing import Any

from app.services.formal.evidence import fold_evidence as _folded
from app.services.formal.evidence import (
    mask_measurement_units,
    number_tokens,
    quote_pattern,
    quoted_number,
)
from app.services.formal.maths import Setup, unit_registry
from app.services.formal.money import currency_mark
from app.services.formal.motion_axis import motion_axis
from app.services.formal.problem import (
    AverageMotion,
    FormalProblem,
    FormalRelation,
    Given,
    LinearRelationship,
    PercentageChange,
)
from app.services.formal.spoken_values import spoken_numbers
from app.services.stem.question_parts import part_labels
from app.services.stem.school_rounding import without_asked_rounding


def _number_spans(text: str) -> set[tuple[int, int]]:
    return {match.span() for match in number_tokens(text)} | {
        span for span, _ in spoken_numbers(text)
    }


def _quoted_number(
    source: str, quote: str, spans: set[tuple[int, int]], *, binary_adjustment: bool = False
) -> tuple[re.Match[str], tuple[int, int]] | None:
    numbers = _number_spans(quote)
    if len(numbers) != 1:
        return None
    return quoted_number(
        source, quote, spans, next(iter(numbers)), binary_adjustment=binary_adjustment
    )


def _attached_operator_belongs_to_relation(
    problem: FormalProblem, name: str, source: str, span: tuple[int, int]
) -> bool:
    """The consuming clause must include the original operator and its left operand."""
    start, end = span
    direction = "add" if source.startswith("+", start) else "subtract"
    for relation in problem.relations:
        if not isinstance(relation, LinearRelationship) or (
            relation.offset != name or relation.direction != direction
        ):
            continue
        clause = _folded(relation.quote)
        if clause and any(
            match.start() < start and end <= match.end()
            for match in quote_pattern(clause).finditer(source)
        ):
            return True
    return False


def _source_quotes(problem: FormalProblem, question: str) -> dict[str, str]:
    """Bind each given separately and account for all numeric givens."""
    source = _folded(without_asked_rounding(question))
    unused = _number_spans(source)
    quotes = {given.symbol: _folded(given.quote) for given in problem.givens}
    offsets = {r.offset for r in problem.relations if isinstance(r, LinearRelationship)}
    for name, quote in sorted(quotes.items(), key=lambda item: len(item[1]), reverse=True):
        evidence = _quoted_number(source, quote, unused, binary_adjustment=name in offsets)
        if evidence is None:
            raise ValueError("each given needs its own complete source number")
        match, span = evidence
        if span[0] < match.start() and not _attached_operator_belongs_to_relation(
            problem, name, source, span
        ):
            raise ValueError("the source sign is outside its adjustment clause")
        unused.remove(span)
    if unused:
        raise ValueError("the plan omitted a source number")
    return quotes


def _require_linear_units(setup: Setup, names: tuple[str, ...]) -> None:
    registry = unit_registry()
    for name in names:
        unit = setup.written_units[setup.symbols[name]]
        if registry.Quantity(0, unit).to_base_units().magnitude != 0:
            raise ValueError("the relationship requires units with an absolute zero")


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
    if rate_source is not None and _quoted_number(quote, rate_source, _number_spans(quote)) is None:
        raise ValueError("quote the stated percentage in its change")
    _require_linear_units(setup, (relation.before, relation.after))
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


_OFFSET_CUE = re.compile(
    r"\b(?:(?P<add>plus|added\s+to|increased\s+by)"
    r"|(?P<forward>minus|decreased\s+by)"
    r"|(?P<reverse>subtracted\s+from|more\s+than|less\s+than))\b"
)
_SYMBOLIC_OFFSET = re.compile(r"(?P<symbol>[+\-\u2212])\s*$")
_UNARY_CONTEXT = re.compile(r"(?:[=,.;:?!+\-]|\b(?:is|equals|by|and|with|of|plus|minus))\s*$")


_GROUPED_OPERAND = re.compile(
    r"\b(?:sum|difference|product|quotient|ratio|average|total|result)\s+of\b"
)


def _operands_bound(
    quote: str, spans: set[tuple[int, int]], operands: tuple[str | None, ...]
) -> bool:
    pending = set(spans)
    for operand in sorted(
        (operand for operand in operands if operand is not None), key=len, reverse=True
    ):
        evidence = _quoted_number(quote, operand, pending)
        if evidence is None:
            return False
        pending.remove(evidence[1])
    return True


def _require_top_level_adjustment(quote: str, position: int) -> None:
    prefix = quote[:position]
    if any(prefix.count(a) > prefix.count(b) for a, b in ("()", "[]", "{}")):
        raise ValueError("the adjustment is inside a grouped expression")


def _adjustment_operator(
    cue: re.Match[str],
    scale: re.Match[str],
    quote: str,
    spans: set[tuple[int, int]],
    scaled_operands: tuple[str | None, ...],
    offset: str | None,
) -> str:
    """Bind the multiplier on the side with the scaling operation."""
    _require_top_level_adjustment(quote, cue.start())
    if offset is None and not any(scaled_operands):
        raise ValueError("anchor the operands of the adjustment in the source")
    scale_first = scale.end() <= cue.start()
    if (cue["reverse"] and scale_first) or (cue["forward"] and not scale_first):
        raise ValueError("the source does not apply the offset to the scaled amount")
    before = {span for span in spans if span[1] <= cue.start()}
    after = {span for span in spans if span[0] >= cue.end()}
    scaled_spans, offset_spans = (before, after) if scale_first else (after, before)
    if not _operands_bound(quote, scaled_spans, scaled_operands) or not _operands_bound(
        quote, offset_spans, (offset,)
    ):
        raise ValueError("bind the operands to the scaled amount and to its adjustment")
    if cue["add"] or (cue["reverse"] or "").startswith("more"):
        return "add"
    return "subtract"


def _validate_linear_offset(
    relation: LinearRelationship, scale: re.Match[str], quote: str, givens: dict[str, str]
) -> None:
    if _GROUPED_OPERAND.search(quote):
        raise ValueError("a named linear adjustment requires a single ungrouped operand")
    spans = _number_spans(quote)
    factor_source, offset_source = givens.get(relation.factor), givens.get(relation.offset)
    scaled_operands = (factor_source, givens.get(relation.base))
    offset = _relation_given(quote, spans, offset_source, binary_adjustment=True)
    operators = [
        _adjustment_operator(match, scale, quote, spans, scaled_operands, offset_source)
        for match in _OFFSET_CUE.finditer(quote)
        if not any(start <= match.start() < end for start, end in spans)
    ]
    if offset_source is not None and not operators:
        # Prefer the adjustment occurrence joined to its operator.
        signed = {
            span for span in spans if quote.startswith(("minus ", "-", "\u2212", "+"), span[0])
        }
        offset = _quoted_number(quote, offset_source, signed, binary_adjustment=True) or offset
    if offset is not None and not operators:
        match, (start, _) = offset
        before = {span for span in spans if span[1] <= start}
        if scale.end() > start or not _operands_bound(quote, before, scaled_operands):
            raise ValueError("the adjustment must follow the scaled amount in this clause")
        if start < match.start() or quote.startswith("+", start):
            _require_top_level_adjustment(quote, start)
            # An attached sign is an operator only after the preceding operand.
            if start == 0 or _UNARY_CONTEXT.search(quote, 0, start):
                raise ValueError("a signed offset cannot be treated as a binary operator")
            operators.append("add" if quote.startswith("+", start) else "subtract")
        if symbol := _SYMBOLIC_OFFSET.search(quote, 0, start):
            _require_top_level_adjustment(quote, symbol.start())
            operators.append("add" if symbol["symbol"] == "+" else "subtract")
    if operators != [relation.direction]:
        raise ValueError("direction conflicts with the quoted adjustment")


def _relation_given(
    quote: str,
    spans: set[tuple[int, int]],
    evidence: str | None,
    *,
    binary_adjustment: bool = False,
) -> tuple[re.Match[str], tuple[int, int]] | None:
    if evidence is None:
        return None
    bound = _quoted_number(quote, evidence, spans, binary_adjustment=binary_adjustment)
    if bound is None:
        raise ValueError("quote the multiplier and adjustment in the relationship")
    return bound


_SCALE_CUE = re.compile(r"\b(?:times|twice|thrice|multipl(?:y|ied|ying)|per|each)\b|[\u00d7⋅*]")
_UNSUPPORTED_SCALE = re.compile(
    r"\b(?:divide|divided|dividing|division|squared|cubed|power|exponent|roots?)\b|[/÷√^]"
)


_STATED_RESULT = re.compile(r"\b(?:is|equals?)\b|(?<![<>=])=(?!=)")


def _linear_expression(quote: str) -> tuple[str, re.Match[str]]:
    """Identify the adjusted calculation separately from a stated result."""
    phrases = [phrase.strip() for phrase in _STATED_RESULT.split(quote)]
    candidates = []
    for phrase in phrases:
        arithmetic = mask_measurement_units(phrase, _number_spans(phrase))
        scales = list(_SCALE_CUE.finditer(arithmetic))
        if len(scales) == 1 and not _UNSUPPORTED_SCALE.search(arithmetic):
            candidates.append((phrase, scales[0]))
    if len(candidates) != 1:
        raise ValueError("the source must specify one multiplication of the base")
    return candidates[0]


_RESULT_CLAUSES = re.compile(r"[!?;]|\.(?=\s|$)")
_RESULT_LEAD = re.compile(r"(?:(?:i|we|they) paid|it reports|the (?:result|total) was)?")


def _plain_result(phrase: str, given: Given) -> bool:
    spans = _number_spans(phrase)
    bound = _quoted_number(phrase, _folded(given.quote), spans)
    if bound is None or len(spans) != 1:
        return False
    start, end = bound[1]
    masked = mask_measurement_units(phrase, spans)
    lead, tail = masked[:start].strip(), masked[end:].strip()
    mark = currency_mark(given.unit)
    if mark:
        lead = lead.removesuffix(_folded(mark)).strip()
        tail = tail.removeprefix(_folded(mark)).strip()
    return bool(_RESULT_LEAD.fullmatch(lead)) and not tail


def _result_outside_calculation(source: str, calculation: str, given: Given) -> bool:
    """Require the other side of the equality or a separate statement of the result."""
    for expression in quote_pattern(calculation).finditer(source):
        for side, before in (
            (source[: expression.start()], True),
            (source[expression.end() :], False),
        ):
            clauses = _RESULT_CLAUSES.split(side)
            adjacent = clauses.pop(-1 if before else 0).strip()
            parts = _STATED_RESULT.split(adjacent)
            if len(parts) == 2 and not parts[1 if before else 0].strip():
                if _plain_result(parts[0 if before else 1], given):
                    return True
            if not adjacent and any(
                _plain_result(_STATED_RESULT.split(clause)[-1], given) for clause in clauses
            ):
                return True
    return False


def _linear_equation(
    relation: LinearRelationship,
    setup: Setup,
    quote: str,
    givens: dict[str, str],
    source: str,
    result_given: Given | None,
) -> tuple[Any, Any]:
    names = (relation.base, relation.factor, relation.offset, relation.result)
    if len(set(names)) != len(names) or not all(name in setup.symbols for name in names):
        raise ValueError("declare distinct linear relationship quantities")
    calculation, scale = _linear_expression(quote)
    _require_linear_units(setup, names)
    if result_given is not None and not _result_outside_calculation(
        source, calculation, result_given
    ):
        raise ValueError("bind the stated result outside the calculation")
    _validate_linear_offset(relation, scale, calculation, givens)
    base, factor, offset, result = (setup.symbols[name] for name in names)
    return result, base * factor + offset if relation.direction == "add" else base * factor - offset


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
        elif isinstance(relation, AverageMotion):
            if relation.quantity == "velocity":
                setup.motion_axes[relation.result] = motion_axis(relation, givens, source)
            equations.append(_average_motion_equation(relation, setup))
        else:
            result_given = next((g for g in problem.givens if g.symbol == relation.result), None)
            equations.append(_linear_equation(relation, setup, quote, givens, source, result_given))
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
            elif isinstance(relation, PercentageChange):
                before, after, rate = (
                    float(values[setup.symbols[name]])
                    for name in (relation.before, relation.after, relation.rate)
                )
                if not _nonnegative((before, after, rate)):
                    return False
                if relation.direction == "decrease" and rate > 1:
                    return False
            elif not _nonnegative((float(values[setup.symbols[relation.offset]]),)):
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
