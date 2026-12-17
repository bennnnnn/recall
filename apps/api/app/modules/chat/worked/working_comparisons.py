"""Check an affirmative final-to-initial comparison against a workout's own quantities."""

from __future__ import annotations

import math
import re
from typing import TYPE_CHECKING

from app.core import sympy_executor
from app.modules.chat.worked.formal_cards import reply_cards
from app.modules.chat.worked.working_numbers import within_rounding
from app.modules.chat.worked.working_units import converted, quantity_unit, unit_after
from app.services.stem.scaled_followup import scale_factor
from app.services.text.md_fence_scan import iter_fences
from app.services.text.number_text import DECIMAL, SIGNED_DECIMAL

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState


async def check_result_comparison(state: FinalizeState) -> str:
    text = state.text
    if state.was_cancelled or "```answer" not in text or not _COMPARISON.search(text):
        return text
    return await sympy_executor.run_sympy(
        checked_comparison, text, timeout=state.settings.stem_solve_timeout_seconds
    )


# A standalone statement of the result, never a hypothesis, quotation or negation.
# Joint motion may have one moving body and another starting at rest.
_COMPARISON = re.compile(
    r"(?P<lead>(?:the|their|its) (?:final|new|resulting) (?P<noun>speed|mass|length|resistance) is "
    r"|(?:they|the (?:two )?(?:carts|bodies|objects|blocks)) "
    r"(?:move|drift|roll|travel)(?: (?:right|left|off|away))? together at )"
    rf"(?P<scale>half|twice|thrice|{DECIMAL} times) (?:the|its|their) "
    r"(?:original|initial|starting) (?P<original>speed|mass|length|resistance)"
    r"(?=[.;!]|$)",
    re.I,
)
_UNITS = {"speed": "m/s", "mass": "kg", "length": "m", "resistance": "ohm"}
_ASSIGNMENT = re.compile(
    rf"\$(?P<symbol>[^$=\n]+?)\s*=\s*(?P<number>{SIGNED_DECIMAL})(?P<unit>[^$=\d\n]+)\$"
)
_GIVENS = re.compile(r"^\*\*Given\*\*[^\n]*\n(?P<body>.*?)(?=^\*\*\w)", re.M | re.S)


def checked_comparison(text: str) -> str:
    """Replace only a demonstrably conflicting comparison with the card's actual value."""
    fences = list(iter_fences(text))
    answers = [f for f in fences if f.lang == "answer" and f.closed]
    if len(answers) != 1:
        return text
    end = answers[0].end
    stop = next((f.start for f in fences if f.start >= end), len(text))
    tail = text[end:stop]
    match = _COMPARISON.match(tail.lstrip())
    if match is None:
        return text
    name = match["original"].lower()
    joint = match["noun"] is None
    if name != ("speed" if joint else match["noun"].lower()):
        return text
    cards = reply_cards(text)
    given = _GIVENS.search(text, 0, answers[0].start)
    if not given or len(cards) != 1 or not cards[0].worked:
        return text
    # A card giving average speed cannot disprove a statement about the final speed.
    required, solution, _ = text[given.end() : answers[0].start].partition("**Solution**")
    if not solution or not required.startswith("**Required**"):
        return text
    asked = required.removeprefix("**Required**").strip()
    quantity = (
        r"(?:common|shared|combined|joint) (?:velocity|speed)(?: after (?:impact|collision))?"
        if joint
        else rf"(?:final|new|resulting) {name}"
    )
    if not re.fullmatch(rf"(?:\$[^$\n]+\$\s*\({quantity}\)|(?:the )?{quantity})[.]?", asked, re.I):
        return text
    card = cards[0]
    target, standard = quantity_unit(card.unit), quantity_unit(_UNITS[name])
    if target is None or standard is None or not target.is_compatible_with(standard):
        return text
    starts = []
    zero_speeds = 0
    for value in _ASSIGNMENT.finditer(given["body"]):
        unit = quantity_unit(unit_after(value["unit"]))
        if unit is None:
            continue
        start = converted(float(value["number"]), unit, target)
        if start is None:
            continue
        symbol = value["symbol"].strip().replace("{", "").replace("}", "")
        if joint:
            if symbol not in {"v_1", "v_2", "u_1", "u_2", "v_1i", "v_2i", "u1", "u2", "v1", "v2"}:
                return text
            if start == 0:
                zero_speeds += 1
                continue
        elif not (symbol == "u" and name == "speed") and not re.fullmatch(
            {"speed": "v", "mass": "m", "length": "[Ll]", "resistance": "R"}[name]
            + r"_(?:0|i|initial)",
            symbol,
        ):
            return text
        starts.append(start)
    if joint and zero_speeds != 1:
        return text
    factor = scale_factor(match["scale"].lower())
    if len(starts) != 1 or starts[0] <= 0 or factor is None or card.value <= 0:
        return text
    if math.isclose(starts[0] * factor, card.value, rel_tol=0.02) or (
        r"\approx" in text[given.end() : answers[0].start]
        and card.places is not None
        and within_rounding(starts[0] * factor, card.value, card.places)
    ):
        return text
    start = end + len(tail) - len(tail.lstrip())
    at = start + match.start("scale")
    return text[:at] + f"{card.value:g} {card.unit}" + text[start + match.end() :]
