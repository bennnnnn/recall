"""A split-ring DC motor in end view. One orientation determines the entire diagram."""

import math

from app.modules.physics.ask import SENTENCE
from app.modules.physics.page_sense import stated_turns
from app.modules.physics.scene_drawing.schematics.drawing import FRAMES, Drawing
from app.modules.physics.schemas import SimulationBlockSpec
from app.services.stem.student_claim import YES_NO

MOTOR_CONTRACT = """
* motor: split-ring DC motor viewed end-on between horizontal poles. Here roles
  lists only the orientation constraints given, [] if none. Normalize equivalent
  facts from either side to the following labels in the viewer's frame:
  north_left or north_right (field points from N toward S),
  right_in or right_out (conventional current on the right into or out of the page),
  turns_clockwise or turns_anticlockwise (rotation, or equivalent force directions).
  Do not infer missing facts or include directions being asked for. For incompatible
  viewpoints, AC drive or comparison of different arrangements return null.
"""


def motor(text: str, roles: list[str]) -> SimulationBlockSpec | None:
    """Choose a consistent end view, preferring N left then anticlockwise when free."""
    constraints = set(roles)
    # A proposed answer is not a constraint. Keep statements in the same
    # problem and explanations of a given rotation.
    for sentence in SENTENCE.findall(text):
        if not YES_NO.match(sentence):
            constraints.update(stated_turns(sentence))
    # B is along x and current on the right along z. F_y = I_z B_x.
    # The sign of the right force fixes the sense of the driving torque.
    for field in (1, -1):
        for turn in (1, -1):
            current = turn * field
            facts = {
                "north_left" if field > 0 else "north_right",
                "right_out" if current > 0 else "right_in",
                "turns_anticlockwise" if turn > 0 else "turns_clockwise",
            }
            if constraints <= facts:
                return _draw(field, turn, current)
    return None


def _rotor(d: Drawing, turn: int) -> None:
    """The coil and split ring turn together past two fixed brushes."""
    angles = [turn * math.tau * j / FRAMES for j in range(FRAMES)]
    for i in range(-4, 5):
        d.walk(
            [
                (160 + 14 * i * math.cos(a), 96 - 14 * i * math.sin(a), 5 if abs(i) == 4 else 2.5)
                for a in angles
            ]
        )
    for side in (-1, 1):
        d.line((160 + side * 25, 96), (160 + side * 36, 96), ink="ink", width=5)
        for offset in (-0.93, 0.0, 0.93):
            d.walk(
                [
                    (
                        160 + side * 21 * math.cos(a + offset),
                        96 - side * 21 * math.sin(a + offset),
                        4,
                    )
                    for a in angles
                ],
                "secondary",
            )


def _draw(field: int, turn: int, current: int) -> SimulationBlockSpec:
    d = Drawing()
    rotation = "counterclockwise" if turn > 0 else "clockwise"
    d.label(160, 15, f"End view · {rotation}")
    d.arrow((160 - field * 29, 29), (160 + field * 29, 29), "secondary")
    d.label(104, 33, "B", "secondary")
    descriptions = []
    for side, name in ((-1, "Left"), (1, "Right")):
        x = 160 + side * 127
        pole = "N" if side * field < 0 else "S"
        d.line((x - 17, 55), (x + 17, 55), (x + 17, 141), (x - 17, 141), (x - 17, 55))
        d.label(x, 102, pole)
        arm = 160 + side * 84
        up = side * turn
        d.arrow((arm, 96 + 20 * up), (arm, 96 - 20 * up))
        d.label(arm, 65, "F", "primary")
        flow = "out" if side * current > 0 else "in"
        d.label(arm, 139, f"I {flow}")
        force = "upward" if up > 0 else "downward"
        descriptions.append(f"{name} ({pole}) has current {flow} and {force} force.")
    _rotor(d, turn)
    d.label(160, 171, "Split ring · fixed brushes", "secondary")
    d.label(160, 192, "Current reverses each half-turn")
    return d.scene(
        "DC motor",
        f"The loop rotates {rotation} in end view. {' '.join(descriptions)} "
        "In and out refer to the page. The split ring swaps connections every half-turn.",
    )
