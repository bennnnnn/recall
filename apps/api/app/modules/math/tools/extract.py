"""Ordered MathIntent extraction behind the stable public seam."""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence

from app.core.readings import reading
from app.modules.math.function_calls import functions_dropped
from app.modules.math.function_names import MATH_FUNCTION_NAMES, variable_letters
from app.modules.math.match.literal_plot import literal_plot_point
from app.modules.math.request_consumption import request_consumption_complete
from app.modules.math.root_aggregate_request import root_aggregate_request
from app.modules.math.schemas import MathIntent, declined_reading, is_declined
from app.modules.math.tools.expr_rewrite import math_expr_or_none
from app.modules.math.tools.extractors.algebra import (
    ALGEBRA_EXTRACTORS,
    PRE_DISCRETE_ALGEBRA_EXTRACTORS,
    oversized_system,
)
from app.modules.math.tools.extractors.approximation import extract_approximation_intent
from app.modules.math.tools.extractors.calculus import CALCULUS_EXTRACTORS
from app.modules.math.tools.extractors.calculus_applications import CALCULUS_APPLICATION_EXTRACTORS
from app.modules.math.tools.extractors.discrete_statistics import DISCRETE_STATISTICS_EXTRACTORS
from app.modules.math.tools.extractors.functions import (
    FUNCTION_EXTRACTORS,
    function_analysis_constraint_would_be_dropped,
)
from app.modules.math.tools.extractors.geometry_graph import (
    GEOMETRY_GRAPH_EXTRACTORS,
    SOLID_EXTRACTOR,
)
from app.modules.math.tools.extractors.geometry_request import finish_geometry_intent
from app.modules.math.tools.extractors.readings import read
from app.modules.math.tools.function_def import (
    has_assignment_evaluation_request,
    peel_function_definition,
)
from app.modules.math.tools.keyboard_notation import (
    keyboard_bounds_read_first,
    keyboard_math_to_plain,
    stacked_in_a_line,
)
from app.modules.math.tools.request_text import CLOSING_BANG, _split_response_instruction_sentence
from app.modules.math.tools.school import SCHOOL_EXTRACTORS
from app.modules.math.tools.school.trig_said import TRIG_NAME
from app.services.solving import SolveServiceError
from app.services.text.glyphs import fold_primes

_INTENT_EXTRACTORS: Sequence[Callable[[str], MathIntent | None]] = (
    # First: a named numerical method decides the whole reading. "The trapezoidal rule with
    # n = 4 … the integral of x^2 from 0 to 2" read as the integral was a checked 8/3 for
    # T_4 = 2.75; the method is read whole here, or declined.
    extract_approximation_intent,
    SOLID_EXTRACTOR,
    # Ahead of the school and algebra extractors. "area between y=x and y=x^2
    # from 0 to 1" reads as two simultaneous equations to the algebra side,
    # which is how it once answered with the curves' intersection points.
    *CALCULUS_APPLICATION_EXTRACTORS,
    *SCHOOL_EXTRACTORS,
    *GEOMETRY_GRAPH_EXTRACTORS,
    *FUNCTION_EXTRACTORS,
    *CALCULUS_EXTRACTORS,
    *PRE_DISCRETE_ALGEBRA_EXTRACTORS,
    *DISCRETE_STATISTICS_EXTRACTORS,
    *ALGEBRA_EXTRACTORS,
)

