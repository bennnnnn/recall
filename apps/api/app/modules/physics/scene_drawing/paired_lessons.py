"""Multiple diagrams from one set of givens. The model chooses a relationship only."""

import math
from collections.abc import Sequence

from app.modules.math.schemas import GraphBlockSpec
from app.modules.physics.extractors.circuit_patterns import resistor_values
from app.modules.physics.graph_labels import TIME, axis_label, graph_title
from app.modules.physics.scene_drawing.role_bindings import measurements
from app.modules.physics.scene_drawing.schematics.applied import concave, solved_scene
from app.modules.physics.scene_drawing.values import dimension_of
from app.modules.physics.schemas import PhysicsIntent, SimulationBlockSpec
from app.services.law_binding.givens import Given

Diagram = GraphBlockSpec | SimulationBlockSpec

PAIR_CONTRACT = """
If comparing two complete configurations with exactly the SAME measurements,
return ONE setup block for the pair. No additional components, forces, or stages.
* mirrors: concave AND convex spherical mirrors, same positive focal length
  magnitude and object distance. Roles d_obj, focal in written order.
* networks: the same 2 to 4 individual resistors ALL in series AND ALL in parallel
  on the same ideal voltage supply. Never a mixed circuit or repeated unit load.
  Roles are the two connections IN THE ORDER ASKED.
  Use ["parallel","series"] for parallel first or ["series","parallel"] for
  series first. A single connection instead uses the usual circuit block.
* round_trip: uniform motion directly out then all the way back without a pause.
  Compare distance and displacement against time. Choose outward positive.
  Roles length, outward, return in written order. A shared duration unit may
  be omitted once. Do not assume a return from two arbitrary legs.
Set reverse=true only when the first case asked is convex or displacement.
Example structure: {"kind":"setup","system":"mirrors","roles":["d_obj","focal"]}.
"""


def _network(text: str, givens: list[Given]) -> list[Diagram]:
    supplies = [g.si for g in givens if g.dimension == dimension_of("V")]
    components = [g for g in givens if g.dimension != dimension_of("V")]
    loads = [g.si for g in components if g.dimension == dimension_of("Ω")]
    if len(components) != len(loads):
        # Share the circuit solver's list grammar. Every unnamed value must
        # occupy its own exact position in the recognized resistance list.
        listed = resistor_values(text)
        if len(listed) != len(components) or any(
            (g.unit and (g.dimension != dimension_of("Ω") or g.si != value))
            or (not g.unit and g.value != value)
            for g, value in zip(components, listed, strict=True)
        ):
            return []
        loads = [*listed]
    if len(supplies) != 1 or not 2 <= len(loads) <= 4 or len(loads) + 1 != len(givens):
        return []
    params = {}
    for key, value in zip(
        ["V", *[f"R{i + 1}" for i in range(len(loads))]], supplies + loads, strict=True
    ):
        if value is None or not math.isfinite(value) or value <= 0:
            return []
        params[key] = value
    drawings: list[Diagram] = []
    for op in ("series_current", "parallel_current"):
        scene = solved_scene(PhysicsIntent(kind="circuit", physics_op=op, physics_params=params))
        if scene is None:
            return []
        drawings.append(scene)
    return drawings


def _trip(roles: list[str], givens: list[Given]) -> list[Diagram]:
    if sorted(roles) != ["length", "outward", "return"] or len(givens) != 3:
        return []
    pairs = dict(zip(roles, givens, strict=True))
    distance = pairs["length"]
    if distance.dimension != dimension_of("m") or distance.si is None:
        return []
    durations = [pairs[key] for key in ("outward", "return")]
    scale = None
    for time in durations:
        if time.dimension == dimension_of("s") and time.si and time.value:
            scale = time.si / time.value
        elif time.unit:
            return []
    if scale is None:
        return []
    away, back = (time.si if time.unit else time.value * scale for time in durations)
    if (
        away is None
        or back is None
        or not all(math.isfinite(v) and v > 0 for v in (2 * distance.si, away, back, away + back))
    ):
        return []
    length = distance.si
    return [
        GraphBlockSpec(
            type="trajectory",
            expr=f"{symbol}(t)",
            variable="t",
            x_min=0,
            x_max=away + back,
            points=[[0, 0], [away, length], [away + back, end]],
            title=graph_title(symbol),
            x_label=axis_label(TIME, "s"),
            y_label=axis_label(symbol, "m"),
            quantity="distance" if symbol == "d" else "displacement",
            trajectory_type="position_vs_time",
        )
        for symbol, end in (("d", 2 * length), ("x", 0.0))
    ]


def paired_lesson(
    system: str, roles: list[str], givens: list[Given], text: str
) -> Sequence[Diagram]:
    if system == "networks":
        if roles and sorted(roles) != ["parallel", "series"]:
            return []
        network = _network(text, givens)
        return network[::-1] if roles and roles[0] == "parallel" else network
    if system == "round_trip":
        return _trip(roles, givens)
    if system == "mirrors":
        data = measurements(roles, givens, {"d_obj": "m", "focal": "m"})
        if not data or not (first := concave(data)):
            return []
        second = solved_scene(
            PhysicsIntent(
                kind="optics",
                physics_op="image_place_and_size",
                physics_params={**data, "mirror": 1.0, "diverging": 1.0},
            )
        )
        if second:
            return [first, second]
    return []
