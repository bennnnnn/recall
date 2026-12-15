# ruff: noqa: RUF001, RUF002 -- the module reads the minus sign as a card writes it.
"""A card of an inequality's solution, written as the interval a question asks for.

Maths QA round (2026-12-02): "Solve 5 − 2x > 11 and write the solution in interval notation"
got "In interval notation, this is written as:" over a card of "x < -3". The solution is the
same set either way, so on a question that asks for interval notation (``question_form``) a
card that states it as one variable's inequalities ("x < -3", "-2 \\le x < 5", "x < 1 or
x \\ge 4") shows it as the interval: (-\\infty, -3). Anything else on the card (an equation,
two variables, an endpoint that is no number) leaves it as written.
"""

from __future__ import annotations

import re
from fractions import Fraction

from app.modules.chat.worked.card_walk import answer_cards
from app.services.stem.answer_fence import answer_header_and_value

# The comparisons, as a card writes them: "<", "\le", "\leq", "≤", "\geqslant", "\lt".
_LESS = r"(?:<|\\lt(?![A-Za-z]))"
_LESS_EQ = r"(?:≤|\\leq?(?:slant)?(?![A-Za-z]))"
_MORE = r"(?:>|\\gt(?![A-Za-z]))"
_MORE_EQ = r"(?:≥|\\geq?(?:slant)?(?![A-Za-z]))"
_OP = rf"(?:{_LESS_EQ}|{_MORE_EQ}|{_LESS}|{_MORE})"
# An endpoint: a number, a fraction or a root, signed.
_END = (
    r"[-−]?\s*(?:\d+(?:\.\d+)?|\\d?frac\s*\{\s*\d+\s*\}\s*\{\s*\d+\s*\}"
    r"|\\sqrt\s*\{\s*\d+\s*\}|\d+\s*/\s*\d+)"
)
_VAR = r"[A-Za-z]"
_ONE = re.compile(rf"(?P<v>{_VAR})\s*(?P<op>{_OP})\s*(?P<a>{_END})")
_FLIPPED = re.compile(rf"(?P<a>{_END})\s*(?P<op>{_OP})\s*(?P<v>{_VAR})")
_BETWEEN = re.compile(
    rf"(?P<a>{_END})\s*(?P<op1>{_OP})\s*(?P<v>{_VAR})\s*(?P<op2>{_OP})\s*(?P<b>{_END})"
)
# Its blanks open where their run does, or an "or" a match's own blanks led to (quadratic from
# each blank of a long run, the regex scan of 2026-12-14).
_OR = re.compile(
    r"(?:(?<!\s)\s*|(?<=\s))(?:\\text\s*\{\s*or\s*\}|\bor\b|\\lor(?![A-Za-z])|\\vee(?![A-Za-z]))\s*"
)
_INF = r"\infty"
_TEX_SPACE = re.compile(r"\\(?:q?quad(?![A-Za-z])|[,;:! ])")


def _kind(op: str) -> tuple[str, bool]:
    """ "<" or ">" and whether the end is included."""
    for pattern, kind, closed in (
        (_LESS_EQ, "<", True),
        (_MORE_EQ, ">", True),
        (_LESS, "<", False),
        (_MORE, ">", False),
    ):
        if re.fullmatch(pattern, op.strip()):
            return kind, closed
    raise ValueError(op)


def _end(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("−", "-")).strip()


def _value(end: str) -> float | None:
    """An endpoint's size, to order the pieces of a union; None for a root."""
    plain = end.replace(" ", "")
    sign = -1 if plain.startswith("-") else 1
    plain = plain.lstrip("-")
    frac = re.fullmatch(r"\\d?frac\{(\d+)\}\{(\d+)\}|(\d+)/(\d+)", plain)
    if frac is not None:
        top, bottom = frac[1] or frac[3], frac[2] or frac[4]
        return sign * float(Fraction(int(top), int(bottom))) if int(bottom) else None
    try:
        return sign * float(plain)
    except ValueError:
        return None


def _piece(text: str) -> tuple[str, str, float | None] | None:
    """One inequality as (variable, interval, its lower end's size)."""
    text = text.strip().strip("$").strip()
    if (both := _BETWEEN.fullmatch(text)) is not None:
        (k1, c1), (k2, c2) = _kind(both["op1"]), _kind(both["op2"])
        if k1 != k2:
            return None
        low, high = (both["a"], both["b"]) if k1 == "<" else (both["b"], both["a"])
        low_closed, high_closed = (c1, c2) if k1 == "<" else (c2, c1)
        interval = (
            f"{'[' if low_closed else '('}{_end(low)}, {_end(high)}{']' if high_closed else ')'}"
        )
        return both["v"], interval, _value(_end(low))
    one = _ONE.fullmatch(text)
    flipped = one is None and (one := _FLIPPED.fullmatch(text)) is not None
    if one is None:
        return None
    kind, closed = _kind(one["op"])
    if flipped:
        kind = ">" if kind == "<" else "<"
    end = _end(one["a"])
    if kind == "<":
        return one["v"], f"(-{_INF}, {end}{']' if closed else ')'}", float("-inf")
    return one["v"], f"{'[' if closed else '('}{end}, {_INF})", _value(end)


def as_interval(value: str) -> str | None:
    """The card's value as an interval, or a union of them; None when it is no inequality
    of one variable."""
    # TeX spacing is no part of an inequality: "x \\le -2 \\quad \\text{or} \\quad x \\ge 2".
    plain = _TEX_SPACE.sub(" ", value).strip()
    pieces = [_piece(part) for part in _OR.split(plain) if part.strip()]
    if not pieces or any(piece is None for piece in pieces):
        return None
    found = [piece for piece in pieces if piece is not None]
    if len({variable for variable, _interval, _low in found}) != 1:
        return None
    if len(found) > 1:
        if any(low is None for _v, _i, low in found):
            return None
        found.sort(key=lambda piece: piece[2] or 0.0)  # every lower end is known here
    return r" \cup ".join(interval for _v, interval, _low in found)


def interval_cards(text: str) -> str:
    """Every card of ``text`` that states an inequality's solution, as its interval."""
    changes: list[tuple[int, int, str]] = []
    for card in answer_cards(text):
        body = card.body(text)
        headers, value = answer_header_and_value(body)
        if not value or "\n" in value:
            continue
        interval = as_interval(value)
        if interval is None:
            continue
        shown = "\n".join([*headers, interval]) + ("\n" if body.endswith("\n") else "")
        changes.append((card.fence.body_start, card.fence.body_end, shown))
    for start, end, body in reversed(changes):
        text = text[:start] + body + text[end:]
    return text
