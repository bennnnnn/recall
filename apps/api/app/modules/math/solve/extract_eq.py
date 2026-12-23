"""Pull equations/inequalities out of homework prose."""

from __future__ import annotations

import re
import unicodedata
from itertools import pairwise

from app.modules.math.match.letter_runs import peel_edge_english
from app.modules.math.schemas import EquationInput
from app.modules.math.solve.declines import sympy_decline
from app.modules.math.solve.discrete import guess_variables
from app.modules.math.solve.equation_sides import (
    EQUATION_SIDE_CHARS,
    english_run_len,
    sentence_period,
    side_end,
    side_start,
)
from app.modules.math.solve.latex_normalize import normalize_latex_to_sympy
from app.services.stem.function_names import GREEK_LETTERS
from app.services.stem.question_parts import labelled_equations
from app.services.text.glyphs import SUBSCRIPT_GLYPHS, fold_operator_glyphs

_GREEK_LETTER = re.compile(rf"[{GREEK_LETTERS}]")

_FILLER_VERBS = (
    "solve",
    "find",
    "calculate",
    "compute",
    "evaluate",
    "determine",
    "simplify",
    "what is",
    "what's",
)
_SYSTEM_PREFIXES = (
    "the system of equations ",
    "the system ",
    "the equations ",
)


def _is_equation_side(s: str) -> bool:
    stripped = s.strip()
    if not stripped or len(stripped) > 120:
        return False
    if not all(c in EQUATION_SIDE_CHARS for c in stripped):
        return False
    k = 0
    n = len(stripped)
    while k < n:
        run = english_run_len(stripped, k)
        if run:
            # A side that is only a name (`velocity`) is a valid lhs; mixed
            # math + English (`0 Factor it`) is a collapsed homework label.
            has_math = any(c in "0123456789+-*/^()." for c in stripped)
            return not has_math
        if stripped[k].isalpha():
            while k < n and stripped[k].isalpha():
                k += 1
        else:
            k += 1
    return True


def _strip_side_punct(side: str) -> str:
    """Drop sentence punctuation so ``1/2 + 1/3 = x.`` still solves for x."""
    s = side.strip()
    while s and s[-1] in ".?!;:,":
        s = s[:-1].rstrip()
    return s


def _strip_leading_prefixes(text: str, *, strip_bare_x: bool) -> str:
    """Strip leading solve/find/... filler without ``\\s+`` regex pumps."""
    s = text.strip()
    while True:
        prev = s
        low = s.lower()
        if low.startswith("please "):
            s = s[7:].lstrip()
            low = s.lower()
        for polite in ("can you ", "could you "):
            if low.startswith(polite):
                s = s[len(polite) :].lstrip()
                low = s.lower()
                break
        stripped_verb = False
        for verb in _FILLER_VERBS:
            if low.startswith(verb + " "):
                s = s[len(verb) + 1 :].lstrip()
                low = s.lower()
                stripped_verb = True
                break
        if not stripped_verb:
            return s
        if strip_bare_x:
            for sys in _SYSTEM_PREFIXES:
                if low.startswith(sys):
                    s = s[len(sys) :].lstrip()
                    low = s.lower()
                    break
        if low.startswith("for me "):
            s = s[7:].lstrip()
            low = s.lower()
        # "solve the system x + y = 5" used to drop the first x because this
        # path treated a bare "x " filler token the same as the variable in
        # "x + y". Only strip when the next character is not math.
        if strip_bare_x and low.startswith("x "):
            rest = s[2:].lstrip()
            # "x \u2212 y = 1": a typed minus is maths too, never filler (review of #2802).
            if rest and fold_operator_glyphs(rest[0]) not in "+-*/=^().0123456789":
                s = rest
                low = s.lower()
        if low.startswith("if "):
            s = s[3:].lstrip()
        if s == prev:
            return s


def _strip_leading_filler(text: str) -> str:
    return _strip_leading_prefixes(text, strip_bare_x=True)


def _strip_leading_verb(text: str) -> str:
    """Verb-only filler — keep bare ``x`` as a possible inequality lhs."""
    return _strip_leading_prefixes(text, strip_bare_x=False)


def rejected_equality_chain(text: str) -> bool:
    """True when the text is one ``a=b=c`` chain the solver must not collapse."""
    return _is_equal_chain(_equation_pairs(text))


