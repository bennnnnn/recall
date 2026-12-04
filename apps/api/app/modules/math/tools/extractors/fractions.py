"""Closed whole-request grammars for primary-school fraction procedures."""

from __future__ import annotations

import re

from app.modules.math.response_intent import strip_math_response_wrappers
from app.modules.math.schemas import MathIntent
from app.modules.math.tools.lesson import lesson_math_text
from app.services.text.text_normalize import collapse_ws

_F = r"\d+\s*/\s*\d+"
# A fraction, or a mixed number such as ``2 1/2``.
_MIXED_OR_F = rf"(?:\d+\s+)?{_F}"
_SIMPLE = re.compile(rf"^(?:simplify|reduce)\s+(?P<a>{_F})$", re.IGNORECASE)
_BINARY = re.compile(
    rf"^(?P<a>{_MIXED_OR_F})\s*(?P<op>\+|-|\*|\u00d7|x|\u00f7|divided\s+by)\s*"
    rf"(?P<b>{_MIXED_OR_F})$",
    re.IGNORECASE,
)
_MIXED = re.compile(r"^(\d+)\s+(\d+)\s*/\s*(\d+)")
# "divide 3/4 by 2/9": the operation named first.
_DIVIDE_BY = re.compile(
    rf"^divide\s+(?P<a>{_MIXED_OR_F})\s+by\s+(?P<b>{_MIXED_OR_F})$", re.IGNORECASE
)
# "half of 3/4" is 1/2 times 3/4.
_PART_NAMES = {"half": "1/2", "third": "1/3", "quarter": "1/4", "fourth": "1/4"}
_PART_OF_FRACTION = re.compile(
    r"^(?:(?:find|what\s+is|what's|whats|calculate|work\s+out)\s+)?"
    rf"(?:a|one)?\s*(?P<part>half|third|quarter|fourth)\s+of\s+(?P<a>{_MIXED_OR_F})$",
    re.IGNORECASE,
)
_OF_QUANTITY = re.compile(
    rf"^(?:(?:find|what\s+is|what's|whats|calculate|work\s+out)\s+)?"
    rf"(?P<a>{_F})\s+of\s+(?P<quantity>\d+(?:\.\d+)?)$",
    re.IGNORECASE,
)
_MIXED_TO_IMPROPER = re.compile(
    rf"^(?:convert\s+)?(?P<whole>\d+)\s+(?P<a>{_F})\s+(?:to|into)\s+(?:an?\s+)?improper\s+fraction$",
    re.IGNORECASE,
)
_IMPROPER_TO_MIXED = re.compile(
    rf"^(?:convert\s+)?(?P<a>{_F})\s+(?:to|into)\s+(?:a\s+)?mixed\s+(?:number|fraction)$",
    re.IGNORECASE,
)
_EQUIVALENT = re.compile(
    rf"^(?:find\s+)?(?:an?\s+)?equivalent\s+fraction\s+(?:to|for)\s+(?P<a>{_F})\s+"
    r"with\s+denominator\s+(?P<target>\d+)$",
    re.IGNORECASE,
)
_COMPARE = re.compile(
    rf"^(?:compare|which\s+is\s+(?:larger|greater|smaller|less),?)\s+(?P<a>{_F})\s+"
    rf"(?:and|or)\s+(?P<b>{_F})$",
    re.IGNORECASE,
)


def _compact_fraction(value: str) -> str:
    return value.replace(" ", "")


def _improper(value: str) -> str:
    """``2 1/2`` -> ``5/2``; a plain fraction is only compacted."""
    mixed = _MIXED.fullmatch(value.strip())
    if mixed is None:
        return _compact_fraction(value)
    whole, numerator, denominator = (int(part) for part in mixed.groups())
    return f"{whole * denominator + numerator}/{denominator}"


def _written(value: str) -> str:
    """``2  1 / 2`` -> ``2 1/2``: the operand as written, one space before a fraction."""
    mixed = _MIXED.fullmatch(value.strip())
    if mixed is None:
        return _compact_fraction(value)
    return f"{mixed[1]} {mixed[2]}/{mixed[3]}"


def _fraction_body(text: str) -> str:
    body = lesson_math_text(strip_math_response_wrappers(text)).strip(" :?.!")
    return collapse_ws(body)


def _simplify_intent(body: str) -> MathIntent | None:
    """``simplify 6/8``."""
    match = _SIMPLE.fullmatch(body)
    if not match:
        return None
    operand = _compact_fraction(match["a"])
    return MathIntent(
        kind="arithmetic",
        school_op="fraction_simplify",
        fraction_operands=[operand],
        expr=operand,
        operation="solve",
    )


