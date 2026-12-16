"""Apply an explicit scalar magnitude request after the signed calculation."""

import re
from dataclasses import replace

from app.modules.physics.ask import ask_clause
from app.modules.physics.display import latex_given, latex_unit
from app.modules.physics.solvers.results import PhysicsResult
from app.services.solving import SolveServiceError

_MAGNITUDE = re.compile(r"\bmagnitude\b", re.IGNORECASE)


def asks_magnitude(text: str) -> bool:
    clause = ask_clause(text)
    return clause is not None and _MAGNITUDE.search(clause) is not None


def magnitude_answer(result: PhysicsResult, symbol: str) -> PhysicsResult:
    if len(result.quantities) != 1 or result.parts:
        raise SolveServiceError("magnitude request must identify one scalar target")
    item = result.quantities[0]
    value = abs(item.value)
    row = rf"|{symbol}| = |{latex_given(item.value)}| = {latex_given(value)}"
    if item.unit:
        row += rf"\,{latex_unit(item.unit)}"
    return replace(
        result,
        answer=row,
        quantities=(replace(item, value=value),),
        substitutions=(*result.substitutions, row),
    )
