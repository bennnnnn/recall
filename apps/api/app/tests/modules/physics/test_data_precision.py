"""The data's significant figures are the values the solver read, as the question wrote them,
never any number the text holds (review of #2604: a list's "1." showed a checked 3.62 m/s as
"4 m/s")."""

from __future__ import annotations

import pytest

from app.modules.physics.data_precision import bound_figures, data_figures, graded_law
from app.modules.physics.extract import extract_physics_intent

_ASKED = "Give the answer to the correct number of significant figures."
_TROLLEY = f"A trolley travels 4.345 m in 1.20 s. What is its average speed? {_ASKED}"


@pytest.mark.parametrize(
    "written",
    [
        # The reviewer's input, and the same values with other numbers that are no data.
        f"1. {_TROLLEY}",
        f"Question 2: {_TROLLEY}",
        f"Exercise 4.3 {_TROLLEY}",
        f"Q7) {_TROLLEY}",
        f"{_TROLLEY} (Use v = 1/2 (u + v) only if it helps.)",
        f"Part 3 of 5: {_TROLLEY}",
    ],
)
def test_only_the_values_the_solver_read_count(written: str) -> None:
    intent = extract_physics_intent(_TROLLEY)
    assert intent is not None
    assert bound_figures(intent, written) == 3  # 4.345 m (4) and 1.20 s (3)


@pytest.mark.parametrize(
    ("question", "figures"),
    [
        (_TROLLEY, 3),
        (
            "A trolley travels a distance of 4.345 m in a time of 1.2 s. What is its average "
            f"speed? {_ASKED}",
            2,
        ),
        (
            "In 1.2 s a trolley covers 4.345 m. Using the right number of significant figures, "
            "what is its speed?",
            2,
        ),
        (
            "A TROLLEY TRAVELS 4.345 m IN 1.2 s. WHAT IS ITS AVERAGE SPEED, TO THE CORRECT NUMBER "
            "OF SIGNIFICANT FIGURES?",
            2,
        ),
    ],
)
def test_a_solved_question_gives_its_data_s_figures(question: str, figures: int) -> None:
    assert bound_figures(extract_physics_intent(question), question) == figures


def test_no_solve_no_data_figures() -> None:
    assert bound_figures(None, _TROLLEY) == 0


_FIGURES = " Give the answer to the correct number of significant figures."


@pytest.mark.parametrize(
    "question",
    [
        # The reviewer's input (round 2 of #2604): the solve stores a = -2.0, the scan +2.0.
        "A car at 25.0 m/s decelerates at 2.0 m/s² for 4.00 s. What is its final speed?",
        "A car moving at 25.0 m/s slows down at 2.0 m/s² for 4.00 s. Find its final speed.",
        "A train at 25.0 m/s has an acceleration of -2.0 m/s² for 4.00 s. What is its final "
        "velocity?",
        "A cyclist going 25.0 m/s brakes with a deceleration of 2.0 m/s² for 4.00 s. How fast "
        "is she going then?",
    ],
)
def test_a_value_stored_with_its_direction_s_sign_still_counts(question: str) -> None:
    question += _FIGURES
    assert bound_figures(extract_physics_intent(question), question) == 2  # 2.0 m/s²


@pytest.mark.parametrize(
    ("question", "figures"),
    [
        # 25 °C is 298 K, three figures with 2.50 L and 1.00 atm: 2.09 L (OpenStax).
        (
            "A gas occupies 2.50 L at 25 °C and 1.00 atm. What volume will it occupy at 100 °C "
            "and 1.50 atm?",
            3,
        ),
        # 27 °C is 300 K, known to the unit: three figures, never the rule's 1.02 by chance.
        ("How many moles of gas are in a 10.0 L tank at 2.50 atm and 27 °C?", 3),
        (
            "A gas occupies 4.0 L at 1.0 atm. What volume will it occupy at 2.5 atm if "
            "temperature is constant?",
            2,
        ),
        # A typed 300 K is three figures, as 27 °C is and as chemistry counts it (review).
        (
            "A gas occupies 2.500 L at 300 K. At constant pressure it is heated to 400 K. Its new volume?",
            3,
        ),
        # "1 atm" defines the state and limits nothing: 300 K and 400 K give three.
        (
            "A sealed container of gas at 27 °C and 1 atm is heated to 127 °C. Find the new pressure.",
            3,
        ),
    ],
)
def test_a_gas_law_s_card_keeps_its_data_s_figures(question: str, figures: int) -> None:
    """The gas laws are graded by their data's figures (owner, 2026-12-03), a Celsius reading
    counted as its kelvin value."""
    intent = extract_physics_intent(question)
    assert intent is not None and graded_law(intent.physics_op)
    assert data_figures(intent, question, graded=True) == figures


def test_another_law_is_not_graded_in_figures() -> None:
    intent = extract_physics_intent(_TROLLEY)
    assert intent is not None and not graded_law(intent.physics_op)


_CHARLES = (
    "A gas occupies 2.50 L at 25 °C and 1.00 atm. What volume will it occupy at 100 °C and "
    "1.50 atm?"
)


def test_a_celsius_reading_counts_as_kelvin_only_for_a_graded_law() -> None:
    """Ungraded, "25 °C" is two figures as written; graded, it is 298 K, three."""
    intent = extract_physics_intent(_CHARLES)
    assert intent is not None
    assert bound_figures(intent, _CHARLES) == 2
    assert bound_figures(intent, _CHARLES, graded=True) == 3


def test_one_degree_celsius_is_a_reading_that_limits() -> None:
    """ "1 atm" limits nothing, but 1 °C is 274 K, three figures (review of #2743)."""
    question = "A gas occupies 12.50 L at 25.00 °C at constant pressure. It is cooled to 1 °C. Its new volume?"
    intent = extract_physics_intent(question)
    assert intent is not None
    assert data_figures(intent, question, graded=True) == 3


def test_the_model_s_own_card_takes_the_figures_the_turn_read() -> None:
    """A gas law read this turn grades the model's own card, and a gas question with no law
    read is graded by its words (STEM live QA, 2026-12-17); another law read keeps the rule."""
    import contextvars

    from app.core.readings import begin_turn
    from app.modules.physics.data_precision import own_card_precision
    from app.services.stem.rounding_rule import Precision

    assert own_card_precision(_CHARLES) == Precision(figures=3)  # no law read: its words

    def turn() -> None:
        begin_turn()
        assert own_card_precision(_CHARLES) == Precision(figures=3)  # not read: its words
        extract_physics_intent(_CHARLES)
        assert own_card_precision(_CHARLES) == Precision(figures=3)
        extract_physics_intent(_TROLLEY)
        assert own_card_precision(_TROLLEY) is None

    contextvars.copy_context().run(turn)  # the turn's readings stay in its own context


def test_the_figures_are_kept_between_two_and_four() -> None:
    question = "A gas occupies 3 L at 2 atm. What volume will it occupy at 1 atm if temperature is constant?"
    intent = extract_physics_intent(question)
    assert intent is not None
    assert data_figures(intent, question, graded=True) == 2
