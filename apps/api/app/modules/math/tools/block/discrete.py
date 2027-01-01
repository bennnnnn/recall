"""Combinatorics and number theory verified blocks."""

from __future__ import annotations

import math
from dataclasses import replace

from app.core.config import Settings
from app.modules.math import solve as math_solve
from app.modules.math.schemas import (
    CombinatoricsInput,
    CombinatoricsResult,
    MathIntent,
    NumberTheoryInput,
    NumberTheoryResult,
)
from app.modules.math.tools.calculation_lesson import calculation_lesson
from app.modules.math.tools.canonical import finish_with_answer
from app.modules.math.tools.keyboard_notation import standalone_formula
from app.services.solving import VerifiedMathBlock


def _format_number_theory_answer(result: NumberTheoryResult) -> str:
    """Short final for ```answer — matches the verified step language."""
    if result.operation == "factorize" and result.factors is not None:
        parts = [f"{p}^{{{e}}}" if e > 1 else f"{p}" for p, e in sorted(result.factors.items())]
        return " \\times ".join(parts)
    if result.operation == "is_prime" and result.result_bool is not None:
        return "prime" if result.result_bool else "not prime"
    if result.result_int is not None:
        return str(result.result_int)
    return result.steps[-1] if result.steps else ""


def _several_number_theory(intent: MathIntent, lines: list[str]) -> VerifiedMathBlock | None:
    """ "the gcd and lcm of 252 and 198": each result named on the one card, in the order
    asked. The card held the gcd alone, and a complete reply lost its check (2026-11-13)."""
    if intent.numtheory_a is None:
        return None
    parts: list[str] = []
    for op in intent.numtheory_ops or ():
        result = math_solve.compute_number_theory(
            NumberTheoryInput(
                operation=op,
                a=intent.numtheory_a,
                b=intent.numtheory_b,
                values=intent.numtheory_values,
            )
        )
        if result.result_int is None:
            return None
        lines.extend(result.steps)
        taken = intent.numtheory_values or [intent.numtheory_a, intent.numtheory_b or 0]
        name = r"\gcd" if op == "gcd" else r"\operatorname{lcm}"
        parts.append(f"{name}({', '.join(str(value) for value in taken)}) = {result.result_int}")
    return finish_with_answer(lines, r",\quad ".join(parts))


def _verified_block_combinatorics(
    intent: MathIntent, settings: Settings, lines: list[str]
) -> VerifiedMathBlock | None:
    if intent.combo_op is None or intent.combo_n is None:
        return None
    if intent.combo_op != "factorial" and intent.combo_k is None:
        return None
    result = math_solve.compute_combinatorics(
        CombinatoricsInput(operation=intent.combo_op, n=intent.combo_n, k=intent.combo_k)
    )
    lines.extend(result.steps)
    lines.append(f"Result: {result.result}")
    answer = str(result.result)
    n = intent.combo_n
    if intent.combo_op == "factorial" and standalone_formula(intent._request_text or ""):
        product_tex = _descending(n, n) if n else "1"
        lesson = calculation_lesson(
            name="factorial",
            rule=r"n! = n \times (n-1)! \quad (n \ge 1), \quad 0! = 1",
            substitute=f"$n = {n}$",
            substituted=rf"{n}! = {product_tex}",
            steps=[],
            answer=answer,
            meaning="A factorial counts the arrangements of distinct items in a row.",
        )
        return replace(finish_with_answer(lines, answer), worked_reply=lesson)
    if intent.combo_op == "factorial" and 2 <= n <= 10:
        # One checked line, like ``17 * 23 = 391``: ``5! = 5 * 4 * 3 * 2 * 1 = 120``.
        product = " \u00d7 ".join(str(factor) for factor in range(n, 0, -1))
        answer = f"{n}! = {product} = {answer}"
    working = _counting_working(result)
    if working is None:
        return finish_with_answer(lines, answer)
    # The answer card supplies its own heading. Keep its fence out of model hints.
    return replace(finish_with_answer(lines, answer), worked_reply=working)


def _descending(first: int, count: int) -> str:
    """Show cancellation without printing hundreds of factors."""
    last = first - count + 1
    if count > 6:
        return rf"{first} \times {first - 1} \times \cdots \times {last}"
    return r" \times ".join(str(i) for i in range(first, last - 1, -1))


def _counting_steps(n: int, r: int, choose: bool) -> list[str]:
    """Cancel the larger factorial and carry the arithmetic through to the checked value."""
    count = min(r, n - r) if choose else r
    if count == 0:
        return [r"0! = 1", rf"= \frac{{{n}!}}{{{n}!}}"]

    top = _descending(n, count)
    if not choose:
        return [f"= {top}"] if count > 1 else []
    bottom = _descending(count, count)
    steps = [rf"= \frac{{{top}}}{{{bottom}}}"]
    if 1 < count <= 6:
        steps.append(rf"= \frac{{{math.perm(n, count)}}}{{{math.factorial(count)}}}")
    return steps


def _counting_working(result: CombinatoricsResult) -> str | None:
    """Teach from the checked operation, including empty and complete selections."""
    n, r = result.n, result.k
    if r is None or result.operation == "factorial":
        return None
    choose = result.operation == "combinations"
    if choose:
        name = "combination"
        rule = r"\binom{n}{r} = \frac{n!}{r!(n-r)!}"
        substituted = rf"\binom{{{n}}}{{{r}}} = \frac{{{n}!}}{{{r}!\,{n - r}!}}"
    else:
        name = "permutation"
        rule = r"P(n,r) = \frac{n!}{(n-r)!}"
        substituted = rf"P({n},{r}) = \frac{{{n}!}}{{{n - r}!}}"

    steps = _counting_steps(n, r, choose)
    ways = "is **1 way**" if result.result == 1 else f"are **{result.result} different ways**"
    action = "choose" if choose else "arrange"
    order = "does not matter" if choose else "matters"
    selection = f"{r} {'item' if r == 1 else 'items'} from {n} {'item' if n == 1 else 'items'}"
    meaning = f"There {ways} to {action} {selection} when order {order}."
    if len(str(result.result)) > 20:
        meaning = f"This counts the ways to {action} {selection} when order {order}."
    return calculation_lesson(
        name=name,
        rule=rule,
        substitute=f"$n = {n}$ and $r = {r}$",
        substituted=substituted,
        steps=steps,
        answer=str(result.result),
        meaning=meaning,
    )


def _verified_block_number_theory(
    intent: MathIntent, settings: Settings, lines: list[str]
) -> VerifiedMathBlock | None:
    if intent.numtheory_op == "crt":
        if not intent.vec_a or len(intent.vec_a) != 4:
            return None
        from app.modules.math.formulas import chinese_remainder

        a, m, b, n = (int(value) for value in intent.vec_a)
        answer = chinese_remainder(a, m, b, n)
        lines.append(f"x \\equiv {answer} \\pmod{{{int(intent.vec_a[1] * intent.vec_a[3])}}}")
        return finish_with_answer(lines, answer)
    if intent.numtheory_op is None or intent.numtheory_a is None:
        return None
    if intent.numtheory_ops:
        return _several_number_theory(intent, lines)
    result = math_solve.compute_number_theory(
        NumberTheoryInput(
            operation=intent.numtheory_op,
            a=intent.numtheory_a,
            b=intent.numtheory_b,
            exponent=intent.numtheory_exponent,
            values=intent.numtheory_values,
        )
    )
    lines.extend(result.steps)
    answer = _format_number_theory_answer(result)
    if not answer:
        return VerifiedMathBlock(text="\n".join(lines))
    return finish_with_answer(
        lines,
        answer,
    )
