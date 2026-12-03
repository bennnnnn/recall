"""The maths-ink rule every turn gets, and everyday sums shown. The maths pack is
``modules/math/reply_policy``."""

from app.services.stem.math_notation import MATH_NOTATION_CLARIFICATION_HINT

MATH_FENCE_SAFETY_HINT = (
    "If you write math, use inline `$...$` (never backticks around `$...$`). Code is not math: "
    "in a programming answer, values and expressions stay in `inline code`, never `$...$`. "
    "A ```math fence is only for a standalone display equation. "
    "Money keeps its sign: write amounts as plain text ($48, $7.20), never inside `$...$`, "
    "where a `$` opens maths and the sign is lost (inside maths, write \\$7.20). "
    "Do NOT emit ```answer, ```arithmetic, ```graph, or ```geometry. NEVER ```latex or an untagged "
    "code fence for LaTeX. "
    f"{MATH_NOTATION_CLARIFICATION_HINT}"
)

# Everyday sums no solver checks, from the 590-turn live test (2026-12-03): a budget redone with
# rent $1,250 for $1,650 and "$500 of cuts on a $553 gap" called "+$30" (daniel#123); a savings
# plan of $780 a month that comes to $19,455, not $20,000, defended when questioned (daniel#13);
# "$136 x 4000 = $544,000" of mortgage (daniel#138); "$400" and "$250" a month in one reply
# (leo#22, #23). A sum written out is one a reader, and the model, can check. In the first
# system message, so every model reads it on every turn.
EVERYDAY_SUMS_RULE = (
    "Everyday sums the app has not worked for you (a budget, a bill, a split, units such as "
    "kWh or therms; never figures the app gives you, nor homework, which keeps its worked "
    "layout): write each step as a line of arithmetic with the chat's figures exactly as "
    "given (1,650 + 650 = 2,300), and check every total against its parts before you state it."
)