_MAKE_SUBJECT_RE = re.compile(
    r"\bmake\s+([a-zA-Z])\s+the\s+subject\s+of\s+(?:the\s+formula\s+)?(\S.*=.*?)[.?!]?$",
    re.IGNORECASE,
)
_ROOTS_RE = re.compile(r"\b(?:find(?:\s+the)?\s+)?(?:roots|zeros)\s+of\s+(.+)", re.IGNORECASE)
# A trig function with its argument, in brackets or bare: "sin(x)", "tan x", "cos²θ", "\sin x".
# Bare, "tan x = 3 solve it between 0 and 360 pls" kept its interval out of the guard below and
# got a checked general solution in radians under working on [0°, 360°] (live, 2026-12-03).
_TRIG_FUNCTION_RE = re.compile(
    TRIG_NAME + r"\s*(?:\^\s*(?:\{\d+\}|\d+)|[²³])?\s*"
    r"(?:\(|\{|[A-Za-z\u0370-\u03ff\d\\])",
    re.IGNORECASE,
)
_RESTRICTED_TRIG_DOMAIN_RE = re.compile(
    r"[<>\u2264\u2265\u2208\u2102\u2124\u2115\u211a\[\]]"
    # The keyboard's ``$0 \le x \le 2\pi$`` bounds x as much as ``0 <= x``.
    r"|\\(?:le|ge|lt|gt|leq|geq|leqslant|geqslant)(?![A-Za-z])"
    r"|\\in\b|\\mathbb\s*\{[CZNQ]\}"
    r"|\b(?:complex|imaginary|integers?|naturals?|rationals?|irrationals?|"
    r"positive|negative|nonnegative|nonpositive|degrees?)\b"
    r"|\bin\s*(?:\(|[CZNQ]\b)",
    re.IGNORECASE,
)
_INTERVAL_BOUND = (
    r"[-+]?\s*(?:\d+(?:\.\d+)?|\.\d+|pi|π|\\pi|oo|infinity|∞)"
    r"(?:\s*[*/]\s*(?:\d+(?:\.\d+)?|pi|π|\\pi))*"
)
_TRIG_INTERVAL_RE = re.compile(
    rf"\bfrom\s+{_INTERVAL_BOUND}\s+to\s+{_INTERVAL_BOUND}"
    rf"|\bbetween\s+{_INTERVAL_BOUND}\s+and\s+{_INTERVAL_BOUND}"
    r"|\bwithin\s+(?:the\s+)?interval\b",
    re.IGNORECASE,
)


def trig_domain_would_be_dropped(expression: str, text: str) -> bool:
    """The trig solver owns all real values, not an interval or another domain.

    Equation extraction peels surrounding prose. Do not silently drop a
    user-specified domain and certify an all-real answer in its place.
    Explicit real-domain wording remains supported.
    """
    from app.modules.math.tools.school.trig_said import says_more_than

    return bool(
        _TRIG_FUNCTION_RE.search(expression)
        and (
            _RESTRICTED_TRIG_DOMAIN_RE.search(text)
            or _TRIG_INTERVAL_RE.search(text)
            # Anything else said beside the equation, for the reading and the model's own
            # sympy call alike: "tan x = 3 for acute x" got a checked general solution
            # through the tool loop (review of #2784).
            or says_more_than(text, ())
        )
    )


# An area, arc length or volume over a region is a calculus application, and
# the curves in it are the *input*. No extractor here solves one, so the whole
# shape is refused at the funnel rather than left for whichever extractor
# recognises half of it.
#
# Measured before this guard: "area between y=x and y=x^2 from 0 to 1" was
# claimed by the simultaneous-system extractor and answered
# `x = 0, y = 0; x = 1, y = 1` - where the curves *cross*, not the area
# between them, which is 1/6. Guarding only that extractor moved the bug
# rather than fixing it: the question then fell through to the single-equation
# extractor, which answered `y = 0`.
#
# A verified block tells the model not to recompute, so a confident answer to
# a question nobody asked is worse than no block at all.
# #1344 refused every area/arc-length/volume-over-a-region question outright,
# after "area between y=x and y=x^2 from 0 to 1" was answered with the curves'
# *intersection points*. Three of those shapes are solved now, so the guard
# moved from *before* the extractors to *after* them: whatever the calculus
# application extractors claim is let through, and whatever they decline is
# still refused.
#
# It has to stay this broad. Narrowing it to the unimplemented wordings
# reopened the original bug immediately: "area between y=x and y=x^2" with no
# stated interval is declined by the application extractor, fell through to the
# algebra side, and answered `x = 0, y = 0; x = 1, y = 1` all over again.
_REGION_QUESTION_RE = re.compile(
    r"\b(?:area|arc\s+length|volume)\b[^.?!]{0,80}?"
    r"\b(?:between|under|bounded\s+by|enclosed\s+by|of\s+revolution|revolved|rotated)\b",
    re.IGNORECASE,
)

_SOLVED_REGION_OPS = {
    "area_between_curves",
    "arc_length",
    "volume_revolution_x",
    "volume_revolution_y",
}


# ``f(x)``, ``g(t)``: a single-letter function of a single-letter variable.
_FUNCTION_NOTATION = re.compile(r"(?<![A-Za-z\\])[a-zA-Z]\s*\(\s*[a-zA-Z]\s*\)")
# Prose before an equation that ends inside a function call: the equation's left side was
# cut out of ``log_(2)(x+1)`` or ``log _2(x+1)``, so its "equation" is 2(x+1) = 3.
_CUT_FROM_A_CALL = re.compile(
    r"(?:[_^]|\b(?:log|ln|lg|sin|cos|tan|sec|csc|cot|sqrt|exp))\s*$", re.IGNORECASE
)


