"""Choose the precomputed regression consistent with the final answer's units."""

import json
import re

from app.modules.physics.givens import unit_expression, unit_factors_at
from app.modules.physics.scene_drawing.values import plain_text
from app.services.law_binding.units import dimension_of
from app.services.stem.answer_fence import (
    ANSWER_FENCE_LANGS,
    answer_fence_value,
    land_answer_card,
    stated_answers,
)
from app.services.stem.figure_choice import FigureChoice
from app.services.text.md_fence_scan import Fence, block_end, iter_fences, map_fence_blocks

# Consume the complete number even when the typeset unit touches it, and the bracket that
# closes a value with its uncertainty: "(0.48 ± 0.02) cm/N".
_NUMBER = re.compile(r"(?:[0-9]+(?:[.,][0-9]+)?|[.,][0-9]+)(?:\s*\))?")


def _values(text: str) -> list[str]:
    # This pass can precede card creation. Use the same grouping as the actual
    # answer, including multiple values such as a slope and an intercept.
    landed = land_answer_card(text, None, school=True)
    cards = [
        answer_fence_value(landed[f.body_start : f.body_end])
        for f in iter_fences(landed)
        if f.closed and f.lang in ANSWER_FENCE_LANGS
    ]
    if cards:
        return cards
    stated, working = stated_answers(text)
    return [stated or working or ""]


class FitPicture(FigureChoice):
    """A swapped plot is a second regression over the original observations."""

    x_unit: str
    y_unit: str
    swapped: str | None
    points: list[tuple[float, float]]

    def without_duplicates(self, text: str, selected: str) -> str:
        points = [(y, x) for x, y in self.points] if selected == self.swapped else self.points

        def keep(fence: Fence, body: str) -> str:
            if _plots_same_points(body, points):
                return ""
            return text[fence.start : block_end(text, fence)]

        return map_fence_blocks(text, keep, lang="chart").strip()

    def for_reply(self, text: str) -> str | None:
        x, y = unit_expression(self.x_unit), unit_expression(self.y_unit)
        if not x or not y:
            return self
        forward = dimension_of(f"({y}) / ({x})")
        reverse = dimension_of(f"({x}) / ({y})")
        directions: set[bool] = set()
        for value in _values(text):
            line = plain_text(value)
            for number in _NUMBER.finditer(line):
                factors = unit_factors_at(line, number.end())
                if not factors:
                    continue
                # Equal dimensions cancel. Only the exact written units can
                # distinguish those axes (e.g. centimetres per metre).
                if forward == reverse:
                    for swap, top, bottom in ((False, y, x), (True, x, y)):
                        if sorted(factors) == sorted([(top, 1), (bottom, -1)]):
                            directions.add(swap)
                    continue
                product = " * ".join(f"({unit}) ** {power}" for unit, power in factors)
                if (dimension := dimension_of(product)) is not None:
                    if dimension in (forward, reverse):
                        directions.add(dimension == reverse)
        return self.swapped if directions == {True} else self


def _plots_same_points(body: str, points: list[tuple[float, float]]) -> bool:
    """Only replace an untransformed x/y plot of the same two columns."""
    try:
        chart = json.loads(body)
        rows = chart["data"]["values"]
        if not isinstance(rows, list) or len(rows) != len(points) or "transform" in chart:
            return False
        layers = chart.get("layer", [chart])
        if not isinstance(layers, list) or not layers:
            return False
        for layer in layers:
            if (
                not isinstance(layer, dict)
                or "transform" in layer
                or ("data" in layer and layer is not chart)
            ):
                return False
            # A shared encoding can add scales or grouping to a layer.
            if layer is not chart and "encoding" in layer and "encoding" in chart:
                return False
            encoding = layer.get("encoding", chart.get("encoding"))
            if not isinstance(encoding, dict) or "mark" not in layer:
                return False
            mark = layer["mark"]
            kind = mark.get("type") if isinstance(mark, dict) else mark
            # A stepped or smoothed curve is not the straight-line fit.
            if isinstance(mark, dict) and "interpolate" in mark:
                return False
            if kind not in ("point", "line", "circle") or set(encoding) - {"x", "y", "tooltip"}:
                return False
            x, y = encoding["x"], encoding["y"]
            if any(
                not isinstance(axis, dict)
                or axis.get("type", "quantitative") != "quantitative"
                or axis.get("scale", {}) not in ({}, {"type": "linear"})
                or set(axis) - {"field", "type", "scale", "title", "axis"}
                for axis in (x, y)
            ):
                return False
            pairs = [(row[x["field"]], row[y["field"]]) for row in rows]
            if any(type(v) not in (int, float) for pair in pairs for v in pair):
                return False
            if sorted(pairs) != sorted(points):
                return False
        return True
    except (ValueError, RecursionError, TypeError, KeyError):
        return False
