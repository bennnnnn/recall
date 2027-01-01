"""Is a sympy tool call about the problem the user actually wrote?

The model transcribes the user's problem into the tool's arguments. When it
mistypes (rhs 19 for "2x + 5 = 17") the tool faithfully solves the typo, and
that result used to become the turn's verified answer. A tool result is only
the verified answer when its equation or expression is one the user wrote,
compared with SymPy (``2x - 12 = 0`` matches ``2x + 5 = 17``), and its numeric
settings (bounds, the limit point, a radius) appear in the user's text.

The model's other reading, the structured extraction a turn falls back to when no regex
reader matched (``tools/llm_extract.py``), is held to the same test
(``intent_check.intent_in_user_text``): "The polynomial f(x) = A(x - 1)^2 + B(x + 2)^2 is divided by
x + 1 and x - 2 …" was read as 9B = 3 and A + 16B = -15, and SymPy's checked card said
A = -61/3, B = 1/3 for A = 1, B = -1 (2026-11-01).

Runs inside the SymPy process pool (``run_sympy``); every failure is "no match",
which only withholds the green check, never the tool result itself.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterable
from typing import Any

from app.modules.math.figure.shape_names import names_shape
from app.modules.math.function_names import FUNCTION_APPLIED
from app.modules.math.match.derivative_order import derivative_orders
from app.modules.math.match.shape_words import shape_call_answers
from app.services.text.glyphs import OPERATOR_GLYPHS
from app.services.text.script_runs import fold_superscript_runs

logger = logging.getLogger(__name__)

_MAX_CANDIDATES = 24
_MAX_VALUE_RUNS = 400
_MAX_TEXT = 2000

# The operators are the shared table (services/text/glyphs.py) and raised powers the shared
# reading (services/text/script_runs.py); the rest are this check's.
_UNICODE = {
    **OPERATOR_GLYPHS,
    "π": "pi",
    "√": "sqrt",
    "≤": "<=",
    "≥": ">=",
}
_FUNCTIONS = frozenset(
    {
        "sin",
        "cos",
        "tan",
        "sec",
        "csc",
        "cot",
        "asin",
        "acos",
        "atan",
        "arcsin",
        "arccos",
        "arctan",
        "sinh",
        "cosh",
        "tanh",
        "ln",
        "log",
        "exp",
        "sqrt",
        "abs",
        "pi",
        "e",
    }
)
_TOKEN = re.compile(r"\d+(?:\.\d+)?|[A-Za-z]+|<=|>=|[-+*/^()=<>!,]|\s+|.")
_MATH_TOKEN = re.compile(r"[\d.]+|[-+*/^()=<>]|<=|>=")
_COMPARATORS = ("<=", ">=", "<", ">")
_APOSTROPHES = frozenset({"'", "\u2019"})
_INFINITY_WORDS = ("infinity", "∞", "oo", "inf")
# A minus that signs a number, not one that subtracts it ("x-1"): after a space, a bracket,
# an operator, a subscript mark ("∫_1^2") or the start.
_SIGNED = re.compile(r"(?<![A-Za-z0-9).])((?:-|minus\s+|negative\s+)?)\s*(\d+(?:\.\d+)?)")
_SIGNED_INFINITY = re.compile(
    r"(?<![\w).])((?:-|minus\s+|negative\s+)?)\s*(?:∞|\\infty|infinity|oo|inf)(?![a-z])"
)
_FORMULA_ARGS = ("expr", "expr2", "lhs", "rhs")


# A pair after a word that takes a range: the plot's window, not a point.
_INTERVAL = re.compile(
    r"\b(?:on|over|in|for|within|interval|domain|x\s*(?:∈|\\in))\s*\$?\s*\([^(),]*,[^(),]*\)",
    re.IGNORECASE,
)
# The words that only present a comparison's graph. Any other word beside it ("in the first
# quadrant", "above the x-axis", "with integer coordinates") may narrow the region, so the
# comparison is then not drawn as if it stood alone. An explanation's own words are free.
_GRAPH_WORDS = frozenset(
    "graph plot draw sketch show display shade shading shaded mark label highlight include "
    "region area half plane side solution solutions set sets boundary line lines dashed "
    "dotted solid inequality inequalities linear coordinate coordinates cartesian grid axes "
    "graphing calculator the a an of on in to and its it with that which where satisfying "
    "satisfied satisfies satisfy represented represents by for me us please now thanks "
    "thank you can could i need want would like real quick quickly briefly using use also "
    "then is are xy all points point correct clearly neatly carefully this let s".split()
)
_EXPLAINS = re.compile(r"\b(?:explain|describe|tell|discuss|say)\b", re.IGNORECASE)


def _only_presents(before: str, after: str) -> bool:
    # Each side on its own: "explain" before the comparison frees no condition after it.
    prose = " ".join(_EXPLAINS.split(side, maxsplit=1)[0] for side in (before, after))
    return all(word in _GRAPH_WORDS for word in re.findall(r"[a-z]+", prose.lower()))


def _normalize(text: str) -> str:
    out = fold_superscript_runs(text[:_MAX_TEXT])
    for raw, plain in _UNICODE.items():
        out = out.replace(raw, plain)
    return out.replace("$", " ").replace("\\cdot", "*").replace("\\times", "*")


def _latex_as_typed(text: str) -> str:
    """LaTeX the keypad or a photo's reading writes, in the plain spelling runs read."""
    from app.modules.math.solve.latex_normalize import normalize_latex_to_sympy
    from app.modules.math.tools.keyboard_notation import keyboard_math_to_plain

    plain = keyboard_math_to_plain(text[:_MAX_TEXT])
    # Twice: a fraction holding a braced power (\frac{x^{2}-1}{x-1}) opens on the second.
    return normalize_latex_to_sympy(normalize_latex_to_sympy(plain))


