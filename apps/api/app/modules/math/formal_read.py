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

import json
import logging
import time

from app.core.config import Settings
from app.models.routing_lanes import ROUTING
from app.services.formal.answer import FormalAnswer, answer_of
from app.services.formal.problem import FormalProblem

logger = logging.getLogger(__name__)

_MAX_TOKENS = 1200
_MAX_CHARS = 2000

PROMPT = (
    "Write this maths word problem down as maths, as JSON. The problem may be in any "
    "language and any wording; read what it means.\n"
    "\n"
    "givens: each value the problem states, one entry each: symbol, value (the number "
    "exactly as the problem writes it, digits only), unit, quote (the problem's own words "
    'that state it, copied exactly, e.g. "$1.20", "3 pencils", "260 ETB"). The unit: a sum '
    'of money is "currency:" followed by the currency exactly as the problem writes it '
    'beside that amount ("currency:$", "currency:€", "currency:ETB", "currency:ብር", '
    '"currency:₹"), and its quote holds that mark; a measure in standard symbols (cm, m^2, '
    'kg, L, cup, h, min, year, km/h; an age in year); a percentage in "%" (its value as '
    'written, "15" for 15%); a count of things or a pure number "". A '
    'count written in words is a given too ("two boxes" -> 2). Never invent a value; when '
    "a value the answer needs is missing, solvable is false.\n"
    "unknowns: the quantity asked, and every other symbol the equations use that is not a "
    "given, each with its unit (money in the givens' currency).\n"
    'equations: the relations that join them, one per entry, "lhs = rhs" in the symbols, '
    "with * / ** and sqrt. Put no given value into an equation as a number: use its symbol "
    "(small factors like 2, 1 or 1/2 are fine). A percentage given is a fraction by its "
    "unit, so 25% off is price*(1 - r): never divide it by 100.\n"
    "asked (always): one entry per value the problem asks for, in order: part (the letter "
    'of a problem asked in labelled parts, a to h, else ""), symbol (the unknown asked '
    "for), unit (as the answer is given: a sum of money in the givens' currency, a count "
    '"", a measure in its unit, a percentage "%"), answer (your own numeric answer, in that '
    "unit).\n"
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
    from app.core.redis import get_redis_client
    from app.gateways.structured_completion import complete_structured
    from app.services import quota as quota_service

    try:
        if await quota_service.global_spend_exceeded(get_redis_client(), settings):
            return None
        return await complete_structured(
            settings=settings,
            model_alias=model_alias or ROUTING.physics_setup,
            messages=[
                {"role": "system", "content": PROMPT},
                {"role": "user", "content": question[:_MAX_CHARS]},
            ],
            schema=FormalProblem,
            max_tokens=_MAX_TOKENS,
            usage=usage,
            timeout_seconds=settings.formal_read_timeout_seconds,
            allow_fallback=False,
            quiet_timeout=True,
        )
    except Exception as exc:  # A read is a hint: any failure reads nothing.
        logger.info("maths setup read failed (%s)", type(exc).__name__)
        return None


async def formal_answer(question: str, settings: Settings) -> FormalAnswer | None:
    """The server's answers to the problem, worked out from the model's setup; None with no
    read or a setup the server refuses. A part whose setup answer is not the server's is
    left out: that reading is not to be trusted."""
    from app.core.sympy_executor import run_sympy
    from app.services.formal.solve import solve_formal

    started = time.monotonic()
    setup = await read_math_setup(settings, question)
    if setup is None:
        logger.info("maths setup: no read after %.2f s", time.monotonic() - started)
        return None
    try:
        raw = await run_sympy(
            solve_formal,
            setup.model_dump_json(),
            question,
            timeout=settings.stem_solve_timeout_seconds,
        )
    except Exception as exc:  # the pool timed out or failed: no answer to hold a reply to
        logger.info("maths setup not solved (%s)", type(exc).__name__)
        return None
    result = json.loads(raw)
    logger.info(
        "maths setup: %s after %.2f s",
        "solved" if result.get("solved") else f"refused ({result.get('reason')})",
        time.monotonic() - started,
    )
    return answer_of(result)
