"""A worked reply's result comes after its working, never above it: not as a guess
(2026-10-30), and not said early either (2026-11-07). The working's own last line, worked
to its value, stays above the card (2026-11-11)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.modules.chat.finalize.finalize_passes import FINALIZE_PASSES
from app.modules.chat.quality import _collect_format_signals
from app.modules.chat.worked.worked_lead import drop_guessed_lead, drop_restated_tail

_WORKED = (
    "**Given**\n$m_1 = 160\\ \\text{kg}$\n\n**Formula**\n$E = \\frac{1}{2}Mv^2$\n\n"
    "**Answer**\n\n```answer\n$E_1 : E_2 = 4 : 5$\n```\n"
)


@pytest.mark.parametrize(
    "lead",
    [
        "The ratio of fuel used on the first day to the second day is **5: 7**\n\n",
        "The car covers **290 m** in total.\n\n",
        "The time of contact is **0.054 s**.\n\n",
    ],
)
def test_a_number_above_the_working_goes(lead: str) -> None:
    assert drop_guessed_lead(lead + _WORKED) == _WORKED


@pytest.mark.parametrize("heading", ["Required", "Find"])
def test_a_number_above_a_working_that_opens_on_what_is_asked_goes(heading: str) -> None:
    # A follow-up may skip Given; what is asked (Find, in an older reply) opens the working.
    worked = f"**{heading}**\n$t$\n\n**Answer**\n\n```answer\n$t = 200\\ \\text{{s}}$\n```\n"
    assert drop_guessed_lead("The bus takes **150 s**.\n\n" + worked) == worked


def test_a_heading_or_a_photo_above_the_working_stays() -> None:
    text = "[Image: /attachments/a1b2/file]\n\n## Stage 1\n\nAtomic structure of Mg\n\n" + _WORKED
    assert drop_guessed_lead(text) == text


def test_only_the_guess_goes_from_a_lead_with_a_heading() -> None:
    text = "## Stage 1\n\nThe car covers **290 m**.\n\n" + _WORKED
    assert drop_guessed_lead(text) == "## Stage 1\n\n" + _WORKED


@pytest.mark.parametrize(
    "text",
    [
        # No card: the lead may be the only place the answer is.
        "The car covers **310 m**.\n\n**Given**\n$u = 0$\n",
        # A long lead is an answer of its own, not a guess.
        " ".join(["word"] * 70) + " 12 m\n\n" + _WORKED,
        # A Given in a code example is not the reply's working.
        "Use 3 workers.\n\n```md\n**Given**\n```\n\n```answer\n3\n```\n",
        # No number above the working.
        "Here is the working.\n\n" + _WORKED,
    ],
)
def test_anything_else_is_left_alone(text: str) -> None:
    assert drop_guessed_lead(text) == text


def test_a_photo_fence_above_the_working_stays() -> None:
    text = "```photo\nEiffel Tower 1889\n```\n\n" + _WORKED
    assert drop_guessed_lead(text) == text


_CAR = (
    "**Given**\n$u = 0$, 100 m, 5 s, 2 m/s²\n\n**Answer**\n\n```answer\n$s = 25\\ \\text{m}$\n```\n"
)


@pytest.mark.parametrize(
    "lead",
    [
        # Review (2026-10-30): a lead the working agrees with is the reader's, not a guess.
        "No, the student is wrong: the car does not reach 100 m in 5 s.",
        "(a) The acceleration is 2 m/s².",
        "Warning: never connect 230 V mains directly.",
        "![diagram](https://x/1.png)",
        "$$v = \\sqrt{2gh}$$",
        "- step 1 of 3",
        "Let's find how far the car goes in 5 s.",
    ],
)
def test_a_lead_that_states_no_result_stays(lead: str) -> None:
    text = f"{lead}\n\n{_CAR}"
    assert drop_guessed_lead(text) == text


@pytest.mark.parametrize(
    "lead",
    [
        "**s = 25 m**",
        "The car covers **25 m** (0.025 km).",
        "The car travels **25 m** before it stops, here is why:",
    ],
)
def test_the_answer_said_above_the_working_goes(lead: str) -> None:
    # Right but early: the card under the working says it, once, as a textbook does.
    assert drop_guessed_lead(f"{lead}\n\n{_CAR}") == _CAR


_SOLVE_X = "**Given**\n$5x - 3 = 12$\n\n**Answer**\n\n```answer\nverified: false\nx = 3\n```\n"


@pytest.mark.parametrize(
    ("lead", "worked"),
    [
        # Review (2026-11-07): a digit the card shares is not the card's result.
        ("Let's solve 5x - 3 = 12 for x.", _SOLVE_X),
        ("The car is 100 m from the wall when it brakes.", _CAR),
    ],
)
def test_a_lead_sharing_a_number_with_the_card_stays(lead: str, worked: str) -> None:
    text = f"{lead}\n\n{worked}"
    assert drop_guessed_lead(text) == text


def test_the_cards_statement_must_stand_whole() -> None:
    # "x = 30" does not say x = 3, nor "125 m" 25 m; both are numbers the working holds.
    worked = "**Given**\n$x = 30$, 125 m\n\n**Answer**\n\n```answer\nverified: true\nx = 3\n```\n"
    for lead in ("Start from **x = 30**.", "The track is **125 m** long."):
        text = f"{lead}\n\n{worked}"
        assert drop_guessed_lead(text) == text


@pytest.mark.parametrize(
    "heading",
    [
        "## Q7",
        "**Ex 4**",
        "## Set B2",
        "**Stage 1**",
        # Review (2026-11-07): a number followed by words still names a part.
        "## Chapter 4 Kinematics",
        "**Step 1 of 3**",
        "## Question 12 Part b",
        # Review (2026-11-07): the word after the number is no unit.
        "## Section 2 Forces",
        "## Problem 3 Heat",
    ],
)
def test_a_short_heading_with_a_number_stays(heading: str) -> None:
    # Review (2026-11-07): a heading names a part; its number is no stated result.
    text = f"{heading}\n\n{_CAR}"
    assert drop_guessed_lead(text) == text


@pytest.mark.parametrize("lead", ["## 25 m", "**Answer: 9.8 m/s²**", "**42 km/h**"])
def test_a_bold_line_ending_on_a_unit_says_a_value(lead: str) -> None:
    # A heading that ends on a number and a unit states it; one the working lacks goes.
    worked = "**Given**\n$d = 120$ m, $t = 12$ s\n\n```answer\nverified: false\nv = 10\\,\\mathrm{m/s}\n```\n"
    assert drop_guessed_lead(f"{lead}\n\n{worked}") == worked


def test_a_models_bold_answer_over_its_steps_goes() -> None:
    # Live, 2026-11-07: "**x = 3**" over Given, Required, Solution and a card of x = 3.
    worked = (
        "**Given**\n$5 x - 3 = 12$\n\n**Required**\n$x = ?$\n\n**Solution**\n\n"
        "**1. Add 3 to both sides** (addition property of equality)\n$5 x - 3 + 3 = 12 + 3$\n"
        "$5 x = 15$\n\n**2. Divide both sides by 5**\n$x = 3$\n\n**Answer**\n\n"
        "```answer\nverified: false\nx = 3\n```\n"
    )
    assert drop_guessed_lead("**x = 3**\n\n" + worked) == worked


def test_a_ratio_is_compared_as_a_pair() -> None:
    worked = "**Working**\n$E_1 = 80v^2$, $E_2 = 100v^2$\n\n```answer\n$E_1 : E_2 = 4 : 5$\n```\n"
    assert drop_guessed_lead("**The ratio is 1 : 5.**\n\n" + worked) == worked


# The worked layout's cards as finalize lands them (``check_working``).
_DISPLACEMENT = (
    "**Required**  \n$s$ (displacement)\n\n**Answer**\n\n"
    "```answer\nverified: false\ns = 2400\\,\\mathrm{m}\\ \\text{east}\n```"
)
_DISPLACEMENT_ASKED = (
    "A car moves at a speed of 20m/s for 120 seconds due East. What is the displacement?"
)
_CAR_AND_TRAIN = (
    "**Required**  \n(a) $v$ (speed of the car)  \n(b) $v$ (speed of the train)\n\n"
    "**Solution**\n\n**(a) speed of the car**\n\n**Answer (a)**\n\n"
    "```answer\nverified: false\n20\\,\\mathrm{m/s}\n```\n\n---\n\n"
    "**(b) speed of the train**\n\n**Answer (b)**\n\n"
    "```answer\nverified: false\n30\\,\\mathrm{m/s}\n```"
)
_CAR_AND_TRAIN_ASKED = (
    "A car goes 100 m in 5 s; find its speed. A train goes 300 m in 10 s; find its speed."
)


@pytest.mark.parametrize(
    ("worked", "asked", "tail"),
    [
        (_DISPLACEMENT, _DISPLACEMENT_ASKED, "The displacement of the car is **2400 m** due East."),
        (_DISPLACEMENT, _DISPLACEMENT_ASKED, "So the displacement is $s = 2400\\,\\mathrm{m}$."),
        (
            _CAR_AND_TRAIN,
            _CAR_AND_TRAIN_ASKED,
            "The car's speed is **20 m/s**, and the train's speed is **30 m/s**.",
        ),
    ],
)
def test_a_one_line_summary_after_the_cards_stays(worked: str, asked: str, tail: str) -> None:
    """The owner (2026-11-12, and 2026-11-22: "yes"): one line gathering the cards stays, even
    when it only repeats their numbers."""
    text = f"{worked}\n\n{tail}\n"
    assert drop_restated_tail(text, asked) == text


def test_restatements_before_the_summary_go() -> None:
    """Two paragraphs saying the cards again: the first goes, the closing line stays."""
    tail = "The speed of the car is 20 m/s.\n\nThe speed of the train is 30 m/s."
    out = drop_restated_tail(f"{_CAR_AND_TRAIN}\n\n{tail}\n", _CAR_AND_TRAIN_ASKED)
    assert out == f"{_CAR_AND_TRAIN}\n\nThe speed of the train is 30 m/s.\n"


@pytest.mark.parametrize(
    ("worked", "asked", "tail"),
    [
        # A caveat, a number of its own, a comparison, a direction the card lacks.
        (_DISPLACEMENT, _DISPLACEMENT_ASKED, "This assumes the car keeps a constant speed."),
        (_CAR_AND_TRAIN, _CAR_AND_TRAIN_ASKED, "The train is faster by 10 m/s."),
        (_CAR_AND_TRAIN, _CAR_AND_TRAIN_ASKED, "At 30 m/s the train is faster than the car."),
        (
            _DISPLACEMENT.replace("\\ \\text{east}", ""),
            "A car moves at 20 m/s for 120 s. What is its displacement?",
            "The displacement is 2400 m east.",
        ),
        # Not a sentence: a list, a heading.
        (_CAR_AND_TRAIN, _CAR_AND_TRAIN_ASKED, "- car: 20 m/s\n- train: 30 m/s"),
    ],
)
def test_a_tail_saying_something_new_stays(worked: str, asked: str, tail: str) -> None:
    text = f"{worked}\n\n{tail}\n"
    assert drop_restated_tail(text, asked) == text


def test_a_picture_after_a_summary_stays_and_so_does_the_summary() -> None:
    graph = '```graph\n{"type": "function", "expr": "20*t"}\n```'
    text = f"{_DISPLACEMENT}\n\nThe displacement is 2400 m east.\n\n{graph}\n"
    assert drop_restated_tail(text, _DISPLACEMENT_ASKED) == text


def test_a_reply_without_a_card_is_unchanged() -> None:
    text = "**Answer**\n\n$s = 2400$\n\nThe displacement is 2400 m.\n"
    assert drop_restated_tail(text, _DISPLACEMENT_ASKED) == text


def _card(value: str) -> str:
    return f"**Answer**\n\n```answer\nverified: true\n{value}\n```\n"


_DERIVATIVE = (
    "**1. Chain rule with inside $x^{2} + 1$** — Chain rule  \n"
    "$\\frac{d}{dx}\\left(\\ln{\\left(x^{2} + 1 \\right)}\\right) = \\frac{1}{x^{2} + 1} \\times 2 x$  \n"
    "$= \\frac{2 x}{x^{2} + 1}$\n\n" + _card("\\frac{2 x}{x^{2} + 1}")
)
_NACL = (
    "**Substitution**  \n$m = (0.5\\,\\mathrm{mol})(58.440\\,\\mathrm{g/mol})$  \n"
    "$m = 29.2\\,\\mathrm{g}$\n\n" + _card("m(\\mathrm{NaCl}) = 29.2\\,\\mathrm{g}")
)
_INTEGRAL = (
    "**3. Integrate what is left**  \n$\\int \\cos{\\left(x \\right)}\\,dx = \\sin{\\left(x \\right)}$\n\n"
    "**4. Combine**  \n$- x \\cos{\\left(x \\right)} + \\sin{\\left(x \\right)} + C$\n\n"
    + _card("- x \\cos{\\left(x \\right)} + \\sin{\\left(x \\right)} + C")
)
# The phone test of 2026-11-11: a verified cyclist and a model's train stopped one line short.
_CYCLIST = (
    "**Substitution**  \n$v = \\frac{45\\,\\mathrm{km}}{3\\,\\mathrm{h}}$  \n"
    "$v = 15\\,\\mathrm{km/h}$\n\n" + _card("15\\,\\mathrm{km/h}")
)
_TRAIN = "**Substitution**  \n$d = 60 \\times 4.5$  \n$d = 270\\,\\mathrm{mi}$\n\n" + _card(
    "270\\,\\mathrm{mi}"
)
_ROUNDED = "**Substitution**  \n$A = \\pi(3)^2 = 9\\pi \\approx 28.27$\n\n" + _card(
    "\\approx 28.27\\ \\mathrm{cm}^{2}"
)


def _worked_lead_pass(text: str) -> str:
    """The ``worked_lead`` finalize pass over ``text``."""
    step = next(item for item in FINALIZE_PASSES if item.name == "worked_lead")
    out = step.run(SimpleNamespace(text=text))  # type: ignore[arg-type]
    assert isinstance(out, str)
    return out


@pytest.mark.parametrize(
    ("worked", "last"),
    [
        (_CYCLIST, "$v = 15\\,\\mathrm{km/h}$"),
        (_TRAIN, "$d = 270\\,\\mathrm{mi}$"),
        (_NACL, "$m = 29.2\\,\\mathrm{g}$"),
        (_DERIVATIVE, "$= \\frac{2 x}{x^{2} + 1}$"),
        (_INTEGRAL, "**4. Combine**"),
        (_ROUNDED, "9\\pi \\approx 28.27$"),
    ],
)
def test_the_working_ends_on_its_value_above_the_card(worked: str, last: str) -> None:
    """Textbook form: the last line worked to its value, then the boxed answer. Dropped as
    the card's restatement from 2026-11-09, the working stopped one step short ("v = 45 km
    / 3 h", then the card) in the owner's phone test (2026-11-11)."""
    assert _worked_lead_pass(worked) == worked
    assert last in worked
    # The working reaching the card's value is the layout, not an answer said twice.
    assert not any(signal.code == "duplicate_answer" for signal in _collect_format_signals(worked))


