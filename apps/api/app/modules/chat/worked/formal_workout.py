# ruff: noqa: RUF001 -- replies write the times and minus signs.
"""Render one independent solution without retaining competing model calculations.

The rebuilt working takes the reply's place, so it must answer what was asked in the chat's
own terms (physics round, 2026-12-17): never a reply to a verdict ("constructive or
destructive?" lost its answer to a bare n = 1), nor one whose own values it contradicts (the
setup's g = 9.8 under a reply worked with 9.81: 4.41 m for 4.40 m); and a name the setup
spelled with an empty subscript ("lambda_") prints bare (``rebuild_fits``, ``_clean``).
"""

import math
import re

from app.modules.chat.worked.question_values import key_of, question_numbers
from app.modules.chat.worked.statement_sides import plain_name
from app.services.formal.answer import FormalAnswer, FormalValue, unit_latex
from app.services.formal.money import currency_mark, money_latex
from app.services.part.answer_cards import PART_ANSWER_HEADING, SECTION_ANSWER_HEADING
from app.services.stem.answer_fence import UNCHECKED_ANSWER_MARKER
from app.services.stem.question_form import asks_a_verdict
from app.services.stem.rounding_rule import Precision, for_card, number_latex
from app.services.stem.workout import Workout, math_line, render_workout
from app.services.text.md_fence_scan import line_fences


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
# A number as a working writes it, whole: "9.8", "9,81" (a decimal comma), "1{,}500" and
# "1,500" (thousands), "3 \\times 10^{8}", "6.6743 \\cdot 10^{-11}", "3e8".
_NUMBER = re.compile(
    r"(?P<sign>-?)(?P<whole>\d{1,3}(?:(?:\{,\}|,)\d{3})+|\d+)(?:[.,](?P<part>\d+))?(?!\d|[.,]\d)"
    r"(?:\s*(?:\\times|\\cdot|×)\s*10\s*\^\s*\{?\s*(?P<power>[-−]?\d+)\s*\}?"
    r"|e(?P<e>[-+]?\d+))?"
)
# A name the reply sets ("g = ", "v_{s} = ", "\\lambda = "), the number after it.
_ASSIGNED = re.compile(r"(?<![\w\\])(?P<name>\\?[A-Za-z]+(?:_\{?[\w,]+\}?)?)\s*=\s*(?=[-\d])")
# How near the reply's value of a setup's constant must be: the working's six figures.
_SAME_CONSTANT = 5e-6


def _clean(row: str) -> str:
    return _EMPTY_SUBSCRIPT.sub("", row)


def _value(found: re.Match[str]) -> float:
    whole = found["whole"].replace("{,}", "").replace(",", "")
    power = (found["power"] or found["e"] or "0").replace("−", "-")
    return float(f"{found['sign']}{whole}.{found['part'] or 0}e{power}")


def _answer_sections(reply: str) -> int:
    """A worked explanation has its own heading even before its card is placed.
    An intermediate calculation can have a card without answering a separate part.
    """
    return sum(
        1
        for line, owner in zip(reply.split("\n"), line_fences(reply), strict=True)
        if owner is None and (PART_ANSWER_HEADING.match(line) or SECTION_ANSWER_HEADING.match(line))
    )


def rebuild_fits(answer: FormalAnswer, question: str, reply: str) -> bool:
    """The rebuilt working may take the reply's place: the question asks no verdict a number
    alone does not state (``asks_a_verdict``), and no value the setup added (a constant: g,
    the speed of sound) is one the reply writes otherwise ("g = 9.81" in the reply, 9.8 in
    the setup). Each number is read whole (powers of ten, a decimal comma, thousands), and
    the same constant to the working's six figures is the same ("c = 299792458" beside the
    setup's 299792000)."""
    working = answer.working
    if working is None or asks_a_verdict(question) or _answer_sections(reply) > len(answer.values):
        return False
    stated = question_numbers(question)
    for row in working.givens:
        name, _equals, right = _clean(row).partition("=")
        number = _NUMBER.match(right.strip())
        if not name.strip() or number is None:
            continue
        setup = _value(number)
        if key_of(repr(setup)) in stated or key_of(number[0]) in stated:
            continue
        # Names compared plainly: the setup's SymPy "v_{s}" is the reply's "v_s".
        said = plain_name(name.strip())
        for written in _ASSIGNED.finditer(reply):
            if plain_name(written["name"]) != said:
                continue
            other = _NUMBER.match(reply, written.end())
            if other is not None and not math.isclose(_value(other), setup, rel_tol=_SAME_CONSTANT):
                return False
    return True
