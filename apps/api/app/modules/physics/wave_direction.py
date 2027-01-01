"""Propagation along the horizontal axis of a travelling-wave diagram."""

from __future__ import annotations

import re
from typing import Literal

from app.modules.physics.schemas import SimulationBlockSpec

Direction = Literal["left", "right", "ambiguous"]

# A point at the left end is a location. Motion to the left and motion
# from right to left have the same destination. A signed x-axis is equivalent.
_TRAVEL = re.compile(
    r"\b(?:left|right)-to-(?P<hyphened>left|right)\b"
    r"|\b(?:(?:to|towards?)\s+(?:the\s+)?|(?:moving|moves?|travell?ing|travels?|propagat\w*|going|goes)\s+)"
    r"(?P<side>left|right)(?:wards?)?\b(?![\s-]+(?:now|angle|side|to)\b)"
    r"|\b(?P<direct>left|right)(?:wards?|[- ](?:moving|travell?ing|propagating))\b"
    r"|\b(?:in|along|towards?|to)\s+(?:the\s+)?(?P<axis>negative|positive|[-+\u2212])\s*[- ]?x\b",
    re.I,
)


def wave_direction(text: str) -> Direction | None:
    """Conflicting directions cannot be illustrated by a single travelling wave."""
    senses = set()
    for match in _TRAVEL.finditer(text.lower()):
        senses.add(
            (match["hyphened"] or match["side"] or match["direct"] or match["axis"])
            in {"negative", "-", "\u2212", "left"}
        )
    if len(senses) > 1:
        return "ambiguous"
    if not senses:
        return None
    return "left" if True in senses else "right"


def directed_waves(
    scenes: list[SimulationBlockSpec], direction: Direction | None
) -> list[SimulationBlockSpec]:
    """Orient an already sampled cycle, keeping the initial crest under the marks."""
    if direction is None:
        return scenes
    result = []
    for scene in scenes:
        wave = scene.wave
        if wave is None or wave.nodes or wave.antinodes:
            result.append(scene)
            continue
        if direction == "ambiguous":
            continue
        if direction == "left":
            # A periodic sequence omits the repeated endpoint. Reverse the
            # phase after frame zero, keeping x samples and label anchors fixed.
            frames = [wave.frames[0], *reversed(wave.frames[1:])]
            wave = wave.model_copy(update={"frames": frames})
        alt = f"{scene.alt or ''} The wave travels to the {direction}.".strip()
        result.append(scene.model_copy(update={"wave": wave, "alt": alt}))
    return result
