"""A piecewise-linear position graph from timed, directed path lengths."""

from app.modules.math.schemas import GraphBlockSpec
from app.modules.physics.graph_labels import TIME, axis_label, graph_title
from app.modules.physics.scene_drawing.values import dimension_of
from app.services.law_binding.givens import Given

_AXES = {"east": ("x", 1), "west": ("x", -1), "north": ("y", 1), "south": ("y", -1)}


def timed_path(roles: list[str], givens: list[Given]) -> GraphBlockSpec | None:
    """One axis, one elapsed time per leg, retaining every stationary interval."""
    axis = None
    points = [[0.0, 0.0]]
    pending = None
    for role, g in zip(roles, givens, strict=True):
        if g.si is None or not 1e-7 < g.si < 1e12:
            return None
        if role in _AXES:
            if pending is not None or g.dimension != dimension_of("m"):
                return None
            direction, sign = _AXES[role]
            if axis is not None and axis != direction:
                return None
            axis = direction
            pending = sign * g.si
            continue
        expected = "pause" if pending is None else "duration"
        if role != expected or g.dimension != dimension_of("s"):
            return None
        t, x = points[-1]
        points.append([t + g.si, x + (pending or 0.0)])
        pending = None
    if pending is not None or axis is None:
        return None
    return GraphBlockSpec(
        type="trajectory",
        expr="x(t)",
        variable="t",
        x_min=0,
        x_max=points[-1][0],
        points=points,
        title=graph_title("x"),
        x_label=axis_label(TIME, "s"),
        y_label=axis_label("x", "m"),
        quantity="displacement",
        trajectory_type="position_vs_time",
    )