def _numeric_statement(text: str, intent: MathIntent) -> bool:
    """``15% of 80 = 12?`` or ``sqrt(16) = 4?`` is a claim to check, not an equation.

    Neither side has an unknown, so solving it can only answer "no solution"
    or "all real numbers", which is wrong or meaningless to a student. A
    typed ``solve 0 = 1`` still reads as the contradiction it is.
    """
    if intent.kind not in {"equation", "inequality"} or intent.system_equations:
        return False
    sides = f"{intent.lower or ''} {intent.lhs or ''} {intent.rhs or ''}"
    if variable_letters(sides.replace("Abs(", "(")) - {"e"}:  # Euler's number, never the unknown
        return False
    return re.search(r"\bsolve\b", text, re.IGNORECASE) is None


_WRITTEN_MATHS = re.compile(r"\$([^$]+)\$")
_HAS_OPERATOR = re.compile(r"\\(?:int|sum|prod|lim)(?![a-z])|\\frac\{d\}")
# ``Work out 3 + $…$ please``: a sign between a number and the formula, outside its marks.
_JOINED = r"(?:[-+*/\u00d7\u00f7]|times|plus|minus)"
_TYPED_BESIDE = re.compile(
    rf"[\d)$]\s?{_JOINED}\s?\$|\$\s?{_JOINED}\s?[\d($]|\b(?:times|plus|minus)\s?\$"
    r"|\b(?:twice|double|triple|half(?:\s+of)?|(?:more|less)\s+than)\s?\$"
    r"|\$\s?(?:squared|cubed|doubled|halved|divided\s+by)\b",
    re.IGNORECASE,
)
_OPERATOR_SIGNS = {ord("\u222b"): r"\int", ord("\u2211"): r"\sum", ord("\u220f"): r"\prod"}
_MATHS_MARKS = re.compile(r"\$|\\[()\[\]]")
# "Find", "What is the value of": the plain request a message opens with, after a "(a)" or "2.".
_PLAIN_ASK = re.compile(
    r"\s*+(?:[\u2022>]\s*+)?(?:\(?(?:\d{1,3}|[a-z])[.)]\s*+|#\d{1,3}\s++|q(?:uestion)?\s*+\d{1,2}[a-z]?[.):]?\s*+)?(?:please\s++)?(?:(?:find|evaluate|compute|calculate|simplify|solve|work\s++out"
    r"|what\s++is|what's)\b\s*+)?(?:the\s++(?:exact\s++)?(?:value|limit|integral|sum|derivative)\b"
    r"\s*+(?:of\b\s*+)?)?(?::\s*+)?",
    re.IGNORECASE,
)
_WORD = re.compile(r"(?<![A-Za-z\\])[A-Za-z]{2,}+")


def _bare_formula(text: str) -> list[str]:
    """The LaTeX of a message with no dollar signs, or none where words stay in it: the
    letters of ``Find \\lim_{x\\to 1}x`` were multiplied into ``F i n d``."""
    if "\\" not in text:
        return []
    opening = _PLAIN_ASK.match(text)
    formula = text[opening.end() if opening else 0 :].rstrip(" \n.?!=")
    words = {word.lower() for word in _WORD.findall(formula)}
    prose = {
        word for word in words - MATH_FUNCTION_NAMES - {"pi"} if not re.fullmatch("d[a-z]", word)
    }
    return [] if prose else [formula]


# ``$(2^{3})!$``, ``$\\sin(30)!$``, ``$3!!$``: a factorial of a value, or two of them.
_FACTORIAL = re.compile(r"(?:[\d)}\]]|(?<![A-Za-z])[A-Za-z])[ \t]*!(?!=)")
# ``mean(2,4!)``, ``\\(5!\\)``: more of the maths follows it, so it ends no sentence.
_INNER_FACTORIAL = re.compile(r"\d[ \t]*![ \t]*[,)\]}\\]")
_LAST_FACTORIAL = re.compile(r"\d[ \t]*!\s*[?.]?\s*$")
# 5!! is 15, or (5!)!; "chosen from 5!!" is said with feeling.
_TWO_FACTORIALS = re.compile(
    r"(?:^|[$=:]|\b(?:is|of|find|evaluate|compute|calculate|simplify))\s*\d+[ \t]*!!", re.I
)
_VALUE_FACTORIAL = re.compile(r"(?:[)}\]|]|\\r(?:floor|ceil|vert)|!)\s*!")


_SAID_FACTORIAL = re.compile(r"\d\s+factorial\b|\bfactorial\s+of\s+\d", re.IGNORECASE)


