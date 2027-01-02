"""A value in a follow-up may be an amount of change rather than a replacement."""

import time

import pytest

from app.modules.chat.turn_prep.followups import resolve_posed_followup, resolve_subject_followup
from app.services.stem.replacement import replacement_value

_TROLLEY = "A 6 kg trolley accelerates at 7 m/s². What is the net force?"
_SAMPLE = "How many moles are in 36 g of water?"
_CAR = "A car travels 120 m in 10 s. What is its speed?"
_DROP = "A ball is dropped from a height of 20 m. How long does it take to reach the ground?"
_CIRCUIT = "A 12 V battery is connected across a 4 Ω resistor. What is the current?"
_PULLED = "A 2 kg block is pulled with a force of 10 N. Find its acceleration."
_GAS = "A gas at 300 K has a volume of 2 L. What is its volume at 600 K at constant pressure?"
_CAST = "A stone moving at 20 m/s stops in 4 s. What is its acceleration?"
_THROWN = "A ball is thrown straight up at 10 m/s. How high does it go?"


@pytest.mark.parametrize(
    ("problem", "line", "old", "value"),
    [
        (
            _TROLLEY,
            "If it keeps the same acceleration but gains 500 g of mass, what is the new net force?",
            "6 kg",
            "500 g",
        ),
        (_TROLLEY, "What if it loses a mass of 2 kg?", "6 kg", "2 kg"),
        (_TROLLEY, "And with a mass of 2 kg on top?", "6 kg", "2 kg"),
        (_TROLLEY, "What if it only loses 2 kg?", "6 kg", "2 kg"),
        (_TROLLEY, "And the mass 2 kg lighter?", "6 kg", "2 kg"),
        (_TROLLEY, "What if it sheds a package with a mass of 2 kg?", "6 kg", "2 kg"),
        (_TROLLEY, "What if it gains a load equal to 2 kg?", "6 kg", "2 kg"),
        (_SAMPLE, "What if it absorbs a total of 9 g?", "36 g", "9 g"),
        (_TROLLEY, "What if it loses 2 kg?", "6 kg", "2 kg"),
        (_TROLLEY, "What if there is a change of 2 kg?", "6 kg", "2 kg"),
        (_TROLLEY, "What if it sheds 350 g?", "6 kg", "350 g"),
        (_SAMPLE, "What if it absorbs 9 g?", "36 g", "9 g"),
        (_SAMPLE, "What if it loses 4 g?", "36 g", "4 g"),
        (_TROLLEY, "What if 2 kg is removed?", "6 kg", "2 kg"),
        (_TROLLEY, "What if 2 kg of sand falls off?", "6 kg", "2 kg"),
        (_TROLLEY, "And with 2 kg taken off?", "6 kg", "2 kg"),
        (_TROLLEY, "What if someone takes 2 kg off?", "6 kg", "2 kg"),
        (_TROLLEY, "What if there is a 2 kg loss?", "6 kg", "2 kg"),
        (_TROLLEY, "What if it has 2 kg of sand?", "6 kg", "2 kg"),
        (_CAR, "What if it travels 50 m further?", "120 m", "50 m"),
        # Review of #3387: the change itself as the subject, and an added load.
        (_TROLLEY, "What if the loss is 2 kg?", "6 kg", "2 kg"),
        (_TROLLEY, "What if the mass lost is 2 kg?", "6 kg", "2 kg"),
        (_TROLLEY, "What if the added mass is 2 kg?", "6 kg", "2 kg"),
        (_TROLLEY, "What if the trolley is 2 kg lighter?", "6 kg", "2 kg"),
        (_TROLLEY, "What if it's loaded with 500 g?", "6 kg", "500 g"),
        (_TROLLEY, "And with 500 g of cargo?", "6 kg", "500 g"),
        (_TROLLEY, "What if it's filled with 2 kg of sand?", "6 kg", "2 kg"),
        (_TROLLEY, "What if the crate weighs 2 kg?", "6 kg", "2 kg"),
        (_TROLLEY, "What if the trolley is carrying 2 kg?", "6 kg", "2 kg"),
        (_TROLLEY, "What if it's tied to a box with a mass of 2 kg?", "6 kg", "2 kg"),
        (_SAMPLE, "What about 9 g of ethanol?", "36 g", "9 g"),
    ],
)
def test_a_delta_never_replaces_a_given(problem: str, line: str, old: str, value: str) -> None:
    history = [{"role": "user", "content": problem}, {"role": "assistant", "content": "Done"}]
    assert not resolve_subject_followup(line, history).found
    assert not resolve_posed_followup(line, problem, "Done", [(old, value)]).found