def try_extract_equations_from_text(text: str) -> list[tuple[str, str]]:
    """Best-effort extraction of every `lhs=rhs` clause in the text.

    Every ``=`` is walked, so "solve x+y=5, x-y=1" returns both clauses (reading only
    the first would answer half a system with full confidence); callers decide whether
    one match is an equation and two or more a system.
    A chained equality returns no pairs; ``rejected_equality_chain`` tells
    that refusal apart from text that simply has no equation.
    """
    pairs = _equation_pairs(text)
    if _is_equal_chain(pairs):
        return []
    return pairs


_SPACE_RUN = re.compile(r" {2,}")


def _walked_text(text: str) -> str:
    """The text the side walker reads: filler dropped, LaTeX expanded so
    ``\\frac{1}{2}x = 3`` survives the ASCII-only walker (which rejects ``\\`` / ``{}``),
    and each run of spaces one space, so a padded message costs what its words do."""
    parts = labelled_equations(text)
    written = "; ".join(parts) if parts else text
    return normalize_latex_to_sympy(_SPACE_RUN.sub(" ", _strip_leading_filler(written)))


def _equation_spans(text: str) -> list[tuple[int, int, str, str]]:
    """``(lhs_index, rhs_end, lhs, rhs)`` for every equation the walker accepts."""
    cleaned = _walked_text(text)
    spans: list[tuple[int, int, str, str]] = []
    start = 0
    while start < len(cleaned):
        eq = cleaned.find("=", start)
        if eq == -1:
            break
        if eq + 1 < len(cleaned) and cleaned[eq + 1] == "=":
            start = eq + 2
            continue
        left = side_start(cleaned, eq)
        right = side_end(cleaned, eq)
        lhs = _strip_side_punct(peel_edge_english(cleaned[left:eq].strip()))
        rhs = _strip_side_punct(peel_edge_english(cleaned[eq + 1 : right].strip()))
        if _cut_short(cleaned, left, right):
            # ``∛(x)=2`` stopped at a root sign the walker cannot carry, which
            # left ``(x)=2``. A side cut short by a math symbol is not the side.
            start = right if right > eq + 1 else eq + 1
            continue
        if cleaned[left - 1 : left] == "=" and not (spans and spans[-1][1] == eq):
            # The tail of ``a = b = c`` whose first link was no equation: lines of
            # working run together, never an equation of their own.
            start = right if right > eq + 1 else eq + 1
            continue
        if _is_equation_side(lhs) and _is_equation_side(rhs):
            spans.append((left, right, lhs, rhs))
        start = right if right > eq + 1 else eq + 1
    return spans


def _cut_short(text: str, left: int, right: int) -> bool:
    """The walk from an ``=`` (or an inequality) stopped inside the maths, not at its edge."""
    return (
        _stopped_at_math_symbol(text, left - 1)
        or _stopped_at_math_symbol(text, right)
        or _stopped_in_a_name(text, left - 1, toward=1)
        or _stopped_in_a_name(text, right, toward=-1)
    )


def _stopped_in_a_name(text: str, index: int, *, toward: int) -> bool:
    """True when the walk ended inside a name it cannot carry: a subscript (``a_n``,
    ``x_1``, ``u_{n+1}``), a Greek letter (``2θ``), or a word it read half of (``où``).
    ``toward`` is the step from ``index`` to the side the walk read.

    A subscripted name is one symbol, and the walker carries no ``_``: "a_n = 2n" was the
    equation n = 2n, a checked n = 0; "x₁ + x₂ = 5" was 2 = 5, a checked "no solution", and
    "5 = x_1 + 2" was 5 = x (2026-11-14). "2θ + 1 = 7" and "Solve θ + 1 = 7" were + 1 = 7 the
    same way, and "x = 5 où" the equation x = 5o. A name the walker cannot carry leaves no
    side. Another alphabet's word after a space only ends the side: "3x = 9 и 2y = 8" is two
    equations, as "3x = 9 and 2y = 8" is.
    """
    if not 0 <= index < len(text):
        return False
    char = text[index]
    if char == "_" or char in SUBSCRIPT_GLYPHS or _GREEK_LETTER.fullmatch(char):
        return True
    inner = index + toward
    return (
        char.isalpha()
        and not char.isascii()
        and 0 <= inner < len(text)
        and text[inner].isascii()
        and text[inner].isalpha()
    )


