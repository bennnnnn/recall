"""Closed whole-request grammars for primary-school fraction procedures."""

from __future__ import annotations

import re
from functools import partial

from app.modules.math.response_intent import strip_math_response_wrappers
from app.modules.math.schemas import MathIntent
from app.modules.math.schemas.teaching import FractionBarSpec
from app.modules.math.tools.lesson import lesson_math_text
from app.services.text.text_normalize import collapse_ws, trim_marks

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
    body = trim_marks(lesson_math_text(strip_math_response_wrappers(text)))
    return collapse_ws(body)


def _one_fraction_intent(pattern: re.Pattern[str], school_op: str, body: str) -> MathIntent | None:
    """One fraction and what to do with it: ``simplify 6/8``, ``7/3 to a mixed number``."""
    match = pattern.fullmatch(body)
    if not match:
        return None
    operand = _compact_fraction(match["a"])
    return MathIntent(
        kind="arithmetic",
        school_op=school_op,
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
    partial(_one_fraction_intent, _SIMPLE, "fraction_simplify"),
    _binary_intent,
    _divide_by_intent,
    _part_of_fraction_intent,
    _of_quantity_intent,
    _mixed_to_improper_intent,
    partial(_one_fraction_intent, _IMPROPER_TO_MIXED, "fraction_improper_to_mixed"),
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


# What may stand beside an illustrated sum: words that ask for the picture, or say what the
# student thinks of their answer. A closed list, as any other word may change the sum
# ("1/2 + 1/4 minus one quarter", "and double it"): with one of those nothing is drawn.
_ILLUSTRATING = frozenset(
    "a an the this that it its them and with using as on in by for to of i me my we us our you "
    "is are was be do does did can could should would will please now then so if but not get got "
    "draw show illustrate sketch picture pictures drawing diagram diagrams image model visual "
    "visually fraction fractions bar bars strip strips rectangle rectangles "
    "explain see understand help tell check how why what where which work works working step "
    "steps sum answer answers result solution question problem homework think thought say says "
    "said right wrong correct incorrect true mistake mistakes error went or".split()
)
# The operation named before it is written: "how to add 1/2 + 1/4".
_OPERATION_WORDS = {
    "+": frozenset({"add", "adding", "addition"}),
    "-": frozenset({"subtract", "subtracting", "subtraction"}),
}
# The fraction key's brackets, as the phone writes \\frac{1}{2}: "(1/2) + 1/4".
_BRACKETED_F = re.compile(rf"(?<![\w)])\(\s*({_F})\s*\)(?![\w(^])")


def illustrated_sum(expr: str, question: str) -> FractionBarSpec | None:
    """An illustration of the complete written operation, never a guessed solution.

    The model selects an expression. Both operands and the operator must be in
    the current question together. Only a student's check can have a separate
    fraction following it. The solver supplies all three rows, including the sum.
    """
    from app.modules.math.response_intent import MathResponseMode, classify_math_response_intent
    from app.modules.math.solve.fractions import build_fraction_work
    from app.modules.math.solve.teaching_elementary import fraction_bar_spec

    expr = collapse_ws(expr)
    if not _BINARY.fullmatch(expr) or len(expr) > 120:
        return None
    # Match the two simple fractions as complete tokens, preserving their order.
    source = re.fullmatch(
        rf"(?P<lead>[^\d+*/=\u2212-]*[ :])?(?P<op>{_F}\s*[+-]\s*{_F})(?!\w)(?P<tail>.*)",
        _BRACKETED_F.sub(r"\1", collapse_ws(question)),
    )
    if source is None or _compact_fraction(source["op"]) != _compact_fraction(expr):
        return None
    asked = classify_math_response_intent(question)
    # The bars hold the sum: a request for a hint only is not shown it.
    if not asked.reveal_answer:
        return None
    lead, tail = source["lead"] or "", source["tail"]
    # A "\u00bd" or a "\u221a" before the sum changes it as a word would.
    if not re.fullmatch(r"[ .?!,;:'\u2019\"a-zA-Z]*", lead):
        return None
    named = _OPERATION_WORDS["+" if "+" in source["op"] else "-"]
    if any(w not in _ILLUSTRATING | named for w in re.findall(r"[a-z]+", lead.lower())):
        return None
    if any(w not in _ILLUSTRATING for w in re.findall(r"[a-z]+", tail.lower())):
        return None
    if not re.fullmatch(r"[ .?!,;:'a-zA-Z]*", tail):
        if asked.mode != MathResponseMode.CHECK:
            return None
        if not re.fullmatch(rf"(?: *= *| [a-zA-Z]+ ){_F}[ .?!,;:'a-zA-Z]*", tail):
            return None
    intent = _binary_intent(expr)
    work = build_fraction_work(intent) if intent is not None else None
    if work is None:
        return None
    for operand in work.operands:
        top, bottom = operand.split("/")
        if int(top) > int(bottom):
            return None
    return fraction_bar_spec(work.operation, work.operands, work.answer)