def _factorial_dropped(text: str, intent: MathIntent) -> bool:
    """A formula's ``!`` on a whole value, left out of the reading: ``$(2^{3})!$`` was 8."""
    read = f"{intent.expr or ''}{intent.lhs or ''}{intent.rhs or ''}"
    if kept := read.count("!") + read.count("factorial("):
        return len(_FACTORIAL.findall(text)) > kept  # ``10!/8!`` was read without its last one
    if intent.kind != "combinatorics" and _SAID_FACTORIAL.search(text):
        return True  # "50% of 5 factorial" was 2.5
    if intent.kind == "combinatorics":
        from app.modules.math.calculator.call_company import without_quoted_formula

        text = without_quoted_formula(text)
        if _TWO_FACTORIALS.search(text):
            return True
    # ``2^3!`` is 64; in words a closing ! is the sentence's.
    if intent.kind == "arithmetic" and not _WORD.search(text) and _LAST_FACTORIAL.search(text):
        return True
    formulas = _WRITTEN_MATHS.findall(text)
    if any(map(_VALUE_FACTORIAL.search, formulas)):
        return True
    if intent.kind != "combinatorics" and (
        _INNER_FACTORIAL.search(text) or any(map(_FACTORIAL.search, formulas))
    ):
        return True  # "the totient of $5!$" was the totient of 5
    asked_in_words = _WORD.search(text) is not None
    return any(
        _bracket_of_maths(
            text,
            closed.start(),
            said=asked_in_words and CLOSING_BANG.match(text, closed.end()) is not None,
        )
        for closed in _BRACKET_FACTORIAL.finditer(text)
    )


_BRACKET_FACTORIAL = re.compile(r"\)[ \t]*!")
_WORKED_OUT = re.compile(r"[\d)]\s*[-+*/^\u00d7\u00f7]")
_LONGEST_BRACKET = 200


def _bracket_of_maths(text: str, at: int, *, said: bool) -> bool:
    """The bracket closed at ``at`` holds a sum, not words: ``(sin(90°)+2)!`` was 3, and
    "Solve x + 2 = 5 (question 3)!" is said with feeling. Where the ``!`` ends what was
    ``said``, only a sum of numbers has a factorial: (2+3)!, not f(3)!, (x+2)(x+3)! or /(2)!"""
    depth = 0
    for index in range(at, max(-1, at - _LONGEST_BRACKET), -1):
        depth += (text[index] == ")") - (text[index] == "(")
        if depth == 0:
            inside = text[index + 1 : at]
            words = {word.lower() for word in _WORD.findall(inside)} - MATH_FUNCTION_NAMES - {"pi"}
            if words or "," in inside:  # a point or a list has no factorial
                return False
            if said and (text[index - 1 : index].isalpha() or _LONE_LETTER.search(inside)):
                return False
            if said and not _WORKED_OUT.search(inside):
                return False
            return any(character.isdigit() for character in inside)
    return False


# ``3x = 1 mod 7`` asks for x, not for 1 mod 7; ``x = 17 mod 5`` asks for the remainder.
_CONGRUENCE = re.compile(
    r"(?:\d[ \t]*[a-z]|[a-z][ \t]*(?:[-+][ \t]*\d+|\^\{?\d+\}?|[\u00b2\u00b3]))"
    r"[ \t]*(?:=|\u2261|\\equiv)"
)


def _more_than_the_remainder(text: str, intent: MathIntent) -> bool:
    """``$5(1\\bmod 3)$`` was answered 1: a formula that comes to another number than its mod."""
    if intent.numtheory_op != "mod" or intent.numtheory_a is None or not intent.numtheory_b:
        return False
    if _CONGRUENCE.search(text):
        return True
    from app.modules.math.calculator.reader import read_expression

    power = intent.numtheory_exponent
    remainder = pow(intent.numtheory_a, 1 if power is None else power, abs(intent.numtheory_b))
    for formula in _WRITTEN_MATHS.findall(text):
        if r"\bmod" not in formula:
            continue
        try:
            value = read_expression(formula).value
        except SolveServiceError:
            return False
        return bool(value.is_number and value != remainder)
    return False


