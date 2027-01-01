"""Recover a single corrected input for the teaching figure and independent check.

Only the immediately preceding user problem is eligible. The existing posed read
selects the input. The user messages supply both values, including their units.
"""

from __future__ import annotations

import re

from app.modules.chat.decision.posed_read import PosedPick, picked, posed_started
from app.modules.chat.decision.turn_decision import TurnDecision
from app.services.stem.problem_followup import changes_relatively
from app.services.stem.problem_numbers import stated_numbers
from app.services.stem.unit_text import LENGTH_UNITS, MASS_UNITS, TIME_UNITS, alternation
from app.services.text.number_text import SIGNED_DECIMAL


async def corrected_input(line: str, decision: TurnDecision | None) -> str | None:
    if decision is None or decision.subject != "physics" or decision.follow != "change":
        return None
    started = posed_started(line)
    if not started:
        return None
    messages, task = started
    if len(messages) < 2 or messages[-2][0] != "user" or messages[-1][0] != "assistant":
        return None
    pick = await picked(task, seconds=0.5)
    if not pick or pick.message != len(messages) - 1:
        return None
    return corrected_problem(messages[-2][1], line, pick)


_UNITS = LENGTH_UNITS | TIME_UNITS | MASS_UNITS
_VALUE = re.compile(rf"({SIGNED_DECIMAL})\s*({alternation(_UNITS)})?", re.I)


_IN_PLACE_OF = re.compile(
    r"\b(?:not|instead\s+of|rather\s+than)\s+(?:in\s+|an?\s+|the\s+)*([a-z]{3,})\b", re.I
)


def _quantity(text: str, quoted: str | None) -> tuple[re.Match[str], str] | None:
    """Locate a unique scalar in the source. Unit aliases share the same scale."""
    quote = _VALUE.fullmatch(quoted or "")
    if not quote:
        return None
    token = re.escape(quote[1])
    pattern = rf"(?<![\w.+\u2212-]){token}(?!\.\d|\d)(?:\s*({alternation(_UNITS)})\b)?"
    matches = list(re.finditer(pattern, text, re.I))
    if len(matches) != 1:
        return None
    match = matches[0]
    unit = _UNITS.get((match[1] or "").lower(), "")
    if unit != _UNITS.get((quote[2] or "").lower(), ""):
        return None
    if re.match(r"[\w/^²³%°]", text[match.end() :]):
        return None
    return match, unit


def corrected_problem(problem: str, line: str, pick: PosedPick) -> str | None:
    """Keep the same unit or a count. Conversions need the subject's full rewrite."""
    if (
        pick.kind != "change"
        or pick.new_ask
        or pick.part
        or len(pick.changes) != 1
        or len(problem) > 4000
        or len(line) > 500
        or changes_relatively(line)
    ):
        return None
    swapped = _IN_PLACE_OF.search(line)
    if swapped and re.search(rf"\b{swapped[1]}\b", problem, re.I):
        return None  # "80 grams, in oil not water": the setup changed too
    pair = pick.changes[0]
    old = _quantity(problem, pair.given)
    new = _quantity(line, pair.new)
    if not old or not new or old[1] != new[1]:
        return None
    if stated_numbers(line) not in (
        stated_numbers(new[0].group()),
        stated_numbers(new[0].group() + " " + old[0].group()),
    ):
        return None
    return problem[: old[0].start()] + new[0].group() + problem[old[0].end() :]
