"""A value in a follow-up may be an amount of change rather than a replacement."""

import pytest

from app.modules.chat.turn_prep.followups import resolve_posed_followup, resolve_subject_followup

_TROLLEY = "A 6 kg trolley accelerates at 7 m/s². What is the net force?"
_SAMPLE = "How many moles are in 36 g of water?"
_CAR = "A car travels 120 m in 10 s. What is its speed?"
_DROP = "A ball is dropped from a height of 20 m. How long does it take to reach the ground?"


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
    ],
)
def test_a_delta_never_replaces_a_given(problem: str, line: str, old: str, value: str) -> None:
    history = [{"role": "user", "content": problem}, {"role": "assistant", "content": "Done"}]
    assert not resolve_subject_followup(line, history).found
    assert not resolve_posed_followup(line, problem, "Done", [(old, value)]).found


@pytest.mark.parametrize(
    ("problem", "line", "old", "value"),
    [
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
