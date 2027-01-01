"""Paired experimental readings. The reader names the axes, never the points or fit."""

import math
import re
from itertools import pairwise
from statistics import StatisticsError, linear_regression
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.modules.physics.givens import unit_at, unit_expression, unit_symbol
from app.modules.physics.numbers import normalize_physics_numbers
from app.modules.physics.scene_drawing.schematics.drawing import Drawing
from app.modules.physics.scene_drawing.values import plain_text
from app.modules.physics.schemas import SimulationBlockSpec
from app.services.law_binding.givens import Given
from app.services.stem.answer_fence import ANSWER_FENCE_LANGS, answer_fence_value, stated_answers
from app.services.stem.figure_choice import FigureChoice
from app.services.text.md_fence_scan import iter_fences

FIT_CONTRACT = """
When a straight-line fit helps answer a question about paired data, return JSON
{"draw":{"kind":"fit","x":"...","y":"...","x_unit":"...","y_unit":"..."}}.
Copy each axis name (a short noun, up to 16 characters) and unit VERBATIM from the
headings of the data, even when the question gives the same quantity another name.
Use the axes of the latest request. Otherwise put the controlled variable
on x and the response on y. Respect the order of the original observations.
Only if units alone cannot distinguish the lists add order xy (x first) or yx (y first).
Only two complete, ordered lists of equal length, same units within each list.
A constant response is a valid horizontal line. Equal y values give slope zero.
Whenever the question asks about this fit or its gradient, include the fit.
For alternating pairs, unrelated numbers, nonlinear or constrained fits or if a
straight-line fit is irrelevant, return {"draw":null}.
"""


