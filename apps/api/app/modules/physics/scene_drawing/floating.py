"""The forces on a floating body: its weight down and the water's upthrust up, equal.

"can you draw the forces on the floating ship" after "Why does a steel ship float when a
steel bolt sinks?" got "I couldn't draw this diagram" (STEM round, 2026-12-03): the
simplest free-body diagram there is, which no situation of ``force_pictures`` reads. The
figure read names it ({"kind": "forces", "body": "ship", "forces": ["weight",
"upthrust"]}) and the server draws it only when the words say the body floats and those
two are every force named: a body held under water by a string, or sinking, is another
picture.
"""

from __future__ import annotations

import re

from app.modules.physics.schemas import SimulationBlockSpec, SimulationSolid, SimulationVector
from app.modules.physics.solvers.force_scenes import free_body_scene

_FLOAT = r"(?:float(?:s|ing|ed)?|afloat)"
# A body the water does not hold up alone: tied down, pushed or held under, speeding up,
# or carrying a load ("a man stands in it", "a coin resting on top"; review of #2782).
_HELD = re.compile(
    r"\b(?:string|rope|cable|chain|tied|anchored|moored|towed|pulled|push(?:es|ed|ing)?|"
    r"held\s+(?:down|under)|accelerat\w*|stands?|standing|sits?|sitting|rest(?:s|ing)?\s+on|"
    r"placed\s+on|on\s+top|loads?|loaded|cargo|passengers?|carr(?:y|ies|ying)|"
    r"weighs?\s+down)\b",
    re.IGNORECASE,
)
# A body in air, not water: a balloon's upthrust is the air's (review of #2782).
_IN_AIR = re.compile(r"\b(?:air|balloons?|helium|airships?|blimps?)\b", re.IGNORECASE)
# "No, it sinks." after the body's own question.
_IT_SINKS = re.compile(r"\bit\s+(?:sinks|sank)\b", re.IGNORECASE)
# A sentence, and in it one clause: what a sink or float word is said of. A line break ends
# one too: the earlier turns of a follow-up are joined by it.
_SENTENCE = re.compile(r"[^.?!\n]+[.?!]?")
_CLAUSE = re.compile(r"[;,:]|\b(?:but|when|while|whereas|and|so|though|although)\b", re.I)
# A yes/no question only asks whether it floats: "Will the block float in water?"
_YES_NO = re.compile(
    r"^\W*(?:will|would|does|do|did|can|could|is|are|was|were|should|might|may)\b", re.I
)
_SINK_WORD = re.compile(r"\b(?:sinks?|sank|sinking|sunk)\b", re.IGNORECASE)
_FLOAT_WORD = re.compile(rf"\b{_FLOAT}\b", re.IGNORECASE)
# A word said not to happen: "doesn't sink", "without sinking", "can't a steel block float",
# a curly apostrophe too.
_NEGATED = re.compile(
    r"(?:\bnot|n['\u2019]t|\bnever|\bwithout|\bcannot)\W+(?:\w+\W+){0,4}$", re.IGNORECASE
)
FLOATING_FORCES = frozenset({"weight", "upthrust"})


def _said(pattern: re.Pattern[str], clause: str) -> bool | None:
    """Whether ``clause`` says what ``pattern`` names (True), says it does not (False), or
    names it not at all (None)."""
    found = pattern.search(clause)
    if found is None:
        return None
    return _NEGATED.search(clause[: found.start()]) is None


def _floats(question: str, body: str) -> bool:
    """The words say this body floats, in a clause that names it: "the floating ship", "a
    steel ship floats", "why doesn't the ship sink?", never that it sinks or cannot float. A
    body another clause says floats or sinks is another body ("The cork floats. Draw the
    forces on the ship."), and a yes/no question only asks ("Will the block float in water?"
    is the block that sinks; review of #2820)."""
    name = rf"\b{re.escape(body.strip().lower())}(?:e?s)?\b"
    if _IT_SINKS.search(question):
        return False  # "Does the steel bolt float? No, it sinks."
    floats = False
    for sentence in _SENTENCE.findall(question):
        if _YES_NO.match(sentence):
            continue
        for clause in _CLAUSE.split(sentence):
            if re.search(name, clause, re.IGNORECASE) is None:
                continue
            sinks, afloat = _said(_SINK_WORD, clause), _said(_FLOAT_WORD, clause)
            if sinks is True or afloat is False:
                return False
            floats = floats or afloat is True or sinks is False
    return floats


def floating_picture(question: str, body: str) -> SimulationBlockSpec | None:
    """The floating body's free-body diagram, the water's surface through it; None unless
    the words say this body floats and nothing else holds it."""
    if not _floats(question, body) or _HELD.search(question) or _IN_AIR.search(question):
        return None
    vectors = [
        SimulationVector(anchor=[0.0, 0.0], dx=0.0, dy=1.0, label="U", body=0),
        SimulationVector(anchor=[0.0, 0.0], dx=0.0, dy=-1.0, label="mg", body=0),
    ]
    alt = (
        "A floating body: its weight mg down and the upthrust U of the water up, equal in "
        "size, so it floats at rest."
    )
    (spec,) = free_body_scene(
        vectors,
        shape="box",
        title_key="buoyancy",
        # The water it floats in, its surface through the body: the upthrust is its push.
        solids=[SimulationSolid(rect=[-1.9, -1.95, 1.9, 0.0], kind="fluid")],
        alt=alt,
    )
    return spec