def _more_than_the_operator(text: str, intent: MathIntent) -> bool:
    """``intent`` is one integral, sum, limit or derivative of a formula with more beside it:
    ``$3+\\int_{0}^{1}x\\,dx$`` was answered ½, the integral's own value. The same of a
    counting or list call: ``$mean(1,3)+5$`` was answered 3."""
    if intent.kind in ("combinatorics", "number_theory", "statistics"):
        from app.modules.math.calculator.call_company import call_has_company

        return call_has_company(text) or _more_than_the_remainder(text, intent)
    if intent.kind not in ("calculus", "series", "limit"):
        return False
    from app.modules.math.calculator.company import operator_has_company

    # The message is one formula (``2\\lim_{x\\to 0}…``, ``3 + $\\int…$`` with the 3 typed outside
    # the marks), or has its formulas among words.
    text = text.translate(_OPERATOR_SIGNS)
    whole = _bare_formula(_MATHS_MARKS.sub(" ", text))
    if not whole or re.search(r"(?<!\\)[,;]|\n", whole[0]):
        whole = _WRITTEN_MATHS.findall(text)
        if any(map(_HAS_OPERATOR.search, whole)) and _TYPED_BESIDE.search(text):
            return True
    return any(map(operator_has_company, whole))


@reading(declined=None)
def extract_math_intent(text: str) -> MathIntent | None:
    intent = _extract_math_intent_any(text)
    if is_declined(intent):
        # Recognised and declined: the turn's reading, which nothing else replaces.
        return intent
    if intent is None or (intent.kind == "graph" and not intent.expr):
        intent = _heard_math_intent(text) or intent
    if intent is None:
        intent = _lone_equation_intent(text)
    if intent is None or _numeric_statement(text, intent):
        return None
    if _stacked_row_lost(text, intent):
        return declined_reading("operator_with_company")
    if functions_dropped(text, intent):
        # Each path reads part of the message (a caption's equation, the heard words);
        # none may answer it without a function the message applies.
        return None
    if _factorial_dropped(text, intent) or _more_than_the_operator(text, intent):
        return declined_reading("operator_with_company")
    if intent.kind == "complex":
        return _letter_i_reading(text, intent)
    if intent.kind == "limit" and intent.limit_direction == "+-":
        from app.modules.math.match.calculus import limit_side_in_words

        side = limit_side_in_words(text)
        if side is None:
            return declined_reading("limit_sides")
        intent.limit_direction = side  # "Find the left-hand limit: $\\lim_{x\\to 0}…$"
    if intent.kind == "point":
        intent.plot_point = literal_plot_point(text)
    return intent


def _stacked_row_lost(text: str, intent: MathIntent) -> bool:
    """Equations stacked on the keypad and not read row for row: ``x+1=2`` over ``2x=6`` was
    answered x = 1, a row left empty dropped the rest, and two systems were solved as one."""
    stacked = text.partition(r"\begin{cases}")[2].partition(r"\end{cases}")[0]
    if not stacked or "&" in stacked or intent.kind == "graph":  # ``&``: a function in pieces
        return False
    rows = text.count(r"\\") + 1
    read = len(intent.system_equations or ()) if intent.kind == "system" else 0
    return text.count(r"\begin{cases}") > 1 or read != rows


def _letter_i_reading(text: str, intent: MathIntent) -> MathIntent | None:
    """A complex reading checked against the whole message. A reader may see one sentence
    of it: "Let i be the interest rate. Simplify 1000(1+i)^2 - 1000" made -1000 + 2000i.
    Where the message says i is a rate, an index or a vector, i is a letter."""
    from app.modules.math.tools.school.complex import imaginary_unit_meant, lone_i

    expression = intent.expr or ""
    if not lone_i(expression) or imaginary_unit_meant(text, expression):
        return intent
    if intent.school_op not in {"eval", "expand"}:
        return None
    reread = MathIntent(
        kind="calculus",
        expr=expression,
        operation="expand" if intent.school_op == "expand" else "simplify",
        variable="i",
    )
    reread._request_text = intent._request_text
    return reread


# An equation written as one run: "2x+3=12", "2x + 3 = 12" (single spaces about its signs).
# From where its run opens (quadratic from each of a long run, the regex scan of 2026-12-14).
_EQUATION_RUN = re.compile(r"(?<![\w^.()])[\w^.()]+(?: ?[-+*/^=] ?[\w^.()]+)+")
_SIGN = re.compile(r"[-+*/^]")
_LETTER = re.compile(r"[A-Za-z]")
_WORDS_AROUND = 10
# Its words and their separators read once, whole: a separator may be a blank, which the
# trailing blanks split every way (quadratic, the regex scan of 2026-12-14).
_PLAIN_WORDS = re.compile(r"[^\W\d_\s]*(?:[\s,.!?¿¡'\u2019][^\W\d_]*)*+\s*", re.UNICODE)
_FOLLOW_UP_CHARS = 200
_LONE_LETTER = re.compile(r"(?<![A-Za-z])[A-Za-z](?![A-Za-z])")
_ASKED_OPERATION = re.compile(
    r"\b(?:solve|find|calculate|compute|evaluate|simplify|factor|expand|graph|plot|prove|"
    r"show|check|verify|resolve|resuelve|résous|resolva|реши|çöz|हल)\w*",
    re.IGNORECASE,
)


