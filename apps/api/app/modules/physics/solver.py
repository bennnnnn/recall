"""Stable public facade for the subject-grouped physics solvers."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import replace

from app.modules.physics.display import GIVEN_FIGURES, plain_quantity
from app.modules.physics.expression import taking_stated
from app.modules.physics.schemas import PhysicsIntent, SimulationBlockSpec
from app.modules.physics.solvers.circuits import solve_circuit
from app.modules.physics.solvers.circular import solve_circular
from app.modules.physics.solvers.energy import solve_energy
from app.modules.physics.solvers.fluids import solve_fluids
from app.modules.physics.solvers.forces import solve_force
from app.modules.physics.solvers.friction import solve_friction
from app.modules.physics.solvers.gravitation import solve_gravitation
from app.modules.physics.solvers.kinematics import solve_kinematics
from app.modules.physics.solvers.magnetism import solve_magnetism
from app.modules.physics.solvers.materials import solve_materials
from app.modules.physics.solvers.modern import solve_modern
from app.modules.physics.solvers.momentum import solve_momentum
from app.modules.physics.solvers.optics import solve_optics
from app.modules.physics.solvers.oscillations import solve_spring
from app.modules.physics.solvers.projectile import solve_projectile
from app.modules.physics.solvers.relation import drawn_values, solve_expression
from app.modules.physics.solvers.results import PhysicsResult
from app.modules.physics.solvers.rotation import solve_rotation
from app.modules.physics.solvers.school_extensions import SCHOOL_SOLVERS
from app.modules.physics.solvers.si import params_in_si
from app.modules.physics.solvers.suvat import solve_suvat
from app.modules.physics.solvers.thermal import solve_thermal
from app.modules.physics.solvers.torque import solve_torque
from app.modules.physics.solvers.waves import solve_waves
from app.services.solving import ImpossibleProblemError, SolveServiceError

# What callers import; the subject solvers stay reachable as module attributes for tests.
__all__ = ["PHYSICS_SOLVERS", "PhysicsResult", "solve_physics"]


def _accepts_si_params(
    fn: Callable[[dict[str, float]], PhysicsResult],
) -> Callable[[PhysicsIntent], PhysicsResult]:
    def run(intent: PhysicsIntent) -> PhysicsResult:
        return fn(params_in_si(intent))

    return run


def _claim_solvers() -> dict[str, Callable[[PhysicsIntent], PhysicsResult]]:
    """One operation, one solver. A second claim is a registration error."""
    from app.modules.physics.catalog import CATALOG

    by_kind: dict[str, Callable[[PhysicsIntent], PhysicsResult]] = {
        "kinematics": solve_kinematics,
        "suvat": solve_suvat,
        "projectile": solve_projectile,
        "force": solve_force,
        "energy": solve_energy,
        "momentum": solve_momentum,
        "friction": solve_friction,
        "circular": solve_circular,
        "spring": solve_spring,
        "circuit": solve_circuit,
        "torque": solve_torque,
        "waves": solve_waves,
        "optics": solve_optics,
        "thermal": solve_thermal,
        "gravitation": solve_gravitation,
        "fluids": solve_fluids,
        "rotation": solve_rotation,
        "magnetism": solve_magnetism,
        "materials": solve_materials,
        "modern": solve_modern,
    }
    claimed: dict[str, Callable[[PhysicsIntent], PhysicsResult]] = {}

    def claim(operation: str, fn: Callable[[PhysicsIntent], PhysicsResult]) -> None:
        if operation in claimed:
            raise RuntimeError(f"two physics solvers claim {operation}")
        claimed[operation] = fn

    # A law the catalog writes as arithmetic needs no solver of its own.
    for spec in CATALOG.values():
        if spec.expression is not None:
            claim(spec.id, solve_expression)
    for operation, fn in SCHOOL_SOLVERS.items():
        claim(operation, _accepts_si_params(fn))
    # Intent callables. The fluids and circular kind solvers do not know these ops.
    from app.modules.physics.solvers.drag import DRAG_SOLVERS

    for operation, drag_solver in DRAG_SOLVERS.items():
        claim(operation, drag_solver)
    for spec in CATALOG.values():
        if spec.id in claimed:
            continue
        kind_solver = by_kind.get(spec.kind)
        if kind_solver is None:
            raise RuntimeError(f"no physics solver for kind {spec.kind}")
        claim(spec.id, kind_solver)
    missing = set(CATALOG) - set(claimed)
    if missing:
        raise RuntimeError(f"physics catalog ids without a solver: {sorted(missing)}")
    return claimed


PHYSICS_SOLVERS = _claim_solvers()


def _rule_its_kind_breaks(value: float, unit: str) -> str | None:
    """The rule a result breaks when no quantity of its kind takes it (``law_binding.domains``):
    a mass of -5 kg, a resistance of -3 Ω. An angular rate keeps its sign."""
    from app.modules.physics.givens import unit_dimension, unit_expression
    from app.modules.physics.solvers.si import to_si
    from app.services.law_binding.domains import kind_rule

    expression = unit_expression(unit) or ""
    reading = unit_dimension(expression) if unit else None
    if reading is None or expression.startswith(("radian", "revolution")):
        return None
    try:
        return kind_rule(reading[0], to_si(value, unit))
    except SolveServiceError:
        return None


def solve_physics(intent: PhysicsIntent) -> PhysicsResult:
    """Dispatch on the operation. The catalog id is the only key."""
    from app.modules.physics.solvers.catalog_scenes import catalog_scene
    from app.modules.physics.working import attach_recorded_working

    operation = intent.physics_op or ""
    solver = PHYSICS_SOLVERS.get(operation)
    if solver is None:
        raise SolveServiceError(f"unsupported physics op: {operation}")
    # "h = 6.63e-34": the question's own constants, as the student works with them.
    with taking_stated(intent.stated_constants):
        result = attach_recorded_working(solver(intent), intent)
    for quantity in result.quantities:
        rule = _rule_its_kind_breaks(quantity.value, quantity.unit)
        if rule is not None:
            # Read with the signs as the question states them: "a force of -10 N gives
            # 2 m/s²" is a mass of -5 kg (``prompt``).
            shown = plain_quantity(quantity.value, quantity.unit, GIVEN_FIGURES)
            raise ImpossibleProblemError(
                f"Read with the signs as written, the stated values give {shown}, and {rule}."
            )
    if intent.answer_magnitude:
        from app.modules.physics.answer_target import magnitude_answer
        from app.modules.physics.working import result_symbol_for

        result = magnitude_answer(result, intent, result_symbol_for(intent) or "x")
    if intent.beside:
        from app.modules.physics.solvers.motion_scenes import side_by_side_scene

        together = side_by_side_scene(intent.beside, params_in_si(intent))
        # The bodies side by side, unless the solve's own picture measures the answer and they
        # do not (a range's R): a picture never loses the answer's measure.
        if together is not None and not _measures_the_answer(result, together):
            result = replace(result, simulation_specs=[together])
    # A law solved as arithmetic has no solver of its own to draw it.
    if result.quantities and not result.simulation_specs and not result.graph_specs:
        quantity = result.quantities[0]
        try:
            values, value = drawn_values(
                intent, params_in_si(intent), quantity.value, quantity.unit
            )
        except SolveServiceError:
            return result  # a result no SI reads is drawn as nothing, never at its card's number
        scene = catalog_scene(intent, values, value)
        if scene:
            result = replace(result, simulation_specs=scene)
    if intent.wave_direction and result.simulation_specs:
        from app.modules.physics.wave_direction import directed_waves

        scenes = directed_waves(result.simulation_specs, intent.wave_direction)
        return replace(result, simulation_specs=scenes)
    return result


def _measures_the_answer(result: PhysicsResult, together: SimulationBlockSpec) -> bool:
    """The solve's picture measures the answer ("R = 10.10 m") and ``together`` does not."""
    if not result.quantities:
        return False
    quantity = result.quantities[0]
    shown = plain_quantity(quantity.value, quantity.unit)
    ours = {label for label in _measures(result.simulation_specs) if shown in label}
    return bool(ours) and not ours & _measures([together])


def _measures(scenes: Sequence[SimulationBlockSpec]) -> set[str]:
    return {
        vector.label or ""
        for scene in scenes
        for vector in scene.vectors or ()
        if vector.role == "measure"
    }