def test_a_line_of_working_above_the_last_saying_the_card_is_still_flagged() -> None:
    """Only the working's last line, just above the card, says its value by design."""
    text = "**Substitution**  \n$v = 15\\,\\mathrm{km/h}$  \n$v = \\frac{45}{3}$\n\n" + _card(
        "15\\,\\mathrm{km/h}"
    )
    assert any(signal.code == "duplicate_answer" for signal in _collect_format_signals(text))


def test_prose_saying_the_cards_value_again_is_still_flagged() -> None:
    text = (
        "**Substitution**  \n$v = 15\\,\\mathrm{km/h}$\n\nSo v is 15\\,\\mathrm{km/h}.\n\n"
        + _card("15\\,\\mathrm{km/h}")
    )
    assert any(signal.code == "duplicate_answer" for signal in _collect_format_signals(text))


def test_a_heading_whose_lines_went_goes_with_them() -> None:
    """A reply in parts (2026-11-22): its closing "**Answer**" summary was a restatement and
    went, and the bare heading was left last."""
    # Two lines saying the cards again: no one-line summary, so it goes.
    recap = "The speed of the car is 20 m/s.\nThe speed of the train is 30 m/s."
    text = f"{_CAR_AND_TRAIN}\n\n**Answer**\n\n{recap}\n"
    assert drop_restated_tail(text, _CAR_AND_TRAIN_ASKED) == f"{_CAR_AND_TRAIN}\n"
    # A heading with something of its own under it stays.
    kept = f"{_CAR_AND_TRAIN}\n\n**Answer**\n\nThe train is faster by 10 m/s.\n"
    assert drop_restated_tail(kept, _CAR_AND_TRAIN_ASKED) == kept