def _lone_equation_intent(text: str) -> MathIntent | None:
    """The one equation a message holds among a few words with no number of their own ("what
    about if it was 2x+3=12", "now try 3x-2=10", "x/4+1=3 instead"), read as that equation
    alone: a follow-up's new equation was read as no maths, and its answer came unchecked in
    another layout (QA chat, 2026-12-12). Its words say nothing of its own operation ("what
    is 2x+3 when x=4" has a number around it, and is left to the readers)."""
    # A follow-up is short: a long text (a pasted sequence) is never read this way, and the
    # run is never tried over it (review of #3039).
    if len(text) > _FOLLOW_UP_CHARS:
        return None
    runs = [run for run in _EQUATION_RUN.finditer(text) if run.group().count("=") == 1]
    if len(runs) != 1:
        return None
    equation = runs[0].group()
    # An unknown and an operation of its own: "x=4" is an answer, not a problem. One unknown
    # and a number: "v=d/t" or "m=(y2-y1)/(x2-x1)" is a formula quoted, nothing to solve.
    if not _LETTER.search(equation) or not _SIGN.search(equation.replace("=", " ")):
        return None
    letters = {letter.lower() for letter in re.findall(r"[A-Za-z]", equation)}
    if len(letters) != 1 or not re.search(r"\d", equation):
        return None
    around = f"{text[: runs[0].start()]} {text[runs[0].end() :]}"
    # Only words and a stop around it: any other sign ("√x+1=3", an en dash, "±x", "12%")
    # belongs to the equation, which the run would have read without it (review of #3039).
    if not _PLAIN_WORDS.fullmatch(around) or len(around.split()) > _WORDS_AROUND:
        return None
    # Words that ask an operation were the readers' to read, and one that returned nothing
    # did so on purpose ("Solve x^2 = 9 positive", "Solve in N: x^2 = 4"); words naming the
    # unknown restrict it ("for whole x", "with x natural"). Either is no follow-up's
    # filler, so the equation is not read alone.
    if _ASKED_OPERATION.search(around):
        return None
    unknowns = {letter.lower() for letter in _LONE_LETTER.findall(equation)}
    if any(word.lower() in unknowns for word in _LONE_LETTER.findall(around)):
        return None
    intent = _extract_math_intent_any(equation)
    if intent is None or is_declined(intent) or intent.kind != "equation":
        return None
    # The whole message held to the readers' own restriction check: "x^2 = 4 in N", "x^2 = 9
    # positive", "smallest solution" are no plain solve (review of #3039, high); and one
    # answer only, a linear equation, so no domain left unsaid picks among roots.
    from app.modules.math.request_consumption import request_consumption_complete

    if not _linear(intent) or not request_consumption_complete(text, intent):
        return None
    return intent


def _linear(intent: MathIntent) -> bool:
    """The equation, as SymPy reads it, is of the first degree in its unknown: a power or a
    product in brackets ("(x-2)^2=9", "(x+1)(x-1)=8") is no linear equation (review of
    #3039)."""
    import sympy
    from sympy.polys.polyerrors import PolynomialError

    from app.modules.math.solve.parse import parse_expression

    unknown = intent.variable or "x"
    try:
        difference = parse_expression(f"({intent.lhs})-({intent.rhs})", [unknown])
        return bool(sympy.Poly(sympy.expand(difference), sympy.Symbol(unknown)).degree() == 1)
    except (PolynomialError, sympy.SympifyError, TypeError, ValueError):
        # An expression SymPy does not read as a polynomial is no linear equation (a refused
        # one's SolveServiceError is a ValueError).
        return False


def _heard_math_intent(text: str) -> MathIntent | None:
    """The reading of maths said in words ("what is 3 squared", "graph y equals x
    squared", match/spoken.py), when the written text gave none (or a graph with no
    function). Kept only when it reads: "plus I'm over it" stays chat."""
    from app.modules.math.match.spoken import spoken_math_to_plain

    spoken = spoken_math_to_plain(text)
    if spoken == text:
        return None
    heard = _extract_math_intent_any(spoken)
    if heard is None or (heard.kind == "graph" and not heard.expr):
        return None
    if not request_consumption_complete(text, heard):
        # The words say more than the maths heard in them: "for negative x" is a domain,
        # not the minus sign "-x" it reads as aloud.
        return None
    heard._request_text = text.strip()
    return heard


