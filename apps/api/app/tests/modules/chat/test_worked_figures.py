"""A worked answer's card shows its value by the one rule (``services.stem.rounding_rule``).

phys30 (2026-11-16): "29.008 N" on a card. Review of the first fix: rounding from the
working rewrote exact values on every worked block ("6185 students" became 6190, "3 groups
of 40 from 130" became 3.25): a whole number stays whole. The owner's standard (2026-11-18):
two decimal places, zeros kept, at least three figures, every subject; a decimal card the
working's last line writes more finely takes that value first, so the zeros are never padding
over digits the working has (physics QA round, 2026-12-01).
"""

from __future__ import annotations

import re

import pytest

from app.modules.chat.worked.worked_asks import fitted
from app.modules.chat.worked.worked_figures import card_answer, finer_answer
from app.modules.chat.worked.worked_render import WorkedLayout, render_worked
from app.modules.chat.worked.worked_solution import Answer, assemble, read_record


@pytest.mark.parametrize(
    ("value", "note", "card", "kept_note"),
    [
        ("29.008", "", "29.01", ""),
        ("5.488", "down", "5.49", "down"),
        ("2.4499", "to 4 s.f.", "2.45", ""),
        ("1.4142", "", "1.41", ""),
        # Two places, zeros kept; a whole number exact as written.
        ("3.2", "to 2 s.f.", "3.20", ""),
        ("3.24", "", "3.24", ""),
        ("4.8", "away from the wall", "4.80", "away from the wall"),
        ("96", "", "96", ""),
        ("4186", "", "4186", ""),
        ("65536", "", "65536", ""),
        ("6185", "", "6185", ""),
        # A carry into the next place (Gemini on #2489): the figure count holds.
        ("9.996", "", "10.00", ""),
        ("-9.996", "", "-10.00", ""),
        ("0.09996", "", "0.100", ""),
        ("0.0009996", "", "1.00 \\times 10^{-3}", ""),
        ("99.96", "", "99.96", ""),
        ("999.6", "", "999.60", ""),
    ],
)
def test_a_card_rounds_once_by_the_rule(value: str, note: str, card: str, kept_note: str) -> None:
    out = card_answer(Answer(symbol="F", value=value, unit="N", note=note))
    assert (out.value, out.note) == (card, kept_note)


@pytest.mark.parametrize("value", ["\\frac{1}{2}", "9.79 \\times 10^{5}", "x + 2"])
def test_a_card_that_is_no_plain_decimal_stays(value: str) -> None:
    answer = Answer(symbol="v", value=value, unit="m/s")
    assert card_answer(answer) == answer


def _rendered(records: list[str], *, physics: bool) -> str:
    solution = assemble([record for line in records if (record := read_record(line)) is not None])
    return render_worked(solution, WorkedLayout(law_heading=physics))


@pytest.mark.parametrize(
    ("working", "answer", "shown"),
    [
        # The review's repros: exact values, floor and ceiling answers, money, a molar mass.
        ("n = 1237 \\times 5 = 6185", "n | 6185 | students", "6185"),
        ("y = 2026 + 5 = 2031", "y | 2031 |", "2031"),
        ("n = 2^{16} = 65536", "n | 65536 |", "65536"),
        ("E = 1 \\times 4186 \\times 1 = 4186", "E | 4186 | J", "4186"),
        ("C = 1234.56", "C | 1234.56 | dollars", "1234.56"),
        ("M = 180.156", "M | 180.156 | g/mol", "180.16"),
        ("g = \\frac{130}{40} = 3.25", "g | 3 | groups", "3"),
        ("p = \\frac{5}{2} = 2.5", "p | 2 | pieces", "2"),
        ("t = \\frac{20}{3} = 6.67", "t | 7 | trips", "7"),
    ],
)
def test_a_card_outside_physics_follows_the_rule_and_keeps_its_counts(
    working: str, answer: str, shown: str
) -> None:
    text = _rendered([f"substitution: {working}", f"answer: {answer}"], physics=False)
    card = text.split("**Answer**")[-1]
    assert re.search(rf"(?<![\d.]){re.escape(shown)}(?![\d.])", card), card