def _math_runs(text: str) -> list[str]:
    """Maximal runs of formula tokens; an English word or a comma ends a run.

    A letter that ends a word after an apostrophe is the word's: "balloon's", "let's" and
    "it's" made the message's ``s`` its formula, so a follow-up never read the problem
    before it (2026-10-24). A quoted formula ("plot 'x^2'") keeps its letters.
    """
    runs: list[str] = []
    current: list[str] = []
    depth = 0
    pieces = _TOKEN.findall(_normalize(text))
    for index, piece in enumerate(pieces):
        if piece.isalpha():
            mathy = (len(piece) == 1 and not _ends_a_word(pieces, index)) or (
                piece.lower() in _FUNCTIONS
            )
        elif not piece.strip():
            mathy = True  # spacing inside a formula
        elif piece == ",":
            mathy = depth > 0  # f(x, y) keeps its comma; a list ends the run
        else:
            mathy = _MATH_TOKEN.fullmatch(piece) is not None
        if mathy:
            depth += piece.count("(") - piece.count(")")
            current.append(piece)
            continue
        if current:
            runs.append("".join(current).strip())
        current = []
        depth = 0
    if current:
        runs.append("".join(current).strip())
    return [run for run in runs if run and any(ch.isdigit() or ch.isalpha() for ch in run)]


def _ends_a_word(pieces: list[str], index: int) -> bool:
    """The letter at ``index`` closes a contraction or possessive: a word, an apostrophe,
    then it, then no more letters."""
    return (
        index >= 2
        and pieces[index - 1] in _APOSTROPHES
        and pieces[index - 2].isalpha()
        and not (index + 1 < len(pieces) and pieces[index + 1].isalpha())
    )


def _parse(text: str, *, evaluate: bool = True) -> Any | None:
    """``text`` as an expression; a point ``(1, 2)``, ``True`` or a bare SymPy name is none.
    ``evaluate=False`` keeps it as written (``ln 1`` stays a logarithm)."""
    from sympy import Expr

    from app.modules.math import solve as math_solve
    from app.modules.math.solve.declines import sympy_decline

    candidate = text.strip().strip(".,;:")
    if not candidate or len(candidate) > 200:
        return None
    with sympy_decline():
        parsed = math_solve.parse_expression(candidate, evaluate=evaluate)
        return parsed if isinstance(parsed, Expr) else None
    return None


def _split_relation(run: str) -> list[tuple[str, str, str]]:
    """``a = b = c`` → [(a, =, b), (b, =, c)]; ``a < b`` → [(a, <, b)]."""
    parts = re.split(r"(<=|>=|=|<|>)", run)
    out: list[tuple[str, str, str]] = []
    for index in range(1, len(parts) - 1, 2):
        out.append((parts[index - 1], parts[index], parts[index + 1]))
    return out


