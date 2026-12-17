"""Render one independent solution without retaining competing model calculations."""

from app.services.formal.answer import FormalAnswer, unit_latex
from app.services.stem.answer_fence import UNCHECKED_ANSWER_MARKER
from app.services.stem.rounding_rule import Precision, number_latex
from app.services.stem.workout import Workout, math_line, render_workout


def formal_workout(answer: FormalAnswer, precision: Precision, *, answer_only: bool = False) -> str:
    (value,) = answer.values
    working = answer.working
    shown_unit = unit_latex(value.unit)
    number = number_latex(value.value, precision)
    shown = f"{number}\\, {shown_unit}" if shown_unit else number
    if working is None or answer_only:
        body = ""
    else:
        body = render_workout(
            Workout(
                given=tuple(math_line(row) for row in working.givens),
                find=(math_line(working.target),),
                formula=tuple(math_line(row) for row in working.equations),
                substitution=tuple(math_line(row) for row in working.substitutions),
            ),
            answer_heading=None,
        )
    card = f"```answer\n{UNCHECKED_ANSWER_MARKER}\n{shown}\n```"
    return f"{body}\n\n**Answer**\n\n{card}" if body else card