class _Fit(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    kind: Literal["fit"]
    order: Literal["xy", "yx"] | None = None
    x: str = Field(min_length=1, max_length=16)
    y: str = Field(min_length=1, max_length=16)
    x_unit: str = Field(min_length=1, max_length=12)
    y_unit: str = Field(min_length=1, max_length=12)


def measurement_text(source: str) -> str | None:
    """Resolve list delimiters before the scalar reader interprets commas as grouping."""
    if len(source) > 4000:
        return None
    if source.count(";") >= 4:
        # A semicolon separates observations in each column. A comma inside a
        # number is decimal. Decline ambiguous grouped integers and mixed formats.
        decimals = re.findall(r"(?<=\d),(\d+)", source)
        if decimals:
            if all(len(part) == 3 for part in decimals) or re.search(r"\d\.\d", source):
                return None
            source = re.sub(r"(?<=\d),(?=\d)", ".", source)
        return normalize_physics_numbers(source)
    normalized = normalize_physics_numbers(source)
    if normalized or source.count(",") < 4:
        return normalized
    # Retry only paired lists. Keep the normal scalar grammar for all other setups.
    return normalize_physics_numbers(re.sub(r"(?<=\d),(?=\d)", ", ", source))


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
    if any(not math.isfinite(g.value) for g in values):
        return False
    half = len(values) // 2
    if not any(c.isalpha() for c in text[_after(text, values[half - 1]) : values[half].start]):
        return False
    a, b = values[:half], values[half:]
    if any(len({unit_expression(g.unit) for g in col if g.unit}) > 1 for col in (a, b)):
        return False
    return all(
        re.fullmatch(r"[\s,;]+", text[_after(text, left) : right.start])
        for col in (a, b)
        for left, right in pairwise(col)
    )


def _axis(source: str, column: list[Given], name: str, unit: str, alternate: str) -> str | None:
    if not re.fullmatch(r"[\w -]+", name):
        return None
    if name.casefold() not in source.casefold() and not re.search(
        rf"(?<!\w){re.escape(name)}(?!\w)", alternate, re.I
    ):
        return None
    expression = unit_expression(plain_text(unit).strip())
    if not expression:
        return None
    explicit = {unit_expression(g.unit) for g in column if g.unit}
    if explicit:
        if explicit != {expression}:
            return None
    else:
        # A unit in a heading has no preceding number. Read it directly
        # from the same unit table as the individual measurements.
        if not any(
            found and found[1] == expression
            for found in (
                unit_at(source, match.start()) for match in re.finditer(r"(?<!\w)\S", source)
            )
        ):
            return None
    unit = unit_symbol(expression) or unit
    return f"{name} ({unit})"


class _FitPicture(FigureChoice):
    """Both regressions use the original data, including when the reply reverses axes."""

    x_unit: str
    y_unit: str
    swapped: str | None

    def for_reply(self, text: str) -> str | None:
        # Figures attach before unboxed answers become cards. Read the same
        # answer the card pass will use, never the surrounding discussion.
        answers = [
            answer_fence_value(text[f.body_start : f.body_end])
            for f in iter_fences(text)
            if f.closed and f.lang in ANSWER_FENCE_LANGS
        ]
        if not answers:
            stated, working = stated_answers(text)
            answers = [stated or working or ""]
        directions: set[bool] = set()
        for answer in answers:
            for line in plain_text(answer).splitlines():
                ratio = re.search(
                    r"(?<![\d.])(?:\d+(?:\.\d*)?|\.\d+)\s*([^\d.\s/][^\s/]*)\s*/\s*([^\s/]+)$",
                    line.strip(" $."),
                )
                if not ratio:
                    continue
                units = tuple(unit_expression(part) for part in ratio.groups())
                if units == (self.x_unit, self.y_unit):
                    directions.add(True)
                if units == (self.y_unit, self.x_unit):
                    directions.add(False)
        return self.swapped if directions == {True} else self


def lab_plot(raw: str, text: str, values: list[Given]) -> str | None:
    from app.modules.physics.fence import scene_fence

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
    # The question may rename a measured quantity after the table. Only a
    # distinct unit can bind this alternate label, never a conflicting heading.
    tail = text[_after(text, b[-1]) :]
    if unit_expression(fit.x_unit) == unit_expression(fit.y_unit):
        tail = ""

    def alternate(name: str) -> str:
        return "" if any(name.casefold() in h.casefold() for h in headers) else tail

    matches = []
    for order, x, y in (("xy", a, b), ("yx", b, a)):
        if fit.order is not None and fit.order != order:
            continue
        x_head, y_head = headers if order == "xy" else headers[::-1]
        x_label = _axis(x_head, x, fit.x, fit.x_unit, alternate(fit.x))
        y_label = _axis(y_head, y, fit.y, fit.y_unit, alternate(fit.y))
        if x_label and y_label and x_label != y_label:
            matches.append((x, y, x_label, y_label))
    if len(matches) != 1:
        return None
    x, y, xlabel, ylabel = matches[0]
    xs, ys = [g.value for g in x], [g.value for g in y]
    plot = _plot(xs, ys, xlabel, ylabel)
    if not plot:
        return None
    picture = _FitPicture(scene_fence(plot.model_dump(mode="json", exclude_none=True)))
    picture.x_unit = unit_expression(fit.x_unit) or fit.x_unit
    picture.y_unit = unit_expression(fit.y_unit) or fit.y_unit
    reverse = _plot(ys, xs, ylabel, xlabel)
    picture.swapped = (
        scene_fence(reverse.model_dump(mode="json", exclude_none=True)) if reverse else None
    )
    return picture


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
    a, b = values[:half], values[half:]
    x, y = [g.value for g in a], [g.value for g in b]
    forward, reverse = _fit(x, y), _fit(y, x)
    if not forward and not reverse:
        return None

    def coefficients(fit: tuple[float, float] | None) -> str:
        return f"slope {fit[0]:.10g}, intercept {fit[1]:.10g}" if fit else "undefined"

    relation = "A constant column cannot be the independent variable."

    if forward and reverse:
        product = forward[0] * reverse[0]
        if math.isclose(product, 1.0, rel_tol=1e-12):
            relation = (
                "A perfect nonhorizontal straight line has reciprocal slopes at ANY intercept."
            )
        elif math.isfinite(product):
            relation = (
                f"These are DIFFERENT fitted lines. The slope product is {product:.12g}, "
                "so never describe these slopes as reciprocals. Refit when swapping axes."
            )
            if forward[0] and reverse[0]:
                relation += (
                    f" Inverting the first slope gives {1 / forward[0]:.10g}, "
                    f"whereas refitting gives {reverse[0]:.10g}."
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
