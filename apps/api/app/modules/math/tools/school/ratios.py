"""Ratio and proportion extractors and verified blocks."""

from __future__ import annotations

import re

from app.modules.math.schemas import MathIntent
from app.modules.math.solve import school_ops as math_school
from app.modules.math.tools.canonical import finish_with_answer
from app.modules.math.tools.school._parse import (
    _colon_ratio_parts,
)
from app.services.solving import VerifiedMathBlock
from app.services.text.number_text import DECIMAL_LITERAL

# A letter beside a number is a term ("3n", "2(m"), never a quantity in a ratio.
_TERM = re.compile(r"\d[a-z(]|[a-z)]\s*[+\-*/^]", re.IGNORECASE)


def _extract_colon_ratio(cleaned: str, lower: str) -> MathIntent | None:
    """``12:18``, its two numbers on either side of one colon, and no other number.

    The first two numbers anywhere were the ratio once: "Simplify by combining like
    terms: -(m + n) + 2(m - 3n)" had a colon and the word, and was a checked 2:3
    (2026-11-13). The colon of a prompt's lead-in is not a ratio's.
    """
    if not ("ratio" in lower or "simplify" in lower) or _TERM.search(cleaned):
        return None
    grouped = _colon_ratio_parts(cleaned)
    if grouped is None or len(grouped[0]) != 2:
        return None
    (left, right), spans = grouped
    if any((m.start(), m.end()) not in spans for m in DECIMAL_LITERAL.finditer(cleaned)):
        return None
    return MathIntent(
        kind="arithmetic",
        school_op="ratio",
        percent_rate=left,
        percent_base=right,
        operation="solve",
    )


def _block_ratio(intent: MathIntent, lines: list[str]) -> VerifiedMathBlock | None:
    if intent.percent_rate is None or intent.percent_base is None:
        return None
    answer = math_school.simplify_ratio(intent.percent_rate, intent.percent_base)
    lines.append(f"Simplified ratio: {answer}")
    return finish_with_answer(lines, answer)
