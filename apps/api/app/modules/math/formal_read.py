"""A maths word problem written down as maths by a model, in any wording and any language.

The server once read word problems with rules on their words: a proportion took its three
numbers in order ("3 pencils cost $1.20. How many pencils can I buy for $4?" was a checked
1.6), a currency was a list of signs and names, and every new wording was a new rule (owner,
2026-11-30: rules on wording break as the wording changes). Here, as physics does
(docs/FORMAL_READER.md), a model writes the problem down: each value with its unit and the
question's own words for it, a sum of money in the currency the question writes beside it,
the unknowns, the relations that join them and what is asked, with its own answer
(``services.formal.problem.FormalProblem``). The server holds every value to the question's
words, solves the setup with SymPy (``services.formal.solve``) and keeps a part only when
its answer agrees with the model's own. Notation needs no model: an equation or an
expression the user typed is read by the deterministic readers, as before.
"""

from __future__ import annotations

import logging
import time
from dataclasses import replace

from app.core.config import Settings
from app.models.routing_lanes import ROUTING
from app.services.formal.answer import FormalAnswer, answer_of
from app.services.formal.problem import FormalProblem
from app.services.formal.reader import read_setup, solved_reading

logger = logging.getLogger(__name__)

_MAX_TOKENS = 1200

PROMPT = (
    "Write this maths word problem down as maths, as JSON. The problem may be in any "
    "language and any wording; read what it means.\n"
    "\n"
    "givens: each value the problem states, one entry each: symbol, value (the number "
    "exactly as the problem writes it, digits only), unit, quote (the problem's own words "
    'that state it, copied exactly, e.g. "$1.20", "3 pencils", "260 ETB"). The unit: a sum '
    'of money is "currency:" followed by the currency exactly as the problem writes it '
    'beside that amount ("currency:$", "currency:€", "currency:ETB", "currency:ብር", '
    '"currency:₹"; a currency written as a word stays that word, never its sign: "12 '
    'dollars" is "currency:dollars", "a 50 dollar meal" "currency:dollar"), and its quote '
    "holds that mark; a measure in standard symbols (cm, m^2, "
    "kg, L, cup, h, min, year, km/h; an age in year); a rate, dose or concentration in its "
    'whole unit as written (mg/kg, mcg/kg/min, mg/mL, mL/h; "3 mg x kg" is mg/kg); a count '
    'per measure as 1 over that measure (20 drops/mL -> "1/mL", 1,200 units/h -> "1/h"); a '
    'percentage in "%" (its value as written, "15" for 15%); a count of things or a pure '
    'number "". A count written in words is a given too ("two boxes" -> 2). Never invent a '
    "value; when a value the answer needs is missing, solvable is false.\n"
    "unknowns: the quantity asked, and every other symbol the equations use that is not a "
    "given, each with its unit (money in the givens' currency).\n"
    'equations: the relations that join them, one per entry, "lhs = rhs" in the symbols, '
    "with * / ** and sqrt. Put no given value into an equation as a number: use its symbol "
    "(small factors like 2, 1 or 1/2 are fine). A percentage given is a fraction by its "
    "unit, so 25% off is price*(1 - r): never divide it by 100. The server converts every "
    "unit: never write a conversion factor (60 for minutes to hours, 1000 for mg to mcg) "
    "into an equation, as each symbol keeps the unit it has.\n"
    "asked (always): one entry per value the problem asks for, in order: part (the letter "
    'of a problem asked in labelled parts, a to h, else ""), symbol (the unknown asked '
    "for), unit (as the answer is given: a sum of money in the givens' currency, a count "
    '"", a measure in its unit, a percentage "%"), answer (your own numeric answer, in that '
    "unit).\n"
    "relations: for a percentage change, identify the amount before the change, the amount "
    "after it, and the rate. Use one entry per change, with kind (percentage_change), "
    "before (symbol), after (symbol), rate (symbol in %), direction (increase or decrease), "
    "and quote (the exact words that state this change, including the stated rate). This "
    "works for discounts, tax, markups, and successive changes. For successive changes, "
    "use the same symbol for the end of one change and the start of the next. For a "
    "reverse change, the prior amount is the unknown; the rate still applies to that prior "
    "amount. The server supplies these equations. Use equations: [] if relations covers "
    "the whole problem. With named relations, put null in asked.answer. Otherwise use "
    "equations and relations: []. Quote each numeric given separately, including its "
    "currency or percent sign. For labelled parts, list "
    "the asked targets in part order and give the exact request from each part as asked.quote.\n"
    "For a scaled amount with a fixed addition or subtraction, use kind linear_relationship. "
    "Set base (quantity multiplied), factor (multiplier), offset (nonnegative adjustment), "
    "direction (add or subtract), result (quantity after the adjustment), and quote "
    "(the exact clause giving the relationship with the factor and offset). For a rate plus "
    "a fee, the factor is the rate and the offset is the fee. Any of the four quantities "
    "can be the unknown. Use this relation only when the clause explicitly says how it "
    "adjusts the amount, such as plus, minus, more than, or less than. "
    "Quote the complete spelled number and give its value in digits. "
    "For binary subtraction (a number minus seven), quote the unsigned offset (seven).\n"
    "checks: [].\n"
    "solvable: false when the message asks no value (a concept, an explanation, a proof), "
    "lacks a value the answer needs, or is only an equation or expression to solve, "
    "simplify or evaluate with no story around it.\n"
    "\n"
    'Example: "3 pens cost $4.50. How many pens can I buy with $18?" -> {"solvable": true, '
    '"givens": [{"symbol": "n1", "value": "3", "unit": "", "quote": "3 pens"}, {"symbol": '
    '"c1", "value": "4.50", "unit": "currency:$", "quote": "$4.50"}, {"symbol": "b", '
    '"value": "18", "unit": "currency:$", "quote": "$18"}], "unknowns": [{"symbol": "n", '
    '"unit": ""}], "equations": ["n = b/(c1/n1)"], "asked": [{"part": "", "symbol": "n", '
    '"unit": "", "answer": 12}], "checks": []}'
)


async def read_math_setup(
    settings: Settings,
    question: str,
    *,
    model_alias: str | None = None,
    usage: dict[str, int] | None = None,
) -> FormalProblem | None:
    """The model's setup of the problem, or None when there is no read."""
    return await read_setup(
        settings,
        question,
        PROMPT,
        model_alias=model_alias or ROUTING.physics_setup,
        max_tokens=_MAX_TOKENS,
        usage=usage,
        label="maths",
    )


async def formal_answer(
    question: str, settings: Settings, *, model_alias: str | None = None
) -> FormalAnswer | None:
    """The server's answers to the problem, worked out from the setup ``model_alias`` (the
    setup lane when None) writes; None with no read or a setup the server refuses. A part
    whose setup answer is not the server's is left out: that reading is not to be trusted."""
    started = time.monotonic()
    reader = model_alias or ROUTING.physics_setup
    setup = await read_math_setup(settings, question, model_alias=reader)
    if setup is None:
        logger.info("maths setup: no read after %.2f s", time.monotonic() - started)
        return None
    result = (await solved_reading(setup, question, settings, label="maths")).result
    logger.info(
        "maths setup: %s after %.2f s",
        "solved" if result.get("solved") else f"refused ({result.get('reason')})",
        time.monotonic() - started,
    )
    # What a refused setup calls missing is never said here: this prompt asks for no such
    # list, and a height given at three times was "missing" its gravity (2026-12-28).
    answer = answer_of(result) if result.get("solved") else None
    return None if answer is None else replace(answer, reader=reader)