class _UserMath:
    """What the user wrote, parsed: expressions, equations, inequalities, numbers."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.lower = text.lower()
        self.expressions: list[Any] = []
        self.equations: list[Any] = []
        self.inequalities: list[tuple[Any, str]] = []
        # The constant sides of "y = 3": the level lines a graph of a constant draws.
        self.levels: list[Any] = []
        runs = _math_runs(text)
        if "\\" in text:
            # The keypad and a photo's reading type LaTeX: \frac{1}{x}, \int_{1}^{2}, x^{2}.
            runs += [run for run in _math_runs(_latex_as_typed(text)) if run not in runs]
        # Runs keep commas only inside parentheses. A coordinate tuple supplies
        # its own data even when it cannot be parsed as a scalar expression. An
        # interval ("plot it on (-2, 2)") is a window for the curve already asked for.
        self.has_tuple = any("," in run for run in _math_runs(_INTERVAL.sub(" ", text)))
        pairs = self._extracted_pairs(text)
        for run in runs[:_MAX_CANDIDATES]:
            relations = _split_relation(run)
            if not relations:
                self._add_expression(run)
                continue
            for left, op, right in relations:
                self._add_expression(left)
                self._add_expression(right)
                lhs, rhs = _parse(left), _parse(right)
                if lhs is None or rhs is None:
                    continue
                if op == "=":
                    self.equations.append(lhs - rhs)
                    for side, other in ((lhs, rhs), (rhs, lhs)):
                        if side.is_Symbol and str(side) != "x" and not other.free_symbols:
                            self.levels.append(other)
                else:
                    self.inequalities.append((lhs - rhs, op))
        for left, right in pairs:
            lhs, rhs = _parse(left), _parse(right)
            if lhs is not None and rhs is not None:
                self.equations.append(lhs - rhs)
                self.expressions.extend([lhs, rhs])
        normalized = _normalize(text)
        self.functions = {match["name"] for match in FUNCTION_APPLIED.finditer(normalized)}
        self.numbers = {float(match) for match in re.findall(r"\d+(?:\.\d+)?", normalized)}
        # A number with its sign as written: "-1" or "minus 1" is no 1, and "1" no -1.
        signed = [(bool(m.group(1)), float(m.group(2))) for m in _SIGNED.finditer(normalized)]
        self.negatives = {value for minus, value in signed if minus}
        self.positives = {value for minus, value in signed if not minus}
        # "\infty" the keypad types, and infinity after a unicode minus, read as meant.
        self.infinities = {bool(m.group(1)) for m in _SIGNED_INFINITY.finditer(normalized.lower())}

    @staticmethod
    def _extracted_pairs(text: str) -> list[tuple[str, str]]:
        from app.modules.math.solve.declines import sympy_decline

        with sympy_decline():
            from app.modules.math.solve.extract_eq import try_extract_equations_from_text

            return try_extract_equations_from_text(text)[:_MAX_CANDIDATES]
        return []

    def _add_expression(self, text: str) -> None:
        parsed = _parse(text)
        if parsed is not None and len(self.expressions) < _MAX_CANDIDATES * 2:
            self.expressions.append(parsed)

    @property
    def empty(self) -> bool:
        return not (self.expressions or self.equations or self.inequalities or self.has_tuple)


def _zero(expr: Any) -> bool:
    from sympy import simplify

    from app.modules.math.solve.declines import sympy_decline

    with sympy_decline():
        return bool(simplify(expr) == 0)
    return False


def _ratio(a: Any, b: Any) -> Any | None:
    """``a / b`` when it is a nonzero constant, else None."""
    from sympy import simplify

    from app.modules.math.solve.declines import sympy_decline

    with sympy_decline() as declined:
        if _zero(b):
            return None
        ratio = simplify(a / b)
    if declined:
        return None
    if ratio.free_symbols or not ratio.is_number or _zero(ratio):
        return None
    return ratio


def _same_expression(expr: Any, candidates: Iterable[Any]) -> bool:
    return any(_zero(expr - candidate) for candidate in candidates)


def _same_equation(difference: Any, user: _UserMath) -> bool:
    return any(_ratio(difference, candidate) is not None for candidate in user.equations)


def _same_inequality(difference: Any, comparator: str, user: _UserMath) -> bool:
    flip = {"<": ">", ">": "<", "<=": ">=", ">=": "<="}
    for candidate, op in user.inequalities:
        ratio = _ratio(difference, candidate)
        if ratio is None:
            continue
        if (ratio > 0 and op == comparator) or (ratio < 0 and op == flip[comparator]):
            return True
    return False


def _number_written(value: Any, user: _UserMath) -> bool:
    """``value`` is written in the user's text with its sign: a bound read as -1 from
    "between 1 and 2" certified 3 for 7/3, and -∞ for "0 and infinity" a sum that diverges."""
    text = str(value).strip().lower()
    if not text:
        return True
    negative = text.startswith("-")
    if text.lstrip("+-") in {"oo", "inf", "infinity"}:
        return any(sign == negative for sign in user.infinities)
    if text in {"pi", "e"}:
        return text in user.lower or "π" in user.text
    try:
        number = float(text)
    except ValueError:
        parsed = _parse(text)
        return parsed is not None and _same_expression(parsed, user.expressions)
    if number == 0:
        return True
    return abs(number) in (user.negatives if number < 0 else user.positives)


def _expression_arg(args: dict[str, Any], key: str, user: _UserMath) -> bool:
    parsed = _parse(str(args.get(key) or ""))
    return parsed is not None and _same_expression(parsed, user.expressions)


def _graph_arg(args: dict[str, Any], key: str, user: _UserMath) -> bool:
    """A graph of the user's formula. A constant is graphed only as a level line the user
    writes ("y = 3"): the 3 of "x = 3" (a vertical line) or of "from -3 to 3" is none."""
    parsed = _parse(str(args.get(key) or ""))
    if parsed is None or not _same_expression(parsed, user.expressions):
        return False
    return bool(parsed.free_symbols) or _same_expression(parsed, user.levels)


def _applies_a_function(args: dict[str, Any], user: _UserMath) -> bool:
    """A formula of the call applies a function the user defines, which SymPy reads as a
    product: lim (f(3 + h) - f(3))/h was a checked "f" for f(x) = x^2 - x + 3 (2026-11-14)."""
    sides = [args.get(key) for key in _FORMULA_ARGS]
    sides += [side for pair in args.get("equations") or [] for side in pair]
    parsed = [_parse(str(side)) for side in sides if side]
    return any({str(s) for s in p.free_symbols} & user.functions for p in parsed if p is not None)


def _answers_an_area(args: dict[str, Any], user: _UserMath) -> bool:
    """A definite integral for a question that asks an area is its answer only when the
    integrand keeps one sign on the interval: "the area bounded by y = x² - 3x + 2 and the
    x-axis between x = 0 and x = 3" carried the signed ∫₀³ = 3/2 as checked under working
    that found the area, 11/6 (2026-11-16). An indefinite integral, or a question that asks
    no area, is not held to it."""
    from app.modules.math.calculus_applications import integral_is_an_area
    from app.modules.math.match.asked_quantities import quantity_mentions

    lower, upper = args.get("lower"), args.get("upper")
    if lower in (None, "") or upper in (None, ""):
        return True
    if "area" not in {name for name, _start, _end in quantity_mentions(user.text)}:
        return True
    variable = str(args.get("variable") or "x")
    expr = str(args.get("expr") or "")
    if not _integrates_the_gap(expr, str(lower), str(upper), user.text):
        return False
    return integral_is_an_area(expr, str(lower), str(upper), variable)


def _integrates_the_gap(expr: str, lower: str, upper: str, text: str) -> bool:
    """For an area question, the integrand is the gap between the region's curves (either
    way round; ``integral_is_an_area`` holds it to one sign) over the region's own bounds:
    ∫(x² + 1) for "the area between y = x² + 1 and y = x" is a step of the working, and so
    is one piece of a region split where its curves cross, or ∫₁² of "the area under
    y = x² from 0 to 2" (Gemini on #2481). The x-axis is the curve 0, so one curve alone
    is its own gap there. A region the area readers do not read whole gets no check, nor
    does a model that sums pieces: correctness over the tick."""
    from app.modules.math.match.scan import prepare
    from app.modules.math.tools.extractors.calculus_applications import area_question_region

    cleaned = prepare(text)
    region = area_question_region(cleaned) if cleaned else None
    if region is None:
        return False
    read = [_parse(part) for part in (*region, expr, lower, upper)]
    parsed = [part for part in read if part is not None]
    if len(parsed) != len(read):
        return False
    first, second, low, high, integrand, start, end = parsed
    gap = first - second
    if not (_zero(integrand - gap) or _zero(integrand + gap)):
        return False
    return _zero(start - low) and _zero(end - high)


def _matches(args: dict[str, Any], user: _UserMath) -> bool:
    action = str(args.get("action") or "solve").strip().lower()
    if action == "integrate":
        # The tool integrates over lower|start to upper|end (``sympy_tool.py``): the check reads
        # the bounds it integrates over, whichever name carries them (Gemini on #2481).
        args = {
            **args,
            "lower": args.get("lower") or args.get("start"),
            "upper": args.get("upper") or args.get("end"),
        }
    if user.functions and _applies_a_function(args, user):
        return False
    if action == "solve":
        lhs, rhs = _parse(str(args.get("lhs") or "")), _parse(str(args.get("rhs") or "0"))
        return lhs is not None and rhs is not None and _same_equation(lhs - rhs, user)
    if action == "system":
        equations = args.get("equations") or []
        if not equations:
            return False
        for pair in equations:
            if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                return False
            lhs, rhs = _parse(str(pair[0])), _parse(str(pair[1]))
            if lhs is None or rhs is None or not _same_equation(lhs - rhs, user):
                return False
        return True
    if action == "inequality":
        lhs, rhs = _parse(str(args.get("lhs") or "")), _parse(str(args.get("rhs") or "0"))
        comparator = str(args.get("comparator") or "")
        if lhs is None or rhs is None or comparator not in _COMPARATORS:
            return False
        return _same_inequality(lhs - rhs, comparator, user)
    if action in {"diff", "integrate", "simplify", "factor", "expand", "newton", "series", "limit"}:
        if not _expression_arg(args, "expr", user):
            return False
        if action == "diff":
            # An order the user named, the first when none: a first derivative for "the 2nd
            # derivative" answers another question, and "the nth" is no order at all.
            order = int(args.get("order") or 1)
            return order in (derivative_orders(fold_superscript_runs(user.text)) or (1,))
        settings = {
            "integrate": ("lower", "upper"),
            "limit": ("point",),
            "series": ("start", "end"),
        }.get(action, ())
        written = all(
            args.get(key) in (None, "") or _number_written(args.get(key), user) for key in settings
        )
        return written and (action != "integrate" or _answers_an_area(args, user))
    if action == "graph":
        if not _graph_arg(args, "expr", user):
            return False
        return not args.get("expr2") or _graph_arg(args, "expr2", user)
    if action in {"rectangle", "square", "circle"}:
        keys = [key for key in ("width", "height", "side", "radius") if args.get(key) is not None]
        # A circle card answers a circle, never a sphere's equation (round 3, c079).
        named = action != "circle" or names_shape([user.lower], "circle")
        # It asks nothing else, of no other shape (``match/shape_words``).
        whole = shape_call_answers(action, user.text)
        return (
            named and whole and bool(keys) and all(_number_written(args[key], user) for key in keys)
        )
    # dsolve, or the free-text fallback: the text must be the user's own words.
    text = str(args.get("text") or args.get("expr") or "")
    compact = re.sub(r"\s+", "", text.lower())
    return bool(compact) and compact in re.sub(r"\s+", "", user.lower)


def holds_no_formula(text: str) -> bool:
    """``text`` has no formula this check could match a call against."""
    return _UserMath(text).empty


def single_graph_inequality(text: str) -> str | None:
    """The sole written comparison in a graph request, without evaluating either side.

    Leaving the original operations intact matters for domain restrictions. Only
    prose may surround the relation. A second formula or an unsupported operator
    must not be silently stripped by the more permissive tool-call matcher.
    """
    if len(text) > _MAX_TEXT:
        return None
    plain = _normalize(text)
    if not any(op in plain for op in "<>") or re.search(r"[^a-zA-Z0-9\s.,?:'()+*/^=<>-]", plain):
        return None
    formulas = [s for s in _math_runs(plain) if len(s) > 1 or s.isdigit()]
    if len(formulas) != 1:
        return None
    # Unknown identifiers end a run. Reject a cut inside a product such as
    # "2xy", where the scanner sees "xy" as a word, not two factors.
    before, _, after = plain.partition(formulas[0])
    if before[-1:].isalnum() or after[:1].isalnum() or not _only_presents(before, after):
        return None
    run = formulas[0].removesuffix(".").strip()
    pieces = _split_relation(run)
    if any(op not in _COMPARATORS for _, op, _ in pieces):
        return None
    # "1 < x <= 3" is one condition on one unknown, an interval. Two half-planes are not.
    interval = len(pieces) == 2 and len(set(re.findall(r"[a-zA-Z]+", run))) == 1
    return run if len(pieces) == 1 or interval else None


def written_relations(text: str) -> list[tuple[Any, str, Any]]:
    """The relations ``text`` writes, each side parsed whole: "y = 2x + 1" is (y, "=",
    2x + 1), and "-3 < n <= 2" is two. A side is never a piece of a longer formula."""
    found: list[tuple[Any, str, Any]] = []
    for run in _runs(text):
        for left, op, right in _split_relation(run):
            lhs, rhs = _parse(left), _parse(right)
            if lhs is not None and rhs is not None:
                found.append((lhs, op, rhs))
    return found


def written_expressions(text: str) -> list[Any]:
    """The formulas ``text`` writes outside any relation ("graph x^2 - 4"), each whole."""
    found = [_parse(run) for run in _runs(text) if not _split_relation(run)]
    # A lone letter ("for x", "point A") is a name, not a formula.
    return [expr for expr in found if expr is not None and expr.free_symbols and not expr.is_Symbol]


def written_values(text: str) -> list[float]:
    """Each real value a side of a relation or in a list, line by line: "f(2) = √5", "(e, 1)"."""
    found: list[float] = []
    for run in [run for line in text.splitlines() for run in _runs(line)][:_MAX_VALUE_RUNS]:
        for piece in [side for a, _op, b in _split_relation(run) for side in (a, b)] or [run]:
            inner = piece.strip(" .,;:")
            inner = inner[1:-1] if inner[:1] + inner[-1:] in {"()", "[]"} else inner
            values = [_parse(part) for part in inner.split(",")]
            found += [float(v) for v in values if v is not None and v.is_number and v.is_real]
    return found


def parse_formula(text: str) -> Any | None:
    """``text`` as one SymPy expression, or None."""
    return _parse(text)


def parse_latex_formula(text: str, *, evaluate: bool = True) -> Any | None:
    """``text``, typed LaTeX, as one SymPy expression, or None; ``evaluate=False`` keeps it
    as written."""
    return _parse(_latex_as_typed(text), evaluate=evaluate)


def same_value(a: Any, b: Any) -> bool:
    """``a`` and ``b`` are the same expression (their difference simplifies to 0)."""
    return _zero(a - b)


def same_inequalities(read: str, text: str) -> bool:
    """``read`` writes the inequalities ``text`` writes, every one and no other: "x > -3"
    is not "2x > -3", and "x <= 3" is not "-2 < x <= 3"."""
    mine, theirs = _UserMath(read), _UserMath(text)
    if not mine.inequalities or not theirs.inequalities:
        return False
    return all(_same_inequality(d, op, theirs) for d, op in mine.inequalities) and all(
        _same_inequality(d, op, mine) for d, op in theirs.inequalities
    )


def _runs(text: str) -> list[str]:
    runs = _math_runs(text)
    if "\\" in text:
        runs += [run for run in _math_runs(_latex_as_typed(text)) if run not in runs]
    return runs[:_MAX_CANDIDATES]


def tool_call_matches_user_text(raw_args: str | dict[str, Any], user_texts: list[str]) -> bool:
    """True when the sympy call works on a problem from the user's own messages."""
    return matched_user_text(raw_args, user_texts) is not None


def matched_user_text(raw_args: str | dict[str, Any], user_texts: list[str]) -> str | None:
    """The user's message the sympy call works on, or None when it works on none.

    ``user_texts`` is newest first. The newest message that has any formula in
    it is the reference, so "now graph it" reads the question before it.
    """
    try:
        args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
    except (TypeError, ValueError):
        return None
    if not isinstance(args, dict):
        return None
    try:
        for text in user_texts:
            if not text or not text.strip():
                continue
            user = _UserMath(text)
            if user.empty:
                continue
            return text if _matches(args, user) else None
    except Exception:
        logger.info("tool-call match check failed", exc_info=True)
    return None