def test_a_physics_card_rounds_its_working_s_value_once() -> None:
    """Under the two-places rule a card of 3.2 N padded to 3.20 N gave figures the working
    contradicts; the card rounds the working's 3.2439 once, as ``card_numbers`` does for any
    card it can still read as a rounding (physics QA round, 2026-12-01: "ω ≈ 31.416 rad/s"
    carded 31.40 rad/s, and "T = 5547.1 s" carded 92.50 min for 92.45)."""
    text = _rendered(
        ["substitution: T = 3.2439\\,\\mathrm{N}", "answer: T | 3.2 | N"], physics=True
    )
    assert "3.24" in text.split("**Answer**")[-1]


@pytest.mark.parametrize(
    ("last", "value", "unit", "card"),
    [
        ("\\omega \\approx 31.416\\,\\text{rad/s}", "31.4", "rad/s", "31.416"),
        ("T = 5547.1\\,\\mathrm{s}", "92.5", "min", "92.4517"),
        ("v \\approx 12.566\\,\\text{m/s}", "12.6", "m/s", "12.566"),
        # Review of #2679: the value after the last relation, never an earlier one's; a value
        # of 10⁴ or more keeps every digit before the point.
        (
            "v = r\\omega = 0.40 \\times 31.416 \\approx 12.566\\,\\text{m/s}",
            "12.6",
            "m/s",
            "12.566",
        ),
        ("T = 2 \\times 3.1416 \\times 883 \\approx 5547.6\\,\\mathrm{s}", "92.5", "min", "92.46"),
        ("E = 45678.27\\,\\mathrm{J}", "45678.3", "J", "45678.27"),
        ("E = 45678.25\\,\\mathrm{J}", "45678.3", "J", "45678.25"),
        ("E = 1234567.89\\,\\mathrm{J}", "1234567.9", "J", "1234567.89"),
        ("t = 761300.4\\,\\mathrm{s}", "12688.3", "min", "12688.34"),
        # As written: a value the working does not round to, another kind, a count, an
        # exact form, money, the same value.
        ("x = 4.6\\,\\mathrm{m}", "4.0", "m", "4.0"),
        ("x = 3.512\\,\\mathrm{s}", "3.5", "m", "3.5"),
        ("n = 4.6", "5", "", "5"),
        ("\\omega = 10\\pi", "31.4", "rad/s", "31.4"),
        ("C = 12.344", "12.3", "dollars", "12.3"),
        ("C = 12.344\\,\\text{dollars}", "12.34", "dollars", "12.34"),
        ("C = 12.344\\,\\text{USD}", "12.34", "USD", "12.34"),
        ("a = 2.5\\,\\mathrm{m/s^2}", "2.5", "m/s^2", "2.5"),
    ],
)
def test_a_card_takes_the_value_its_working_ends_on_more_finely(
    last: str, value: str, unit: str, card: str
) -> None:
    assert finer_answer(Answer(symbol="x", value=value, unit=unit), [last]).value == card


def test_a_ph_keeps_its_concentration_s_figures() -> None:
    """A pH's decimals are the figures of the concentration it came from: the working's
    2.8761 never replaces a card of 2.88 (review of #2679)."""
    answer = Answer(symbol="pH", value="2.88", unit="")
    assert finer_answer(answer, ["pH = -\\log(1.33\\times10^{-3}) = 2.8761"]) == answer


