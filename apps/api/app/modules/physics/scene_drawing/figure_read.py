"""The picture a physics question is taught from, read beside the reply and drawn by the server.

A Grade 11 textbook round (2026-11-25) put 150 questions to the app; 77 needed a picture (the
forces on a box on a ramp, two displacements head to tail, a bar with its moments, a
projectile's path) and 11 got one. The reply was asked to describe its setup in a ```draw
block, and the fast reply models mostly left it out; nothing else drew a picture the student
had not asked for. The owner (2026-11-25): "Diagrams must be drawn".

So, as maths does (``math.figure.read``), one short structured call beside the reply says
what the question's picture is, in the blocks a physics reply describes (``contract``): a
scene, the question's own arrows, the forces on one body, a bar's moments, a motion's graph
and, asked for, an electric field. The server holds the block to the question exactly as it
holds a reply's (``build.physics_fences``): every value one the question states, every force
the server's own reading of the situation, every stated value of the picture's kind drawn.
One that does not hold draws nothing, and no picture ever waits for the reply's first word
(``chat.figure_turn`` adds it under the reply when it is done). Nothing here raises into a
turn.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel

from app.core import sympy_executor
from app.core.config import Settings
from app.models.routing_lanes import ROUTING
from app.modules.physics.field_lines.contract import FIELD_DRAW_CONTRACT
from app.modules.physics.scene_drawing.contract import (
    BEAM_VOCABULARY,
    FORCES_VOCABULARY,
    ILLUSTRATION_VOCABULARY,
    MOTION_DRAW_CONTRACT,
    RELATION_VOCABULARY,
    SCENE_VOCABULARY,
    VECTORS_DRAW_CONTRACT,
    WAVE_VOCABULARY,
)
from app.modules.physics.scene_drawing.schematics.contract import SCHEMATIC_CONTRACT
from app.modules.physics.schemas import SimulationBlockSpec
from app.modules.physics.solvers.line_scenes import SEES_MOTION
from app.services.stem.figure_read_message import figure_read_message

logger = logging.getLogger(__name__)

_MAX_TOKENS = 700
# A question in many parts states its last pictures late ("8. Graphs: ..."): read it whole.
_MAX_CHARS = 4000
# The most pictures one question gets: its setup and its motion's graphs.
_MOST_BLOCKS = 3


class PhysicsPictureRead(BaseModel):
    """The block that draws the question's picture, the blocks of the pictures it asks for
    (its free-body diagram and its motion's graphs), or none."""

    draw: dict[str, Any] | list[dict[str, Any]] | None = None


_ASKED = (
    "The user wants to see a picture for this physics question. Say what it shows as one "
    "block below, from what the question states; a question that asks for several pictures "
    "(a free-body diagram and its motion's graphs) gets a block for each.\n"
)
# Not asked: the picture a textbook draws beside the problem (owner, 2026-11-25).
_TEACH = (
    "Choose a textbook visual that helps explain the physical situation even if no "
    "calculation or drawing was requested. Show the mechanism, relationship or change "
    "behind the student's confusion. Treat their guesses as claims to check, never as "
    "givens. For comparisons give one block per distinct setup. For word-only requests, "
    "mere definitions, conversions, insufficient information or unsupported situations "
    "return null. Never choose a particular arrangement the user leaves ambiguous. "
    "An illustration can show a qualitative concept without invented measurements.\n"
)
_RULES = (
    'Answer only JSON: {"draw": <one block>}, {"draw": [<a block for each picture asked, '
    'in the order asked>]} or {"draw": null}. Each block is the JSON '
    "named below (a reply writes it in a ```draw block; here it is the value of draw). "
    "Copy every value exactly as the question writes it, with its unit; never a value you "
    "worked out, never a coordinate. Draw what the question describes, at the moment it "
    "describes it. Never guess a value, a direction or a force the question does not give: "
    "a block that would need one is null, as no picture is better than a wrong one.\n"
    "When the last message only asks to draw, show or animate it, the picture is the "
    "problem in the earlier user messages, with the values they state: the block that "
    "holds those values, never an illustration. When they hold several problems, it is the "
    "one the last message is about (usually the latest).\n"
    "A body at rest, held or in limiting equilibrium on a slope, or pulled or pushed along "
    "a surface, is forces; the incline scene is a block sliding down with a stated "
    "coefficient of friction, and a block on a frictionless or smooth slope is forces "
    "(weight and normal). Arrows of one quantity the question gives directions are "
    "vectors. A bar with forces at points along it is beam.\n"
    'Examples: "A box is pulled along a flat table with a force of 7 N. Its mass is 2 kg. '
    'Find the coefficient of kinetic friction." -> {"draw": {"kind": "forces", "body": '
    '"box", "forces": ["weight", "normal", "tension", "friction"]}}; "A crate weighing '
    '40 N rests on a ramp at 25°." -> {"draw": {"kind": "forces", "body": "crate", '
    '"forces": ["weight", "normal", "friction"]}}; "A cyclist rides 4 km due south then 3 '
    'km due west. Find the displacement." -> {"draw": {"kind": "vectors", "layout": '
    '"chain", "quantity": "displacement", "arrows": [{"size": "4 km", "direction": "due '
    'south"}, {"size": "3 km", "direction": "due west"}], "resultant": true}}; "What is '
    'Newton\'s first law?" -> {"draw": null}; "Convert 72 km/h to m/s." -> {"draw": '
    "null}.\n\n"
)


def _prompt(asked: bool) -> str:
    blocks = [
        "A scene: " + SCENE_VOCABULARY,
        VECTORS_DRAW_CONTRACT,
        FORCES_VOCABULARY,
        BEAM_VOCABULARY,
        MOTION_DRAW_CONTRACT,
    ]
    if asked:
        blocks += [RELATION_VOCABULARY, FIELD_DRAW_CONTRACT]
    blocks += [SCHEMATIC_CONTRACT, WAVE_VOCABULARY, ILLUSTRATION_VOCABULARY]
    return (_ASKED if asked else _TEACH) + _RULES + "\n\n".join(blocks)


async def read_physics_picture(
    settings: Settings,
    question: str,
    earlier: Sequence[str],
    *,
    asked: bool,
    instruction: str | None = None,
) -> list[dict[str, Any]]:
    """The blocks the question's pictures are, as the figure read says them; none for none."""
    if instruction is None:
        from app.modules.physics.scene_drawing.lab_plot import FIT_CONTRACT
        from app.modules.physics.scene_drawing.quantity_roles import SETUP_CONTRACT, setup_prompt

        prompt = setup_prompt(problem_text(question, earlier))
        if prompt == FIT_CONTRACT:
            return await _read_blocks(settings, question, earlier, prompt)
        if prompt == SETUP_CONTRACT or (prompt and not asked):
            instruction = _prompt(asked) + "\n" + prompt
        elif prompt:
            blocks = await _read_blocks(settings, question, earlier, prompt)
            if len(blocks) == 1 and blocks[0].get("kind") in {"setup", "motion", "fit"}:
                return blocks
    return await _read_blocks(settings, question, earlier, instruction or _prompt(asked))


async def _read_blocks(
    settings: Settings, question: str, earlier: Sequence[str], instruction: str
) -> list[dict[str, Any]]:
    from app.core.redis import get_redis_client
    from app.gateways.structured_completion import complete_structured
    from app.services import quota as quota_service

    try:
        if await quota_service.global_spend_exceeded(get_redis_client(), settings):
            return []
        read = await complete_structured(
            settings=settings,
            # The lane that reads a physics question beside the reply (the formal reader's):
            # the maths figure read's model left the forces on a box on a ramp undrawn.
            model_alias=ROUTING.physics_setup,
            messages=[
                {"role": "system", "content": instruction},
                {
                    "role": "user",
                    "content": figure_read_message(question, earlier, question_chars=_MAX_CHARS),
                },
            ],
            schema=PhysicsPictureRead,
            max_tokens=_MAX_TOKENS,
            timeout_seconds=settings.figure_read_timeout_seconds,
            allow_fallback=False,
            quiet_timeout=True,
        )
    except Exception as exc:  # A read is a hint: any failure draws nothing.
        logger.info("physics figure read failed (%s)", type(exc).__name__)
        return []
    return _blocks(read.draw) if read is not None else []


def _blocks(draw: dict[str, Any] | list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    """The read's blocks, in its order: none for null or a block of no kind."""
    blocks = [draw] if isinstance(draw, dict) else list(draw or [])
    drawn = [block for block in blocks if block.get("kind") not in (None, "none")]
    return drawn[:_MOST_BLOCKS]


def problem_text(question: str, earlier: Sequence[str]) -> str:
    """The text the picture's values are held to: the message alone, or on a follow-up the
    problem it follows and every message since, the message last ("A 2 kg box rests on a 30°
    ramp" then "What if the mass is 5 kg?" holds the box and its slope; review of #2603).
    ``earlier`` is the problem's messages, oldest first, and empty for a message that stands
    alone (``chat.figure_turn``)."""
    lines = [text for text in earlier if text.strip()]
    return "\n".join([*lines, question]) if lines else question


def _fit_source(question: str, earlier: Sequence[str]) -> str | None:
    """The reader sees the latest request. A quoted result is not a new observation."""
    from app.modules.physics.scene_drawing.lab_plot import FIT_CONTRACT
    from app.modules.physics.scene_drawing.quantity_roles import setup_prompt

    if len(earlier) == 1 and setup_prompt(earlier[0]) == FIT_CONTRACT:
        if setup_prompt(question) == FIT_CONTRACT:
            return question
        return earlier[0]
    return None


def problem_fences(
    descriptions: Sequence[str], question: str, earlier: Sequence[str], asked: bool
) -> list[str]:
    """The pictures the read's blocks draw of the problem, held to the whole problem: its
    oldest message on, every value to one it states and every value it states to the
    picture. No earlier line is left out: any may set the problem's world or a condition the
    later lines leave unsaid ("Imagine we're on Jupiter.", "from the top of a 45 m cliff"),
    so a line that is no part of it ("for the exercise i got 0.314 s, option b" before
    "animate the pendulum") draws nothing rather than a picture of another setting (review
    of #2782)."""
    from app.modules.physics.fence import scene_fence
    from app.modules.physics.scene_drawing.build import physics_fences
    from app.modules.physics.scene_drawing.quantity_roles import comparison_fences, setup_scene
    from app.modules.physics.scene_drawing.schematics.read import schematic_for

    # Each named picture owns one block. Only a single explicit request may
    # use the standalone fallback without a matching model description.
    problem = problem_text(question, earlier)
    if pictures := comparison_fences(descriptions, problem):
        return pictures
    drawings = []
    multi = len(descriptions) > 1
    groups = [[raw] for raw in descriptions[:_MOST_BLOCKS]] if multi else [descriptions]
    for group in groups:
        drawing = setup_scene(group, problem)
        if drawing is None:
            drawing = schematic_for(group, problem, followup=bool(earlier) or multi or not asked)
        if drawing:
            drawings.append(scene_fence(drawing.model_dump(mode="json", exclude_none=True)))
    if drawings and not multi:
        return drawings

    fences = physics_fences(
        descriptions,
        [problem, question],
        None,
        True,  # the read's block was asked under every contract
        asked,  # but only the student's own request reads a setup with its question
    )

    if not asked and not earlier and not drawings and not fences:
        from app.modules.physics.scene_drawing.illustration import illustrated

        # Only an explicit qualitative illustration, never a fallback from
        # a rejected numerical setup or a request about an earlier problem.
        for spec in illustrated(descriptions[:_MOST_BLOCKS], [question]):
            drawings.append(scene_fence(spec.model_dump(mode="json", exclude_none=True)))
    if drawings:
        return list(dict.fromkeys([*drawings, *fences]))[:_MOST_BLOCKS]
    if fences or not asked or earlier:
        return fences
    # A missing model description must not lose a motion the whole
    # question independently determines. Never infer from a partial follow-up.
    from app.modules.physics.force_drawn import sliding
    from app.modules.physics.force_pictures import force_picture
    from app.modules.physics.scene_drawing.known_setup import stated_scene
    from app.modules.physics.scene_drawing.vectors import stated_force_motion

    scene = stated_scene(question)
    if scene is None:
        if not SEES_MOTION.search(question):
            return []
        scene = stated_force_motion(question)
    if scene is None:
        picture = force_picture(question, asked=False)
        if picture is not None and (resolved := sliding(picture, question)) is not picture:
            scene = resolved.spec
    return [scene_fence(scene.model_dump(mode="json", exclude_none=True))] if scene else []


async def draw_physics_figure(
    question: str, earlier: Sequence[str], settings: Settings, *, asked: bool = True
) -> str | None:
    """The fence of the question's picture, read and checked; None when nothing is drawn.
    ``earlier``: the problem's earlier messages, oldest first."""
    if not settings.figure_read_enabled or not question.strip():
        return None
    if not asked and not settings.teaching_figures_enabled:
        return None
    if source := _fit_source(question, earlier):
        from app.modules.physics.scene_drawing.lab_plot import FIT_CONTRACT

        blocks = await read_physics_picture(
            settings, question, earlier, asked=asked, instruction=FIT_CONTRACT
        )
        if len(blocks) != 1 or blocks[0].get("kind") != "fit":
            return None
        question, earlier = source, []
    else:
        blocks = await read_physics_picture(settings, question, earlier, asked=asked)
    if not blocks and (not asked or earlier):
        return None
    try:
        fences = await sympy_executor.run_sympy(
            problem_fences,
            [json.dumps(block) for block in blocks],
            question,
            list(earlier),
            asked,
            timeout=settings.stem_solve_timeout_seconds,
        )
    except Exception as exc:  # A failed build draws nothing; the reply stands.
        logger.info("physics figure build failed (%s)", type(exc).__name__)
        return None
    kinds = ",".join(str(b.get("of") or b.get("scene") or b["kind"]) for b in blocks)
    way = "asked" if asked else "teach"
    logger.info("physics figure %s: %s -> %d drawn", way, kinds, len(fences))
    if len(fences) == 1:
        return fences[0]
    return "\n\n".join(fences) if fences else None


_CHANGE = """
Determine whether the new request ONLY changes the wiring of the same components.
Return {"draw":{"kind":"rewire","arrangement":"parallel"}} or use arrangement "series".
The new arrangement must be unambiguous. Keep the same supply, polarity, component
identities, ratings and count. Subsequent questions about the effects of removing
a component do not change the requested drawing of the intact network. For any
other edit, negation, ambiguity or unrelated turn return {"draw":null}.
"""


async def changed_network(line: str, prior: str, settings: Settings) -> SimulationBlockSpec | None:
    from app.modules.physics.givens import scan_givens
    from app.modules.physics.scene_drawing.lamp_network import lamp_network

    if len(line) > 1200 or scan_givens(line) or not (original := lamp_network(prior)):
        return None
    blocks = await read_physics_picture(settings, line, [prior], asked=True, instruction=_CHANGE)
    if len(blocks) != 1 or not original.circuit:
        return None
    mode = "parallel" if original.circuit.load.series else "series"
    if blocks[0] != {"kind": "rewire", "arrangement": mode}:
        return None
    return lamp_network(prior, rewire=mode)
