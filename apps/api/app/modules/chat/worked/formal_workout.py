"""Render one independent solution without retaining competing model calculations.

The rebuilt working takes the reply's place, so it must answer what was asked in the chat's
own terms (physics round, 2026-12-17): never a reply to a verdict ("constructive or
destructive?" lost its answer to a bare n = 1), nor one whose own values it contradicts (the
setup's g = 9.8 under a reply worked with 9.81: 4.41 m for 4.40 m); and a name the setup
spelled with an empty subscript ("lambda_") prints bare (``rebuild_fits``, ``_clean``).
"""

import re

from app.modules.chat.worked.question_values import key_of, question_numbers
from app.services.formal.answer import FormalAnswer, FormalValue, unit_latex
from app.services.formal.money import currency_mark, money_latex
from app.services.stem.answer_fence import UNCHECKED_ANSWER_MARKER
from app.services.stem.question_form import asks_a_verdict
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
                given=tuple(math_line(_clean(row)) for row in working.givens),
                find=(math_line(_clean(working.target)),),
                formula=tuple(math_line(_clean(row)) for row in working.equations),
                substitution=tuple(math_line(_clean(row)) for row in working.substitutions),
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


# An empty subscript SymPy prints for a name ending in "_" ("lambda_" is \\lambda_{}).
_EMPTY_SUBSCRIPT = re.compile(r"_\{\s*\}")
# The number a given row's right side opens on ("9.8" of "9.8\\, \\mathrm{m/s^{2}}").
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?(?![\d.])")


def _clean(row: str) -> str:
    return _EMPTY_SUBSCRIPT.sub("", row)


def rebuild_fits(answer: FormalAnswer, question: str, reply: str) -> bool:
    """The rebuilt working may take the reply's place: the question asks no verdict a number
    alone does not state (``asks_a_verdict``), and no value the setup added (a constant: g,
    the speed of sound) is one the reply writes otherwise ("g = 9.81" in the reply, 9.8 in
    the setup)."""
    working = answer.working
    if working is None or asks_a_verdict(question):
        return False
    stated = question_numbers(question)
    for row in working.givens:
        name, _equals, right = _clean(row).partition("=")
        number = _NUMBER.match(right.strip())
        if not name.strip() or number is None or key_of(number[0]) in stated:
            continue
        said = re.escape(name.strip())
        for written in re.finditer(rf"(?<![\w\\]){said}\s*=\s*(-?\d+(?:\.\d+)?)", reply):
            if float(written[1]) != float(number[0]):
                return False
    return True
