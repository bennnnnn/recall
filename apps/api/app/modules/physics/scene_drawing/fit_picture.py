"""Choose the precomputed regression consistent with the final answer's units."""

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
from app.services.text.md_fence_scan import iter_fences

# Consume the complete number even when the typeset unit touches it.
_NUMBER = re.compile(r"(?:[0-9]+(?:[.,][0-9]+)?|[.,][0-9]+)")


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
