"""The scene a reply described, checked and drawn: one picture of the question's setup."""

from __future__ import annotations

from collections.abc import Sequence

from app.modules.physics.fence import scene_fence
from app.modules.physics.field_lines.build import field_fences
from app.modules.physics.scene_drawing.apparatus import described_apparatus
from app.modules.physics.scene_drawing.beam import described_beam
from app.modules.physics.scene_drawing.describe import described_scene
from app.modules.physics.scene_drawing.forces import described_forces
from app.modules.physics.scene_drawing.illustration import described_wave, illustrated
from app.modules.physics.scene_drawing.motion_graph import described_motion
from app.modules.physics.scene_drawing.relation_graph import described_relation
from app.modules.physics.scene_drawing.setup_motion import described_setup_motion
from app.modules.physics.scene_drawing.standing import described_standing
from app.modules.physics.scene_drawing.vectors import described_vectors, stated_displacements
from app.modules.physics.schemas import SimulationBlockSpec
from app.services.stem.question_parts import statement_before_parts


def _resolved_vector(question: str) -> str | None:
    """A component calculation already gives the full, signed triangle.
    A description of its single given arrow would lose both projections."""
    from app.modules.physics.extract import extract_physics_intent
    from app.modules.physics.solver import solve_physics
    from app.services.solving import SolveServiceError

    intent = extract_physics_intent(question)
    if intent is None or intent.physics_op != "resolve_vector":
        return None
    try:
        scenes = solve_physics(intent).simulation_specs
    except SolveServiceError:
        return None
    return scene_fence(scenes[0].model_dump(mode="json", exclude_none=True)) if scenes else None


def scene_fences(
    descriptions: Sequence[str],
    texts: Sequence[str],
    asked: bool = True,
    asked_to_see: bool | None = None,
) -> list[str]:
    """The pictures of the first described scene that checks against ``texts`` (the user's
    messages, the last first); none when none does. One setup, one scene: a question in
    parts gets one picture of what it is about. A motion's graphs, and the question's own
    arrows, only when their contracts were given (``asked``, review). ``asked_to_see``: the
    student asked to see the picture (``asked`` when not given), the one case a setup that
    asks no quantity is read with its scene's question (``describe._kind_readings``); a
    teaching picture is drawn under the asked contracts but was never asked for."""
    to_see = asked if asked_to_see is None else asked_to_see
    # Both the reply description and the independent picture read pass here.
    # The latter supplies the same text twice for a standalone problem.
    fences: list[str] = []
    if asked and to_see and texts and len(set(texts)) == 1:
        if triangle := _resolved_vector(texts[0]):
            fences.append(triangle)
    # A question in parts is about what it sets out before its first part: the readers read
    # that setup when the whole question, its asks and their numbers, reads as no one scene
    # (a block on a slope asked for in ten parts, 2026-11-27).
    setup = statement_before_parts(texts[0]) if texts else None
    readings = [list(texts), [setup, *texts]] if setup else [list(texts)]
    for body in descriptions:
        drawn = (_setup_picture(body, read, asked, to_see) for read in readings)
        specs = next((found for found in drawn if found), [])
        if specs and not fences:
            fences = [
                scene_fence(spec.model_dump(mode="json", exclude_none=True)) for spec in specs
            ]
    # A motion's graphs beside its scene: the first description of them that checks, a motion
    # in stages or the scene's own motion from rest (``setup_motion``); or a law's curve
    # between two quantities (``relation_graph``).
    described = (
        (
            described_motion(body, texts)
            or described_setup_motion(body, texts)
            or described_relation(body, texts)
        )
        for body in (descriptions if asked else ())
    )
    graphs = next((g for g in described if g), [])
    return [*fences, *(scene_fence(g.model_dump(mode="json", exclude_none=True)) for g in graphs)]


def _setup_picture(
    body: str, texts: Sequence[str], asked: bool, asked_to_see: bool
) -> list[SimulationBlockSpec]:
    """The scene, apparatus, arrows, forces or bar one description draws of ``texts``."""
    specs = described_scene(body, texts, asked_to_see) or described_apparatus(body, texts)
    if not specs and asked:
        specs = described_vectors(body, texts) or described_wave(body, texts)
    if not specs and asked_to_see:
        # A standing wave's harmonics, only on the student's own request (``standing``).
        specs = described_standing(body, texts)
    # The forces on a body and a bar's moments come from the figure read alone
    # (``figure_read``), whose own check of the read is the server's reading.
    return specs or described_forces(body, texts) or described_beam(body, texts)


def physics_fences(
    descriptions: Sequence[str],
    texts: Sequence[str],
    problem: str | None = None,
    asked: bool = True,
    asked_to_see: bool | None = None,
) -> list[str]:
    """Every picture a physics reply described: its field pictures, read from the user's
    own lines (the parts, plates and charges of "Draw the field lines around: a) ..."),
    only when the message asks to see one; then its scene, of the problem a follow-up
    points back to when there is one. ``asked_to_see`` as in ``scene_fences``."""
    scene_texts = [problem, *texts] if problem else list(texts)
    fields = field_fences(descriptions, texts) if asked else []
    fences = [*fields, *scene_fences(descriptions, scene_texts, asked, asked_to_see)]
    # A picture the student asked to see of a setup the question gives no values for is
    # drawn from school defaults, titled an illustration (``illustration``).
    if fences or not (asked if asked_to_see is None else asked_to_see):
        return fences
    if asked and scene_texts and len(set(scene_texts)) == 1:
        if chain := stated_displacements(scene_texts[0]):
            return [scene_fence(chain.model_dump(mode="json", exclude_none=True))]
    drawn = illustrated(descriptions, scene_texts)
    return [scene_fence(spec.model_dump(mode="json", exclude_none=True)) for spec in drawn]