def _extract_math_intent_any(text: str) -> MathIntent | None:
    # iOS smart punctuation turns derivative primes into curly apostrophes, and a book's
    # double prime is two. Normalize them before every extractor while retaining the
    # original request text for whole-request direct-reply checks.
    normalized = fold_primes(stacked_in_a_line(text))
    aggregates = root_aggregate_request(normalized)
    # Read on the raw text: prepare() collapses the newlines that separate
    # a student's lines of work.
    work = work_check_intent(normalized)
    if work is not None:
        work._request_text = text.strip()
        return work
    # A reader that recognised the line and declined it keeps that reading unless another
    # spelling of the line reads (the keyboard's ``\\cdot`` only reads plain); nothing
    # after these retries may answer it.
    declined: list[MathIntent] = []

    def tried(candidate: str) -> MathIntent | None:
        intent = _extract_math_intent(candidate)
        if (
            intent is None
            or not request_consumption_complete(candidate, intent)
            or (aggregates is not None and not request_consumption_complete(normalized, intent))
        ):
            return None
        intent._request_text = text.strip()
        if is_declined(intent):
            declined.append(intent)
            return None
        return intent

    # The scanner caption is English plus a confirmed line. Solving the whole
    # caption leaves "I read this as" unconsumed, so a bare equation never
    # verifies. The line after the prefix is the problem.
    from app.services.subject_scan import confirmed_scan_reading

    reading = confirmed_scan_reading(normalized)
    if reading and reading.strip() != normalized.strip() and (found := tried(reading)):
        return found
    # The math keyboard's LaTeX (``\int_{0}^{1}…\,dx``, ``\frac{d}{dx}``,
    # ``\binom``, ``30^{\circ}``) in the plain notation the extractors read.
    # A product's ``n=1`` bound reads as an equation, so it goes plain first.
    plain = keyboard_math_to_plain(normalized)
    readings = [normalized, plain]
    if aggregates is not None:
        readings.insert(0, aggregates.equation_request)
    if keyboard_bounds_read_first(normalized):
        readings.reverse()
    for candidate in dict.fromkeys(readings):
        if found := tried(candidate):
            return found
    # A second sentence can specify the teaching method or output format
    # without changing the mathematical input: ``cos(75°). Use an angle-sum
    # identity``. Give every extractor one shared retry at that sentence
    # boundary instead of teaching each subject a growing list of phrasings.
    presentation_free = _split_response_instruction_sentence(normalized).strip()
    if presentation_free and presentation_free != normalized.strip():
        if found := tried(presentation_free):
            return found
    # "Explain how to solve 2x+3<7" / "show steps for …": the teaching words
    # are response metadata. Some extractors find math inside prose; the
    # stricter ones (inequalities) need them gone. One retry, same grammar.
    from app.modules.math.tools.lesson import lesson_math_text

    stripped = lesson_math_text(normalized)
    if stripped and stripped != normalized.strip() and _bare_math_request(stripped):
        if found := tried(stripped):
            return found
    # Chat before the question: "ok cool. what is 2+2" (match/chatter.py). The
    # question alone has no chat left, so this retries once.
    from app.modules.math.match.chatter import question_after_chat

    question = question_after_chat(normalized)
    if question is not None:
        intent = _extract_math_intent_any(question)
        if intent is not None:
            intent._request_text = text.strip()
            return intent
    if declined:
        return declined[0]
    # A system longer than the solver allows must not fall through to the
    # first free-standing equation and certify that one clause.
    if oversized_system(normalized):
        return None
    recovered = _intent_from_free_standing_equation(normalized)
    # The whole message still holds what the equation alone does not carry: "solve x^2 -
    # 4 = 0 for negative x" was declined above and recovered here as the bare ±2.
    if recovered is not None and request_consumption_complete(normalized, recovered):
        recovered._request_text = text.strip()
        return recovered
    return None


