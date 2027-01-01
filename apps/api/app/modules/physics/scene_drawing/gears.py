"""A single external mesh. Both pitch circles advance the same number of teeth."""

from __future__ import annotations

import math
import re

from app.modules.physics.display import given_number
from app.modules.physics.page_sense import stated_turns
from app.modules.physics.schemas import SimulationBlockSpec, SimulationBody
from app.modules.physics.schemas.simulation import SimulationGear
from app.modules.turn_reading.see_request import see_request_object
from app.services.solving import VerifiedPhysicsBlock

# Distinguish the driver by the subject of the rotation clause or the action
# connecting the two gears. A bare pair of counts does not identify it.
_COUNT = r"(?<![\w.+-])(\d{1,2})(?![\d.])"
_TEETH = re.compile(_COUNT + r"[-\s]+(?:teeth|tooth)\b")
_PAIR = re.compile(_COUNT + r"\s+and\s+" + _COUNT + r"\s+teeth\b")
_SPEED = re.compile(r"(?<![\w.+-])(\d{1,6}(?:\.\d+)?)\s*(?:rpm|revolutions? per minute)\b")
_SUBJECT = re.compile(r"\b(smaller|larger|driving|input|driver)(?: gear)?\s+(?:turn|rotat|spin)")
_DRIVES = re.compile(r"\bdrives\b")
_OTHER = re.compile(
    r"\b(?:belt|chain|slip\w*|compound|internal\w*|ring|planetary|idler|rack|worm|"
    r"intermediate|middle|via|through an?|"
    r"not|never|instead|revers\w*|accelerat\w*|decelerat\w*|changes?|initially|then)\b"
)


# The mesh every pair drawn here has: "without slipping" rules nothing out.
_NO_SLIP = re.compile(r"\b(?:without(?:\s+any)?|with\s+no|no|non)[-\s]+slip(?:ping|page)?\b")


def _counts(text: str, at: int) -> tuple[int, int] | None:
    pair = _PAIR.search(text)
    each = list(_TEETH.finditer(text))
    subjects = list(_SUBJECT.finditer(text[:at]))
    if len(subjects) > 1:
        return None
    subject = subjects[0] if subjects else None
    if pair:
        if (
            len(each) != 1
            or each[0].end() != pair.end()
            or not subject
            or subject[1] not in ("smaller", "larger")
            or not re.search(r"\bmesh\w*\b", text)
        ):
            return None
        a, b = sorted(map(int, pair.groups()))
        return None if a == b else ((a, b) if subject[1] == "smaller" else (b, a))
    if len(each) != 2:
        return None
    first, last = each
    action = _DRIVES.search(text, first.end(), last.start())
    if not action or not (
        first.end() < at < action.start()
        or (
            subject
            and subject[1] in ("input", "driver", "driving")
            and subject.start() > last.end()
        )
    ):
        return None
    return int(first[1]), int(last[1])


def _wants_mesh(question: str) -> bool:
    """Require a request for the mechanism itself, not another plot or force diagram."""
    targets = [
        target
        for part in re.split(r"[.!?;]\s+", question)
        if (target := see_request_object(part)) is not None
    ]
    return bool(targets) and all(
        re.fullmatch(
            r"(?:an?\s+(?:\w+\s+)?(?:diagram|picture|sketch|animation)\s+of\s+)?"
            r"(?:(?:the|both|these|two|meshing|rotating|their|this)\s+)*"
            r"(?:gears?|gear pair|rotation|motion|it|them|this|setup)",
            target,
        )
        for target in targets
    )


def gear_scene(question: str) -> SimulationBlockSpec | None:
    text = _NO_SLIP.sub("", question.lower())
    if not re.search(r"\bgears?\b", text) or _OTHER.search(text) or not _wants_mesh(question):
        return None
    speed = _SPEED.search(text)
    # Direction must belong to the same rotation as the one input speed.
    if not speed:
        return None
    # Only a single rotation predicate can govern the input. A direction
    # can precede or follow its speed but cannot cross a clause boundary.
    before = re.split(r"[.!?;,]\s+|\b(?:while|whereas|but)\b", text[: speed.start()])[-1]
    after = re.split(r"[.!?;,]\s+|\b(?:and|while|whereas|but|drives)\b", text[speed.end() :])[0]
    rotations = re.findall(r"\b(?:rotat(?:e[sd]?|ing)|turn(?:s|ing)?|spin(?:s|ning)?)\b", before)
    if len(rotations) != 1:
        return None
    senses = stated_turns(before + " " + after)
    if float(speed[1]) <= 0 or len(senses) != 1:
        return None
    # A sense stated of the other wheel has to be the one this mesh turns it in.
    elsewhere = stated_turns(
        text[: speed.start() - len(before)] + " . " + text[speed.end() + len(after) :]
    )
    if senses & elsewhere:
        return None
    counts = _counts(text, speed.start())
    if not counts or min(counts) < 8 or max(counts) > 80:
        return None
    # Reject extra loads, stages, speeds or a duration we would not honour.
    if re.search(r"\d", _SPEED.sub("", _TEETH.sub("", _PAIR.sub("", text)), count=1)):
        return None
    a, b = counts
    clockwise = "turns_clockwise" in senses
    return _mesh(a, b, float(speed[1]), clockwise)


def _mesh(a: int, b: int, rpm: float, clockwise: bool) -> SimulationBlockSpec:
    # One turn of the faster wheel. The slower one travels only the
    # corresponding fraction, so playback stops instead of snapping back.
    sweep = (-1 if clockwise else 1) * math.tau * min(a, b)
    bodies = []
    for n, x, phase, sign in ((a, -a, 0.0, 1), (b, b, math.pi + math.pi / b, -1)):
        path = []
        for i in range(121):
            theta = phase + sign * sweep * i / (120 * n)
            path.append([x + 0.7 * n * math.cos(theta), 0.7 * n * math.sin(theta)])
        bodies.append(
            SimulationBody(
                gear=SimulationGear(centre=(x, 0), teeth=n),
                path=path,
                radius=0.065 * n,
                role="primary" if sign == 1 else "secondary",
            )
        )
    one, two = ("CW", "CCW") if clockwise else ("CCW", "CW")
    v, w = given_number(rpm), given_number(rpm * a / b)
    half = max(a, b) + 5
    return SimulationBlockSpec(
        type="free_body",
        title=f"{a}T · {v} rpm {one}  |  {b}T · {w} rpm {two}",
        bodies=bodies,
        x_min=-2 * a - 5,
        x_max=2 * b + 5,
        y_min=-half,
        y_max=half,
        alt=(
            f"The {a}-tooth driver turns {one} at {v} rpm. "
            f"The {b}-tooth gear turns {two} at {w} rpm."
        ),
    )


def gear_picture_block(question: str) -> VerifiedPhysicsBlock | None:
    """Keep the narrative and the picture on the same angular convention."""
    scene = gear_scene(question)
    if scene is None:
        return None
    return VerifiedPhysicsBlock(
        subject="physics",
        text=(
            f"The diagram shows the external mesh. {scene.alt} "
            "The gears pass the same number of teeth per minute in opposite directions. "
            "Speed is a nonnegative magnitude in rpm. Only signed angular velocities "
            "take opposite signs, with N1 ω1 + N2 ω2 = 0 for tooth counts N1 and N2. "
            "Explain only the requested quantities. The animation is supplied."
        ),
        canonical_fence=scene.model_dump(),
        allow_direct=False,
        picture_only=True,
    )
