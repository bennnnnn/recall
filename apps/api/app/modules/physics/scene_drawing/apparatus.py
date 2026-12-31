"""A circuit or a plane mirror a reply describes, checked against the question and drawn by
the builders physics' solves draw with.

"Draw the circuit diagram for this" after a worked series circuit came back as a Mermaid
flowchart, and "Construct a ray diagram ... in front of a plane mirror" as "I can't draw the
rays myself" (Grade 8 round, 2026-11-18): neither is a scene of the closed vocabulary, and a
question in parts never reached a solve that draws one. The reply names the setup in a
```draw block, never a coordinate:

- {"kind": "circuit", "arrangement": "series", "supply": "120 V", "resistors": ["40 Ω",
  "40 Ω"]}: every value one the question states, and the circuit the physics readers read
  in it (``setup_readings``: the whole question, each of its parts, then the question
  without its requests to draw) the same network. A network no solve reads (a question
  asking several things, values written as a list) is the circuit reader's own reading of
  the setup (``extractors.circuits.stated_network``), unless the question changes the
  circuit. A lamp, meter or switch the question gives no resistance is another circuit.
  The schematic is the solve's own (``circuit_scenes``), labelled with the stated values
  and the current the server works out from them.
- {"kind": "plane_mirror", "object_distance": "30 cm"} (the distance only when the
  question states one): a question that names a plane mirror and no curved one. The
  server places the object, its virtual image as far behind the mirror, and two rays
  from the object's tip with their construction lines behind the mirror.

A description that does not check draws nothing: a refusal is always safe.
"""

from __future__ import annotations

import json
import logging
import math
import re
from collections.abc import Sequence
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.modules.physics.claims import question_without_claims
from app.modules.physics.display import GIVEN_FIGURES, plain_number
from app.modules.physics.extractors.circuits import names_another_part, stated_network
from app.modules.physics.givens import PHYSICS_UNITS
from app.modules.physics.numbers import normalize_physics_units
from app.modules.physics.scene_drawing.cell_circuit import cell_circuit
from app.modules.physics.scene_drawing.relation_laws import si
from app.modules.physics.scene_drawing.setup import setup_readings
from app.modules.physics.scene_drawing.values import Stated, dimension_of
from app.modules.physics.schemas import (
    OpticsArrow,
    OpticsRay,
    OpticsSpec,
    PhysicsIntent,
    SimulationBlockSpec,
)
from app.modules.physics.solver import solve_physics
from app.modules.physics.solvers.resistor_network import RESISTOR_KEY_RE
from app.services.law_binding.fit import read_givens
from app.services.law_binding.givens import Given

logger = logging.getLogger(__name__)

# The texts a follow-up's picture may be of: the problem it points back to, the line, and
# the user's messages before it, newest first.
_MAX_TEXTS = 4
# The readings of a network, by its wiring; a current's reading carries the supply.
_READS: dict[str, tuple[str, ...]] = {
    "series": ("series_current", "series_resistance"),
    "parallel": ("parallel_current", "parallel_resistance"),
    "series_parallel": ("series_parallel_current", "series_parallel_resistance"),
}
_PLANE_MIRROR = re.compile(r"\bplane\s+mirrors?\b", re.IGNORECASE)
_CURVED = re.compile(
    r"\b(?:concave|convex|curved|spherical|parabolic)\b|\bfocal\b|\blens(?:es)?\b",
    re.IGNORECASE,
)