def test_a_bold_summary_kept_after_a_recap_is_no_heading() -> None:
    """Review (#2527): "**Roots: 1 and 3**" after a recap is the summary itself, kept."""
    from app.modules.chat.worked.worked_lead import drop_recap_tail

    recap = "The car went 100 m in 5 s, so its speed is 20 m/s; the train 300 m in 10 s, 30 m/s."
    summary = "**Car 20 m/s, train 30 m/s**"
    text = f"{_CAR_AND_TRAIN}\n\n{recap}\n\n{summary}\n"
    assert drop_recap_tail(text, _CAR_AND_TRAIN_ASKED).rstrip().endswith(summary)


# The answer comes once, at the end, whatever words state it first (owner, 2026-11-30: "dont
# put answer before working"): a lead stating a number a card shows, one the question and
# its Given do not hold, is the result said before it is worked.
_CIRCLE = (
    "**Given**\nRadius ($r$) = 3 units\n\n**Required**\nArea ($A$)\n\n**Solution**\n\n"
    "**Substitution**\n$A = \\pi (3)^2 \\approx 28.27433$\n\n**Answer**\n\n"
    "```answer\nverified: true\n\\approx 28.27\\ \\mathrm{units}^{2}\n```\n"
)
_CIRCLE_ASKED = "find the area of a circle of radius 3 and show work"
_ROOTS = (
    "### Step 1: Factor the quadratic\n$x^2 - 5x + 6 = (x - 2)(x - 3) = 0$\n\n### Step 2: Each factor is "
    "zero\n$x = 2$ or $x = 3$\n\n**Answer**\n\n"
    "```answer\nverified: true\nx = 2 \\text{ or } x = 3\n```\n"
)
_ROOTS_ASKED = "Solve x² − 5x + 6 = 0 and explain"