def _binary_intent(body: str) -> MathIntent | None:
    """``1/2 + 1 1/3``: two fractions or mixed numbers and one operation."""
    match = _BINARY.fullmatch(body)
    if not match:
        return None
    left, right = _improper(match["a"]), _improper(match["b"])
    op = match["op"].lower()
    operation = {
        "+": "fraction_add",
        "-": "fraction_subtract",
        "*": "fraction_multiply",
        "\u00d7": "fraction_multiply",
        "x": "fraction_multiply",
        "\u00f7": "fraction_divide",
        "divided by": "fraction_divide",
    }[op]
    return MathIntent(
        kind="arithmetic",
        school_op=operation,
        fraction_operands=[left, right],
        # As written, so a mixed number is shown the way it was asked.
        expr=f"{_written(match['a'])} {match['op']} {_written(match['b'])}",
        operation="solve",
    )


def _divide_by_intent(body: str) -> MathIntent | None:
    """``divide 3/4 by 1/2``."""
    match = _DIVIDE_BY.fullmatch(body)
    if not match:
        return None
    return MathIntent(
        kind="arithmetic",
        school_op="fraction_divide",
        fraction_operands=[_improper(match["a"]), _improper(match["b"])],
        expr=f"{_written(match['a'])} ÷ {_written(match['b'])}",
        operation="solve",
    )


def _part_of_fraction_intent(body: str) -> MathIntent | None:
    """``half of 3/4``: a named part times the fraction."""
    match = _PART_OF_FRACTION.fullmatch(body)
    if not match:
        return None
    part = _PART_NAMES[match["part"].lower()]
    return MathIntent(
        kind="arithmetic",
        school_op="fraction_multiply",
        fraction_operands=[part, _improper(match["a"])],
        expr=f"{part} \u00d7 {_written(match['a'])}",
        operation="solve",
    )


def _of_quantity_intent(body: str) -> MathIntent | None:
    """``3/4 of 20``."""
    match = _OF_QUANTITY.fullmatch(body)
    if not match:
        return None
    fraction = _compact_fraction(match["a"])
    quantity = match["quantity"]
    return MathIntent(
        kind="arithmetic",
        school_op="fraction_of_quantity",
        fraction_operands=[fraction, quantity],
        expr=f"{fraction} of {quantity}",
        operation="solve",
    )


def _mixed_to_improper_intent(body: str) -> MathIntent | None:
    """A mixed number to write as an improper fraction."""
    match = _MIXED_TO_IMPROPER.fullmatch(body)
    if not match:
        return None
    fraction = _compact_fraction(match["a"])
    return MathIntent(
        kind="arithmetic",
        school_op="fraction_mixed_to_improper",
        fraction_operands=[match["whole"], fraction],
        expr=f"{match['whole']} {fraction}",
        operation="solve",
    )


def _improper_to_mixed_intent(body: str) -> MathIntent | None:
    """An improper fraction to write as a mixed number."""
    match = _IMPROPER_TO_MIXED.fullmatch(body)
    if not match:
        return None
    operand = _compact_fraction(match["a"])
    return MathIntent(
        kind="arithmetic",
        school_op="fraction_improper_to_mixed",
        fraction_operands=[operand],
        expr=operand,
        operation="solve",
    )


def _equivalent_intent(body: str) -> MathIntent | None:
    """An equivalent fraction with a given denominator."""
    match = _EQUIVALENT.fullmatch(body)
    if not match:
        return None
    operand = _compact_fraction(match["a"])
    return MathIntent(
        kind="arithmetic",
        school_op="fraction_equivalent",
        fraction_operands=[operand],
        fraction_target=int(match["target"]),
        expr=operand,
        operation="solve",
    )


def _compare_intent(body: str) -> MathIntent | None:
    """Which of two fractions is larger."""
    match = _COMPARE.fullmatch(body)
    if not match:
        return None
    left, right = _compact_fraction(match["a"]), _compact_fraction(match["b"])
    return MathIntent(
        kind="arithmetic",
        school_op="fraction_compare",
        fraction_operands=[left, right],
        expr=f"{left} ? {right}",
        operation="solve",
    )


# Tried in this order: the first shape that reads the whole request wins.
_FRACTION_READERS = (
    _simplify_intent,
    _binary_intent,
    _divide_by_intent,
    _part_of_fraction_intent,
    _of_quantity_intent,
    _mixed_to_improper_intent,
    _improper_to_mixed_intent,
    _equivalent_intent,
    _compare_intent,
)


def extract_fraction_intent(text: str) -> MathIntent | None:
    """Extract only when the complete remaining request is one fraction task."""
    body = _fraction_body(text)
    if not body:
        return None
    for reader in _FRACTION_READERS:
        intent = reader(body)
        if intent is not None:
            return intent
    return None