def test_a_part_worked_in_stages_rounds_its_last_stage_s_value() -> None:
    """Review of #2679: a part whose working runs in stages (a circumference, then the
    period from it) padded 92.5 min to 92.50 for a working of 5547.6 s (92.46 min)."""
    block = [
        "required: v | orbital speed",
        "required: T | period",
        "formula: Orbital speed | v = \\sqrt{\\frac{GM}{r}}",
        "substitution: v = \\sqrt{\\frac{3.98\\times10^{14}}{6.77\\times10^{6}}} = 7667.6\\,\\mathrm{m/s}",
        "answer: v | 7667.6 | m/s",
        "formula: Circumference | C = 2\\pi r",
        "substitution: C = 2\\pi(6.77\\times10^{6}) = 4.2537\\times10^{7}\\,\\mathrm{m}",
        "formula: Period | T = \\frac{C}{v}",
        "substitution: T = \\frac{4.2537\\times10^{7}}{7667.6} = 5547.6\\,\\mathrm{s}",
        "answer: T | 92.5 | min",
    ]
    solution = fitted([record for line in block if (record := read_record(line)) is not None])
    assert solution.parts[-1].then, "the period's part is worked in stages"
    text = render_worked(solution, WorkedLayout(law_heading=True))
    assert "92.46" in text and "92.50" not in text


@pytest.mark.parametrize("unit", ["$", "dollars", "USD", "€", "£", "cents", "\\$"])
def test_a_sum_of_money_is_never_rounded(unit: str) -> None:
    """Gemini on #2489: an electricity bill of $12.34 is exact to the cent."""
    answer = Answer(symbol="C", value="1234.56", unit=unit)
    assert card_answer(answer) == answer


@pytest.mark.parametrize(
    ("value", "unit", "card"),
    [("12.345", "kWh", "12.35"), ("29.008", "pounds", "29.01"), ("29.008", "lb", "29.01")],
)
def test_a_measured_quantity_still_rounds(value: str, unit: str, card: str) -> None:
    """Claude on #2489: "pounds" is a force or a mass in physics, rounded as one."""
    assert card_answer(Answer(symbol="F", value=value, unit=unit)).value == card


@pytest.mark.parametrize(
    ("question", "value", "card"),
    [
        ("Find the force, to 4 s.f.", "12.3456", "12.35"),
        ("Find the force, to 4 s.f.", "12.35", "12.35"),
        ("Find the force to 2 d.p.", "12.3456", "12.35"),
        ("Find the force to 2 decimal places.", "1.5", "1.50"),
        ("Find the force to the nearest tenth.", "29.008", "29.0"),
        ("Find the force.", "12.3456", "12.35"),
    ],
)
def test_a_card_keeps_the_precision_the_question_asks(question: str, value: str, card: str) -> None:
    """Claude on #2489: "to 4 s.f." came back to 3, its note dropped."""
    from app.services.stem.rounding_rule import RULE, rounding_asked

    asked = rounding_asked(question)
    answer = Answer(symbol="F", value=value, unit="N", note="to 4 s.f.")
    out = card_answer(answer, asked)
    assert out.value == card
    if asked != RULE:
        assert out.note == "to 4 s.f."


@pytest.mark.parametrize(
    ("question", "asked"),
    [
        ("Find the force to 3 s.f.", (3, -1)),
        ("Find the force to 3 sf", (3, -1)),
        ("Find the force to 3 S.F.", (3, -1)),
        ("Find the force to 2 d.p.", (0, 2)),
        # Gemini on #2489: a sentence's stop and a line break are no abbreviation's.
        ("The force acts from t = 0 to 1 s. F(t) = 5t^2 N. Find the impulse.", (0, -1)),
        ("The force acts from t = 0 to 1 s\nf = 5 N on the block.", (0, -1)),
    ],
)
def test_the_asked_precision_is_read_on_one_line(question: str, asked: tuple[int, int]) -> None:
    from app.services.stem.school_rounding import asked_rounding

    figures, places, _ = asked_rounding(question)
    assert (figures, places) == asked


def test_a_precision_beyond_what_a_card_keeps_leaves_the_value() -> None:
    """Gemini on #2489: "to 30 d.p." asked Decimal for more digits than it holds."""
    answer = Answer(symbol="F", value="1.23456789", unit="N")
    from app.services.stem.rounding_rule import Precision

    assert card_answer(answer, Precision(places=30)) == answer
    assert card_answer(answer, Precision(figures=40)) == answer


