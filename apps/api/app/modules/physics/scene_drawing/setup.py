"""The physics readers' own reading of a question's setup, which a described scene must
agree with.

``extract_physics_intent`` is the reader the solvers and the STEM sweep trust: it reads a
launch's height and direction, a collision's type and which body moves, the media a ray
passes between, the planet an orbit goes round. A question in parts is read part by part
as its solve reads it (``split_parts.part_readings``). A scene is drawn only from one of
these readings; a setup no reader reads is not drawn.
"""

from __future__ import annotations

import re

from app.modules.physics.ask import QUANTITY, SENTENCE, asks
from app.modules.physics.extract import extract_physics_intent
from app.modules.physics.extractors.surface_gravity import detect_gravity
from app.modules.physics.scene_drawing.values import Stated
from app.modules.physics.schemas import PhysicsIntent
from app.modules.physics.split_parts import part_readings

# Readings at most: a question in eight parts is read twice per part.
_MAX_READINGS = 17
# The words an asking sentence may hold beside its quantities and the setup's own words: the
# ask itself ("what is", "find", "how far does it go"), a pronoun, a joining word. Any other
# word may be a condition the picture would leave out ("on Jupiter", "if the battery has
# internal resistance"), so the sentence is no ask alone (review of #2782).
_ASK_WORDS = frozenset(
    "a an the its it it's their they them this that these those what what's whats which how "
    "is are was were be been being does do did will would can could should find calculate "
    "determine work out compute get give show tell me us you please pls plz and also then "
    "each every both all too as well of in on at to for from by across through over with "
    "when where far long fast high much many go goes going travel travels land lands "
    "landing hit hits reach reaches take takes air ground base top bottom maximum max "
    "minimum min total final initial average horizontal vertical net peak value values "
    "magnitude size answer answers part parts".split()
)
# Quantities that are themselves a condition the scenes leave out: a medium's push, a drag,
# a rub, a source's own resistance. Asked for, they stay a word the ask does not cover.
_CONDITION_QUANTITIES = re.compile(
    r"\b(?:drag|air\s+resistance|friction\w*|upthrust|buoyan\w*|viscosity|viscous|"
    r"terminal\s+velocity|internal\s+resistance|tension)\b",
    re.IGNORECASE,
)
_WORD = re.compile(r"[a-z][a-z'\u2019]*", re.IGNORECASE)
_PART_LABEL = re.compile(r"\(\s*[a-z]\s*\)|\b[a-z]\)", re.IGNORECASE)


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
    the current and the voltage across each resistor", "What's its period and its maximum
    speed?") is no reading at all, so its picture was never drawn (STEM round, 2026-12-03).
    Its statement is read with the picture's own question after it: every sentence but one
    that asks for a quantity. Any other sentence stays, as it may hold a condition of the
    setup ("Draw its path on the Moon.", "... with air drag"; review of #2782), and a
    statement that leaves the text's world behind is not read at all. The setup's values are
    still the user's, each held to the picture as any reading is."""
    sentences = [match.group(0).strip() for match in SENTENCE.finditer(text)]
    asking = [sentence for sentence in sentences if sentence and asks(sentence)]
    statement = " ".join(s for s in sentences if s and s not in asking)
    if not statement or detect_gravity(statement) != detect_gravity(text):
        return []
    if not all(_only_asks(sentence, statement) for sentence in asking):
        return []
    return setup_readings(f"{statement}\n{question}")


def _only_asks(sentence: str, statement: str) -> bool:
    """``sentence`` asks for quantities and says nothing else the setup does not say: no
    value ("what if the battery were 12 V?"), no world ("What is its period on Jupiter?"),
    no condition ("What is the drag force on it?", "... if the battery has internal
    resistance?"). The picture's fallback reads the statement without it, so anything else
    it says would be left out of the picture: then nothing is drawn, as before the
    fallback (review of #2782)."""
    if Stated.of(sentence).left or _CONDITION_QUANTITIES.search(sentence):
        return False
    setup = {word.lower() for word in _WORD.findall(statement)}
    rest = QUANTITY.sub(" ", _PART_LABEL.sub(" ", sentence))
    return all(word.lower() in _ASK_WORDS or word.lower() in setup for word in _WORD.findall(rest))
