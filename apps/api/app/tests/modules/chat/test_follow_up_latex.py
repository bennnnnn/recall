"""Follow-up questions read as plain text, with maths left only where it needs typesetting.

Under "A 2 kg block slides down a frictionless 30 degree incline" the chip read "What if θ
was 45^\\textdegree instead?" (2026-11-08): the model copied the reply's LaTeX.
"""

from __future__ import annotations

import pytest

from app.modules.chat.related.latex import plain_follow_up
from app.modules.chat.related.related_questions import accepted_questions

_INCLINE = "A 2 kg block slides down a frictionless 30 degree incline. Find its acceleration."


@pytest.mark.parametrize(
    ("written", "shown"),
    [
        (r"What if $\theta$ was $45^\text{\textdegree}$ instead?", "What if θ was 45° instead?"),
        (r"What if $\theta = 45^{\circ}$?", "What if θ = 45°?"),
        # Prose and code about LaTeX keep their backslashes: only maths is read.
        (r"How do I write \alpha in LaTeX?", r"How do I write \alpha in LaTeX?"),
        (r"How do I use \text{} in LaTeX?", r"How do I use \text{} in LaTeX?"),
        (r"What does `$\theta$` print?", r"What does `$\theta$` print?"),
        (r"What if $m = 2\,\mathrm{kg}$?", "What if m = 2 kg?"),
        (r"What if $x \leq 3$?", "What if x ≤ 3?"),
        # What only maths can draw stays as written, for the phone to typeset.
        (r"What if $v_f$ was 30 m/s?", r"What if $v_f$ was 30 m/s?"),
        (r"Why is $\frac{1}{2}$ the answer?", r"Why is $\frac{1}{2}$ the answer?"),
        (r"What if $g$ was $1.6\text{ m/s}^2$?", r"What if $g$ was $1.6\text{ m/s}^2$?"),
        (r"What if $x^2$ was $\pi$?", r"What if $x^2$ was π?"),
        ("What if the incline was 60°?", "What if the incline was 60°?"),
    ],
)
def test_plain_follow_up_writes_each_named_character(written: str, shown: str) -> None:
    assert plain_follow_up(written) == shown


def test_a_follow_up_chip_never_shows_latex_source() -> None:
    kept = accepted_questions(
        _INCLINE,
        [
            r"What if $\theta$ was $45^\text{\textdegree}$ instead?",
            "How far does it slide in 2 s?",
        ],
    )
    assert kept[0] == "What if θ was 45° instead?"
    assert not any("\\" in question for question in kept)


_SHIRT = (
    "A shirt costs $40 and is on sale for 25% off. Then 8% sales tax is added. "
    "What is the final price?"
)


@pytest.mark.parametrize(
    ("written", "shown"),
    [
        # A backslash the model typed as a character before a command's own (2026-12-01).
        (
            r"What if $discount_{rate} = 30\text{\textbackslash}\text%$?",
            r"What if $discount_{rate} = 30\%$?",
        ),
        (r"What if $price = 50\text{\textbackslash}\text USD$?", "What if price = 50 USD?"),
        (r"What if $r = 5\textbackslash{}\%$?", "What if r = 5%?"),
        (r"What if $m = 3\text kg$?", "What if m = 3 kg?"),
    ],
)
def test_plain_follow_up_repairs_a_typed_backslash(written: str, shown: str) -> None:
    assert plain_follow_up(written) == shown


def test_a_chip_gets_the_reply_body_s_treatment() -> None:
    """The chips under Free's shirt reply read ``What if $discount_{rate} =
    30\\text{\\textbackslash}\\text%$?``: repaired, its word symbol upright as in the reply,
    and a chip whose maths TeX refuses is left out."""
    kept = accepted_questions(
        _SHIRT,
        [
            r"What if $discount_{rate} = 30\text{\textbackslash}\text%$?",
            "How does tax apply to the discounted price?",
            r"What if $price = 50\text{\textbackslash}\text USD$?",
            r"What if $\frac{1}{2$ of the price was taken off?",
        ],
    )
    assert kept == [
        r"What if $\text{discount}_{\text{rate}} = 30\%$?",
        "How does tax apply to the discounted price?",
        "What if price = 50 USD?",
    ]
    assert not any("textbackslash" in question for question in kept)


@pytest.mark.parametrize(
    ("question", "plain"),
    [
        # A bare \circ is a degree in a follow-up question (maths' reader calls it ∘).
        (r"What if $\theta$ was 30$\circ$?", "What if θ was 30°?"),
        # Every Greek letter reads, Γ included (the question reader keeps its own few).
        (r"Why is $\Gamma$ constant?", "Why is Γ constant?"),
    ],
)
def test_a_follow_up_reads_a_bare_circ_and_every_greek_letter(question: str, plain: str) -> None:
    assert plain_follow_up(question) == plain
