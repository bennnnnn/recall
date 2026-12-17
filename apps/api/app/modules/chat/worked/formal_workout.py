"""Render one independent solution without retaining competing model calculations."""

from app.services.formal.answer import FormalAnswer, FormalValue, unit_latex
from app.services.formal.money import currency_mark, money_latex
from app.services.stem.answer_fence import UNCHECKED_ANSWER_MARKER
from app.services.stem.rounding_rule import Precision, for_card, number_latex
from app.services.stem.workout import Workout, math_line, render_workout


def _card(value: FormalValue, precision: Precision) -> str:
    mark = currency_mark(value.unit)
    precision = for_card(precision, unit_latex(value.unit) or value.unit)  # nearest degree
    if mark is not None:
        shown = money_latex(value.value, mark, precision=precision)
    else:
        number = number_latex(value.value, precision)
        shown_unit = unit_latex(value.unit)
        shown = f"{number}\\, {shown_unit}" if shown_unit else number
    return f"```answer\n{UNCHECKED_ANSWER_MARKER}\n{shown}{value.axis_latex}\n```"


def formal_workout(answer: FormalAnswer, precision: Precision, *, answer_only: bool = False) -> str:
    working = answer.working
    body = ""
    if working is not None and not answer_only:
        body = render_workout(
            Workout(
                given=tuple(math_line(row) for row in working.givens),
                find=(math_line(working.target),),
                formula=tuple(math_line(row) for row in working.equations),
                substitution=tuple(math_line(row) for row in working.substitutions),
            ),
            answer_heading=None,
        )
    cards = [_card(value, precision) for value in answer.values]
    if len(cards) == 1 and not body:
        return cards[0]
    sections = [body] if body else []
    for value, card in zip(answer.values, cards, strict=True):
        heading = f"**Answer ({value.part})**" if value.part else "**Answer**"
        sections.extend((heading, card))
    return "\n\n".join(sections)
