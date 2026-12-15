"""A section of working that opens on a bare "=" gets the left side it continues
(``worked.run_left_side``), only where its value says it continues that equation."""

from __future__ import annotations

import pytest

from app.modules.chat.worked.run_left_side import give_runs_their_left_side

# The owner's turn, 2026-12-14: "the f(x) was supposed to be before =".
_INTEGRAL = (
    "**Fundamental theorem of calculus**\n"
    "$\\int_{1}^{3} (2x + 1)\\,dx = \\left[x^2 + x\\right]_{1}^{3}$\n"
    "\n"
    "**Substitution**\n"
    "$= (3^2 + 3) - (1^2 + 1)$\n"
    "$= (9 + 3) - (1 + 1)$\n"
    "$= 12 - 2$\n"
    "$= 10$\n"
    "\n"
    "**Answer**\n"
    "\n"
    "```answer\n10\n```"
)


def test_the_run_takes_the_left_side_of_the_equation_it_continues() -> None:
    fixed = give_runs_their_left_side(_INTEGRAL)
    assert "**Substitution**\n$\\int_{1}^{3} (2x + 1)\\,dx = (3^2 + 3) - (1^2 + 1)$\n" in fixed
    # Only the run's first line: the rest continue it, as written.
    assert "$= (9 + 3) - (1 + 1)$\n$= 12 - 2$\n$= 10$" in fixed
    assert fixed.endswith("```answer\n10\n```")


@pytest.mark.parametrize(
    ("before", "after"),
    [
        # Display maths, a note after the line, a line break's two spaces.
        (
            "**Rule**  \n$$A = \\left[x^3\\right]_{0}^{2}$$\n\n**Evaluate**  \n"
            "$$= 2^3 - 0^3$$ — evaluate  \n$$= 8$$",
            "**Rule**  \n$$A = \\left[x^3\\right]_{0}^{2}$$\n\n**Evaluate**  \n"
            "$$A = 2^3 - 0^3$$ — evaluate  \n$$= 8$$",
        ),
        # A function before a bare pi (live, 2026-12-14, the run's second sample).
        (
            "**2. Apply the theorem**\n\n$$\\int_{0}^{\\pi} \\sin x\\, dx = "
            "\\left[-\\cos x\\right]_{0}^{\\pi}$$\n\n**3. Evaluate at the bounds**\n\n"
            "$$= (-\\cos \\pi) - (-\\cos 0)$$",
            "**2. Apply the theorem**\n\n$$\\int_{0}^{\\pi} \\sin x\\, dx = "
            "\\left[-\\cos x\\right]_{0}^{\\pi}$$\n\n**3. Evaluate at the bounds**\n\n"
            "$$\\int_{0}^{\\pi} \\sin x\\, dx = (-\\cos \\pi) - (-\\cos 0)$$",
        ),
        # A numbered move's bold line with its rule after a dash is its heading.
        (
            "**2. Apply the limits** — Fundamental theorem of calculus\n"
            "$$\\int_{0}^{\\pi} \\sin x\\, dx = \\left[-\\cos x\\right]_{0}^{\\pi}$$\n\n"
            "**3. Evaluate at the bounds** — Substitution\n$$= (-\\cos \\pi) - (-\\cos 0)$$",
            "**2. Apply the limits** — Fundamental theorem of calculus\n"
            "$$\\int_{0}^{\\pi} \\sin x\\, dx = \\left[-\\cos x\\right]_{0}^{\\pi}$$\n\n"
            "**3. Evaluate at the bounds** — Substitution\n"
            "$$\\int_{0}^{\\pi} \\sin x\\, dx = (-\\cos \\pi) - (-\\cos 0)$$",
        ),
        # Numbers alone: a value rounded to its own places is that value.
        (
            "**Area formula**\n$A = \\pi \\times 3^2$\n\n**Substitution**\n$= 28.27$",
            "**Area formula**\n$A = \\pi \\times 3^2$\n\n**Substitution**\n$A = 28.27$",
        ),
        # A run that opened bare itself: its own opener's left side.
        (
            "$F(3) - F(1) = (9 + 3) - (1 + 1)$\n$= 12 - 2$\n\n### Simplify\n$= 10$",
            "$F(3) - F(1) = (9 + 3) - (1 + 1)$\n$= 12 - 2$\n\n### Simplify\n$F(3) - F(1) = 10$",
        ),
    ],
)
def test_each_shape_of_a_continued_run_gets_its_left_side(before: str, after: str) -> None:
    assert give_runs_their_left_side(before) == after


