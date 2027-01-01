"""Follow-up questions read as plain text: maths in characters, LaTeX source never.

Under "A 2 kg block slides down a frictionless 30 degree incline" the chip read "What if θ
was 45^\\textdegree instead?" (2026-11-08): the model copied the reply's LaTeX. Round 2
(2026-12-06) found it in ten chips ("What if $v_i = 20\\ \\text{m/s}$?") and two sums of
money closed up as maths ("instead of$100").
"""

from __future__ import annotations

import pytest

from app.modules.chat.related.latex import chip_text, plain_maths
from app.modules.chat.related.related_questions import accepted_questions

_INCLINE = "A 2 kg block slides down a frictionless 30 degree incline. Find its acceleration."


@pytest.mark.parametrize(
    ("written", "shown"),
    [
        (r"What if $\theta$ was $45^\text{\textdegree}$ instead?", "What if θ was 45° instead?"),
        (r"What if $\theta = 45^{\circ}$?", "What if θ = 45°?"),
        (r"What does `$\theta$` print?", r"What does `$\theta$` print?"),
        (r"What if $m = 2\,\mathrm{kg}$?", "What if m = 2 kg?"),
        (r"What if $x \leq 3$?", "What if x ≤ 3?"),
        (r"Why is $\frac{1}{2}$ the answer?", "Why is 1/2 the answer?"),
        (r"What if $g$ was $1.6\text{ m/s}^2$?", "What if g was 1.6 m/s²?"),
        (r"What if $x^2$ was $\pi$?", "What if x² was π?"),
        (r"What if $\sqrt{x} = 5$?", "What if √x = 5?"),
        (r"Why use $T = 2\pi\sqrt{m/k}$?", "Why use T = 2π√(m/k)?"),
        (r"Why is $[H^+] = 0.01$ for HCl?", "Why is [H⁺] = 0.01 for HCl?"),
        (r"What if $m(\text{C}_3\text{H}_8) = 11$ g?", "What if m(C₃H₈) = 11 g?"),
        ("What is x^2 + 1?", "What is x² + 1?"),
        ("How does this extend to e^(2x)?", "How does this extend to e²ˣ?"),
        ("What if the incline was 60°?", "What if the incline was 60°?"),
        # A name in code and a lone caret are no maths.
        ("What does x_train hold?", "What does x_train hold?"),
        ("What does ^ do in Python?", "What does ^ do in Python?"),
        # Review (2026-12-06): the blank TeX drops after a name stays dropped.
        (r"Why is $\Delta H$ negative?", "Why is ΔH negative?"),
        (r"What if $\Delta t$ doubled?", "What if Δt doubled?"),
        (r"Why is $\sin^2 x + \cos^2 x = 1$?", "Why is sin² x + cos² x = 1?"),
        (r"Why is $\log_2 8 = 3$?", "Why is log₂ 8 = 3?"),
        (r"Why is the area $\pi r^2$?", "Why is the area πr²?"),
        (r"Why is $2 \times 3 = 6$?", "Why is 2 × 3 = 6?"),
        (r"Is $\alpha \text{ and } \beta$ one angle?", "Is α and β one angle?"),
        # Review round 2 (2026-12-06): a padded span pairs, as the phone reads it; a sign
        # goes with its power; ∂ closes on its letter.
        (r"What if $ \theta $ was 30 degrees?", "What if θ was 30 degrees?"),
        ("What if $ x^2 $ were 9?", "What if x² were 9?"),
        ("What does e^-x look like?", "What does e⁻ˣ look like?"),
        ("How does 2^-x decay?", "How does 2⁻ˣ decay?"),
        (r"What is $\partial f/\partial x$ here?", "What is ∂f/∂x here?"),
        # Review round 3: dollars pair left to right, as the phone pairs them; the words
        # between two spans are never one.
        (r"What if $\theta$ was $\pi/4$ instead?", "What if θ was π/4 instead?"),
        ("How does $F$ relate to $a$ here?", "How does F relate to a here?"),
        (r"Why is 2$\pi$ the period?", "Why is 2π the period?"),
        (r"What if $\theta $ was 30 degrees?", "What if θ was 30 degrees?"),
    ],
)
def test_a_chip_writes_its_maths_as_characters(written: str, shown: str) -> None:
    assert chip_text(written) == shown


@pytest.mark.parametrize(
    ("written", "shown"),
    [
        # Round 2, kebede #99, #100, #139, #160, #161 and jordan #22, #149, #150.
        (r"What if $v_i = 20\ \text{m/s}$?", "What if vᵢ = 20 m/s?"),
        (r"What if $v_0$ was 30 m/s?", "What if v₀ was 30 m/s?"),
        (r"Why use $2v_0$ instead of just $v_0$?", "Why use 2v₀ instead of just v₀?"),
        (r"What if $u = x^2$?", "What if u = x²?"),
        (r"How does this extend to $x^n$?", "How does this extend to xⁿ?"),
        (r"What if $dv = xe^x dx$?", "What if dv = xeˣ dx?"),
        (r"What if $R_1 = 4\text{ }Ω$ instead of 6 Ω?", "What if R₁ = 4 Ω instead of 6 Ω?"),
        (r"What if $R_2 = 4\text{ }Ω$?", "What if R₂ = 4 Ω?"),
        (
            r"Why does the derivative of $x^2$ match $2x$?",
            "Why does the derivative of x² match 2x?",
        ),
        (r"What if $v_0 = 10\text{ m/s}$?", "What if v₀ = 10 m/s?"),
        (r"What if $g = 10\text{ m/s}^2$?", "What if g = 10 m/s²?"),
        (r"What if $M = 100$ g/mol?", "What if M = 100 g/mol?"),
    ],
)
def test_the_round_2_chips_read_as_plain_text(written: str, shown: str) -> None:
    assert chip_text(written) == shown


