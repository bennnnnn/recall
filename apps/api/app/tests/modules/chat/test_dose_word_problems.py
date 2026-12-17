"""A dose or rate word problem is written down by a model and solved by the server.

sofia#22 (2026-12-05), a nursing student revising: "repasar diluciones. tengo dopamina 200 mg
en 250 mL ... 5 mcg/kg/min a un paciente de 80 kg. a cuántos mL/h pongo la bomba?" was read as
chemistry (it opened "repasar diluciones"), so no model wrote it down and the server solved
nothing; asked of the maths reader, every dose setup was refused, as it wrote 60 and 1000 into
its equations. Now the read takes a nursing exercise's drug volume, pump or drip rate as
maths, and the maths reader writes a rate in its own unit with no conversion factor (the
server converts), so the server works the pump rate out in any language.
"""

from __future__ import annotations

import json

import pytest

from app.modules.chat import formal_turn
from app.services.formal.answer import FormalValue
from app.services.formal.problem import FormalProblem
from app.services.formal.solve import solve_formal
from app.tests.modules.chat.test_formal_maths import _card, _ctx, _finalized, _server

_SOFIA = (
    "repasar diluciones. tengo dopamina 200 mg en 250 mL de SG5% y tengo que poner 5 "
    "mcg/kg/min a un paciente de 80 kg. a cuántos mL/h pongo la bomba?"
)
_SOFIA_EN = (
    "let's review dilutions. I have dopamine 200 mg in 250 mL of D5W and I need to give 5 "
    "mcg/kg/min to an 80 kg patient. what mL/h do I set the pump to?"
)


def _given(symbol: str, value: str, unit: str, quote: str) -> dict[str, str]:
    return {"symbol": symbol, "value": value, "unit": unit, "quote": quote}


def _solved(question: str, setup: dict) -> dict:
    problem = FormalProblem.model_validate({"solvable": True, "checks": [], **setup})
    return json.loads(solve_formal(problem.model_dump_json(), question))


# The setup the maths reader wrote for sofia#22 once told the server converts units (probe,
# 2026-12-06): mcg/kg/min, kg, mg and mL as written, the answer in mL/h.
_DOPAMINE = {
    "givens": [
        _given("m", "200", "mg", "200 mg"),
        _given("V", "250", "mL", "250 mL"),
        _given("d", "5", "mcg/kg/min", "5 mcg/kg/min"),
        _given("w", "80", "kg", "80 kg"),
    ],
    "unknowns": [{"symbol": "R", "unit": "mL/h"}, {"symbol": "C", "unit": "mg/mL"}],
    "equations": ["C = m/V", "R = d*w/C"],
    "asked": [{"part": "", "symbol": "R", "unit": "mL/h", "answer": 30}],
}


@pytest.mark.parametrize("question", [_SOFIA, _SOFIA_EN])
def test_the_dopamine_pump_rate_is_worked_out_by_the_server(question: str) -> None:
    result = _solved(question, _DOPAMINE)
    assert result["solved"], result
    answer = result["answers"][0]
    assert answer["unit"] == "mL/h"
    assert answer["value"] == pytest.approx(30.0)


def test_decimal_commas_are_the_questions_own_values() -> None:
    question = (
        "noradrenalina 4 mg en 250 mL, pauta 0,1 mcg/kg/min, paciente de 72,5 kg. ¿a qué "
        "ritmo en mL/h?"
    )
    setup = {
        "givens": [
            _given("m", "4", "mg", "4 mg"),
            _given("V", "250", "mL", "250 mL"),
            _given("d", "0.1", "mcg/kg/min", "0,1 mcg/kg/min"),
            _given("w", "72.5", "kg", "72,5 kg"),
        ],
        "unknowns": [{"symbol": "R", "unit": "mL/h"}],
        "equations": ["R = d*w*V/m"],
        "asked": [{"part": "", "symbol": "R", "unit": "mL/h", "answer": 27.19}],
    }
    result = _solved(question, setup)
    assert result["solved"], result
    assert result["answers"][0]["value"] == pytest.approx(27.1875)


