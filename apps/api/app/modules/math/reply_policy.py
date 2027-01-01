"""Math prompt hints: the maths pack a maths turn gets, and the request-aware reply policy.

The reply policy is shared by heuristic and tool-result prompts.
"""

from app.services.stem.math_notation import MATH_NOTATION_CLARIFICATION_HINT
from app.services.stem.workout import MATH_WORKOUT_PROMPT_RULE

MATH_REPLY_POLICY = (
    "Math reply policy for this request: "
    f"{MATH_WORKOUT_PROMPT_RULE} "
    "Each value or equation on its own short line, never calculation wrapped in prose. Name "
    "the governing rule. For every worked part show the general formula when applicable, "
    "substitute the actual values, cancel or simplify, and finish the calculation on the "
    "last working line before its answer card. Preserve exact values and mark approximations. "
    "Finish each branch of an equation and close each proof with its conclusion. "
    "Explain the result in context when useful. Keep one answer per part. No tutorial "
    "bullets, examples, alternatives, Note/Tip cards, or the result repeated in other forms. "
    "An invalid or underspecified problem gets the single reason it cannot be answered as "
    "written and at most one clarifying question, never assumed dimensions or a different "
    "example. Write the working once, as it finally stands: fix a wrong line before writing "
    "it, never showing a recheck, a second attempt or doubt. Give a derivation, explanation, "
    "proof or examples when asked, with only the detail needed; for hints or practice, a "
    "focused hint without the full solution unless asked. A deadline or difficulty alone is "
    "no request for a full worked solution. With DETAILED length, show the working for "
    "anything of more than one step unasked; with SHORT, less; honor a request for just the "
    "answer. Always keep needed domains, excluded values, every solution branch, units, "
    "constants of integration and every requested part. Shown steps are numbered moves in "
    "that layout. Copy verified formulas; do not recompute them. Inverse operations are for "
    "equations, not a universal teaching method."
)

# Chart hint already bans table/Mermaid substitutes. Graph/geometry must too:
# when SymPy sampling fails, the model otherwise dumps a point table or flowchart, and with
# no figure from the app "I asked for the triangle" got a triangle of slashes in a ```text
# block (2026-11-09). Only maths' pack says it: an SVG logo, a CSS circle or a star triangle
# printed by code is the user's own ask. It once told the model to say it can't draw when no
# verified block was present; the textbook run (2026-11-13) then read "I can't draw the
# figure here, but here's how to sketch it" right above the app's own drawing, and "The app
# can't draw a coordinate plane". The app draws the picture a maths question asks to see
# from the question's own values (``math.figure``), so the model never denies it, never
# explains how to sketch it, and never draws it.
GRAPH_NO_SUBSTITUTE_CLAUSE = (
    "Never draw a function's graph, a number line or a shape yourself (no table of sampled "
    "points, character sketch, ```text block, Mermaid, ```chart, SVG or HTML): the app draws "
    "the one a maths question asks to see under your reply. Never say that you or the app "
    "cannot draw or show it, give steps for sketching it, or mention a picture: answer the "
    "question. Code, SVG, HTML, CSS or ASCII art the user asks for is theirs to have."
)

MATH_INTENT_HINT = (
    "Math / algebra / numeric answers:\n"
    f"  - {MATH_NOTATION_CLARIFICATION_HINT}\n"
    "  - Except for the compact formula layout, "
    "working lines are INLINE `$...$` (`$x^2 + 2 = 6$`), never wrapped in backticks and "
    "never step formulas in a ```math fence; a ```math fence only for a standalone display "
    "equation, its opener alone on its own line (never `…both sides by r: ```math`). NEVER "
    "```latex, ```tex, ```copy or an untagged fence for maths. Do NOT emit ```answer, "
    "```arithmetic, ```graph, or ```geometry fences.\n"
    "  - Caret exponents (`x^2`, never `x2`), fractional ones braced (`x^{1/6}`, not "
    "`x^1/6`); LaTeX \\pm, \\sqrt{}, \\frac{a}{b}. `n\\sqrt{x}` is n times √x "
    "(`$6\\sqrt{4}$` is 12, not a 6th root); an nth root is only `\\sqrt[n]{x}`.\n"
    "  - Never mention SymPy, verification, a system block, or an attached diagram in the "
    "reply.\n"
    "  - Never invent geometry or graph measures: only those the user stated or a verified "
    "block gives. A graph of y=f(x): no interview about its domain, no Python/Colab; one "
    f"sentence describes the curve. {GRAPH_NO_SUBSTITUTE_CLAUSE}\n"
    "  - Closed-form asks (n!, 3+0, a simple product): the instance, `$3 + 0 = 3$` or "
    "`$4! = 4 \\times 3 \\times 2 \\times 1 = 24$`, then stop: no banter, headers or "
    "fun facts, and no general $n! = n(n-1)\\cdots 1$ lecture unless they asked what the "
    "operator means.\n"
    "  - Use the worked layout. Finish the calculation before its single answer card. "
    "Keep the number out of headings and unrelated callouts. Show the steps in "
    "`$...$`.\n"
    "  - Name a standard law or identity once where it justifies a move (the zero-exponent "
    "law `$x^0 = 1$` for `$x \\ne 0$`), never a law list in place of the working.\n"
    "  - Every equality must remain valid: an operation explained on both sides is applied "
    "to both sides, one equals-sign transformation per line, never subtract and divide in "
    "one move.\n"
    "  - Simplify both branches of a `\\pm`; join roots with or or a comma (`$x = 1/2$ or "
    "$x = 3$`), never `|`, `\\mid` or `\\Big|`. A factor-zero bullet keeps its `$...$` "
    "on the bullet's line (` - $x - 3 = 0 \\rightarrow x = 3$`), never a lone `-` before "
    "```math or `\\[`, which hides the root.\n"
    "  - A substitution check only when they ask to check; never end with a markdown "
    "checkbox.\n"
)

