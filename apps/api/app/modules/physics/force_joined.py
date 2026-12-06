"""Free-body diagrams of two blocks joined by a rope on a level floor, one of them pulled.

"Two blocks of 4 kg and 6 kg are tied by a light rope on a frictionless floor. A 50 N force
pulls the 6 kg block. ... Draw the free-body diagram of each block." got "I couldn't draw
this diagram" (STEM round, 2026-12-06): ``force_pictures`` draws one body, and the rigs of
``force_rigs`` hang theirs over a pulley. A textbook draws each block on its own: the back
block with its weight m₁g, the normal force N and the rope's tension T forward; the front
block with m₂g, N, the tension T backward and the pull F forward; friction f backward on
each on a rough floor. Arrows keep symbol labels; no value is drawn.
"""

from __future__ import annotations

import re

from app.modules.physics.force_rigs import ANGLE, SLOPE, listed
from app.modules.physics.schemas import SimulationBlockSpec, SimulationBody, SimulationVector

# Two bodies on the rope: "two blocks", "both crates", "a pair of boxes".
_PAIR = re.compile(
    r"\b(?:two|both|pair\s+of)\s+(?:blocks|boxes|crates|masses|carts|trolleys|sleds|bodies)\b",
    re.IGNORECASE,
)
_JOINED = re.compile(
    r"\b(?:tied|joined|connected|linked|attached)\b[^.?!\n]{0,40}?\b(?:by|with|to)\b"
    r"[^.?!\n]{0,30}?\b(?:rope|string|cord|cable|chain|thread)\b",
    re.IGNORECASE,
)
_FLOOR = re.compile(r"\b(?:floor|table|ground|horizontal\s+surface|level\s+surface)\b", re.I)
_PULLED = re.compile(
    r"\b(?:pull(?:s|ed|ing)?|tow(?:s|ed|ing)?|drag(?:s|ged|ging)?)\b", re.IGNORECASE
)
_PULLEY = re.compile(r"\bpulleys?\b", re.IGNORECASE)
# A pull that is not level ("at 30°", "at an angle θ above the horizontal"), a block over the
# edge or falling, another body or part (a spring, a pulley, a loop), a second pull or a
# push, pulls both ways, or blocks nothing pulls: another situation (review of #2898).
_NOT_LEVEL = re.compile(
    r"\bat\s+an\s+angle\b|\b(?:above|below)\s+the\s+horizontal\b|θ|\btheta\b"
    r"|\bedge\b|\bover\s+the\s+side\b|\bdrop(?:s|ped|ping)?\b|\bfall(?:s|ing)?\b",
    re.IGNORECASE,
)
_OTHER_PARTS = re.compile(
    r"\b(?:springs?|pulleys?|atwood|curve|circle|loop|orbit|wheels?)\b"
    r"|\b(?:two|three|both|pair\s+of)\s+(?:ropes|strings|cables|cords)\b",
    re.IGNORECASE,
)
_PUSHED = re.compile(r"\bpush(?:es|ed|ing)?\b|\bshov(?:e|es|ed|ing)\b", re.IGNORECASE)
_BOTH_WAYS = re.compile(r"\bleft\b[^.?!]*\bright\b|\bright\b[^.?!]*\bleft\b", re.I)
_UNPULLED = re.compile(
    r"\b(?:nothing|no\s+(?:force|one)|neither)\s+(?:\w+\s+)?pull|\bnot\s+(?:being\s+)?pulled\b"
    r"|\b(?:at\s+rest|stationary|not\s+moving|remains?\s+still)\b",
    re.IGNORECASE,
)
# A pull on the rope between the blocks, or on the block behind: the front block pulled is
# the picture's (review of #2898).
_ROPE_OR_REAR = r"(?:rope|string|cord|cable|chain|thread|rear|back|trailing|middle|behind)"
_PULLED_ELSEWHERE = re.compile(
    rf"\b(?:pull|tow|drag)\w*\s+(?:on\s+)?(?:the\s+)?{_ROPE_OR_REAR}\b"
    rf"|\b{_ROPE_OR_REAR}\b[^.?!\n]{{0,25}}?\b(?:is|are)\s+(?:being\s+)?"
    r"(?:pulled|towed|dragged)\b",
    re.IGNORECASE,
)

_SIZE = 0.4
# The front block's applied pull, labelled F: a read may name it a push or, as the forces
# vocabulary names a pull, the rope's tension (``scene_drawing.forces``).
THE_PULL = "the pull F forward"