def _stopped_at_math_symbol(text: str, index: int) -> bool:
    """True when the walk ended at a symbol (``∛``, ``∫``, ``∑``), not prose or a break.

    LaTeX the normalizer left (``\\,dx``) is one too: the side runs on past it.
    """
    if not 0 <= index < len(text):
        return False
    if index and text[index - 1] == "\\":  # the comma of a thin space
        return True
    if text[index] == "\\" and not text.startswith("\\text{", index):  # \text{or} is a word
        return True
    return unicodedata.category(text[index]).startswith("S") and not text[index].isascii()


def _equation_pairs(text: str) -> list[tuple[str, str]]:
    return [(lhs, rhs) for _left, _right, lhs, rhs in _equation_spans(text)]


# ``let x = 5`` is a bare equation. ``and`` / ``if`` are not: those glue a
# formula into a sentence (``the area if 2x=4``) and must stay with the model.
_CLAUSE_LEADINS = frozenset({"let", "set", "given"})


def _clause_start(text: str, index: int) -> bool:
    """The equation is its own clause, not ``says x=5`` inside a sentence.

    A file label ends at ``]``, and a caption ends at a period, so those are
    free. The word ``let`` / ``solve`` may sit directly against the lhs.
    """
    k = index
    while k > 0 and text[k - 1] == " ":
        k -= 1
    if k == 0:
        return True
    prev = text[k - 1]
    if not prev.isalnum():
        return True
    end = k
    start = end - 1
    while start > 0 and text[start - 1].isalpha():
        start -= 1
    return text[start:end].lower() in _CLAUSE_LEADINS


def _has_standalone_letter(side: str) -> bool:
    i = 0
    n = len(side)
    while i < n:
        if side[i].isalpha():
            if (i == 0 or not side[i - 1].isalpha()) and (i + 1 == n or not side[i + 1].isalpha()):
                return True
            while i < n and side[i].isalpha():
                i += 1
            continue
        i += 1
    return False


def free_standing_equation(text: str) -> tuple[str, str, str] | None:
    """``(prose before, "lhs = rhs", prose after)`` when the equation starts a clause.

    ``x^2 = 0 Show your work`` qualifies. ``the answer key says x=5`` does
    not: the lhs is glued to the previous word. An ``a=b=c`` chain is not one
    equation.
    """
    spans = _equation_spans(text)
    if _is_equal_chain([(lhs, rhs) for _left, _right, lhs, rhs in spans]):
        return None
    cleaned = _walked_text(text)
    for left, right, lhs, rhs in spans:
        if left > len(cleaned) or right > len(cleaned) or not _clause_start(cleaned, left):
            continue
        if not (_has_standalone_letter(lhs) or _has_standalone_letter(rhs)):
            continue
        return cleaned[:left], f"{lhs} = {rhs}", cleaned[right:].strip()
    return None


def _is_equal_chain(pairs: list[tuple[str, str]]) -> bool:
    """Adjacent pairs form a chain when the previous RHS is the next LHS.

    ``2x+3=3=7`` is one chain. Independent clauses (``x+y=5, x-y=1``) are not.
    """
    if len(pairs) < 2:
        return False
    return all(pairs[i][1].strip() == pairs[i + 1][0].strip() for i in range(len(pairs) - 1))


def try_extract_equation_from_text(text: str) -> EquationInput | None:
    """Best-effort SINGLE-equation extraction — kept for callers that only
    ever want one equation. See try_extract_equations_from_text for the
    multi-equation (system) case."""
    pairs = try_extract_equations_from_text(text)
    if not pairs:
        return None
    lhs, rhs = pairs[0]
    variables = guess_variables(f"{lhs} {rhs}")
    with sympy_decline():
        return EquationInput(lhs=lhs, rhs=rhs, variables=variables or ["x"])
    return None


# Inequality operators → canonical form. Longer forms first so ``<=`` wins
# over ``<``, and ``\\leq`` wins over ``\\le``. ``\\le``/``\\ge`` must not
# match the prefix inside ``\\left`` / ``\\geq``. ASCII ``<=``/``>=`` are
# required after LaTeX normalize turns ``\\leq`` into ``<=``.
_INEQ_OPS: tuple[tuple[str, str], ...] = (
    ("\\leq", "<="),
    ("\\geq", ">="),
    ("\\le", "<="),
    ("\\ge", ">="),
    ("≤", "<="),
    ("≥", ">="),
    ("<=", "<="),
    (">=", ">="),
    ("<", "<"),
    (">", ">"),
)