_CARRIED = "A 5 kg box on a cart accelerates at 2 m/s². Find the net force on the box."
_CHARGES = "Two charges of 2 μC and 3 μC are 5 m apart. What is the electric force between them?"


@pytest.mark.parametrize(
    "line",
    [
        "What if the cart has a mass of 3 kg?",
        "What if the cart weighs 3 kg?",
        "What if the mass of the cart is 3 kg?",
        "What if the cart's mass is 3 kg?",
        "What if the cart is 3 kg?",
    ],
)
def test_another_body_s_value_never_replaces_the_given(line: str) -> None:
    """The box still has a mass of 5 kg and a net force of 10 N, never the cart's 6 N."""
    assert not resolve_posed_followup(line, _CARRIED, "10 N", [("5 kg", "3 kg")]).found
    history = [{"role": "user", "content": _CARRIED}, {"role": "assistant", "content": "10 N"}]
    assert not resolve_subject_followup(line, history).found


@pytest.mark.parametrize("line", ["What if the box has a mass of 3 kg?", "What if it weighs 3 kg?"])
def test_the_body_s_own_new_value_replaces_its_given(line: str) -> None:
    kept = resolve_posed_followup(line, _CARRIED, "10 N", [("5 kg", "3 kg")])
    assert "A 3 kg box on a cart" in (kept.physics or "")


@pytest.mark.wall_clock
def test_a_long_run_of_leads_is_read_at_once() -> None:
    line = ("and" + " " * 8) * 8 + "choose 2 kg"
    started = time.perf_counter()
    assert not replacement_value(line, line.index("2 kg"), line.index("2 kg") + 1, "kg")
    assert time.perf_counter() - started < 0.5


@pytest.mark.parametrize(
    ("problem", "line", "old", "value"),
    [
        (_CHARGES, "What if they are 2 m away?", "5 m", "2 m"),
        (_SAMPLE, "What if we start with 18 g?", "36 g", "18 g"),
        (_TROLLEY, "What if the mass is 500 g?", "6 kg", "500 g"),
        (_TROLLEY, r"What if the mass is $2\,\mathrm{kg}$?", "6 kg", "2 kg"),
        (_TROLLEY, "What if the mass is $2$ kg?", "6 kg", "2 kg"),
        (_TROLLEY, "And with 2 kg instead?", "6 kg", "2 kg"),
        (_SAMPLE, "What about 9 g?", "36 g", "9 g"),
        (_SAMPLE, "What about 9 g of water?", "36 g", "9 g"),
        (_SAMPLE, "What if it weighs 18 g?", "36 g", "18 g"),
        (_TROLLEY, "What if it weighs 10 kg?", "6 kg", "10 kg"),
        (_TROLLEY, "What if it had a mass of 10 kg?", "6 kg", "10 kg"),
        (_DROP, "What if it falls 45 m?", "20 m", "45 m"),
        (_CAR, "What if it travels 200 m?", "120 m", "200 m"),
        (_CAR, "What if it covers 200 m?", "120 m", "200 m"),
        (_TROLLEY, "What if the mass becomes 10 kg?", "6 kg", "10 kg"),
        (_TROLLEY, "What about a mass of 10 kg?", "6 kg", "10 kg"),
        (_TROLLEY, "What if the trolley weighs 10 kg?", "6 kg", "10 kg"),
        (_CAR, "What if the car travels 200 m?", "120 m", "200 m"),
        (_CAR, "What if it goes 200 m?", "120 m", "200 m"),
        (_CAR, "What if it went 200 m?", "120 m", "200 m"),
        (_DROP, "What if the ball falls 45 m?", "20 m", "45 m"),
        (_CIRCUIT, "What if the voltage changes to 24 V?", "12 V", "24 V"),
        (_CIRCUIT, "What if we use an 8 Ω resistor?", "4 Ω", "8 Ω"),
        (_THROWN, "What if it's thrown with a speed of 20 m/s?", "10 m/s", "20 m/s"),
        (_THROWN, "What if it's thrown with 20 m/s?", "10 m/s", "20 m/s"),
        (_TROLLEY, "What if we make the mass 10 kg?", "6 kg", "10 kg"),
        (_TROLLEY, "Change the mass to 10 kg", "6 kg", "10 kg"),
        (_CIRCUIT, "Use 9 V", "12 V", "9 V"),
        (_CIRCUIT, "What if it's connected to a 9 V battery?", "12 V", "9 V"),
        (_CAR, "What if it needs 20 s?", "10 s", "20 s"),
        (_DROP, "What if it's dropped from a height of 80 m?", "20 m", "80 m"),
        (_PULLED, "What if it's pulled with 20 N?", "10 N", "20 N"),
        (_PULLED, "What if it's pulled with a force of 20 N?", "10 N", "20 N"),
        (_SAMPLE, "What if we had 18 g?", "36 g", "18 g"),
        # Review of #3387: a longer time beside the distance, a change that ends in "to", a
        # mass the line opens on, and "only".
        (_GAS, "What if it's heated to 900 K?", "600 K", "900 K"),
        (_GAS, "What if it is cooled to 150 K?", "600 K", "150 K"),
        (_CIRCUIT, "What if we connect it to a 24 V battery?", "12 V", "24 V"),
        (_TROLLEY, "And with a mass of 10 kg?", "6 kg", "10 kg"),
        (_TROLLEY, "What about for a mass of 10 kg?", "6 kg", "10 kg"),
        (_SAMPLE, "what if i only had 18 g", "36 g", "18 g"),
        (_CAST, "what if it was doing 30 m/s", "20 m/s", "30 m/s"),
        (_TROLLEY, "what if the trolley only has a mass of 3 kg", "6 kg", "3 kg"),
    ],
)
def test_new_absolute_values_still_replace_the_given(
    problem: str, line: str, old: str, value: str
) -> None:
    result = resolve_posed_followup(line, problem, "Done", [(old, value)])
    assert value in (result.physics or result.chemistry or result.asked or "")


