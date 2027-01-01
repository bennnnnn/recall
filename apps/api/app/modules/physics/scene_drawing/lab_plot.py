"""Paired experimental readings. The reader names the axes, never the points or fit."""

import math
import re
from itertools import pairwise
from statistics import StatisticsError, linear_regression
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.modules.physics.givens import scan_givens
from app.modules.physics.numbers import normalize_physics_numbers
from app.modules.physics.scene_drawing.schematics.drawing import Drawing
from app.modules.physics.scene_drawing.values import plain_text
from app.modules.physics.schemas import SimulationBlockSpec
from app.services.law_binding.givens import Given

FIT_CONTRACT = """
For a straight-line fit of two measured lists, use
{"draw":{"kind":"fit","x":"...","y":"...","x_unit":"...","y_unit":"..."}}.
Copy each axis name (a short noun, up to 16 characters) and unit VERBATIM from the
question. Choose x for the variable set by the experimenter, y for the response.
Only if units alone cannot distinguish the lists add order xy (x first) or yx (y first).
Only two complete, ordered lists of equal length, same units within each list.
Never use for alternating pairs, unrelated numbers, nonlinear or constrained fits.
"""


class _Fit(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["fit"]
    order: Literal["xy", "yx"] | None = None
    x: str = Field(min_length=1, max_length=16)
    y: str = Field(min_length=1, max_length=16)
    x_unit: str = Field(min_length=1, max_length=12)
    y_unit: str = Field(min_length=1, max_length=12)


def compact_readings(text: str) -> str | None:
    """Retry only paired lists whose comma delimiters failed scalar parsing."""
    if len(text) > 4000 or text.count(",") < 4:
        return None
    return normalize_physics_numbers(re.sub(r"(?<=\d),(?=\d)", ", ", text))


def _after(text: str, reading: Given) -> int:
    # The scan ends at the last digit. A propagated unit has no written suffix.
    end = reading.end
    if reading.unit:
        tail = text[end:].lstrip()
        if tail.startswith(reading.unit):
            return len(text) - len(tail) + len(reading.unit)
    return end


def paired_lists(text: str, values: list[Given]) -> bool:
    if not 6 <= len(values) <= 24 or len(values) % 2:
        return False
    half = len(values) // 2
    return all(
        re.fullmatch(r"[\s,;]+", text[_after(text, left) : right.start])
        for col in (values[:half], values[half:])
        for left, right in pairwise(col)
    )


def _axis(source: str, column: list[Given], name: str, unit: str) -> str | None:
    if not re.fullmatch(r"[\w -]+", name) or name.casefold() not in source.casefold():
        return None
    normalized = normalize_physics_numbers(plain_text("1 " + unit))
    if not normalized:
        return None
    sample = scan_givens(normalized)
    if len(sample) != 1 or not sample[0].unit or normalized[1:].strip() != sample[0].unit:
        return None
    unit = sample[0].unit
    if not any(g.unit for g in column) and not re.search(
        rf"(?<!\w){re.escape(unit)}(?!\w)", source
    ):
        return None
    if any((g.unit and g.unit != sample[0].unit) or not math.isfinite(g.value) for g in column):
        return None
    return f"{name} ({unit})"


def lab_plot(raw: str, text: str, values: list[Given]) -> SimulationBlockSpec | None:
    if not paired_lists(text, values):
        return None
    try:
        fit = _Fit.model_validate_json(raw)
    except ValidationError:
        return None
    half = len(values) // 2
    a, b = values[:half], values[half:]
    # Each axis must belong to its own list, including any header unit.
    headers = (text[: a[0].start], text[_after(text, a[-1]) : b[0].start])
    matches = []
    for order, x, y in (("xy", a, b), ("yx", b, a)):
        if fit.order is not None and fit.order != order:
            continue
        x_head, y_head = headers if order == "xy" else headers[::-1]
        x_label = _axis(x_head, x, fit.x, fit.x_unit)
        y_label = _axis(y_head, y, fit.y, fit.y_unit)
        if x_label and y_label and x_label != y_label:
            matches.append((x, y, x_label, y_label))
    if len(matches) != 1:
        return None
    x, y, xlabel, ylabel = matches[0]
    return _plot([g.value for g in x], [g.value for g in y], xlabel, ylabel)


def _fit(x: list[float], y: list[float]) -> tuple[float, float] | None:
    try:
        fit = linear_regression(x, y)
    except (StatisticsError, ArithmeticError, ValueError):
        return None
    return fit if all(map(math.isfinite, fit)) else None


def fit_note(text: str, values: list[Given]) -> str | None:
    """Compute both regressions without passing user prose into a system message."""
    if not paired_lists(text, values):
        return None
    half = len(values) // 2
    if not any(c.isalpha() for c in text[_after(text, values[half - 1]) : values[half].start]):
        return None
    a, b = values[:half], values[half:]
    if any(len({g.unit for g in col if g.unit}) > 1 for col in (a, b)):
        return None
    x, y = [g.value for g in a], [g.value for g in b]
    forward, reverse = _fit(x, y), _fit(y, x)
    if not forward and not reverse:
        return None

    def coefficients(fit: tuple[float, float] | None) -> str:
        return f"slope {fit[0]:.10g}, intercept {fit[1]:.10g}" if fit else "undefined"

    relation = ""
    if forward and reverse:
        product = forward[0] * reverse[0]
        if math.isfinite(product) and not math.isclose(product, 1.0, rel_tol=1e-12):
            relation = (
                f"These are DIFFERENT fitted lines. The slope product is {product:.12g}, "
                "so a reciprocal would give a different answer. Explain this if comparing axes."
            )
    return (
        f"If fitting these paired measurements with an intercept, A is the FIRST list {x}, "
        f"B is the SECOND {y}, in the original units. B against A (x=A, y=B): "
        f"{coefficients(forward)}. A against B (x=B, y=A): {coefficients(reverse)}. "
        "Use the controlled variable on x unless specified. Slope units are y units per x unit. "
        f"{relation}"
    )


def _plot(x: list[float], y: list[float], xlabel: str, ylabel: str) -> SimulationBlockSpec | None:
    fit = _fit(x, y)
    if not fit:
        return None
    slope, intercept = fit
    lo, hi = min(x), max(x)
    first, last = lo * slope + intercept, hi * slope + intercept
    bottom, top = min(*y, first, last), max(*y, first, last)
    if top == bottom:
        padding = abs(top) * 0.05 or 1.0
        bottom, top = bottom - padding, top + padding
    if (
        not all(math.isfinite(v) for v in (first, last, hi - lo, top - bottom))
        or top == bottom
        or hi == lo
    ):
        return None

    # Show zero when it lies near the observations. Never force the fit through it.
    if min(abs(lo), abs(hi)) <= (hi - lo) / 2:
        lo, hi = min(lo, 0.0), max(hi, 0.0)
    if min(abs(bottom), abs(top)) <= (top - bottom) / 2:
        bottom, top = min(bottom, 0.0), max(top, 0.0)

    def point(a: float, b: float) -> tuple[float, float]:
        return (66 + 223 * ((a - lo) / (hi - lo)), 145 - 109 * ((b - bottom) / (top - bottom)))

    d = Drawing()
    d.line((55, 25), (55, 155), (303, 155))
    d.label(153, 11, ylabel)
    d.label(175, 189, xlabel)
    for v in (lo, (lo + hi) / 2, hi):
        px, _ = point(v, bottom)
        d.line((px, 152), (px, 158))
        d.label(px, 168, f"{v:.4g}")
    for v in (bottom, (top + bottom) / 2, top):
        _, py = point(lo, v)
        d.line((52, py), (58, py))
        d.label(28, py, f"{v:.3g}")
    d.line(point(min(x), first), point(max(x), last), ink="secondary", width=2)
    for a, b in zip(x, y, strict=True):
        px, py = point(a, b)
        d.line((px - 3, py - 3), (px + 3, py + 3), ink="primary", width=2)
        d.line((px - 3, py + 3), (px + 3, py - 3), ink="primary", width=2)
    return d.scene(
        "Linear fit",
        f"{ylabel} against {xlabel}, {len(x)} observations. "
        f"Slope {slope:.5g}, intercept {intercept:.5g}.",
    )
