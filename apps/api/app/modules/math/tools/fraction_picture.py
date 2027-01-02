"""An exact drawing for two fractions of the same whole.

The reader selects a task, never the values. Only a pair of explicit proper
fractions with no other quantities can enter. The ordinary fraction solver
supplies the answer. The bars keep the original partitions, even for 2/6.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from app.modules.math.response_intent import MathResponseMode, classify_math_response_intent
from app.modules.math.schemas import MathIntent
from app.modules.math.schemas.teaching import FractionBarRow, FractionBarSpec
from app.modules.math.solve.fractions import build_fraction_work
from app.modules.math.tools.canonical import finish_with_answer
from app.modules.math.tools.direct_teaching import attach_teaching
from app.services.solving import VerifiedMathBlock

# Reject competing arithmetic, signed inputs, dates, decimals and mixed numbers.
_FRACTION = re.compile(r"(?<![\w.])(\d{1,2})\s*/\s*(\d{1,2})(?!\w|\.\d)")
_OTHER = re.compile(r"[\d+/=^%\u2212\u00f7-]")


@dataclass(frozen=True)
class FractionPair:
    first: tuple[int, int]
    second: tuple[int, int]

    def lesson(self, mode: Literal["compare", "multiply"]) -> tuple[VerifiedMathBlock, str] | None:
        a, b = self.first
        c, d = self.second
        left, right = f"{a}/{b}", f"{c}/{d}"
        intent = MathIntent(
            kind="arithmetic",
            school_op=f"fraction_{mode}",
            fraction_operands=[left, right],
            operation="solve",
        )
        work = build_fraction_work(intent)
        if work is None:
            return None
        if mode == "compare":
            rows = [
                FractionBarRow(label=left, filled=a, slots=b),
                FractionBarRow(label=right, filled=c, slots=d),
            ]
            if a * d == c * b:
                why = "Both shaded parts reach the same point. The fractions are equal."
            else:
                larger, smaller = (left, right) if a * d > c * b else (right, left)
                why = (
                    f"The shaded part of {larger} reaches farther, so {larger} is larger"
                    f" and {smaller} is smaller."
                )
            speech = f"Both bars show the same whole. {why}"
        else:
            total, shaded, kept = b * d, b * c, a * c
            rows = [
                FractionBarRow(label=right, filled=shaded, slots=total),
                FractionBarRow(label=f"{kept}/{total}", filled=kept, slots=total),
            ]
            speech = (
                f"Start with {right} of the whole. Split each of the {d} parts into {b} "
                f"equal pieces. Now {shaded} of {total} pieces are shaded. "
                f"Keep {a} out of every {b} shaded pieces. That leaves {kept} out of {total}."
            )
        spec = FractionBarSpec(rows=rows, answer=work.answer, speech=speech)
        block = attach_teaching(
            finish_with_answer([speech], work.answer), spec, direct=True, request_text=None
        )
        if block.direct_reply is None:
            return None
        return block, f"{speech}\n\n{block.direct_reply}"


def fraction_pair(line: str) -> FractionPair | None:
    if len(line) > 500 or line.count("/") != 2:
        return None
    matches = list(_FRACTION.finditer(line))
    if len(matches) != 2 or _OTHER.search(_FRACTION.sub("", line)):
        return None
    values = [(int(m[1]), int(m[2])) for m in matches]
    if not all(0 < n < d <= 12 for n, d in values):
        return None
    if classify_math_response_intent(line).mode not in {
        MathResponseMode.SOLVE,
        MathResponseMode.EXPLAIN,
        MathResponseMode.STEPS,
        MathResponseMode.DETAILED,
    }:
        return None
    return FractionPair(*values)