@pytest.mark.parametrize(
    ("lead", "worked", "asked"),
    [
        ("The area of the circle is **28.27 square units**.", _CIRCLE, _CIRCLE_ASKED),
        ("It comes to about 28.27, as worked below.", _CIRCLE, _CIRCLE_ASKED),
        ("The solutions are **x = 2** and **x = 3**.", _ROOTS, _ROOTS_ASKED),
        ("**x = 2 or x = 3**", _ROOTS, _ROOTS_ASKED),
        ("- x = 2\n- x = 3", _ROOTS, _ROOTS_ASKED),
        ("Note: the area is about 28.27.", _CIRCLE, _CIRCLE_ASKED),
    ],
)
def test_the_result_said_above_the_working_goes_in_any_words(
    lead: str, worked: str, asked: str
) -> None:
    assert drop_guessed_lead(f"{lead}\n\n{worked}", question=asked) == worked


@pytest.mark.parametrize(
    ("lead", "worked", "asked"),
    [
        # Only the question's numbers: what is asked, not what was found.
        ("A circle of radius 3 has area $\\pi r^2$.", _CIRCLE, _CIRCLE_ASKED),
        ("Let's factor $x^2 - 5x + 6$.", _ROOTS, _ROOTS_ASKED),
        # No number at all, a note, a picture.
        ("A quadratic is solved by factoring.", _ROOTS, _ROOTS_ASKED),
        ("Note: π is taken as 3.14159.", _CIRCLE, _CIRCLE_ASKED),
        ("![circle](https://x/1.png)", _CIRCLE, _CIRCLE_ASKED),
    ],
)
def test_a_lead_stating_no_result_stays(lead: str, worked: str, asked: str) -> None:
    text = f"{lead}\n\n{worked}"
    assert drop_guessed_lead(text, question=asked) == text


