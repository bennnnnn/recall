"""Keep the stated physical setup when several setups share the same scalar equation."""

from __future__ import annotations

import re

from app.modules.physics.motion import read_motion
from app.modules.physics.page_sense import Running, Turning, running, turning
from app.modules.physics.release import is_vertical_release
from app.modules.physics.scene_drawing.guards import names_concave_mirror
from app.modules.physics.schemas import PhysicsIntent

# A graph asked is the motion's graph, never its scene in place of it.
_ASKS_A_GRAPH = re.compile(r"\b(?:graph|plot|chart)\b", re.IGNORECASE)


def _with_suvat_context(intent: PhysicsIntent, text: str) -> PhysicsIntent:
    """Whether constant-acceleration motion asks path length, and stops at rest."""
    from app.modules.physics.ask import asked_phrases

    if intent.kind != "suvat":
        return intent
    phrases = asked_phrases(text)
    displacement = (
        bool(phrases and phrases[0] == "displacement")
        if intent.physics_op == "suvat_distance"
        else "displacement" in text.lower()
    )
    flags = {"distance_path": not displacement, "halts": read_motion(text).halts}
    return intent.model_copy(
        update={
            "physics_params": {
                **(intent.physics_params or {}),
                **{name: float(on) for name, on in flags.items()},
            },
            "physics_units": {**(intent.physics_units or {}), **dict.fromkeys(flags, "")},
        }
    )


def _with_page_sense(intent: PhysicsIntent, text: str) -> PhysicsIntent:
    """Which way a magnetic picture turns, as the words set it (``page_sense``)."""
    setup: Turning | Running | None
    if intent.physics_op == "charged_particle_radius":
        setup = turning(text)
    elif intent.physics_op == "magnetic_field_wire":
        setup = running(text)
    else:
        return intent
    return intent if setup is None else intent.model_copy(update={"scene_setup": setup})


def with_request_context(intent: PhysicsIntent, text: str) -> PhysicsIntent:
    intent = _with_page_sense(_with_suvat_context(intent, text), text)
    params = intent.physics_params or {}
    if (
        intent.physics_op == "mirror_focal_length"
        and "radius_curvature" in params
        and names_concave_mirror(text)
    ):
        return intent.model_copy(update={"scene_setup": "concave_mirror"})
    if (
        intent.physics_op == "suvat_distance"
        and params.get("u") == 0
        and params.get("a")
        and is_vertical_release(text, (params["a"],))
        and not _ASKS_A_GRAPH.search(text)
    ):
        return intent.model_copy(update={"scene_setup": "vertical_drop"})
    return intent
