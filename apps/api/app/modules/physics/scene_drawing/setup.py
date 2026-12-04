"""The physics readers' own reading of a question's setup, which a described scene must
agree with.

``extract_physics_intent`` is the reader the solvers and the STEM sweep trust: it reads a
launch's height and direction, a collision's type and which body moves, the media a ray
passes between, the planet an orbit goes round. A question in parts is read part by part
as its solve reads it (``split_parts.part_readings``). A scene is drawn only from one of
these readings; a setup no reader reads is not drawn.
"""

from __future__ import annotations

from app.modules.physics.ask import SENTENCE, asks, has_ask
from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.scene_drawing.values import Stated
from app.modules.physics.schemas import PhysicsIntent
from app.modules.physics.split_parts import part_readings

# Readings at most: a question in eight parts is read twice per part.
_MAX_READINGS = 17


def setup_readings(text: str) -> list[PhysicsIntent]:
    """The readings of ``text`` the physics reader makes: the whole question, then each
    of its parts."""
    readings: list[PhysicsIntent] = []
    for reading in [text, *part_readings(text)][:_MAX_READINGS]:
        intent = extract_physics_intent(reading)
        if intent is not None and intent.physics_op:
            readings.append(intent)
    return readings


def asked_setup_readings(text: str, question: str) -> list[PhysicsIntent]:
    """The readings of the setup ``text`` states, read with ``question`` in place of what it
    asks. A request to see a setup that asks for something the readers do not read ("Find
    the current and the voltage across each resistor", "range and max height pls, and draw
    it") is no reading at all, so its picture was never drawn (STEM round, 2026-12-03). Its
    statement is read with the picture's own question after it: every sentence but one that
    asks a question, or asks something and states no value ("draw the circuit: a 6 V
    battery with ..." states its circuit). The setup's values are still the user's, each
    held to the picture as any reading is."""
    statement = " ".join(
        sentence.strip()
        for sentence in (match.group(0) for match in SENTENCE.finditer(text))
        if sentence.strip() and _states(sentence)
    )
    return setup_readings(f"{statement}\n{question}") if statement else []


def _states(sentence: str) -> bool:
    """The sentence is part of the setup: it asks for no quantity, and one that asks
    anything states a value ("can you draw a projectile launched at 20 m/s at 30 degrees?"
    is its whole setup; review of #2782)."""
    if asks(sentence):
        return False
    return not has_ask(sentence) or bool(Stated.of(sentence).left)
