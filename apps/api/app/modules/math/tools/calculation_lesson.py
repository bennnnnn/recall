"""A single display layout for calculations taught from the solver's own values."""

from __future__ import annotations

from collections.abc import Sequence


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
