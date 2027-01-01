"""Choose the precomputed regression consistent with the final answer's units."""

import re

from app.modules.physics.givens import unit_expression, unit_ratio_at
from app.modules.physics.scene_drawing.values import dimension_of, plain_text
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
        directions: set[bool] = set()
        for value in _values(text):
            line = plain_text(value)
            for number in _NUMBER.finditer(line):
                if not (pair := unit_ratio_at(line, number.end())):
                    continue
                top, bottom = pair
                if not unit_expression(top) or not unit_expression(bottom):
                    continue
                if self._compatible(top, self.x_unit) and self._compatible(bottom, self.y_unit):
                    directions.add(True)
                if self._compatible(top, self.y_unit) and self._compatible(bottom, self.x_unit):
                    directions.add(False)
        return self.swapped if directions == {True} else self

    def _compatible(self, written: str, axis: str) -> bool:
        if unit_expression(written) == unit_expression(axis):
            return True
        # Conversion is useful evidence only if it distinguishes the axes.
        dimension = dimension_of(written)
        return (
            dimension is not None
            and dimension_of(self.x_unit) != dimension_of(self.y_unit)
            and dimension == dimension_of(axis)
        )
