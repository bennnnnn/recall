"""A value in a follow-up may be an amount of change rather than a replacement."""

import pytest

from app.modules.chat.turn_prep.followups import resolve_posed_followup, resolve_subject_followup

_TROLLEY = "A 6 kg trolley accelerates at 7 m/s². What is the net force?"
_SAMPLE = "How many moles are in 36 g of water?"


@pytest.mark.parametrize(
    ("problem", "line", "old", "value"),
    [
        (
            _TROLLEY,
            "If it keeps the same acceleration but gains 500 g of mass, what is the new net force?",
            "6 kg",
            "500 g",
        ),
        (_TROLLEY, "What if it loses 2 kg?", "6 kg", "2 kg"),
        (_TROLLEY, "What if there is a change of 2 kg?", "6 kg", "2 kg"),
        (_TROLLEY, "What if it sheds 350 g?", "6 kg", "350 g"),
        (_SAMPLE, "What if it absorbs 9 g?", "36 g", "9 g"),
        (_SAMPLE, "What if it loses 4 g?", "36 g", "4 g"),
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
        (_SAMPLE, "What about 9 g?", "36 g", "9 g"),
    ],
)
def test_new_absolute_values_still_replace_the_given(
    problem: str, line: str, old: str, value: str
) -> None:
    result = resolve_posed_followup(line, problem, "Done", [(old, value)])
    assert value in (result.physics or result.chemistry or result.asked or "")