@pytest.mark.parametrize(
    ("question", "setup", "value"),
    [
        (
            "Heparin 25,000 units in 500 mL D5W. The order is 1,200 units/hour. What rate in mL/h?",
            {
                "givens": [
                    _given("U", "25000", "", "25,000 units"),
                    _given("V", "500", "mL", "500 mL"),
                    _given("r", "1200", "1/h", "1,200 units/hour"),
                ],
                "unknowns": [{"symbol": "q", "unit": "mL/h"}],
                "equations": ["q = r*V/U"],
                "asked": [{"part": "", "symbol": "q", "unit": "mL/h", "answer": 24}],
            },
            24.0,
        ),
        (
            "Tengo que pasar 1000 mL de suero en 8 horas con un equipo de 20 gotas/mL. "
            "¿Cuántas gotas por minuto?",
            {
                "givens": [
                    _given("V", "1000", "mL", "1000 mL"),
                    _given("t", "8", "h", "8 horas"),
                    _given("f", "20", "1/mL", "20 gotas/mL"),
                ],
                "unknowns": [{"symbol": "g", "unit": "1/min"}],
                "equations": ["g = V*f/t"],
                "asked": [{"part": "", "symbol": "g", "unit": "1/min", "answer": 41.67}],
            },
            41.6667,
        ),
    ],
    ids=["heparin-units-per-hour", "drops-per-minute"],
)
def test_a_count_per_measure_is_one_over_that_measure(
    question: str, setup: dict, value: float
) -> None:
    result = _solved(question, setup)
    assert result["solved"], result
    assert result["answers"][0]["value"] == pytest.approx(value, rel=1e-4)


@pytest.mark.parametrize(
    ("unit", "card"),
    [("1/min", "41.67\\ \\mathrm{min^{-1}}"), ("mL/h", "41.67\\ \\mathrm{mL/h}")],
)
def test_a_count_per_measure_reads_as_a_power_on_the_card(unit: str, card: str) -> None:
    """A card the server's value replaces shows drops a minute as min^-1, never "1/min"."""
    value = FormalValue("", "g", 41.6667, unit, 41.6667, 41.6667, (1000.0, 8.0, 20.0), True)
    assert value.card_value == card


def test_a_conversion_factor_written_into_an_equation_is_refused() -> None:
    """What the reader wrote before it was told the server converts: 60 and 1000 are no
    values of the question, so the setup is refused and the server says nothing."""
    setup = {**_DOPAMINE, "equations": ["C = m*1000/V", "R = d*w*60/C"]}
    result = _solved(_SOFIA, setup)
    assert not result["solved"]
    assert "not given" in result["reason"]


_REPLY_ES = (
    "**Datos**  \n"
    "$M_{dopa} = 200\\,\\mathrm{mg}$  \n"
    "$V_{total} = 250\\,\\mathrm{mL}$  \n"
    "$Peso = 80\\,\\mathrm{kg}$  \n"
    "$\\text{Dosis} = 5\\,\\mathrm{mcg/kg/min}$  \n"
    "donde $M_{dopa}$ = masa de dopamina en el vial, $V_{total}$ = volumen total del suero, "
    "$Peso$ = peso del paciente, $\\text{Dosis}$ = dosis prescrita\n\n"
    "**Incógnita**  \n$R$ (velocidad de infusión en mL/h)\n\n"
    "**Solución**\n\n**Sustitución**  \n$C = \\frac{200}{250}$  \n$C = 0,8\\,\\mathrm{mg/mL}$  \n"
    "$D_m = 5 \\times 80$  \n$D_m = 400\\,\\mathrm{mcg/min}$  \n$R_{min} = \\frac{400}{800}$  \n"
    "$R_h = 0,5 \\times 60$\n\n"
    "**Respuesta**\n\n"
)


async def test_an_agreeing_pump_rate_preserves_the_model_read_provenance(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    value = FormalValue("", "R", 30.0, "mL/h", 30.0, 30.0, (5.0, 80.0, 200.0, 250.0), True)
    asked = _server(monkeypatch, value)
    text = await _finalized(_ctx(_SOFIA), _REPLY_ES + _card("R = 30\\,\\mathrm{mL/h}"))
    # The arithmetic agrees, but the model supplied the interpretation of the question.
    assert text.endswith(_card("verified: false\nR = 30\\,\\mathrm{mL/h}"))
    assert asked == [_SOFIA]


async def test_a_chemistry_read_asks_no_maths_setup() -> None:
    """What sofia#22 got: read as chemistry, the turn had no model write it down."""
    from app.tests.modules.chat.test_formal_maths import _settings

    ctx = _ctx(_SOFIA, subject="chemistry")
    assert formal_turn._subject(ctx.live_read, _settings()) is None
    assert formal_turn._subject(_ctx(_SOFIA).live_read, _settings()) == "math"