def test_a_card_in_parts_rounds_its_part_s_working_too() -> None:
    """Review of #2679: the two live repros were questions in parts, which render each
    part's card apart from the one-part path."""
    text = _rendered(
        [
            "part: a | Angular speed",
            "substitution: \\omega \\approx 31.416\\,\\text{rad/s}",
            "answer: \\omega | 31.4 | rad/s",
            "part: b | Linear speed",
            "substitution: v \\approx 12.566\\,\\text{m/s}",
            "answer: v | 12.6 | m/s",
        ],
        physics=True,
    )
    assert "31.42" in text and "12.57" in text
    assert "31.40" not in text and "12.60" not in text


@pytest.mark.parametrize(
    ("answer", "card"),
    [
        ("v^2 | u^2 + 2as |", "$v^2 = u^2 + 2as$"),
        ("I | \\frac{1}{2}MR^2 |", "$I = \\frac{1}{2}MR^2$"),
        ("a | 2.5 | m/s^2", "$2.50\\,\\mathrm{m/s²}$"),
        # Review of #2681: a value that already says what it is, or a number with its own
        # unit, is never given its symbol again.
        ("F_{net} | F_{net} = ma |", "$F_{net} = ma$"),
        ("v | v \\approx 3.2 | m/s", "$v \\approx 3.2$"),
        ("F | 20 N |", "$20 N$"),
        # Review of #2681: a result opening on its coefficient is still in symbols, and a
        # relation says what it is.
        ("T | 2\\pi\\sqrt{L/g} | s", "$T = 2\\pi\\sqrt{L/g}$"),
        ("v | 2\\sqrt{gh} |", "$v = 2\\sqrt{gh}$"),
        ("A | 4\\pi r^2 |", "$A = 4\\pi r^2$"),
        ("v^2 | 2gh |", "$v^2 = 2gh$"),
        ("\\mu_s | \\mu_s \\geq \\tan\\theta |", "$\\mu_s \\geq \\tan\\theta$"),
        ("v | v < \\sqrt{gR} |", "$v < \\sqrt{gR}$"),
        ("x | x >= 2 |", "$x >= 2$"),
        # Review of #2681 (round 2): an "=" in an index or a limit sets nothing; a number in
        # powers of ten or with a thin space before its unit stays bare.
        ("I | \\sum_{i=1}^{n} m_i r_i^2 |", "$I = \\sum_{i=1}^{n} m_i r_i^2$"),
        ("W | \\int_{x=0}^{L} F\\,dx |", "$W = \\int_{x=0}^{L} F\\,dx$"),
        ("F | 1.5 \\times 10^3 N |", "$1.5 \\times 10^3 N$"),
        ("a | 9.8 m/s² |", "$9.8 m/s²$"),
        ("F | 20\\,N |", "$20\\,N$"),
    ],
)
def test_a_physics_card_in_symbols_keeps_what_it_is(answer: str, card: str) -> None:
    """A derivation's card read "u^2 + 2as" for v² = u² + 2as (physics QA round,
    2026-12-01): a value in symbols keeps its symbol; a number stays bare under its law."""
    text = _rendered(["step: v^2 = u^2 + 2as", f"answer: {answer}"], physics=True)
    assert text.split("**Answer**")[-1].strip() == card


@pytest.mark.parametrize(
    ("answer", "card"),
    [
        ("\\mu_s | \\mu_s \\geq \\tan\\theta |", "$\\mu_s \\geq \\tan\\theta$"),
        ("x | x < 3 |", "$x < 3$"),
        ("T | 2\\pi\\sqrt{L/g} | s", "$T = 2\\pi\\sqrt{L/g}$"),
    ],
)
def test_a_card_outside_physics_never_sets_a_relation_equal_to_its_symbol(
    answer: str, card: str
) -> None:
    """Review of #2681: "\\mu_s = \\mu_s \\geq \\tan\\theta" set a relation equal to its own
    symbol on every card."""
    text = _rendered(["step: x = 1", f"answer: {answer}"], physics=False)
    assert text.split("**Answer**")[-1].strip() == card