def test_a_shared_number_from_the_givens_is_no_result() -> None:
    """With no question to read, the Given's own numbers are the data: "5x - 3 = 12" holds
    the 3 a card of x = 3 shows."""
    worked = (
        "**Given**\n$5x - 3 = 12$\n\n**Solution**\n$5x = 15$\n\n**Answer**\n\n"
        "```answer\nverified: false\nx = 3\n```\n"
    )
    text = f"Let's solve 5x - 3 = 12 for x.\n\n{worked}"
    assert drop_guessed_lead(text) == text
    assert drop_guessed_lead(f"So **x = 3**.\n\n{worked}") == worked


def test_the_pass_reads_the_question() -> None:
    """The question's own numbers are data, not a result: the lead stays only because the
    pass hands the question in (review of #2641)."""
    step = next(item for item in FINALIZE_PASSES if item.name == "worked_lead")
    reply = (
        "Let's solve 5x - 3 = 12.\n\n**Solution**\n$5x = 15$\n\n$x = 3$\n\n**Answer**\n\n"
        "```answer\nverified: false\nx = 3\n```\n"
    )

    def ran(question: str) -> str:
        ctx = SimpleNamespace(worked=None, user_message_content=question)
        out = step.run(SimpleNamespace(text=reply, ctx=ctx))  # type: ignore[arg-type]
        assert isinstance(out, str)
        return out

    assert ran("solve 5x - 3 = 12") == reply
    assert ran("") != reply