@pytest.mark.parametrize(
    "written",
    [
        # A lettered subscript with no lowered form, a word as a subscript, a power on a
        # power: no characters write them, and the chip is left out.
        r"What if $v_f = 40\ \text{m/s}$?",
        r"What if $N_A$ was different?",
        r"What if the integrand was $4x e^{x^2}$?",
        r"How would you solve $\frac{1}{2} \frac{d}{dx} e^{x^2}$?",
        r"What if $discount_{rate} = 30\%$?",
        # LaTeX left in the words outside maths.
        r"What if $R_1$ was 4\,\Omega instead?",
        r"How do I write \alpha in LaTeX?",
    ],
)
def test_a_chip_with_no_plain_form_is_left_out(written: str) -> None:
    assert chip_text(written) is None


@pytest.mark.parametrize(
    "chip",
    [
        # Round 2, jordan #74 and #75: "$150 \text{instead} of$100", "instead of1200".
        "Is a monthly payment of $150 better than $100?",
        "Is a balance of $600 instead of $1200?",
        "Should I pay $50 each month instead of $100?",
        "How much total interest is paid with $100 payments?",
        # Review round 2: a dollar after a digit, or a padded one before a digit, opens no maths.
        "Which costs less, 20$/month or 5$/day?",
        "Can I pay $ 5 and $ 6 a week?",
    ],
)
def test_a_sum_of_money_keeps_its_dollars(chip: str) -> None:
    assert chip_text(chip) == chip
    assert accepted_questions("ok say i have 1200 on a card at 24% apr and pay 100 a month", [chip])


def test_maths_beside_money_is_still_read() -> None:
    assert chip_text("Is $5 a lot for $x^2$ apples?") == "Is $5 a lot for x² apples?"


def test_a_follow_up_chip_never_shows_latex_source() -> None:
    kept = accepted_questions(
        _INCLINE,
        [
            r"How fast is it when $\theta$ is $45^\text{\textdegree}$?",
            "How far does it slide in 2 s?",
        ],
    )
    assert kept[0] == "How fast is it when θ is 45°?"
    assert not any("\\" in question or "$" in question for question in kept)


@pytest.mark.parametrize(
    ("written", "shown"),
    [
        # A backslash the model typed as a character before a command's own (2026-12-01).
        (r"$price = 50\text{\textbackslash}\text USD$", "price = 50 USD"),
        (r"$r = 5\textbackslash{}\%$", "r = 5%"),
        (r"$m = 3\text kg$", "m = 3 kg"),
        # A bare \circ is a degree in a follow-up question (maths' reader calls it ∘), and
        # every Greek letter reads, Γ included.
        (r"30\circ", "30°"),
        (r"\Gamma", "Γ"),
    ],
)
def test_plain_maths_repairs_a_typed_backslash(written: str, shown: str) -> None:
    assert plain_maths(written.strip("$")) == shown


def test_a_chip_gets_the_reply_body_s_treatment() -> None:
    """The chips under Free's shirt reply read ``What if $discount_{rate} =
    30\\text{\\textbackslash}\\text%$?``: a word lowered has no plain form, so it goes, and
    a chip whose maths is broken goes too."""
    shirt = (
        "A shirt costs $40 and is on sale for 25% off. Then 8% sales tax is added. "
        "What is the final price?"
    )
    kept = accepted_questions(
        shirt,
        [
            r"What if $discount_{rate} = 30\text{\textbackslash}\text%$?",
            "How does tax apply to the discounted price?",
            r"Find the sale tax when $price = 50\text{\textbackslash}\text USD$",
            r"What if $\frac{1}{2$ of the price was taken off?",
        ],
    )
    assert kept == [
        "How does tax apply to the discounted price?",
        "Find the sale tax when price = 50 USD",
    ]


def test_a_chip_is_held_to_the_user_s_words_as_written() -> None:
    """Review (2026-12-06): read on the chip's x², the user's "x^2" was no repeat and no
    anchor. Their own question is no chip, and a chip on their x^2 keeps its anchor."""
    assert accepted_questions(
        "What is the derivative of x^2 + 3x?",
        [
            "What is the derivative of x^2 + 3x?",
            "What is the derivative of x^3?",
            "Why is the derivative of 3x just 3?",
            "How do you find the second derivative?",
        ],
    ) == [
        "What is the derivative of x³?",
        "Why is the derivative of 3x just 3?",
        "How do you find the second derivative?",
    ]
    kept = accepted_questions(
        "Solve x^2 + 5x + 6 = 0",
        [
            "How do you factor $x^2 + 5x$?",
            "Why does $x^2$ have two roots here?",
            "Solve x² - 5x + 6 = 0 by factoring",
        ],
    )
    assert kept == [
        "How do you factor x² + 5x?",
        "Why does x² have two roots here?",
        "Solve x² - 5x + 6 = 0 by factoring",
    ]
