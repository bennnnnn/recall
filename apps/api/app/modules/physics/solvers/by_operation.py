"""A topic's solve: the solver its operation names, on the givens in SI units."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import replace

from app.modules.physics.schemas import PhysicsIntent, SimulationBlockSpec
from app.modules.physics.solvers.results import PhysicsResult
from app.modules.physics.solvers.si import params_in_si
from app.services.solving import SolveServiceError

OperationSolver = Callable[[PhysicsIntent, dict[str, float]], PhysicsResult]
# A topic's picture for a solved operation: (operation, SI givens, the first answer's value).
SceneDrawer = Callable[[str, dict[str, float], float], list[SimulationBlockSpec]]


def solve_by_operation(
    intent: PhysicsIntent,
    operations: Mapping[str, OperationSolver],
    topic: str,
    *,
    default_op: str = "",
    scene: SceneDrawer | None = None,
) -> PhysicsResult:
    """Solve with the operation's own solver, and add the topic's ``scene`` when the solver
    drew none; an operation the topic has no solver for is refused."""
    p = params_in_si(intent)
    op = intent.physics_op or default_op
    solver = operations.get(op)
    if solver is None:
        raise SolveServiceError(f"unsupported {topic} op: {op}")
    result = solver(intent, p)
    if scene is not None and result.quantities and not result.simulation_specs:
        drawn = scene(op, p, result.quantities[0].value)
        if drawn:
            result = replace(result, simulation_specs=drawn)
    return result