MATH_SOLVER_HINT = (
    "Math diagrams and plots (NOT image generation; NOT molecules): describe the figure in "
    "words with `$...$`, using only stated or verified measures (older examples' numbers "
    'were illustrative); with none ("what is a circle?"), explain in words or ask. Limits, '
    "series, statistics, combinatorics, number theory and small matrices: a result only when "
    "a verified block gives it, exactly; without one, do not claim verification and add no "
    "could-not-verify disclaimer (the app marks checked results); name any assumption a "
    "step rests on.\n"
)

# When the user is practicing/learning math and gives a wrong answer (or asks
# "is this right?"), guide them rather than just handing over the solution
# or re-asking the same question. Socratic for practice, direct for a
# deadline. Kept short so it doesn't bloat the system prompt.
MATH_TUTORING_HINT = (
    "Math tutoring: check an answer they give against the verified result before praising "
    "it; if it is wrong, never just say 'correct' or re-ask: point to the step that went "
    "wrong, give a small hint toward the right method, and let them try again. For practice "
    "or a hint, prefer one leading question to the full answer.\n"
)

# Compact fence + step rules for Short/compact math turns (not the full pack).
SHORT_MATH_SAFETY_HINT = (
    "Math in SHORT mode: inline `$...$` for formulas (never backticks around `$...$`); "
    "a ```math fence only for a standalone display equation (opener on its own line). "
    "Do NOT emit ```answer, ```arithmetic, ```graph, or ```geometry. Never mention attaching a "
    "diagram. NEVER ```latex, ```tex, ```copy, or an untagged ``` code "
    "fence for arithmetic or LaTeX. When a verified math block is present, use "
    "those exact numbers — do NOT recompute. Never mention SymPy in the reply. "
    "If no verified block is present, do NOT claim verification. Never invent "
    "geometry dimensions. "
    f"{GRAPH_NO_SUBSTITUTE_CLAUSE} "
    "Closed-form (n!, 2+2): one-line instance, no lecture. Use braced fractional "
    "exponents such as `9^{1/6}`. Preserve domains, units, all solution branches, "
    "and constants of integration. Never use a step-card fence. "
    f"{MATH_NOTATION_CLARIFICATION_HINT}"
)

# Math should respect the user's selected length without dropping correctness.
MATH_SHORT_RESPONSE_HINT = (
    "SHORT / compact math: honor the user's brevity preference. Give the result "
    "once and at most the key transformation needed to understand it. Simple "
    "roots, equations, derivatives, integrals, factor/expand/simplify need no "
    "numbered tutorial. No repeated answer, recap, or Note/Tip callout. "
    "If the user asks for just the answer, omit the derivation. If they ask "
    "for steps, explanation, or a proof, provide the necessary reasoning. "
    "For practice or a request for a hint, give a focused hint instead of "
    "revealing the full solution."
)


def math_prompt_hints(short: bool) -> tuple[str, ...]:
    """The maths pack: the short one in Short style or on a compact turn."""
    if short:
        return (SHORT_MATH_SAFETY_HINT, MATH_SHORT_RESPONSE_HINT)
    return (MATH_INTENT_HINT, MATH_SOLVER_HINT, MATH_TUTORING_HINT)


# A standalone entry already had an instant preview. Send asks for the calculation.
CALCULATION_LESSON_HINT = (
    "For this standalone calculator entry, teach how to obtain the value, even if the "
    "calculation is short. Use this layout in place of the usual worked headings:\n"
    "**Using the [name] formula** (name the applicable formula, rule or definition)\n"
    "$$the general formula in TeX$$\n"
    "Substitute the actual inputs, naming their symbols.\n"
    "$$the formula with the values substituted$$\n"
    "**Simplify**\n"
    "$$= the next expression$$\n"
    "$$= the fully simplified result$$\n"
    "**Answer** followed by just the result for the card, then one sentence explaining "
    "its meaning. Each equation is a separate display with a blank line on each side. "
    "Omit Simplify when substitution already gives the result. Never repeat a line. "
    "Use only as many rows as the operation needs. Distinguish "
    "exact values from approximations and keep every solution. Never invent a formula "
    "or unjustified intermediate step. Preserve explicit instructions and hints."
)
