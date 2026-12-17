import pytest

from app.core.config import Settings
from app.modules.physics.block import build_verified_physics_block
from app.modules.physics.extract import extract_physics_intent


def _answer(question: str) -> tuple[float, ...] | None:
    intent = extract_physics_intent(question)
    if intent is None:
        return None
    block = build_verified_physics_block(intent, Settings(_env_file=None))  # type: ignore[call-arg]
    return None if block is None else tuple(block.answer_values)


# A bare C in a temperature's place is °C (owner, 2026-12-17): the physics readers read the
# question through ``bare_celsius`` and answer it as they answer "°C".
@pytest.mark.parametrize(
    "question",
    [
        "A 2 kW kettle heats 1.5 kg of water from 20 {} to 100 {}. How long does it take? "
        "c = 4200 J/(kg K)",
        "A kettle heats 1.5 kg of water from 20 {} to 100 {}. How much heat is needed? "
        "c = 4200 J/kg K",
    ],
)
def test_a_bare_c_answers_as_celsius_does(question: str) -> None:
    bare = _answer(question.format("C", "C"))
    assert bare is not None
    assert bare == _answer(question.format("°C", "°C"))
