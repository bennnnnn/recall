"""A reply's description of a physics scene, checked whole before it is drawn.

The reply names the scene and the question's values it uses, never a coordinate:
{"kind": "scene", "scene": "projectile", "values": {"speed": "20 m/s", "angle": "30°",
"height": "45 m"}}. Each value must be one the question states, with its unit and of the
part's kind, each used once, and every other quantity the question states one the scene
can leave aside (``values``). The setup is then the physics readers' own: the question is
read as its solve reads it (``setup``), and the scene is drawn only from a reading of its
kind that agrees with every described value and claim, from the reader's values (a launch's
height and direction, a collision's type, the media's order, the planet). ``guards``
refuses what the words say the scene cannot carry. When the server cannot confirm the
setup, it draws nothing: a refusal is always safe, a wrong picture never is.
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.modules.physics.ask import asks, has_ask
from app.modules.physics.bodies import SCHOOL_GRAVITY
from app.modules.physics.catalog import formula_spec
from app.modules.physics.extractors.stated_values import find_value_with_specific_unit
from app.modules.physics.extractors.unit_patterns import LENGTH_UNIT_PATTERN
from app.modules.physics.scene_drawing.guards import GUARDS
from app.modules.physics.scene_drawing.kinds import SCENES, Part, Quantities, SceneKind
from app.modules.physics.scene_drawing.setup import fall_window_question, setup_readings
from app.modules.physics.scene_drawing.values import Stated, dimension_of, stated_texts
from app.modules.physics.scene_drawing.weight_parts import with_weight_parts
from app.modules.physics.schemas import PhysicsIntent, SimulationBlockSpec
from app.modules.physics.solvers.si import to_si
from app.modules.turn_reading.see_request import asks_for_a_drawing, asks_to_see
from app.services.law_binding.givens import Given

logger = logging.getLogger(__name__)


class _Scene(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str
    scene: str
    values: dict[str, str] = Field(default_factory=dict, max_length=6)
    sticks: bool | None = None
    elastic: bool | None = None
    horizontal: bool | None = None
    # A slope's block with its weight resolved along and into the slope (``weight_parts``).
    components: bool | None = None


def normalized(block: dict[str, Any]) -> dict[str, Any]:
    """Accept the two scene envelopes readers emit. Claims still have to match the setup."""
    kind = block.get("kind")
    if isinstance(kind, str) and kind in SCENES:
        if "scene" in block and block["scene"] != kind:
            return block
        if "values" in block:
            block = {**block, "kind": "scene", "scene": kind}
        else:
            flat = {key: value for key, value in block.items() if key != "kind"}
            block = {"kind": "scene", "scene": kind, "values": flat}
    values = block.get("values")
    if block.get("kind") != "scene" or not isinstance(values, dict):
        return block
    parts = dict(values)
    flags: dict[str, bool] = {}
    for key in ("sticks", "elastic", "horizontal", "components"):
        if key not in parts:
            continue
        # Move only unambiguous booleans. A conflicting or malformed claim stays
        # among the measurements, where validation rejects it.
        value = parts[key]
        if isinstance(value, str) and value in ("true", "false"):
            value = value == "true"
        if not isinstance(value, bool) or (key in block and block[key] is not value):
            return block
        flags[key] = value
        del parts[key]
    return {**block, **flags, "values": parts}


def described_scene(
    body: str, texts: Sequence[str], asked: bool = False
) -> list[SimulationBlockSpec]:
    """The scene one ```draw block describes, drawn by its solver's builder; none when the
    block is no scene or does not check against ``texts`` (the problem first). ``asked``:
    the message asks to see the picture, so a setup that asks for no quantity is read with
    its scene's own question (``_kind_readings``)."""
    try:
        data = json.loads(body)
    except ValueError:
        logger.info("described scene not read: no JSON")
        return []
    if not isinstance(data, dict):
        return []
    data = normalized(data)
    if data.get("kind") != "scene":
        return []  # a field picture's block, or another kind
    try:
        described = _Scene.model_validate(data)
    except ValidationError as exc:
        logger.info("described scene not read: %s", exc.errors()[0].get("loc"))
        return []
    return _checked_scene(described, texts, asked)


def stated_launch(stated: Stated) -> SimulationBlockSpec | None:
    """One speed, angle and launch height at most. Reuse the same checks as
    a described launch, including direction, gravity and every unused value."""

    parts = {
        dimension_of("m/s"): "speed",
        dimension_of("degrees"): "angle",
        dimension_of("m"): "height",
    }
    values = {
        parts[g.dimension]: stated.text[g.start : stated.after_at(g)]
        for g in stated.left
        if g.dimension in parts
    }
    if "speed" not in values or len(values) < 2:
        return None
    described = _Scene(
        kind="scene", scene="projectile", values=values, horizontal="angle" not in values
    )
    scenes = _checked_scene(described, [stated.text], asked=True)
    return scenes[0] if scenes else None


def _checked_scene(
    described: _Scene, texts: Sequence[str], asked: bool
) -> list[SimulationBlockSpec]:
    kind = SCENES.get(described.scene)
    if kind is None:
        logger.info("described scene %s not drawn: no such scene", described.scene[:40])
        return []
    if asked and described.scene == "free_fall" and texts:
        texts = [fall_window_question(texts[0]), *texts[1:]]
    stated = stated_texts(texts)
    held = _values(kind, described, stated)
    if held is None:
        logger.info(
            "described scene %s not drawn: its values (parts %s)",
            described.scene,
            ",".join(sorted(described.values)),
        )
        return []
    drawn = None
    if not GUARDS[described.scene](stated, held):
        readings = _kind_readings(kind, stated.text, asked)
        drawn = next(
            (q for r in readings if (q := _agreed(kind, described, held, r)) is not None), None
        )
    if drawn is None:
        logger.info("described scene %s not drawn: no reading agrees", described.scene)
        return []
    specs = kind.draw(drawn)
    if not described.components:
        return specs
    # The weight resolved along and into the slope, of the reader's mass and g.
    mass, g = (_si(drawn, param) for param in ("m", "g"))
    return [with_weight_parts(spec, mass, g or SCHOOL_GRAVITY["earth"]) for spec in specs]


def _kind_readings(kind: SceneKind, text: str, asked: bool) -> list[PhysicsIntent]:
    """The readers' readings of ``text`` that read this kind's setup. A request to see a
    setup (``asked``) that asks for no quantity, which the readers therefore read nothing
    in, is read again with the kind's own question after it: its values are still the
    user's, each held to the description as any reading is (``_agreed``). A question that
    asks for something the readers decline stays unread, and a statement the student did
    not ask to see is never read so: a setup the readers misread with a question ("a double
    pendulum", "with air drag") is then only ever drawn on the student's own request."""
    readings = setup_readings(text)
    if asked and not readings and kind.ask:
        alone = _setup_sentences(text) if kind.values_alone else ""
        setups = [setup for setup in (text if not asks(text) else "", alone) if setup]
        for setup, question in ((s, q) for s in setups for q in kind.ask.splitlines()):
            readings = [
                reading
                for reading in setup_readings(f"{setup}\n{question}")
                if reading.physics_op in kind.reads
            ]
            if readings:
                break
    return [reading for reading in readings if reading.physics_op in kind.reads]


_SENTENCES = re.compile(r"(?<=[.?!])\s+|\n+")


def _setup_sentences(text: str) -> str:
    """``text`` without the sentences that ask: the setup a question states, read with the
    kind's own question in place of the student's. "… toward each other at 20 m/s and
    30 m/s. when and where do they meet?" asked two things the readers read together as
    none, and "draw it" drew nothing (physics round, 2026-12-17, T1 #8). Only on the
    student's request, for a scene its values alone set (``SceneKind.values_alone``: the words
    of a removed sentence, "on Jupiter", would change another), and every value of the removed
    sentences is still the question's: one the scene does not take draws nothing
    (``_values``). "" when every sentence asks."""
    sentences = [part for part in _SENTENCES.split(text) if part.strip()]
    kept = [s for s in sentences if not has_ask(s) and not _asks_for_the_picture(s)]
    dropped = [s for s in sentences if s not in kept]
    # A dropped sentence must ask and change nothing: "what if the first car were twice as
    # fast?" or "if instead they drive away from each other?" is another motion, and its
    # words, with no value in them, would never reach the checks (review of #3124). A
    # request to see it is held only to the words that set a condition or compare: "draw
    # it with labels" or "draw it, but bigger" asks how to show the setup, never another one
    # (review of #3124, round 2).
    if any(_changes_the_setup(sentence) for sentence in dropped):
        return ""
    return " ".join(kept) if dropped else ""


# A condition or a comparison, in an asking sentence or a request to see.
_CONDITION_OR_COMPARISON = re.compile(
    r"\b(?:if|unless|suppos\w*|assum\w*|given|instead|rather|twice|half|double\w*|tripl\w*"
    r"|times|faster|slower|quicker|than)\b",
    re.IGNORECASE,
)
# A clause that may set a condition in an asking sentence: "when do they meet with ...".
_CLAUSE = re.compile(r"\b(?:with|without|while|after|before|once|but|except)\b", re.IGNORECASE)


def conditional_setup(text: str) -> bool:
    """A condition or comparison can change even a numerically complete setup."""
    return _CONDITION_OR_COMPARISON.search(text) is not None


def _changes_the_setup(sentence: str) -> bool:
    if conditional_setup(sentence):
        return True
    return not _asks_for_the_picture(sentence) and _CLAUSE.search(sentence) is not None


def _asks_for_the_picture(sentence: str) -> bool:
    """The student's request to see the setup, however it says how to show it: "draw it",
    "draw it with labels", "animate it with the cars"."""
    return asks_to_see(sentence) or asks_for_a_drawing(sentence)


def _si(drawn: Quantities, param: str) -> float | None:
    if param not in drawn:
        return None
    value, unit = drawn[param]
    return to_si(value, unit, expected_key=param) if unit else value


def _values(kind: SceneKind, described: _Scene, stated: Stated) -> dict[str, Given] | None:
    """Each described value stated once, of its part's kind; every other stated quantity
    one the scene may leave aside."""
    if set(described.values) - set(kind.parts):
        return None
    if any(part.required and name not in described.values for name, part in kind.parts.items()):
        return None
    held: dict[str, Given] = {}
    for name, written in described.values.items():
        part = kind.parts[name]
        given = stated.take(written, part.sample)
        if given is None or not _labelled(stated, given, part):
            return None
        held[name] = given
    if described.scene == "refraction" and "index_from" not in held:
        stated.take_air()  # "from air (n = 1.00)": the index a refraction from air needs not
    if "g" in kind.parts and "g" not in held:
        gravity = stated.take_gravity()  # "Take g = 9.8 m/s²": the reader must read it too
        if gravity is not None:
            held["g"] = gravity
    return None if stated.leaves_out(kind.tolerates) else held


def _labelled(stated: Stated, given: Given, part: Part) -> bool:
    """A length the part's words must name is the one they name, by the readers' own rule
    (the length nearest the word): "pulled down 4 cm" is no stretch, and "the spring is
    20 cm long" no swing."""
    if not part.labels:
        return True
    named = find_value_with_specific_unit(
        stated.text, LENGTH_UNIT_PATTERN, part.labels, require_keyword=True
    )
    return named is not None and _same(given, named[0], named[1], part.param)


def _same(given: Given, value: float, unit: str, param: str) -> bool:
    try:
        read = to_si(value, unit, expected_key=param)
    except Exception as exc:  # A reading in a unit of another kind agrees with nothing.
        logger.info("described scene: %s read in another unit (%s)", param, type(exc).__name__)
        return False
    written = given.si if given.si is not None else given.value
    return math.isclose(written, read, rel_tol=1e-6, abs_tol=1e-12)


def _agreed(
    kind: SceneKind, described: _Scene, held: dict[str, Given], reading: PhysicsIntent
) -> Quantities | None:
    """The reader's values to draw from, when its reading agrees with every described
    value and claim; None when it does not."""
    params = reading.physics_params or {}
    units = reading.physics_units or {}
    # A reading that names no g takes Earth's school g, the one its solve uses.
    with_g = {"g": SCHOOL_GRAVITY["earth"], **params}
    g_units = {"g": "m/s^2", **units}
    # A reading whose law takes no g is held to none: a period never depends on it, and a
    # stated "Take g = 9.8" is no other value (review of #3127).
    spec = formula_spec(reading.physics_op or "")
    gravity_free = (
        spec is not None
        and "g" not in params
        and not any(variable.name == "g" for variable in spec.variables)
    )
    words = {
        kind.parts[name].param: (given.value, given.unit)
        for name, given in held.items()
        if kind.parts[name].words_only
    }
    for name, given in held.items():
        param = kind.parts[name].param
        if not param or name in kind.unordered or kind.parts[name].words_only:
            continue
        if param == "g" and gravity_free:
            continue
        if param not in with_g or not _same(given, with_g[param], g_units.get(param, ""), param):
            return None
    if kind.unordered:
        written = [held[name] for name in kind.unordered if name in held]
        read = [kind.parts[name].param for name in kind.unordered]
        if not _same_bodies(written, [(params.get(p), units.get(p, ""), p) for p in read]):
            return None
    if not _claims_agree(described, held, params, units):
        return None
    flags = {flag: (1.0, "") for op, flag in kind.marks if op == reading.physics_op}
    # A labelled part the description did not name is not the reading's to draw.
    unnamed = {part.param for name, part in kind.parts.items() if part.labels and name not in held}
    return (
        {
            param: (params[param], units.get(param, ""))
            for param in kind.setup
            if param in params and param not in unnamed
        }
        | words
        | flags
    )


def _same_bodies(written: list[Given], read: list[tuple[float | None, str, str]]) -> bool:
    """The described masses are the reader's, in either order."""
    if len(written) != len(read) or any(value is None for value, _unit, _param in read):
        return False
    left = list(read)
    for given in written:
        match = next(
            (one for one in left if one[0] is not None and _same(given, one[0], one[1], one[2])),
            None,
        )
        if match is None:
            return False
        left.remove(match)
    return True


def _claims_agree(
    described: _Scene, held: dict[str, Given], params: dict[str, float], units: dict[str, str]
) -> bool:
    """A claim the reply makes is the reader's reading: the bodies stick or bounce off
    elastically as the reader read the collision; a launch is horizontal only when the
    reader read 0°; a block slides down a slope too steep for its friction to hold it."""
    scene = described.scene
    if scene == "collision":
        if bool(described.sticks) == bool(described.elastic):
            return False
        return params.get("elastic") == (1.0 if described.elastic else 0.0)
    if described.sticks or described.elastic:
        return False
    if scene == "free_fall":
        return not described.horizontal and params.get("v0") == 0 and params.get("h0", 0) > 0
    if scene == "projectile":
        if described.horizontal:
            return "angle" not in held and params.get("angle") == 0.0
        return "angle" in held
    if described.horizontal:
        return False
    if scene in ("lens", "concave_mirror"):
        # Never a mirror the reader read drawn as a lens, nor a diverging element drawn as a
        # concave mirror; a lens is drawn as the reader reads it, converging or diverging
        # (physics round, 2026-12-17, T10 #7). A mirror's image height is read with no
        # mirror flag (review of #2782): its guard holds the words to one concave mirror,
        # and its scene draws one itself.
        if scene == "concave_mirror":
            return params.get("diverging") != 1.0
        return params.get("mirror") != 1.0
    if scene == "incline":
        angle, mu = params.get("angle"), params.get("mu")
        if params.get("motion_sign", 1.0) != 1.0 or angle is None or mu is None:
            return False
        return mu < math.tan(to_si(angle, units.get("angle", "deg"), expected_key="angle"))
    return True
