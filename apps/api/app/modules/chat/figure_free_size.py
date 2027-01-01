# ruff: noqa: RUF002, RUF003 -- a worked product writes ×.
"""A figure whose asked size is free, drawn at the size the reply found.

"A rectangle 8 cm long has an area of 40 cm²" gives the drawing no width, so it was drawn at
a width of its own (4 cm), which no answer measures. Once the reply finds 5 cm, and 8 × 5 is
the area it works with, the drawing is stretched to it, and its side can carry the value
(``figure_answers``). Every size the question gave lies along the other way, so none moves.
Pure: no IO.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Iterable, Sequence
from typing import Any

XY = tuple[float, float]
_LEVEL = 1e-9
# Each shape's areas and volumes from its size across (a round one's radius, a trapezium's two
# parallel sides added) and its height: what the question fixes to leave the height to find.
_AMOUNTS: dict[str, Callable[[float, float], tuple[float, ...]]] = {
    "rectangle": lambda w, h: (w * h,),
    "trapezium": lambda sides, h: (sides * h / 2,),
    "isosceles_trapezium": lambda sides, h: (sides * h / 2,),
    "triangle": lambda b, h: (b * h / 2,),
    "isosceles_triangle": lambda b, h: (b * h / 2,),
    "right_triangle": lambda b, h: (b * h / 2,),
    "cylinder": lambda r, h: (
        math.pi * r * r * h,
        2 * math.pi * r * h,
        2 * math.pi * r * (r + h),
    ),
    "cone": lambda r, h: (math.pi * r * r * h / 3,),
}
_ROUND = frozenset({"cylinder", "cone"})


def fit_height(spec: dict[str, Any], heights: Iterable[float], numbers: Sequence[float]) -> bool:
    """``spec`` stretched to the one of ``heights`` that gives an area or a volume among
    ``numbers`` (the reply's), when its height is free; whether it was."""
    amounts = _AMOUNTS.get(spec["shape"])
    if amounts is None or not _height_is_free(spec):
        return False
    ys = [p["y"] for p in spec["points"]]
    low, drawn = min(ys), max(ys) - min(ys)
    across = _across(spec)
    if drawn <= 0 or across is None:
        return False
    for height in heights:
        if any(
            math.isclose(amount, number, rel_tol=0.005)
            for amount in amounts(across, height)
            for number in numbers
        ):
            for point in spec["points"]:
                point["y"] = low + (point["y"] - low) * height / drawn
            _draw_height(spec)
            return True
    return False


def _level(spec: dict[str, Any], segment: dict[str, Any]) -> bool:
    at = {p["name"]: p["y"] for p in spec["points"]}
    return bool(abs(at[segment["a"]] - at[segment["b"]]) < _LEVEL)


def _height_is_free(spec: dict[str, Any]) -> bool:
    """Every size the figure shows lies level, and no angle fixes its slope: a right angle
    stays one only between a level arm and an upright one (never an altitude's apex)."""
    labelled = [s for s in spec["segments"] if s.get("label")]
    return (
        bool(labelled)
        and all(_level(spec, s) for s in labelled)
        and not any(a.get("label") for a in spec.get("angles", []))
        and all(_square_on(spec, a) for a in spec.get("angles", []) if a.get("right"))
    )


def _square_on(spec: dict[str, Any], angle: dict[str, Any]) -> bool:
    """The angle's arms lie one along the page and one up it."""
    at: dict[str, XY] = {p["name"]: (p["x"], p["y"]) for p in spec["points"]}
    (x, y), a, b = at[angle["at"]], at[angle["a"]], at[angle["b"]]
    return any(
        abs(level[1] - y) < _LEVEL and abs(upright[0] - x) < _LEVEL
        for level, upright in ((a, b), (b, a))
    )


def _across(spec: dict[str, Any]) -> float | None:
    at = {p["name"]: p["x"] for p in spec["points"]}
    if spec["shape"] in _ROUND:
        return max((arc["rx"] for arc in spec.get("arcs", [])), default=None)
    sides = [abs(at[s["a"]] - at[s["b"]]) for s in spec["segments"] if s.get("label")]
    needed = 2 if "trapezium" in spec["shape"] else 1
    return sum(sides) if len(sides) == needed else None


def _draw_height(spec: dict[str, Any]) -> None:
    """The height drawn down inside a shape that has no upright line of its own."""
    at: dict[str, XY] = {p["name"]: (p["x"], p["y"]) for p in spec["points"]}
    if any(abs(at[s["a"]][0] - at[s["b"]][0]) < _LEVEL for s in spec["segments"]):
        return
    low, high = min(y for _x, y in at.values()), max(y for _x, y in at.values())
    base = [x for x, y in at.values() if abs(y - low) < _LEVEL]
    top = next(
        (n for n, (x, y) in at.items() if y > high - _LEVEL and min(base) < x < max(base)), None
    )
    end = next((n for n, xy in at.items() if xy == (max(base), low)), None)
    if top is None or end is None:
        return
    foot = "_foot"
    spec["points"].append({"name": foot, "x": at[top][0], "y": low})
    spec["segments"].append({"a": top, "b": foot, "dashed": True})
    spec.setdefault("angles", []).append({"at": foot, "a": top, "b": end, "right": True})
