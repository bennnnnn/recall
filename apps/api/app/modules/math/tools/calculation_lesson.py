"""A single display layout for calculations taught from the solver's own values."""

from __future__ import annotations

from collections.abc import Sequence

from app.modules.math.solve.declines import declines


def calculation_lesson(
    *,
    name: str,
    rule: str,
    substitute: str,
    substituted: str,
    steps: Sequence[str],
    answer: str,
    meaning: str,
) -> str:
    """Own the final equality and the one card. A continuation never repeats the left side."""
    rows = [substituted]
    exact = answer.partition(r" \approx ")[0]
    for step in steps:
        if step == f"= {exact}":
            continue
        if step.removeprefix("= ") != rows[-1].rsplit(" = ", 1)[-1]:
            rows.append(step)
    if rows[-1].rsplit(" = ", 1)[-1] != answer:
        rows.append(f"= {answer}")
    return "\n\n".join(
        [
            f"**Using the {name} formula**",
            f"$${rule}$$",
            f"Substitute {substitute}.",
            f"$${rows[0]}$$",
            *(["**Simplify**"] if len(rows) > 1 else []),
            *(f"$${step}$$" for step in rows[1:]),
            f"```answer\n{answer}\n```",
            meaning,
        ]
    )


@declines(None)
def power_lesson(expression: str, answer: str) -> str | None:
    """Expand a single power or undo it for an exact principal root."""
    from sympy import Pow, latex

    from app.modules.math.solve import parse_expression

    if len(answer) > 60 or not answer.removeprefix("-").isdigit():
        return None
    written = parse_expression(expression, ["x"], evaluate=False)
    if not isinstance(written, Pow) or not written.base.is_Integer:
        return None
    # An indexed radical stores its exponent as an unevaluated quotient.
    # Keep the outer power intact so the lesson can still show the substitution.
    base, exponent = written.base, written.exp.doit()
    if not exponent.is_Rational or exponent <= 0:
        return None
    power = latex(Pow(base, exponent, evaluate=False))
    if exponent.p == 1 and 2 <= exponent.q <= 12 and base >= 0:
        root, degree = int(answer), int(exponent.q)
        if root < 0 or root**degree != base:
            return None
        return calculation_lesson(
            name="principal root",
            rule=r"\sqrt[n]{a^n} = a \quad (a \ge 0)",
            substitute=f"$n = {degree}$ and $a = {root}$ since ${root}^{{{degree}}} = {base}$",
            substituted=rf"{power} = \sqrt[{degree}]{{{root}^{{{degree}}}}}",
            steps=[],
            answer=answer,
            meaning=f"Raising **{root}** to the power {degree} gives {base}.",
        )
    if not exponent.is_Integer or not 2 <= exponent <= 100:
        return None
    n = int(exponent)
    if str(base**n) != answer:
        return None
    factor = f"({base})" if base < 0 else str(base)
    times = r" \times "
    factors = [factor] * n if n <= 6 else [factor, factor, r"\cdots", factor]
    steps = []
    if n <= 6 and abs(base) > 1:
        for k in range(2, n):
            steps.append("= " + times.join([str(base**k), *factors[k:]]))
    return calculation_lesson(
        name="power",
        rule=r"a^n = \underbrace{a \times a \times \cdots \times a}_{n\text{ factors}}",
        substitute=f"$a = {base}$ and $n = {n}$",
        substituted=rf"{power} = {times.join(factors)}",
        steps=steps,
        answer=answer,
        meaning=f"The exponent tells us how many factors of ${base}$ to use.",
    )