def joined_blocks(
    text: str, friction: bool, *, hanging: bool
) -> tuple[list[SimulationBlockSpec], str] | None:
    """Each block's free-body diagram, and what they show; None for any other situation:
    a pull at an angle, a block ``hanging`` over the edge, a pull on the rope or the rear
    block. ``friction``: the floor rubs (it is not said to be smooth)."""
    joined = (
        _PAIR.search(text) is not None
        and _JOINED.search(text) is not None
        and _FLOOR.search(text) is not None
        and len(_PULLED.findall(text)) == 1
        and SLOPE.search(text) is None
        and _PULLEY.search(text) is None
        and ANGLE.search(text) is None
        and _NOT_LEVEL.search(text) is None
        and _OTHER_PARTS.search(text) is None
        and _PULLED_ELSEWHERE.search(text) is None
        and _PUSHED.search(text) is None
        and _BOTH_WAYS.search(text) is None
        and _UNPULLED.search(text) is None
        and not hanging
    )
    if not joined:
        return None
    back_weight, front_weight = _weights(text)
    back = [
        f"its weight {back_weight} and the normal force N",
        "the tension T in the rope, forward",
    ]
    front = [
        f"its weight {front_weight} and the normal force N",
        "the tension T backward",
        THE_PULL,
    ]
    if friction:
        back.append("friction f backward")
        front.append("friction f backward")
    specs = [
        _block(back_weight, front=False, friction=friction, forces=back),
        _block(front_weight, front=True, friction=friction, forces=front),
    ]
    shows = (
        "two blocks joined by a rope on a floor, each in its own diagram: on the back block "
        + listed(back)
        + "; on the pulled front block "
        + listed(front)
    )
    return specs, shows


# The question's own names for the blocks ("m₁ = 4 kg", "m2"), and the one it says is pulled.
_MASS = r"\bm\s*_?\{?([12₁₂])\}?(?![\d\w])"
_NAMED = re.compile(_MASS)
_PULLED_NAMED = re.compile(
    rf"\b(?:pull|tow|drag)\w*\s+(?:on\s+)?(?:the\s+)?(?:block\s+|mass\s+|box\s+)?{_MASS}"
    rf"|{_MASS}[^.?!]{{0,20}}?\b(?:is|gets)\s+(?:being\s+)?(?:pulled|towed|dragged)\b",
    re.IGNORECASE,
)
_SUB = {"1": "₁", "2": "₂", "₁": "₁", "₂": "₂"}


def _weights(text: str) -> tuple[str, str]:
    """The back and the front block's weight labels: m₁g and m₂g, the pulled one m₂; the
    question's own when it names the blocks m₁ and m₂ and says which is pulled; mg on each
    when it names them and does not (review of #2898)."""
    named = {_SUB[m.group(1)] for m in _NAMED.finditer(text)}
    if named != {"₁", "₂"}:
        return "m₁g", "m₂g"
    pulled = _PULLED_NAMED.search(text)
    if pulled is None:
        return "mg", "mg"
    front = _SUB[next(group for group in pulled.groups() if group)]
    back = "₂" if front == "₁" else "₁"
    return f"m{back}g", f"m{front}g"


def _block(weight: str, *, front: bool, friction: bool, forces: list[str]) -> SimulationBlockSpec:
    """One block on the floor with its forces: the rope's tension toward the other block."""
    rope = -1.0 if front else 1.0
    vectors = [
        SimulationVector(anchor=[0.0, 0.0], dx=0.0, dy=-1.0, label=weight, body=0),
        SimulationVector(anchor=[0.0, 0.0], dx=0.0, dy=1.0, label="N", body=0),
        SimulationVector(anchor=[rope * _SIZE, 0.0], dx=rope, dy=0.0, label="T", body=0),
    ]
    if front:
        vectors.append(SimulationVector(anchor=[_SIZE, 0.0], dx=1.0, dy=0.0, label="F", body=0))
    if friction:
        vectors.append(
            SimulationVector(anchor=[-_SIZE, -_SIZE * 0.6], dx=-0.5, dy=0.0, label="f", body=0)
        )
    centre = [0.0, _SIZE]
    name = "front block, pulled" if front else "back block"
    return SimulationBlockSpec(
        type="free_body",
        title="Free-Body Diagram",
        title_key="free_body",
        bodies=[
            SimulationBody(
                path=[centre, centre],
                radius=_SIZE,
                role="secondary" if front else "primary",
                shape="box",
            )
        ],
        vectors=vectors,
        ground=True,
        x_min=-2.6,
        x_max=2.6,
        y_min=-0.5,
        y_max=2.2,
        alt=f"The {name}, joined to the other by a rope on a floor: " + listed(forces) + ".",
    )