def _intent_from_free_standing_equation(text: str) -> MathIntent | None:
    """Solve the one equation in a file excerpt or a one-sentence caption.

    The caption and a trailing "Show your work" are not part of the equation.
    A prefix that is itself a math ask (``solve``, ``area of the circle``)
    keeps the normal extractors.
    """
    from app.modules.math.match.scan import _without_attachment_markers, has_math_keyword
    from app.modules.math.solve.extract_eq import free_standing_equation

    marked = any(head in text for head in ("[File:", "[Image:", "[File attached:", "[File ("))
    found = free_standing_equation(_without_attachment_markers(text))
    if found is None:
        return None
    prefix, problem, suffix = found
    # ``Solve x^2=4 where x is positive`` must stay unverified. A file
    # excerpt may keep a trailing "Show your work". A caption with nothing
    # after the equation is the equation.
    if not marked and suffix.strip(" .!?"):
        return None
    if has_math_keyword(prefix.lower()) or _CUT_FROM_A_CALL.search(prefix):
        return None
    intent = _extract_math_intent(problem)
    if intent is not None and request_consumption_complete(problem, intent):
        return intent
    return None


def work_check_intent(text: str) -> MathIntent | None:
    """A check-my-work request with the student's lines, or a bare worked column."""
    from app.modules.math.response_intent import classify_math_response_intent
    from app.modules.math.tools.work_request import parse_work_request

    request = parse_work_request(text)
    if request is None:
        return None
    # A hint request the work grammar did not word-match is still a hint.
    hint_only = request.hint_only or not classify_math_response_intent(text).reveal_answer
    return MathIntent(
        kind="work_check",
        work_lines=list(request.lines),
        work_hint_only=hint_only,
        variable=request.variable,
        operation="solve",
    )


_SOLVE_VERB_RE = re.compile(
    r"^(?:solve|simplify|differentiate|integrate|factor|expand|evaluate)\s+"
    r"(?:the\s+(?:inequality|equation|system)\s+)?"
)
_PROSE_WORD_RE = re.compile(r"[a-z]{3,}")
_FUNCTION_WORDS = MATH_FUNCTION_NAMES


def _bare_math_request(text: str) -> bool:
    """Only math, or a math verb and math, is left: "why y=mx+b" is still prose."""
    body = _SOLVE_VERB_RE.sub("", text.lower().strip())
    return all(word in _FUNCTION_WORDS for word in _PROSE_WORD_RE.findall(body))


def _extract_math_intent(text: str) -> MathIntent | None:
    from app.modules.math import match as mtm

    cleaned = mtm.prepare(text)
    if not cleaned:
        return None
    from app.modules.math.tools.extractors.teaching import closed_teaching_declined

    if closed_teaching_declined(cleaned):
        return None
    if oversized_system(cleaned):
        return None
    # Function analysis currently verifies the maximal real domain only.
    # Refuse the whole extraction before inequality/algebra fallbacks can
    # verify just the trailing restriction and silently ignore the actual ask.
    if function_analysis_constraint_would_be_dropped(cleaned):
        return None
    subject = _MAKE_SUBJECT_RE.search(cleaned)
    if subject is not None:
        # "make r the subject of A = pi r^2" is "solve A = pi r^2 for r".
        cleaned = f"solve {subject.group(2).strip()} for {subject.group(1)}"
    roots_match = _ROOTS_RE.search(cleaned)
    if roots_match:
        # "zeros of f(x) = x^2 - 4x": the function's formula, not the equation f(x) = ….
        tail = math_expr_or_none(peel_function_definition(roots_match.group(1)))
        if tail is not None and "=" not in tail:
            cleaned = f"solve {tail} = 0"
    region_question = _REGION_QUESTION_RE.search(cleaned) is not None
    for extractor in _INTENT_EXTRACTORS:
        # The math gate may have read the line already: its reads are reused.
        intent = read(extractor, cleaned)
        if intent is not None:
            if (
                region_question
                and intent.school_op not in _SOLVED_REGION_OPS
                and intent.kind != "numerical_method"  # an area estimated by a rule
                and not is_declined(intent)
            ):
                # A region question the application extractors declined must
                # not be answered by whichever other extractor recognises half
                # of it. Declining means a given is missing, not that some
                # other reading is available.
                return None
            # Successful substitution arithmetic wins earlier. If that did
            # not parse, never certify just the given assignment(s) while
            # silently ignoring the requested evaluation.
            if intent.kind in {"equation", "system"} and has_assignment_evaluation_request(text):
                return None
            if intent.kind in {"equation", "system"} and _FUNCTION_NOTATION.search(cleaned):
                # ``f(x) = 2x + 3`` names a function. Solved as an equation it
                # reads ``f * x`` and answers for ``f`` or in terms of it.
                return None
            if intent.kind == "equation" and trig_domain_would_be_dropped(
                f"{intent.lhs or ''} {intent.rhs or ''}", text
            ):
                return None
            return finish_geometry_intent(intent, cleaned)
    return None