@pytest.mark.parametrize(
    ("lead", "worked", "asked"),
    [
        # A power of ten's 10 and a formula's 1/2 state no result (review of #2641).
        (
            "Using $G = 6.67 \\times 10^{-11}$.",
            "**Given**\n$m = 5$\n\n**Solution**\n$F = 6.67 \\times 10^{-11} \\times 25 = "
            "1.67 \\times 10^{-9}$\n\n**Answer**\n\n```answer\nverified: false\n"
            "1.67 \\times 10^{-9}\\,\\mathrm{N}\n```\n",
            "two 5 kg balls 1 m apart: the force?",
        ),
        (
            "We use $s = ut + \\frac{1}{2}at^2$.",
            "**Given**\n$a = 1$, $t = 2$\n\n**Solution**\n$s = \\frac{1}{2} \\times 1 \\times "
            "2^2 = 2$\n\n**Answer**\n\n```answer\nverified: false\ns = 2\\,\\mathrm{m}\n```\n",
            "from rest at 1 m/s^2 for 2 s, how far?",
        ),
        # A photo's turn: no numbers to tell the problem from its result.
        (
            "The image shows $2x + 3 = 7$.",
            "### Step 1: Subtract 3\n$2x = 4$\n\n**Answer**\n\n```answer\nverified: false\n"
            "x = 2\n```\n",
            "Solve the math problem in this image step by step.",
        ),
    ],
)
def test_a_method_or_a_read_problem_is_no_result(lead: str, worked: str, asked: str) -> None:
    text = f"{lead}\n\n{worked}"
    assert drop_guessed_lead(text, question=asked) == text


def test_the_question_s_exponent_is_its_data() -> None:
    """ "x^2 + x - 6" holds a 2: "has 2 solutions" states no result (review of #2641)."""
    text = (
        "This quadratic has 2 solutions.\n\n### Step 1: Factor\n$(x + 3)(x - 2) = 0$\n\n"
        "**Answer**\n\n```answer\nverified: false\nx = 2 \\text{ or } x = -3\n```\n"
    )
    assert drop_guessed_lead(text, question="solve x^2 + x - 6 = 0") == text


def test_a_photo_s_caption_is_no_data() -> None:
    """ "Solve question 4 in this photo": its 4 is no problem's number, so a lead stating
    the problem read from the photo stays (review of #2641)."""
    text = (
        "The image shows $2x + 3 = 7$.\n\n### Step 1: Subtract 3\n$2x = 4$\n\n**Answer**\n\n"
        "```answer\nverified: false\nx = 2\n```\n"
    )
    assert drop_guessed_lead(text, question="Solve question 4 in this photo", photo=True) == text
