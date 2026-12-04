# ruff: noqa: RUF002, RUF003 -- the workings are written with × and − as replies write them.
"""A number the line before it gives on its own rounded numbers is no slip (STEM round,
2026-12-03): "T = 6.283 × 0.05", then "T = 0.31415 s" (0.1π, its 2π rounded to 6.283) and
"h = 0.8 m × 0.0152", then "h = 0.01216 m" (1 − cos 10° rounded to 0.0152) were each named
"Check this step: … does not follow from the working". A number the line before it does not
give is still one."""

from __future__ import annotations

import pytest

from app.modules.chat.worked.working_pass import checked_working

_SPRING = (
    "A 0.4 kg mass oscillates on a spring with k = 160 N/m. Find the period and the frequency."
)
_PENDULUM = (
    "Show me a pendulum swinging: 0.8 m long, released from 10°. What's its period and its "
    "maximum speed?"
)
_PERIOD = (
    "**Solution**\n\n"
    "**Simple harmonic motion formula**  \n"
    "$T = 2\\pi\\sqrt{\\frac{m}{k}}$\n\n"
    "**Substitution for Period**  \n"
    "$T = 2 \\pi \\sqrt{\\frac{0.4\\,\\mathrm{kg}}{160\\,\\mathrm{N/m}}}$  \n"
    "$T = 6.283 \\times \\sqrt{0.0025\\,\\mathrm{s²}}$  \n"
    "$T = 6.283 \\times 0.05\\,\\mathrm{s}$  \n"
    "$T = RESULT\\,\\mathrm{s} \\approx 0.314\\,\\mathrm{s}$\n\n"
    "**Answer**\n\n"
    "```answer\nverified: false\nT = 0.31\\,\\mathrm{s}\n```\n"
)
_HEIGHT = (
    "**Solution**\n\n"
    "**Height Calculation**  \n"
    "$h = L(1 - \\cos(\\theta_0))$  \n"
    "$h = 0.8\\,\\mathrm{m} \\times (1 - \\cos(10^\\circ))$  \n"
    "$h = 0.8\\,\\mathrm{m} \\times (1 - 0.9848)$  \n"
    "$h = 0.8\\,\\mathrm{m} \\times 0.0152$  \n"
    "$h = RESULT\\,\\mathrm{m}$\n"
)


def _checked(reply: str, question: str) -> str:
    return checked_working(reply, question, school=True, laid_out=False, decimal_comma=False)


@pytest.mark.parametrize(
    ("reply", "question"),
    [
        (_PERIOD.replace("RESULT", "0.31415"), _SPRING),
        (_HEIGHT.replace("RESULT", "0.01216"), _PENDULUM),
    ],
)
def test_a_number_its_line_before_gives_is_no_slip(reply: str, question: str) -> None:
    assert "Check this step" not in _checked(reply, question)


@pytest.mark.parametrize(
    ("reply", "question", "slip", "worked"),
    [
        (_PERIOD.replace("RESULT", "0.3415"), _SPRING, "T = 0.3415", "T = 0.3142"),
        (_HEIGHT.replace("RESULT", "0.01261"), _PENDULUM, "h = 0.01261", "h = 0.01216"),
    ],
)
def test_a_number_its_line_before_does_not_give_is_still_a_slip(
    reply: str, question: str, slip: str, worked: str
) -> None:
    """Put right from the line before it, as a slip is."""
    out = _checked(reply, question)
    assert slip not in out and worked in out