class _Circuit(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["circuit"]
    arrangement: Literal["series", "parallel", "series_parallel"]
    # One resistor only beside a cell's internal resistance (``cell_circuit``).
    resistors: list[str] = Field(min_length=1, max_length=6)
    supply: str | None = None
    internal: str | None = None


class _Mirror(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["plane_mirror"]
    object_distance: str | None = None


def described_apparatus(body: str, texts: Sequence[str]) -> list[SimulationBlockSpec]:
    """The circuit or plane mirror one ```draw block describes, of the first of ``texts``
    it checks against; none when it is neither or checks against none."""
    try:
        data = json.loads(body)
    except ValueError:
        return []
    kind = data.get("kind") if isinstance(data, dict) else None
    if kind not in ("circuit", "plane_mirror"):
        return []
    try:
        described: _Circuit | _Mirror = (
            _Circuit.model_validate(data) if kind == "circuit" else _Mirror.model_validate(data)
        )
    except ValidationError as exc:
        logger.info("described %s not read: %s", kind, exc.errors()[0].get("loc"))
        return []
    for text in [t for t in texts if t and t.strip()][:_MAX_TEXTS]:
        drawn = (
            _circuit(described, text)
            if isinstance(described, _Circuit)
            else _mirror(described, text)
        )
        if drawn:
            return drawn
    logger.info("described %s not drawn: no text it checks against", kind)
    return []


# The kinds of value a circuit's network carries: its resistances and its supply's voltage.
_CIRCUIT_KINDS = frozenset(kind for kind in (dimension_of("Ω"), dimension_of("V")) if kind)


def _quantity(written: str, sample: str) -> Given | None:
    """``written`` as one quantity of ``sample``'s kind ("40 Ω" of "Ω"), else None."""
    read = list(read_givens(f"{written}", PHYSICS_UNITS))
    kind = read_givens(f"1 {sample}", PHYSICS_UNITS)
    if len(read) != 1 or not kind or read[0].dimension != kind[0].dimension:
        return None
    return read[0]


def _stated(given: Given, stated: Stated) -> bool:
    """The question states this value, of this kind (a value named twice, "two 40 Ω
    resistors", is stated once)."""
    return any(
        one.dimension == given.dimension and math.isclose(si(one), si(given), rel_tol=1e-9)
        for one in stated.left
    )


def _circuit_voltage(text: str) -> str:
    return re.sub(r"(?<=\d)([ \t]*)v\b(?![/^])", r"\1V", text)


def _circuit(described: _Circuit, text: str) -> list[SimulationBlockSpec]:
    """The network the readers read in ``text`` with the described resistors, supply and
    wiring: two readings that agree (a pair in parallel in series with a third resistor is
    ``series_parallel``, never three in series). Read as written first; then, with a claimed
    result taken out ("my teacher says total is 18 Ω", which is no part of the network and
    which no reader reads it beside, T11 #10). Taken out first, a setup after a claim's lead
    ("My textbook says R1 = 6 Ω and R2 = 3 Ω are in series ...") lost its own values (review
    of #3120, round 2)."""
    drawn = _circuit_of(described, text)
    unclaimed = question_without_claims(text)
    return drawn or (_circuit_of(described, unclaimed) if unclaimed != text else [])


def _circuit_of(described: _Circuit, text: str) -> list[SimulationBlockSpec]:
    # The network reader accepts "across 30v". Hold the drawing to the same supply.
    text = _circuit_voltage(normalize_physics_units(text))
    if described.internal:
        return cell_circuit(described.supply, described.internal, described.resistors, text)
    if len(described.resistors) < 2:
        return []
    stated = Stated.of(text)
    # A lamp, a meter or a switch beside the resistors is another circuit, on either path:
    # a request-free reading of the setup reads the resistors alone (review of #2898).
    if names_another_part(stated.text):
        return []
    resistors = [_quantity(value, "Ω") for value in described.resistors]
    supply = _quantity(_circuit_voltage(described.supply), "V") if described.supply else None
    if any(r is None for r in resistors):
        return []
    if described.supply and (supply is None or not _stated(supply, stated)):
        return []
    # Every resistance and voltage the words state is the network's: "what if the battery
    # were 12 V?" beside a 6 V block, an 8 Ω replacing the 4 Ω, a source's 0.5 Ω, or a 12 V
    # supply the block leaves out is another circuit (review of #2782), on either path.
    named = [r for r in resistors if r is not None] + ([supply] if supply is not None else [])
    if not _all_stated_named(stated, named):
        return []
    ohms = sorted(si(r) for r in resistors if r is not None)
    found = None
    if all(_stated(r, stated) for r in resistors if r is not None):
        found = _network_reading(setup_readings(stated.text), described.arrangement, ohms, supply)
    if found is None and _CHANGED.search(stated.text) is None:
        # No solve reads a network whose question asks for several things at once, or one
        # that writes its values as a list ("2, 3 and 5 ohm", whose 2 reads as no
        # resistance): the circuit reader's own reading of the setup, its every resistor the
        # block's (``stated_network``). A question that changes the circuit ("if the voltage
        # is doubled", "the 5 ohm resistor is removed") asks about another one.
        found = _stated_network(stated.text, described.arrangement, ohms, supply)
    return _drawn(found) if found is not None else []


# Words that change the circuit the question sets out: its picture would be the old one.
_CHANGED = re.compile(
    r"\b(?:if|suppose|instead|now|new|doubled?|halved?|tripled?|removed?|replaced?"
    r"|changed?|swapped|increased?|decreased?|reduced?|added|disconnected|shorted"
    r"|short[\s-]circuit(?:ed)?|bypassed|taken\s+out)\b",
    re.IGNORECASE,
)


def _stated_network(
    text: str, arrangement: str, ohms: list[float], supply: Given | None
) -> PhysicsIntent | None:
    """The network the circuit reader reads in ``text``, whatever the question asks, when
    it is the described one: the same wiring, resistors and supply."""
    reading = stated_network(text)
    if reading is None or reading.physics_op not in _READS.get(arrangement, ()):
        return None
    return reading if _same_network(reading, ohms, supply) else None


def _all_stated_named(stated: Stated, named: Sequence[Given]) -> bool:
    """Each resistance and voltage ``stated`` holds is one of ``named``."""
    return all(
        any(
            one.dimension == given.dimension and math.isclose(si(one), si(given), rel_tol=1e-9)
            for given in named
        )
        for one in stated.left
        if one.dimension in _CIRCUIT_KINDS
    )


def _network_reading(
    readings: Sequence[PhysicsIntent], arrangement: str, ohms: list[float], supply: Given | None
) -> PhysicsIntent | None:
    """The first reading of the described network, wired as described: the current's
    reading first (it carries the supply, which the schematic labels)."""
    ops = _READS[arrangement]
    networks = sorted(
        (r for r in readings if r.physics_op in ops), key=lambda r: ops.index(r.physics_op or "")
    )
    return next((r for r in networks if _same_network(r, ohms, supply)), None)


def _same_network(reading: PhysicsIntent, ohms: list[float], supply: Given | None) -> bool:
    """The reader's network is the described one: its resistances, and its supply."""
    params = reading.physics_params or {}
    read = sorted(value for key, value in params.items() if RESISTOR_KEY_RE.fullmatch(key))
    if len(read) != len(ohms) or not all(
        math.isclose(a, b, rel_tol=1e-9) for a, b in zip(read, ohms, strict=True)
    ):
        return False
    resistance = reading.physics_op is not None and reading.physics_op.endswith("_resistance")
    if supply is None or "V" not in params:
        # A total resistance's reading carries no supply: the block's, stated in the words
        # (``_circuit``), labels the battery ("(a) Find the total resistance. (b) Find the
        # current in each resistor."; review of #2820).
        return resistance
    return math.isclose(params["V"], si(supply), rel_tol=1e-9)


def powered_load(text: str) -> list[SimulationBlockSpec]:
    """A single passive load. Let the ordinary solver own its source and labels."""
    from app.modules.physics.extract import extract_physics_intent

    if names_another_part(text) or _CHANGED.search(text):
        return []
    reading = extract_physics_intent(text)
    if not reading or reading.physics_op not in {"current", "electrical_power"}:
        return []
    if set(reading.physics_params or {}) != {"V", "R"}:
        return []
    return _drawn(reading)


def _drawn(reading: PhysicsIntent) -> list[SimulationBlockSpec]:
    try:
        specs = solve_physics(reading).simulation_specs
    except Exception as exc:  # A circuit that cannot be solved is no picture.
        logger.info("described circuit not drawn (%s)", type(exc).__name__)
        return []
    return [spec for spec in specs if spec.type == "circuit"]


def _mirror(described: _Mirror, text: str) -> list[SimulationBlockSpec]:
    if not _PLANE_MIRROR.search(text) or _CURVED.search(text):
        return []
    distance = None
    if described.object_distance:
        distance = _quantity(described.object_distance, "m")
        if (
            distance is None
            or not _stated(distance, Stated.of(normalize_physics_units(text)))
            or distance.value <= 0
        ):
            return []
    return plane_mirror_image(distance)


def plane_mirror_image(distance: Given | None) -> list[SimulationBlockSpec]:
    """An object before a plane mirror and its virtual image as far behind it: two rays
    from the object's tip, each reflected at an equal angle and traced back, dashed, to the
    image's tip. With a stated distance, both are labelled with it."""
    d, h = (distance.value, 0.5 * distance.value) if distance is not None else (2.0, 1.0)
    unit = distance.unit if distance is not None else ""
    label = f"{plain_number(d, GIVEN_FIGURES)} {unit}".strip() if distance is not None else None
    rays = []
    for meets in (1.5 * h, 0.5 * h):
        # Reflected at the angle it met the mirror: back to x = -d at 2 * meets - h.
        rays.append(OpticsRay(points=[[-d, h], [0.0, meets], [-d, 2 * meets - h]]))
        rays.append(OpticsRay(points=[[0.0, meets], [d, h]], virtual=True))
    spec: dict[str, Any] = {
        "element": "plane_mirror",
        "object": OpticsArrow(x=-d, height=h, label=f"dₒ = {label}" if label else None),
        "image": OpticsArrow(x=d, height=h, label=f"dᵢ = {label}" if label else None, virtual=True),
        "rays": rays,
    }
    return [
        SimulationBlockSpec(
            type="rays",
            title="Ray Diagram",
            title_key="mirror",
            optics=OpticsSpec(**spec),
            x_min=-d * 1.4,
            x_max=d * 1.4,
            y_min=-h * 0.6,
            y_max=h * 2.4,
            alt=(
                "An object in front of a plane mirror and its image as far behind it: "
                "upright, the same size, and virtual."
            ),
        )
    ]
