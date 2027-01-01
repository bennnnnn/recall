"""Apply a scalar magnitude request after the signed calculation."""

from dataclasses import replace

from app.modules.physics.ask import ask_clause, asks, names_magnitude, result_reading
from app.modules.physics.display import latex_given, latex_unit
from app.modules.physics.schemas import PhysicsIntent
from app.modules.physics.solvers.results import PhysicsResult
from app.services.solving import SolveServiceError


def asks_magnitude(text: str) -> bool:
    quantities = asks(text)
    if len(quantities) == 1 and quantities[0].magnitude:
        return True
    clause = ask_clause(text)
    return clause is not None and names_magnitude(clause)


def magnitude_answer(result: PhysicsResult, intent: PhysicsIntent, symbol: str) -> PhysicsResult:
    matches = [
        index
        for index, item in enumerate(result.quantities)
        if (reading := result_reading(item.unit)) is not None and reading[0] in intent.asked
    ]
    if len(result.quantities) == 1:
        matches = [0]
    if (
        len(matches) > 1
        and not result.parts
        and all(
            result.quantities[index].value >= 0 and result.quantities[index].signed_value is None
            for index in matches
        )
    ):
        # A fall's speed beside its terminal speed: neither has a sign to drop.
        return result
    if len(matches) != 1 or result.parts:
        raise SolveServiceError("magnitude request must identify one scalar target")
    index = matches[0]
    item = result.quantities[index]
    if item.value >= 0:
        return (
            replace(
                result,
                quantities=tuple(
                    replace(quantity, signed_value=None) if at == index else quantity
                    for at, quantity in enumerate(result.quantities)
                ),
            )
            if item.signed_value is not None
            else result
        )
    value = abs(item.value)
    symbol = item.symbol or symbol
    row = rf"|{symbol}| = |{latex_given(item.value)}| = {latex_given(value)}"
    if item.unit:
        row += rf"\,{latex_unit(item.unit)}"
    return replace(
        result,
        answer=row if len(result.quantities) == 1 else f"{result.answer}; {row}",
        quantities=tuple(
            replace(quantity, value=value, signed_value=None) if at == index else quantity
            for at, quantity in enumerate(result.quantities)
        ),
        substitutions=(*result.substitutions, row),
    )
