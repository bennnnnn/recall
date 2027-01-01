"""A direct reply's working goes above its answer card; the card holds the answer alone.

The solver's checked line reads ``1 ÷ 2 + 1 ÷ 4 = \\frac{3}{4}``. The card shows
``\\frac{3}{4}`` (``services.stem.card_value``), and the reply writes the working above it,
typeset: ``$\\frac{1}{2} + \\frac{1}{4} = \\frac{3}{4}$``. A card-only reply still shows
what was worked out.
"""

from __future__ import annotations

import re

from app.services.part.answer_cards import ANSWER_BOLD
from app.services.stem.answer_fence import answer_header_and_value
from app.services.stem.card_value import split_working
from app.services.stem.workout import math_line
from app.services.text.md_fence_scan import iter_closed_fences, replace_first_closed_fence_body

_ANSWER_HEADING = re.compile(rf"^{ANSWER_BOLD}\b", re.MULTILINE)
_OPERATORS = (("\u00d7", "\\times"), ("\u00f7", "\\div"), ("\u00b7", "\\cdot"), ("\u2212", "-"))
# 1 ÷ 2 between whole numbers, not part of a chain like 12 ÷ 3 ÷ 2.
_DIVISION = re.compile(r"(?<!÷ )(?<![\d.])(\d+) ÷ (\d+)(?![\d.])(?! ÷)")


def working_above_card(reply: str, user_text: str) -> str:
    """``reply`` with its card's working moved above the card, typeset."""
    pieces: list[str] = []
    cursor = 0
    for start, end, body in iter_closed_fences(reply, "answer"):
        lead, card = reply[cursor:start], reply[start:end]
        cursor = end
        headers, value = answer_header_and_value(body)
        working, answer = split_working(value)
        # A worked layout (column sums, Given and Required) owns its steps.
        if working is None or _ANSWER_HEADING.search(lead):
            pieces.extend((lead, card))
            continue
        carded = replace_first_closed_fence_body(card, "answer", "\n".join([*headers, answer]))
        if carded is None:
            pieces.extend((lead, card))
            continue
        # Keep the original relation and all operands. Only the card is shortened.
        before = lead.rstrip("\n")
        pieces.append(f"{before}\n\n" if before else lead)
        pieces.append(f"${typeset_working(value, user_text)}$\n\n{carded}")
    pieces.append(reply[cursor:])
    return "".join(pieces)


def typeset_working(working: str, user_text: str) -> str:
    """The working as maths: ``1 ÷ 2`` is the fraction ½ where the user wrote ``1/2``."""

    def division(match: re.Match[str]) -> str:
        numerator, denominator = match.groups()
        wrote = re.search(rf"(?<![\d.]){numerator}\s*/\s*{denominator}(?![\d.])", user_text)
        return rf"\frac{{{numerator}}}{{{denominator}}}" if wrote else match.group()

    text = _DIVISION.sub(division, working)
    for char, command in _OPERATORS:
        text = text.replace(char, command)
    return text


def completed_calculation(
    expression: str, result: str, note: str | None = None, *, approximate: bool = False
) -> str:
    """Render a completed calculation outside a structured workout."""
    return "  \n".join(calculation_rows(expression, result, note, approximate=approximate))


def calculation_rows(
    expression: str, result: str, note: str | None = None, *, approximate: bool = False
) -> tuple[str, ...]:
    """Finish a solver's equality on a short line before the answer card.

    Call only for two expressions for the same quantity. The last operand may
    already be the exact part of a result that also gives a decimal.
    """
    shown = math_line(expression, note)
    last = expression.rsplit(" = ", 1)[-1]
    if result == last:
        return (shown,)
    if result.startswith(r"\approx "):
        continuation = result
    elif result.startswith((last + " = ", last + r" \approx ")):
        continuation = result[len(last) :].strip()
    else:
        relation = r"\approx" if approximate else "="
        continuation = f"{relation} {result}"
    return shown, math_line(continuation)