@pytest.mark.parametrize(
    "text",
    [
        # A correct "=" continuation under the same equation stays.
        "**Solution**\n$x = 2 + 3$\n$= 5$",
        # The antiderivative is F(x), not its values at the limits.
        "**Antiderivative**\n$F(x) = x^2 + x$\n\n**Substitution**\n$= (3^2 + 3) - (1^2 + 1)$",
        # A run whose value is not the earlier right side's.
        "**Step**\n$y = 2 + 3$\n\n**Next**\n$= 6$",
        # A physics block: F = ma, then its substitution with its left side.
        "**Newton's second law formula**\n$F = ma$\n\n**Substitution**\n"
        "$F = 5 \\times 2$\n$F = 10\\,\\text{N}$",
        # A formula with letters left: no value to hold the run to.
        "**Newton's second law formula**\n$F = ma$\n\n**Substitution**\n$= 5 \\times 2$",
        # A rounding or an inequality in the earlier line: no "=" to carry.
        "**Estimate**\n$t \\approx 4.8 + 0.2$\n\n**Substitution**\n$= 5$",
        "**Bound**\n$x < 2 + 3$\n\n**Substitution**\n$= 5$",
        # Never across an answer, a part, or the question's sections.
        "$x = 2 + 3$\n\n**Answer (a)**\n$= 5$",
        "$x = 2 + 3$\n\n**(b) Speed**\n$= 5$",
        "$x = 2 + 3$\n\n**Answer** — the speed\n$= 5$",
        # Never across a card, a rule or a sentence.
        "$x = 2 + 3$\n\n```answer\n5\n```\n\n**Substitution**\n$= 5$",
        "$x = 2 + 3$\n\nSo the next part is\n\n**Substitution**\n$= 5$",
        # A bare line after a blank line, under no heading of its own, is a continued line.
        "$\\int_1^3 2x\\,dx = \\left[x^2\\right]_1^3$\n\n$= 3^2 - 1^2$",
        # An earlier line with no left side at all (a word left side set as a note).
        "**Torque formula**\n$= 0$ — sum tau\n\n**Substitution**\n$= 0$",
        # Inside a code fence: never maths.
        "```python\nx = 2 + 3\n**Substitution**\n= 5\n```",
        # An evaluation bracket of two letters: no value.
        "**Rule**\n$I = \\left[x^2 + C\\right]_{1}^{3}$\n\n**Substitution**\n$= 8$",
    ],
)
def test_runs_it_cannot_hold_to_an_equation_stay_as_written(text: str) -> None:
    assert give_runs_their_left_side(text) == text


@pytest.mark.asyncio
async def test_the_owners_reply_gains_its_left_side_through_finalize(
    thread_sympy_executor: None,
) -> None:
    """The pass is wired into the real finalize step: the owner's stored reply, saved."""
    from pathlib import Path

    from app.tests.behavior import sweep

    corpus = Path(sweep.__file__).with_name("sweep_corpus") / "integral_area.json"
    (entry,) = [e for e in sweep.load([corpus]) if e.id == "ia-owner-2026-12-14"]
    outcome = await sweep.run_entry(entry)
    assert not outcome.problems
    assert "$\\int_{1}^{3} (2x + 1)\\,dx = (3^2 + 3) - (1^2 + 1)$" in outcome.final