@pytest.mark.parametrize("action", ["acquires", "drops", "carries away", "picks up"])
@pytest.mark.parametrize("object_phrase", ["", "a mass of ", "a package of ", "a load equal to "])
def test_the_object_of_an_action_is_no_mass_assignment(action: str, object_phrase: str) -> None:
    line = f"What if it {action} {object_phrase}2 kg?"
    result = resolve_posed_followup(line, _TROLLEY, "42 N", [("6 kg", "2 kg")])
    assert not result.found


@pytest.mark.parametrize(
    ("problem", "line"),
    [
        (_DROP, "What if it falls 45 m?"),
        (_TROLLEY, "What if the mass becomes 10 kg?"),
        (_CAR, "What if the car covers 200 m in 5 s?"),
    ],
)
def test_a_changed_problem_is_still_solved_without_a_model(problem: str, line: str) -> None:
    """The typed path reads the new value too, so the whole problem is solved at once."""
    history = [{"role": "user", "content": problem}, {"role": "assistant", "content": "Done"}]
    assert resolve_subject_followup(line, history).found


def test_two_bodies_may_end_with_the_same_mass() -> None:
    stuck = (
        "A 2 kg trolley moving at 4 m/s collides with a 3 kg cart at rest and they stick"
        " together. Find their final velocity."
    )
    line = "What if the trolley has a mass of 3 kg?"
    follow = resolve_posed_followup(line, stuck, "1.6 m/s", [("2 kg", "3 kg")])
    assert "A 3 kg trolley" in (follow.physics or follow.asked or "")


def test_a_new_distance_and_time_both_replace_theirs() -> None:
    line = "What if it travels 200 m in 20 s?"
    both = [("120 m", "200 m"), ("10 s", "20 s")]
    follow = resolve_posed_followup(line, _CAR, "12 m/s", both)
    asked = follow.physics or follow.asked or ""
    assert "200 m" in asked and "20 s" in asked


def test_a_second_value_may_leave_its_verb_out() -> None:
    line = "What if the mass is 5 kg and the acceleration 2 m/s²?"
    both = [("6 kg", "5 kg"), ("7 m/s²", "2 m/s²")]
    follow = resolve_posed_followup(line, _TROLLEY, "42 N", both)
    asked = follow.physics or follow.asked or ""
    assert "5 kg" in asked and "2 m/s²" in asked