def _find_inequality_ops(cleaned: str) -> list[tuple[int, int, str]]:
    """Non-overlapping ``(start, end, canon)`` hits, longest-op-first at each index."""
    hits: list[tuple[int, int, str]] = []
    i = 0
    n = len(cleaned)
    while i < n:
        matched: tuple[int, int, str] | None = None
        for op, canon in _INEQ_OPS:
            if cleaned.startswith(op, i):
                after = i + len(op)
                if op in ("\\le", "\\ge") and after < n and cleaned[after].isalpha():
                    continue
                matched = (i, after, canon)
                break
        if matched is not None:
            hits.append(matched)
            i = matched[1]
        else:
            i += 1
    return hits


def try_extract_compound_inequality_from_text(
    text: str,
) -> tuple[str, str, str, str, str] | None:
    """Extract ``low OP mid OP high`` (e.g. ``1 < x < 5``).

    Returns ``(low, low_op, mid, high_op, high)`` with canonical ops, or None.
    Must run before single-op extract so ``1 < x < 5`` is not eaten as ``1 < x``.
    """
    cleaned = normalize_latex_to_sympy(_strip_leading_verb(text))
    hits = _find_inequality_ops(cleaned)
    if len(hits) < 2:
        return None
    for a, b in pairwise(hits):
        left = a[0]
        while left > 0 and cleaned[left - 1] in EQUATION_SIDE_CHARS:
            if sentence_period(cleaned, left - 1):
                break
            left -= 1
        low = cleaned[left : a[0]].strip()
        mid = cleaned[a[1] : b[0]].strip()
        right = b[1]
        while right < len(cleaned) and cleaned[right] in EQUATION_SIDE_CHARS:
            if sentence_period(cleaned, right):
                break
            right += 1
        high = cleaned[b[1] : right].strip()
        if _stopped_in_a_name(cleaned, left - 1, toward=1) or _stopped_in_a_name(
            cleaned, right, toward=-1
        ):
            return None
        if not (
            _is_equation_side(low)
            and _is_equation_side(mid)
            and _is_equation_side(high)
            and any(c.isalpha() for c in mid)
        ):
            continue
        return low, a[2], mid, b[2], high
    return None


def try_extract_inequality_from_text(text: str) -> tuple[str, str, str] | None:
    """Best-effort extraction of a single `lhs OP rhs` inequality (OP ∈
    <, >, ≤, ≥, \\leq, \\geq, \\le, \\ge). Returns (lhs, rhs, canonical_comparator)
    or None. NOTE: callers gate this on a math keyword (needs_symbolic_math)
    having already matched, so prose like "less than 5 minutes" (no keyword)
    never reaches here — bare < / > is safe in that context."""
    cleaned = normalize_latex_to_sympy(_strip_leading_verb(text))
    best: tuple[int, str, str, str] | None = None  # (index, lhs, rhs, canon)
    for start, after, canon in _find_inequality_ops(cleaned):
        left = start
        while left > 0 and cleaned[left - 1] in EQUATION_SIDE_CHARS:
            if sentence_period(cleaned, left - 1):
                break
            left -= 1
        right = after
        while right < len(cleaned) and cleaned[right] in EQUATION_SIDE_CHARS:
            if sentence_period(cleaned, right):
                break
            right += 1
        lhs = cleaned[left:start].strip()
        rhs = cleaned[after:right].strip()
        if cleaned[left - 1 : left] in {"<", ">", "≤", "≥", "="}:
            return None  # one link of a chain the compound reader could not read
        if _stopped_in_a_name(cleaned, left - 1, toward=1) or _stopped_in_a_name(
            cleaned, right, toward=-1
        ):
            return None  # ``x_1 + 2 > 5`` is no inequality in ``1 + 2``
        if _is_equation_side(lhs) and _is_equation_side(rhs):
            if best is not None:
                return None  # ``x < -1 or x > 1``: two inequalities, not one
            best = (start, lhs, rhs, canon)
    if best is None:
        return None
    return best[1], best[2], best[3]
