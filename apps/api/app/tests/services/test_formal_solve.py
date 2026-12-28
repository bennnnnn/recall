"""A model's written-down setup is checked and solved by the server (``services.formal``).

The model reads the question in any wording and language; the server does the arithmetic,
and refuses a setup that uses a number the student never gave, mixes kinds of quantity, or
tries anything that is not plain arithmetic.
"""

from __future__ import annotations

import json
import math
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.formal.solve import grounded, parse_number, solve_formal

CAR = "my car goes from 0 to 100 km/h in 8 seconds, what's the acceleration in m/s^2"
DROP = "A ball is dropped from a 45 m tall building. How long does it take to hit the ground?"
PARALLEL_ES = "Dos resistencias de 10 ohmios están en paralelo a 5 V, ¿cuál es la corriente total?"
THROW = "A ball is thrown at 20 m/s at 30° above horizontal. Find its range."


def _g(value: str = "9.81") -> dict[str, Any]:
    return {"symbol": "g", "value": value, "unit": "m/s^2", "constant": True}


def _car(**changes: Any) -> dict[str, Any]:
    setup: dict[str, Any] = {
        "givens": [
            {"symbol": "v0", "value": "0", "unit": "km/h", "quote": "0"},
            {"symbol": "v", "value": "100", "unit": "km/h", "quote": "100 km/h"},
            {"symbol": "t", "value": "8", "unit": "s", "quote": "8 seconds"},
        ],
        "unknowns": [{"symbol": "a", "unit": "m/s^2"}],
        "equations": ["v = v0 + a*t"],
        "target": "a",
        "target_unit": "m/s^2",
        "answer": 3.47,
    }
    return setup | changes


def _drop(**changes: Any) -> dict[str, Any]:
    setup: dict[str, Any] = {
        "givens": [{"symbol": "h", "value": "45", "unit": "m", "quote": "45 m"}, _g()],
        "unknowns": [{"symbol": "t", "unit": "s"}],
        "equations": ["h = g*t**2/2"],
        "target": "t",
        "target_unit": "s",
        "answer": 3.03,
    }
    return setup | changes


def _asked(setup: dict[str, Any]) -> dict[str, Any]:
    """A one-value setup written with its target, as the setup asks it."""
    setup = dict(setup)
    target, unit, answer = setup.pop("target"), setup.pop("target_unit"), setup.pop("answer")
    asked = [{"symbol": target, "unit": unit, "answer": answer}] if target else []
    return setup | {"asked": asked}


def _solved(setup: dict[str, Any], question: str) -> dict[str, Any]:
    result: dict[str, Any] = json.loads(solve_formal(json.dumps(setup), question))
    return result


def _solve(setup: dict[str, Any], question: str) -> dict[str, Any]:
    """The result, its one answer's fields at the top."""
    result = _solved(_asked(setup) if "target" in setup else setup, question)
    return result | (result["answers"][0] if result.get("answers") else {})


def test_the_server_works_out_the_answer_in_the_unit_asked() -> None:
    result = _solve(_car(), CAR)
    assert result["solved"] and result["value"] == pytest.approx(3.4722, rel=1e-4)
    assert result["agrees"] is True


def test_acceleration_written_with_a_superscript_has_the_same_solution() -> None:
    result = _solve(_car(unknowns=[{"symbol": "a", "unit": "m/s²"}], target_unit="m/s²"), CAR)
    assert result["solved"] and result["value"] == pytest.approx(3.4722, rel=1e-4)
    assert result["agrees"] is True


def test_a_negative_root_the_physics_rules_out_is_set_aside() -> None:
    result = _solve(_drop(), DROP)
    assert result["value"] == pytest.approx(3.0289, rel=1e-4)
    row = result["working"]["substitutions"][-1]
    assert float(row.removeprefix("t = ").partition(r"\,")[0]) == pytest.approx(result["value"])


def test_a_count_in_words_and_a_current_named_i_in_spanish() -> None:
    setup = {
        "givens": [
            {"symbol": "n", "value": "2", "unit": "", "quote": "Dos resistencias"},
            {"symbol": "R", "value": "10", "unit": "ohm", "quote": "10 ohmios"},
            {"symbol": "V", "value": "5", "unit": "V", "quote": "5 V"},
        ],
        "unknowns": [{"symbol": "Req", "unit": "ohm"}, {"symbol": "I", "unit": "A"}],
        "equations": ["Req = R/n", "V = I*Req"],
        "target": "I",
        "target_unit": "A",
        "answer": 1.0,
    }
    assert _solve(setup, PARALLEL_ES)["value"] == pytest.approx(1.0)


def test_degrees_latex_names_and_an_undeclared_step() -> None:
    setup = {
        "givens": [
            {"symbol": "v", "value": "20", "unit": "m/s", "quote": "20 m/s"},
            {"symbol": "\\theta", "value": "30", "unit": "degree", "quote": "30°"},
            _g(),
        ],
        "unknowns": [{"symbol": "R", "unit": "m"}],
        "equations": ["v_y = v*sin(\\theta)", "R = 2*v*cos(\\theta)*v_y/g"],
        "target": "R",
        "target_unit": "m",
        "answer": 35.3,
    }
    assert _solve(setup, THROW)["value"] == pytest.approx(35.31, rel=1e-3)


def test_a_side_written_as_zero_is_any_kind() -> None:
    setup = _drop(equations=["0 = h - g*t**2/2"])
    assert _solve(setup, DROP)["solved"]


@pytest.mark.parametrize(
    ("setup", "reason"),
    [
        # A number the question never gave, even under words that are in it.
        (
            _drop(givens=[{"symbol": "h", "value": "50", "unit": "m", "quote": "45 m"}, _g()]),
            "h is not in the question",
        ),
        # Words that are not in the question.
        (
            _drop(givens=[{"symbol": "h", "value": "45", "unit": "m", "quote": "45 metres"}, _g()]),
            "h is not in the question",
        ),
        # A "constant" that is no standard value.
        (
            _drop(givens=[{"symbol": "h", "value": "45", "unit": "m", "quote": "45 m"}, _g("7")]),
            "constant g is no standard value",
        ),
        # A value written into an equation instead of given.
        (_drop(equations=["50 = g*t**2/2"]), "equation: a value written into an equation"),
        # Kinds that do not match: metres against metres per second.
        (_drop(equations=["h = g*t/2"]), "units of an equation"),
        # Not arithmetic: nothing is executed.
        (_drop(equations=["__import__('os').system('id') = t"]), "equation:"),
        (_drop(equations=["h = g.__class__ * t"]), "equation:"),
        # A setup that asks nothing.
        (_drop(target=""), "no setup"),
        (_drop(solvable=False), "no setup"),
    ],
)
def test_a_setup_that_does_not_hold_is_refused(setup: dict[str, Any], reason: str) -> None:
    result = _solve(setup, DROP)
    assert not result["solved"]
    assert result["reason"].startswith(reason)


def test_two_answers_the_setup_cannot_tell_apart_are_settled_by_the_model_s_own() -> None:
    question = "A number squared is 49 metres squared. What lengths could it be? Take x = 7 m."
    setup = {
        "givens": [{"symbol": "A", "value": "49", "unit": "m^2", "quote": "49 metres"}],
        "unknowns": [{"symbol": "x", "unit": "m"}],
        "equations": ["x**2 = A"],
        "target": "x",
        "target_unit": "m",
        "answer": 7,
    }
    assert _solve(setup, question)["value"] == pytest.approx(7)


@pytest.mark.parametrize(
    ("text", "number"),
    [("1,200", 1200), ("2,5", 2.5), ("3e8", 3e8), ("3×10^8", 3e8), ("−4", -4), ("0.5", 0.5)],
)
def test_numbers_as_people_write_them(text: str, number: float) -> None:
    assert parse_number(text) == pytest.approx(number)


UNIFORM = "A car accelerates uniformly from rest. How far does it go?"


@pytest.mark.parametrize(
    ("value", "quote", "question", "count", "held"),
    [
        (100, "100 km/h", CAR, False, True),
        (100, "100  KM/H", CAR, False, True),  # spacing and case
        (2, "Dos resistencias", PARALLEL_ES, True, True),  # a count in words
        (20, "Dos resistencias", PARALLEL_ES, True, False),  # not a small count
        (100, "100 km/h", "my car goes from 0 to 90 km/h", False, False),
        (0, "from rest", UNIFORM, False, True),  # a state's zero, any unit
        (5, "car", UNIFORM, False, False),  # a time from words that say no number
        (5, "uniformly", UNIFORM, False, False),
        (2, "Dos resistencias", PARALLEL_ES, False, False),  # words count, never measure
    ],
)
def test_a_given_is_held_to_the_question_s_words(
    value: float, quote: str, question: str, count: bool, held: bool
) -> None:
    assert grounded(value, quote, question, count=count) is held


def test_an_invented_time_from_words_with_no_number_is_refused() -> None:
    setup = {
        "givens": [
            {"symbol": "u", "value": "0", "unit": "m/s", "quote": "from rest"},
            {"symbol": "a", "value": "2", "unit": "m/s^2", "quote": "car"},
            {"symbol": "t", "value": "5", "unit": "s", "quote": "uniformly"},
        ],
        "unknowns": [{"symbol": "d", "unit": "m"}],
        "equations": ["d = u*t + a*t**2/2"],
        "target": "d",
        "target_unit": "m",
        "answer": 25,
    }
    assert _solve(setup, UNIFORM)["reason"] == "a is not in the question"


@pytest.mark.asyncio
@pytest.mark.parametrize("gate", [AsyncMock(return_value=True), AsyncMock(side_effect=OSError)])
async def test_no_setup_read_past_the_spend_cap_or_in_an_outage(gate: AsyncMock) -> None:
    from app.core.config import Settings
    from app.modules.physics.formal_read import read_physics_setup

    with (
        patch("app.core.redis.get_redis_client", MagicMock()),
        patch("app.services.quota.global_spend_exceeded", gate),
        patch("app.gateways.structured_completion.complete_structured", AsyncMock()) as call,
    ):
        assert await read_physics_setup(Settings(_env_file=None), CAR) is None  # type: ignore[call-arg]
    call.assert_not_awaited()


def test_a_temperature_asked_in_celsius_is_converted_not_scaled() -> None:
    """Review: degrees Celsius are an offset from kelvin, not a factor of it."""
    question = (
        "Water at 20 °C gains 4186 J per kg per degree and is heated by 25 °C. Final temperature?"
    )
    setup = {
        "givens": [
            {"symbol": "T1", "value": "20", "unit": "degC", "quote": "20 °C"},
            {"symbol": "dT", "value": "25", "unit": "delta_degC", "quote": "25 °C"},
        ],
        "unknowns": [{"symbol": "T2", "unit": "K"}],
        "equations": ["T2 = T1 + dT"],
        "target": "T2",
        "target_unit": "degC",
        "answer": 45,
    }
    result = _solve(setup, question)
    assert result["solved"] and result["value"] == pytest.approx(45.0)


async def _in_process(fn: Any, *args: Any, **_kwargs: Any) -> Any:
    return fn(*args)


@pytest.mark.asyncio
@pytest.mark.parametrize(("own", "kept"), [(3.47, True), (4.5, False), (None, False)])
async def test_the_server_s_answer_is_used_only_when_the_setup_s_own_agrees(
    own: float | None, kept: bool
) -> None:
    """A setup whose own answer is another than the server's replaces no card: the reply
    stands. The server's value is kept only to check a card two companies read alike
    (``FormalAnswer.solved``)."""
    from app.core.config import Settings
    from app.modules.physics import formal_read
    from app.services.formal.problem import FormalProblem

    setup = FormalProblem.model_validate(_asked(_car(answer=own)))
    with (
        patch.object(formal_read, "read_physics_setup", AsyncMock(return_value=setup)),
        patch("app.core.sympy_executor.run_sympy", _in_process),
    ):
        answer = await formal_read.formal_answer(CAR, Settings(_env_file=None))  # type: ignore[call-arg]
    assert answer is not None and bool(answer.values) is kept
    (value,) = answer.solved
    assert value.value == pytest.approx(3.4722, rel=1e-4) and value.unit == "m/s^2"
    assert answer.values == ((value,) if kept else ())


@pytest.mark.asyncio
@pytest.mark.parametrize(("gravity", "kept"), [("9.81", False), ("10", True)])
async def test_formal_physics_uses_the_questions_stated_gravity(gravity: str, kept: bool) -> None:
    from app.core.config import Settings
    from app.modules.physics import formal_read
    from app.services.formal.problem import FormalProblem

    givens = [{"symbol": "h", "value": "45", "unit": "m", "quote": "45 m"}, _g(gravity)]
    setup = FormalProblem.model_validate(_asked(_drop(givens=givens, answer=3.0 if kept else 3.03)))
    with (
        patch.object(formal_read, "read_physics_setup", AsyncMock(return_value=setup)),
        patch("app.core.sympy_executor.run_sympy", _in_process),
    ):
        answer = await formal_read.formal_answer(
            f"{DROP} Use g = 10 m/s^2.",
            Settings(_env_file=None),  # type: ignore[call-arg]
        )
    assert (answer is not None) is kept
    if answer is not None:
        assert answer.values[0].value == pytest.approx(3.0)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "constants",
    [
        "g = 9.81 m/s^2 and G = 6.674e-11 N*m^2/kg^2",
        "G = 6.674e-11 N*m^2/kg^2 and g = 9.81 m/s^2",
    ],
)
async def test_formal_physics_distinguishes_gravity_from_the_gravitational_constant(
    constants: str,
) -> None:
    from app.core.config import Settings
    from app.modules.physics import formal_read
    from app.services.formal.problem import FormalProblem

    expected = 9.81 * (6.37e6) ** 2 / 6.674e-11
    setup = FormalProblem.model_validate(
        {
            "givens": [
                {"symbol": "R", "value": "6.37e6", "unit": "m", "quote": "6.37e6 m"},
                _g(),
                {"symbol": "G", "value": "6.674e-11", "unit": "N*m^2/kg^2", "constant": True},
            ],
            "unknowns": [{"symbol": "M", "unit": "kg"}],
            "equations": ["g = G*M/R**2"],
            "asked": [{"symbol": "M", "unit": "kg", "answer": expected}],
        }
    )
    with (
        patch.object(formal_read, "read_physics_setup", AsyncMock(return_value=setup)),
        patch("app.core.sympy_executor.run_sympy", _in_process),
    ):
        answer = await formal_read.formal_answer(
            f"Find Earth's mass given its radius of 6.37e6 m. Use {constants}.",
            Settings(_env_file=None),  # type: ignore[call-arg]
        )
    assert answer is not None
    assert answer.values[0].value == pytest.approx(expected)


MIXING = "2 kg of water at 80 C is mixed with 3 kg of water at 20 C. What is the final temperature?"
PULLEY = "A pulley lifts a 900 N load 2 m when an effort of 250 N pulls the rope 8 m. Efficiency?"


def _mixing(c: dict[str, Any]) -> dict[str, Any]:
    return {
        "givens": [
            {"symbol": "m1", "value": "2", "unit": "kg", "quote": "2 kg"},
            {"symbol": "T1", "value": "80", "unit": "degC", "quote": "80 C"},
            {"symbol": "m2", "value": "3", "unit": "kg", "quote": "3 kg"},
            {"symbol": "T2", "value": "20", "unit": "degC", "quote": "20 C"},
            c,
        ],
        "unknowns": [{"symbol": "Tf", "unit": "degC"}],
        "equations": ["m1*c*(T1 - Tf) = m2*c*(Tf - T2)"],
        "target": "Tf",
        "target_unit": "degC",
        "answer": 44,
    }


@pytest.mark.parametrize(("unit", "shown"), [("J/(kg*K)", 4186), ("kJ/(kg*K)", 4.186)])
def test_a_standard_constant_named_with_no_value_takes_the_table_s(unit: str, shown: float) -> None:
    """Water's specific heat, the only constant of its kind, named but not valued."""
    c = {"symbol": "c", "value": "", "unit": unit, "constant": True}
    result = _solve(_mixing(c), MIXING)
    assert result["solved"] and result["agrees"] and result["value"] == pytest.approx(44)
    row = next(row for row in result["working"]["givens"] if row.startswith("c = "))
    assert row.removeprefix("c = ").partition(r"\,")[0] == f"{shown:g}"


@pytest.mark.parametrize(
    "c",
    [
        {"symbol": "c", "value": "", "unit": "m/s", "constant": True},
        {"symbol": "c", "value": "", "unit": "kg", "constant": True},
        {"symbol": "c", "value": "", "unit": "J/(kg*K)", "constant": False, "quote": "x"},
    ],
    ids=["a-speed-light-s-or-sound-s", "a-mass-of-five", "not-a-constant"],
)
def test_a_constant_with_no_value_and_more_than_one_of_its_kind_is_refused(
    c: dict[str, Any],
) -> None:
    assert _solve(_mixing(c), MIXING)["reason"] == "value of c"


def test_a_percentage_is_the_ratio_in_the_unit_asked() -> None:
    setup = {
        "givens": [
            {"symbol": "L", "value": "900", "unit": "N", "quote": "900 N"},
            {"symbol": "dl", "value": "2", "unit": "m", "quote": "2 m"},
            {"symbol": "E", "value": "250", "unit": "N", "quote": "250 N"},
            {"symbol": "de", "value": "8", "unit": "m", "quote": "8 m"},
        ],
        "unknowns": [{"symbol": "eta", "unit": "%"}],
        "equations": ["eta = L*dl/(E*de)"],
        "target": "eta",
        "target_unit": "%",
        "answer": 90,
    }
    result = _solve(setup, PULLEY)
    assert result["solved"] and result["agrees"]
    assert (result["value"], result["unit"]) == (pytest.approx(90), "%")
    times_100 = setup | {"equations": ["eta = L*dl/(E*de)*100"]}
    assert not _solve(times_100, PULLEY)["solved"]


HEATER = "A 1000 W heater warms 2 kg of water by 30 C. How long? The specific heat is 4200 J/kg C."


@pytest.mark.parametrize("unit", ["J/kg*degC", "J/kg*K", "J/(kg*K)", "J/(kg*delta_degC)"])
def test_a_unit_after_a_slash_is_all_denominator(unit: str) -> None:
    """A science book's J/kg*K is per kilogram per kelvin, never (J/kg)*K (the heater's time
    was refused for its units)."""
    setup = {
        "givens": [
            {"symbol": "P", "value": "1000", "unit": "W", "quote": "1000 W"},
            {"symbol": "m", "value": "2", "unit": "kg", "quote": "2 kg"},
            {"symbol": "dT", "value": "30", "unit": "delta_degC", "quote": "30 C"},
            {"symbol": "c", "value": "4200", "unit": unit, "quote": "4200 J/kg C"},
        ],
        "unknowns": [{"symbol": "t", "unit": "s"}],
        "equations": ["P*t = m*c*dT"],
        "target": "t",
        "target_unit": "s",
        "answer": 252,
    }
    result = _solve(setup, HEATER)
    assert result["solved"] and result["value"] == pytest.approx(252)


PRESSURE = (
    "A rectangular block of mass 50 kg lies with a side 2m by 1m on a table. What is the "
    "pressure exerted by its weight on the table?"
)


def test_an_answer_carries_the_range_its_constants_allow_and_the_numbers_it_uses() -> None:
    """g as 9.81 gives 245 Pa; the book's g = 10 gives 250 Pa, within the range a reply is
    held to (G8 t18, 2026-11-18). The table's 5 m length is no number it is worked from."""
    setup = {
        "givens": [
            {"symbol": "m", "value": "50", "unit": "kg", "quote": "50 kg"},
            {"symbol": "a", "value": "2", "unit": "m", "quote": "2m"},
            {"symbol": "b", "value": "1", "unit": "m", "quote": "1m"},
            _g(),
        ],
        "unknowns": [{"symbol": "P", "unit": "Pa"}],
        "equations": ["P = m*g/(a*b)"],
        "target": "P",
        "target_unit": "Pa",
        "answer": 245.25,
    }
    result = _solve(setup, PRESSURE)
    assert result["value"] == pytest.approx(245.25)
    assert result["low"] < 245 < 250 < result["high"]
    assert result["uses"] == [1.0, 2.0, 50.0]


LEVER = (
    "A 5m long lever is used to balance a load of 1200 N by a force of 80 N, when the "
    "fulcrum is located at a distance of 2m from the load and 3m from the effort.\na) What "
    "is the clockwise torque? b) What is the anticlockwise torque? c) What is the MA of the "
    "lever? d) What is the VR of the lever?"
)


def _lever(effort: str) -> dict[str, Any]:
    return {
        "givens": [
            {"symbol": "L", "value": "1200", "unit": "N", "quote": "1200 N"},
            {"symbol": "E", "value": effort, "unit": "N", "quote": f"{effort} N"},
            {"symbol": "dL", "value": "2", "unit": "m", "quote": "2m"},
            {"symbol": "dE", "value": "3", "unit": "m", "quote": "3m"},
            {"symbol": "l", "value": "5", "unit": "m", "quote": "5m"},
        ],
        "unknowns": [
            {"symbol": "tc", "unit": "N*m"},
            {"symbol": "ta", "unit": "N*m"},
            {"symbol": "MA", "unit": ""},
            {"symbol": "VR", "unit": ""},
        ],
        "equations": ["tc = L*dL", "ta = E*dE", "MA = L/E", "VR = dE/dL"],
        "asked": [
            {"part": "a", "symbol": "tc", "unit": "N*m", "answer": 2400},
            {"part": "b", "symbol": "ta", "unit": "N*m", "answer": 3 * float(effort)},
            {"part": "c", "symbol": "MA", "unit": "", "answer": 1200 / float(effort)},
            {"part": "d", "symbol": "VR", "unit": "", "answer": 1.5},
        ],
        "checks": [
            {"relation": "tc = ta", "meaning": "a balanced lever has equal moments."},
            {"relation": "MA <= VR", "meaning": "MA is never more than VR"},
        ],
    }


def test_each_part_is_answered_and_the_values_a_question_breaks_are_named() -> None:
    """Live, 2026-11-18: a lever "used to balance" 1200 N by 80 N at arms of 2 m and 3 m."""
    result = _solved(_lever("80"), LEVER.replace("800 N", "80 N"))
    assert [(a["part"], a["value"]) for a in result["answers"]] == [
        ("a", 2400.0),
        ("b", 240.0),
        ("c", 15.0),
        ("d", 1.5),
    ]
    assert result["conflicts"] == [
        {
            "meaning": "a balanced lever has equal moments",
            "left": "2400\\ \\mathrm{N\\cdot m}",
            "broken": "\\neq",
            "right": "240\\ \\mathrm{N\\cdot m}",
            "relation": "tc = ta",
        },
        {
            "meaning": "MA is never more than VR",
            "left": "15",
            "broken": ">",
            "right": "1.50",
            "relation": "MA \\le VR",
        },
    ]


def test_values_that_hold_break_no_check() -> None:
    consistent = LEVER.replace("80 N", "800 N")
    result = _solved(_lever("800"), consistent)
    assert result["solved"] and result["conflicts"] == []
    assert [a["value"] for a in result["answers"]] == [2400.0, 2400.0, 1.5, 1.5]


def test_a_broken_side_keeps_its_own_coefficients() -> None:
    """Review: "MA/VR*100 <= 100" of an MA of 15 over a VR of 1.5 is 1000, not 10."""
    checks = [{"relation": "MA/VR*100 <= 100", "meaning": "efficiency is at most 100%"}]
    result = _solved(_lever("80") | {"checks": checks}, LEVER)
    assert [(c["left"], c["right"]) for c in result["conflicts"]] == [("1000", "100")]


@pytest.mark.parametrize(
    "relation", ["tc = ta = MA", "tc ** = ta", "tc = nowhere", "__import__('os') = tc"]
)
def test_a_check_that_does_not_read_is_no_check(relation: str) -> None:
    setup = _lever("80") | {"checks": [{"relation": relation, "meaning": "x"}]}
    assert _solved(setup, LEVER)["conflicts"] == []


def test_a_setup_s_parts_and_checks_are_read_as_a_model_writes_them() -> None:
    """Live, 2026-11-18: a check written as its relation alone failed the whole read."""
    from app.services.formal.problem import FormalProblem

    setup = FormalProblem.model_validate(
        _lever("80")
        | {
            "checks": ["tc = ta"],
            "asked": [{"part": "(A)", "symbol": "tc", "unit": "N*m", "answer": 2400}],
        }
    )
    assert setup.checks[0].relation == "tc = ta" and setup.checks[0].meaning == ""
    assert setup.asked[0].part == "a"
    result = _solved(setup.model_dump(), LEVER)
    assert result["conflicts"][0]["meaning"] == ""


_TRAINS = (
    "a train leaves at 3 pm going 60 km/h. another leaves the same station at 4 pm going "
    "80 km/h on the same track. when does the second catch up?"
)


def test_a_time_of_day_is_no_amount_of_time() -> None:
    """3 pm and 4 pm read as 3 h and 4 h gave 7, meaning 7 pm, which replaced the reply's
    right 3 h as "t = 7 h" (QA chat, 2026-12-12)."""
    setup = {
        "givens": [
            {"symbol": "t1", "value": "3", "unit": "h", "quote": "3 pm"},
            {"symbol": "v1", "value": "60", "unit": "km/h", "quote": "60 km/h"},
            {"symbol": "t2", "value": "4", "unit": "h", "quote": "4 pm"},
            {"symbol": "v2", "value": "80", "unit": "km/h", "quote": "80 km/h"},
        ],
        "unknowns": [{"symbol": "t", "unit": "h"}],
        "equations": ["v1*(t - t1) = v2*(t - t2)"],
        "target": "t",
        "target_unit": "h",
        "answer": 7,
    }
    assert _solve(setup, _TRAINS)["reason"] == "t1 is a time of day"


@pytest.mark.parametrize(
    ("quote", "clock"),
    [("3 pm", True), ("4:30 a.m.", True), ("15:30", True), ("7 o'clock", True),
     ("3 h", False), ("2 hours", False), ("90 min", False), ("3 pmol", False)],
)  # fmt: skip
def test_what_reads_as_a_time_of_day(quote: str, clock: bool) -> None:
    from app.services.formal.clock_time import _CLOCK_TIME

    assert (_CLOCK_TIME.search(quote) is not None) is clock


def test_picometres_and_a_scale_are_no_time_of_day() -> None:
    """ "71 pm" is a length and "1:50" a ratio: only a given in a unit of time is read as a
    time of day (review of #3032)."""
    setup = {
        "givens": [{"symbol": "lam", "value": "71", "unit": "pm", "quote": "71 pm"}],
        "unknowns": [{"symbol": "d", "unit": "pm"}],
        "equations": ["d = 2*lam"],
        "target": "d",
        "target_unit": "pm",
        "answer": 142,
    }
    result = _solve(setup, "an X-ray has wavelength 71 pm. what is twice it?")
    assert result.get("reason") != "lam is a time of day"


@pytest.mark.parametrize(
    ("quote", "clock"),
    [
        ("7 o\u2019clock", True),
        ("à 15 h", True),
        ("às 15h", True),
        ("a las 3", True),
        ("3 de la tarde", True),
        ("в 15 часов", True),
        ("3 बजे", True),
        ("à 15 heures", True),
        ("às 15 horas", True),
        ("ከጠዋቱ 3 ሰዓት", True),
        ("pendant 3 heures", False),
        ("leaves at 3 going 60 km/h", True),
        ("at 3 in the afternoon", True),
        ("vers 15 h", True),
        ("at 3 s it reaches", False),
        ("at 3 m/s", False),
        ("at 4.5 h", False),
        ("the voltage at 3 ms", False),
        ("at 1 ns", False),
        ("at 3 μs", False),
        ("the population at 5 years", False),
        ("at 2 weeks", False),
        ("at 2 months", False),
        ("at 6 yr", False),
        ("the current at 5 milliseconds", False),
        ("at 3 microseconds", False),
        ("at 2 nanoseconds", False),
        ("saat 15'te", True),
        ("Bir araba 3 saat 60 km/h hızla gider", False),
        ("2 saat 30 dakika", False),
        ("3 ሰዓት", False),
        ("0.50 s", False),
        ("1.20 s", False),
        ("à 60 km/h", False),
        ("15 h", False),
    ],
)
def test_a_time_of_day_in_the_apps_languages(quote: str, clock: bool) -> None:
    """iPhone's curly apostrophe and the app's other languages; a two-decimal duration
    ("0.50 s") is no time of day (review of #3032)."""
    from app.services.formal.clock_time import _CLOCK_TIME

    assert (_CLOCK_TIME.search(quote) is not None) is clock


def test_a_time_of_day_quoted_without_its_words() -> None:
    """ "un train part à 15 h" quoted as "15 h" is a time of day; "pendant 3 h" is not
    (review of #3032)."""
    from app.services.formal.clock_time import a_time_of_day as _a_time_of_day

    question = "un train part à 15 h à 60 km/h et roule pendant 3 h"
    assert _a_time_of_day("15 h", question)
    assert not _a_time_of_day("3 h", question)
    assert not _a_time_of_day("3 h", "il roule pendant 3 h, puis arrive à 18 h")
    # A quote inside a longer number is not it, and durations stay durations (review of #3032).
    assert not _a_time_of_day("5 h", "un train part à 15 h et roule pendant 5 h")
    assert not _a_time_of_day("2 horas", "¿a qué distancia estará a las 2 horas?")
    assert not _a_time_of_day("2 saat", "60 km/saat 2 saat boyunca gider")
    # A long part of the day before the hour (review of #3032).
    assert _a_time_of_day("3 ሰዓት", "አንድ ባቡር ከሰዓት በኋላ 3 ሰዓት ላይ ይነሳል")


_CLIFF = (
    "A ball is thrown from the top of a 45 m high cliff at 20 m/s, at 30° above the horizontal."
    " Take g = 10 m/s². Find (a) how long it takes to hit the ground below and (b) the angle"
    " its velocity makes with the ground at impact."
)


def _cliff(*equations: str, angle_unit: str = "degree") -> dict[str, Any]:
    return {
        "givens": [
            {"symbol": "h", "value": "45", "unit": "m", "quote": "45 m high cliff"},
            {"symbol": "v0", "value": "20", "unit": "m/s", "quote": "20 m/s"},
            {"symbol": "theta", "value": "30", "unit": angle_unit, "quote": "30°"},
            {"symbol": "g", "value": "10", "unit": "m/s^2", "quote": "g = 10 m/s²"},
        ],
        "unknowns": [
            {"symbol": "t", "unit": "s"},
            {"symbol": "vx", "unit": "m/s"},
            {"symbol": "vy", "unit": "m/s"},
            {"symbol": "vf", "unit": "m/s"},
            {"symbol": "phi", "unit": "degree"},
        ],
        "equations": list(equations),
        "asked": [
            {"part": "a", "symbol": "t", "unit": "s", "answer": 4.16},
            {"part": "b", "symbol": "phi", "unit": "degree", "answer": 61.29},
        ],
    }


_CONVERTS = (
    "vx = v0*cos(theta*pi/180)",
    "vy = v0*sin(pi*theta/180)",
    "-h = vy*t - g/2*t**2",
    "vf = vy - g*t",
    "phi = atan(-vf/vx)*180/pi",
)


@pytest.mark.parametrize(
    "equations",
    [
        _CONVERTS,
        (
            "vx = v0*cos(theta)",
            "vy = v0*sin(theta)",
            "-h = vy*t - g/2*t**2",
            "vf = vy - g*t",
            "phi = atan(-vf/vx)",
        ),
    ],
    ids=["converted-by-the-model", "converted-by-the-server"],
)
def test_an_angle_the_setup_converts_itself_is_converted_once(equations: tuple[str, ...]) -> None:
    """Haiku wrote ``theta*pi/180`` and ``atan(...)*180/pi`` for the cliff question, and the
    180 was refused as a value (2026-12-18). The server holds a degree in radians, so its 180
    is the pi radians it is: the conversion is 1, and both setups give 4.16 s and 61.29°."""
    result = json.loads(solve_formal(json.dumps(_cliff(*equations)), _CLIFF))
    assert result["solved"], result["reason"]
    time, angle = (answer["value"] for answer in result["answers"])
    assert time == pytest.approx(1 + math.sqrt(10), rel=1e-6)
    assert angle == pytest.approx(61.2895, rel=1e-4)


@pytest.mark.parametrize(
    ("equation", "angle_unit"),
    [
        ("phi = 180 - atan(-vf/vx)", "degree"),  # a 180 with no pi is a value it may not write
        ("phi = atan(-vf/vx)*180/pi", ""),  # no angle in degrees: 180 is no half turn
    ],
)
def test_a_180_that_converts_no_degree_is_still_refused(equation: str, angle_unit: str) -> None:
    setup = _cliff(*_CONVERTS[:4], equation, angle_unit=angle_unit)
    result = json.loads(solve_formal(json.dumps(setup), _CLIFF))
    assert not result["solved"]


_RAMP = (
    "A 2 kg block is released from rest at the top of a ramp 5 m long, inclined at 37° to the"
    " horizontal. The coefficient of kinetic friction between the block and every surface is"
    " 0.25. At the bottom of the ramp the block slides 3 m along a rough horizontal table top"
    " and then leaves the edge of the table, which is 1.25 m above the floor. Take g = 10 m/s²,"
    " sin 37° = 0.6 and cos 37° = 0.8. Find (a) the block's speed at the bottom of the ramp,"
    " (b) its speed as it leaves the table and (c) how far from the foot of the table it lands."
)


@pytest.mark.parametrize(
    ("quote", "held"),
    [
        ("table top, which is 1.25 m above the floor", "which is 1.25 m above the floor"),
        ("a ramp 5 m long", "a ramp 5 m long"),  # whole in the question
        ("from rest", "from rest"),  # no digits: whole, or nothing
        ("a ramp 7 m long", "a ramp 7 m long"),  # no run with its digit is in the question
    ],
)
def test_a_quote_is_held_to_the_question_s_words(quote: str, held: str) -> None:
    from app.services.formal.quotes import held_quote

    assert held_quote(quote, _RAMP) == held


_TWO_CARS = "Car A moves at 20 m/s and car B moves at 30 m/s. How far apart are they after 4 s?"


@pytest.mark.parametrize(
    ("quote", "held"),
    [
        # "B" is the question's name for the other car: the quote names car A's 20 as B's,
        # and is kept whole, so the reading is refused (review of #3129).
        ("car B moves at 20 m/s", "car B moves at 20 m/s"),
        ("the car A moves at 30 m/s", "the car A moves at 30 m/s"),
        # A word the question writes beside the run, or one it never writes, points nowhere.
        ("the car A moves at 20 m/s", "car A moves at 20 m/s"),
        ("red car B moves at 30 m/s", "car B moves at 30 m/s"),
    ],
)
def test_a_left_out_word_never_names_another_value(quote: str, held: str) -> None:
    from app.services.formal.quotes import held_quote

    assert held_quote(quote, _TWO_CARS) == held


def test_a_quote_that_names_another_value_refuses_the_reading() -> None:
    setup = {
        "givens": [
            {"symbol": "vA", "value": "30", "unit": "m/s", "quote": "car A moves at 30 m/s"},
            {"symbol": "vB", "value": "20", "unit": "m/s", "quote": "car B moves at 20 m/s"},
            {"symbol": "t", "value": "4", "unit": "s", "quote": "after 4 s"},
        ],
        "unknowns": [{"symbol": "d", "unit": "m"}],
        "equations": ["d = (vA - vB)*t"],
        "asked": [{"symbol": "d", "unit": "m", "answer": 40}],
    }
    result = json.loads(solve_formal(json.dumps(setup), _TWO_CARS))
    assert not result["solved"]


def _ramp_setup(height_quote: str) -> dict[str, Any]:
    given = [
        ("m", "2", "kg", "A 2 kg block"),
        ("L", "5", "m", "a ramp 5 m long"),
        ("mu", "0.25", "", "every surface is 0.25"),
        ("d", "3", "m", "slides 3 m"),
        ("h", "1.25", "m", height_quote),
        ("g", "10", "m/s^2", "g = 10 m/s²"),
        ("s", "0.6", "", "sin 37° = 0.6"),
        ("c", "0.8", "", "cos 37° = 0.8"),
    ]
    return {
        "givens": [
            {"symbol": sym, "value": value, "unit": unit, "quote": quote}
            for sym, value, unit, quote in given
        ],
        "unknowns": [
            {"symbol": "v1", "unit": "m/s"},
            {"symbol": "v2", "unit": "m/s"},
            {"symbol": "x", "unit": "m"},
        ],
        "equations": [
            "v1**2 = 2*g*L*(s - mu*c)",
            "v2**2 = v1**2 - 2*mu*g*d",
            "x = v2*sqrt(2*h/g)",
        ],
        "asked": [
            {"part": "a", "symbol": "v1", "unit": "m/s", "answer": 6.32},
            {"part": "b", "symbol": "v2", "unit": "m/s", "answer": 5},
            {"part": "c", "symbol": "x", "unit": "m", "answer": 2.5},
        ],
    }


def test_a_quote_with_a_stitched_word_still_grounds_its_number() -> None:
    """Haiku quoted "table top, which is 1.25 m above the floor" (the question says "the
    table, which is …"), and the whole ramp reading was refused (2026-12-18)."""
    setup = _ramp_setup("table top, which is 1.25 m above the floor")
    result = json.loads(solve_formal(json.dumps(setup), _RAMP))
    assert result["solved"], result["reason"]
    assert [round(a["value"], 4) for a in result["answers"]] == [6.3246, 5.0, 2.5]


def test_a_quote_whose_number_is_not_in_the_question_is_still_refused() -> None:
    setup = _ramp_setup("table top, which is 1.25 m above the floor")
    setup["givens"][4] |= {"value": "1.5", "quote": "table top, which is 1.5 m above the floor"}
    result = json.loads(solve_formal(json.dumps(setup), _RAMP))
    assert not result["solved"]


@pytest.mark.parametrize(
    "fall, landing",
    [
        # Haiku and DeepSeek named the fall time without declaring it (2026-12-18).
        (["h = 1/2*g*t**2", "x = v2*t"], "t"),
        (["h = g*t_fall**2/2", "x = v2*t_fall"], "t_fall"),
    ],
)
def test_an_undeclared_symbol_takes_its_kind_from_the_equation_solved_for_it(
    fall: list[str], landing: str
) -> None:
    setup = _ramp_setup("1.25 m above the floor")
    setup["equations"] = [*setup["equations"][:2], *fall]
    result = json.loads(solve_formal(json.dumps(setup), _RAMP))
    assert result["solved"], result["reason"]
    assert [round(a["value"], 4) for a in result["answers"]] == [6.3246, 5.0, 2.5]


def test_an_undeclared_symbol_inside_a_force_balance_takes_an_acceleration() -> None:
    setup = _ramp_setup("1.25 m above the floor")
    setup["equations"] = [
        "m*g*s - mu*m*g*c = m*a",
        "v1**2 = 2*a*L",
        *setup["equations"][1:],
    ]
    result = json.loads(solve_formal(json.dumps(setup), _RAMP))
    assert result["solved"], result["reason"]
    assert round(result["answers"][0]["value"], 4) == 6.3246


def test_an_undeclared_symbol_still_refuses_when_its_kind_mixes() -> None:
    setup = _ramp_setup("1.25 m above the floor")
    setup["equations"] = [*setup["equations"][:2], "h = g*t**2/2 + t", "x = v2*t"]
    result = json.loads(solve_formal(json.dumps(setup), _RAMP))
    assert not result["solved"]


def test_two_undeclared_symbols_in_one_equation_give_neither_a_kind() -> None:
    setup = _ramp_setup("1.25 m above the floor")
    setup["equations"] = [*setup["equations"], "h = k*t**2"]
    result = json.loads(solve_formal(json.dumps(setup), _RAMP))
    assert not result["solved"]
    assert result["reason"] == "a symbol no equation gives the kind of"


_KICKED = (
    "A 0.5 kg ball is kicked from ground level at 25 m/s, at 53° above the horizontal, toward "
    "a wall 36 m away. Take g = 10 m/s², sin 53° = 0.8 and cos 53° = 0.6. Find (a) how long "
    "the ball takes to reach the wall, (b) whether it is rising or falling at that moment."
)


def _kicked(asked_d: str, *, declared: bool = True) -> dict[str, Any]:
    given = [
        ("v0", "25", "m/s", "25 m/s"),
        ("d", "36", "m", "36 m away"),
        ("g", "10", "m/s^2", "g = 10 m/s²"),
        ("s", "0.8", "", "sin 53° = 0.8"),
        ("c", "0.6", "", "cos 53° = 0.6"),
    ]
    return {
        "givens": [
            {"symbol": sym, "value": value, "unit": unit, "quote": quote}
            for sym, value, unit, quote in given
        ],
        "unknowns": [{"symbol": "t", "unit": "s"}]
        + ([{"symbol": "vy", "unit": "m/s"}] if declared else []),
        "equations": ["d = v0*c*t", "vy = v0*s - g*t"],
        "asked": [
            {"part": "a", "symbol": "t", "unit": "s", "answer": 2.4},
            {"part": "b", "symbol": asked_d, "unit": "m/s", "answer": -4},
        ],
    }


def test_a_part_the_setup_names_nowhere_costs_that_part_only() -> None:
    """A word answer ("rising or falling") read as a symbol no equation uses refused the
    whole reading (2 of 6 live readings, 2026-12-18)."""
    result = json.loads(solve_formal(json.dumps(_kicked("vyf")), _KICKED))
    assert result["solved"], result["reason"]
    assert [(a["part"], round(a["value"], 4)) for a in result["answers"]] == [("a", 2.4)]


def test_an_asked_symbol_only_an_equation_uses_is_answered() -> None:
    result = json.loads(solve_formal(json.dumps(_kicked("vy", declared=False)), _KICKED))
    assert result["solved"], result["reason"]
    assert [round(a["value"], 4) for a in result["answers"]] == [2.4, -4.0]


def test_an_asked_given_still_refuses_the_reading() -> None:
    result = json.loads(solve_formal(json.dumps(_kicked("d")), _KICKED))
    assert not result["solved"]
    assert result["reason"] == "an asked value is no unknown"


def test_a_setup_naming_no_asked_value_is_refused() -> None:
    setup = _kicked("vyf")
    setup["asked"] = setup["asked"][1:]
    result = json.loads(solve_formal(json.dumps(setup), _KICKED))
    assert not result["solved"]


def test_a_working_needs_one_solution_behind_every_answer() -> None:
    """Review of #3119: t = 3 from one branch and v = +10 from the other made a working whose
    rows contradict each other (g·t = 30); with no one solution behind both, no working."""
    question = (
        "A ball is thrown up at 20 m/s, g = 10. When is it 15 m high, and how fast is it moving "
        "then?"
    )
    setup: dict[str, Any] = {
        "givens": [
            {"symbol": "u", "value": "20", "unit": "m/s", "quote": "20 m/s"},
            {"symbol": "g", "value": "10", "unit": "m/s^2", "quote": "g = 10"},
            {"symbol": "h", "value": "15", "unit": "m", "quote": "15 m"},
        ],
        "unknowns": [{"symbol": "t", "unit": "s"}, {"symbol": "v", "unit": "m/s"}],
        "equations": ["h = u*t - g*t**2/2", "v = u - g*t"],
        "asked": [
            {"symbol": "t", "unit": "s", "answer": 3},
            {"symbol": "v", "unit": "m/s", "answer": 10},
        ],
    }
    result = json.loads(solve_formal(json.dumps(setup), question))
    assert [answer["value"] for answer in result["answers"]] == [3.0, 10.0]
    assert result["working"] is None
    # One branch behind both (t = 1, v = 10): its working is built.
    setup["asked"][0]["answer"] = 1
    result = json.loads(solve_formal(json.dumps(setup), question))
    assert result["working"] is not None


def test_a_setup_missing_a_value_says_what_is_missing() -> None:
    """Not solvable for want of a value: the server solves nothing and passes on what the
    setup says is missing (``FormalProblem.missing``), which the reply is told."""
    from app.services.formal.answer import answer_of

    setup = {
        "solvable": False,
        "missing": ["the launch angle", " "],
        "givens": [{"symbol": "v", "value": "15", "unit": "m/s", "quote": "15 m/s"}],
        "equations": ["R = v**2*sin(2*theta)/g"],
        "asked": [{"part": "", "symbol": "R", "unit": "m", "answer": None}],
    }
    result = json.loads(solve_formal(json.dumps(setup), "A stone is thrown at 15 m/s. Range?"))
    assert result["solved"] is False
    assert result["missing"] == ["the launch angle"]
    answer = answer_of(result)
    assert answer is not None
    assert answer.missing == ("the launch angle",)
    assert answer.asked_unit == "m"
    assert answer.values == ()


def test_a_setup_not_solvable_for_another_reason_answers_nothing() -> None:
    from app.services.formal.answer import answer_of

    setup = {"solvable": False, "givens": [], "equations": [], "asked": []}
    assert answer_of(json.loads(solve_formal(json.dumps(setup), "What is inertia?"))) is None


# Live physics round, 2026-12-18: light "into air" refracts by air's index, 1, which no
# question states. It is a constant only beside light and air or a vacuum: a bare 1 anywhere
# else (a friction coefficient "ignore air resistance" never gave) is still made up.
_INTO_AIR = "Light goes from water (n=1.33) into air at 40° to the normal. refraction angle?"


def _snell(answer: float | None) -> dict[str, Any]:
    return {
        "givens": [
            {"symbol": "n_1", "value": "1.33", "quote": "n=1.33"},
            {"symbol": "n_2", "value": "1", "constant": True, "quote": "air"},
            {"symbol": "theta_1", "value": "40", "unit": "degree", "quote": "40°"},
        ],
        "unknowns": [{"symbol": "theta_2", "unit": "degree"}],
        "asked": [{"symbol": "theta_2", "unit": "degree", "answer": answer}],
        "equations": ["n_1*sin(theta_1) = n_2*sin(theta_2)"],
    }


def test_air_s_index_is_a_constant_beside_light_in_air() -> None:
    result = json.loads(solve_formal(json.dumps(_snell(58.75)), _INTO_AIR))
    assert result["solved"], result
    assert result["answers"][0]["value"] == pytest.approx(58.75, abs=0.01)


_PULLED = (
    "A 2 kg box is pulled along a rough floor by a light string at 3 m/s; ignore air "
    "resistance. Find the friction force."
)
_MADE_UP_MU = {
    "givens": [
        {"symbol": "m", "value": "2", "unit": "kg", "quote": "2 kg"},
        {"symbol": "mu", "value": "1", "constant": True, "quote": "air"},
        _g(),
    ],
    "unknowns": [{"symbol": "F", "unit": "N"}],
    "asked": [{"symbol": "F", "unit": "N", "answer": 19.62}],
    "equations": ["F = mu*m*g"],
}
_BOTH_MADE_UP = {
    "givens": [
        {"symbol": "n_1", "value": "1", "constant": True, "quote": "air"},
        {"symbol": "n_2", "value": "1", "constant": True, "quote": "air"},
        {"symbol": "theta_1", "value": "40", "unit": "degree", "quote": "40°"},
    ],
    "unknowns": [{"symbol": "theta_2", "unit": "degree"}],
    "asked": [{"symbol": "theta_2", "unit": "degree", "answer": 40}],
    "equations": ["n_1*sin(theta_1) = n_2*sin(theta_2)"],
}


@pytest.mark.parametrize(
    ("setup", "question", "constant"),
    [
        # "Light" and "air" in mechanics words are no refraction (review of #3128).
        (_MADE_UP_MU, _PULLED, "mu"),
        # "The normal force" is no refraction (review of #3128).
        (
            _MADE_UP_MU,
            "A 2 kg box slides along a floor; friction is equal to the normal force times the "
            "coefficient. Ignore air resistance. Find the friction force.",
            "mu",
        ),
        # The medium the light enters is oil, not air.
        (
            _snell(58.75)
            | {
                "givens": [
                    *_snell(58.75)["givens"][:1],
                    {"symbol": "n_2", "value": "1", "constant": True, "quote": "oil"},
                    *_snell(58.75)["givens"][2:],
                ]
            },
            "Light goes from water (n=1.33) into oil at 40° to the normal. refraction angle?",
            "n_2",
        ),
        # Water's index is never stated: both indices of 1 would answer any angle.
        (
            _BOTH_MADE_UP,
            "Light goes from air into water at 40° to the normal. Find the refraction angle.",
            "n_2",
        ),
    ],
)
def test_a_dimensionless_one_is_no_constant_elsewhere(
    setup: dict[str, Any], question: str, constant: str
) -> None:
    result = json.loads(solve_formal(json.dumps(setup), question))
    assert not result["solved"]
    assert result["reason"] == f"constant {constant} is no standard value"


def test_air_s_index_is_exact_and_beside_a_stated_constant() -> None:
    # A named index is no table value with a tolerance: a card of 57° or 61.5° is not within
    # the server's band (review of #3128: ±3% on n = 1 accepted 56.10° to 61.81°).
    result = json.loads(solve_formal(json.dumps(_snell(58.75)), _INTO_AIR))
    assert result["solved"]
    value = result["answers"][0]
    assert 58.7 < value["low"] <= value["high"] < 58.8
    # A quoted standard constant (c) beside it is no second named medium.
    setup = {
        "givens": [
            {"symbol": "n_1", "value": "1", "constant": True, "quote": "air"},
            {"symbol": "theta_1", "value": "30", "unit": "degree", "quote": "30°"},
            {"symbol": "theta_2", "value": "19", "unit": "degree", "quote": "19°"},
            {
                "symbol": "c",
                "value": "3.0e8",
                "unit": "m/s",
                "constant": True,
                "quote": "c = 3.0 × 10^8 m/s",
            },
        ],
        "unknowns": [{"symbol": "n_2", "unit": ""}, {"symbol": "v", "unit": "m/s"}],
        "asked": [{"symbol": "v", "unit": "m/s", "answer": 1.95e8}],
        "equations": ["n_1*sin(theta_1) = n_2*sin(theta_2)", "v = c/n_2"],
    }
    question = (
        "Light passes from air into glass at 30° to the normal and refracts at 19°. Find the "
        "speed of light in the glass (c = 3.0 × 10^8 m/s)."
    )
    assert json.loads(solve_formal(json.dumps(setup), question))["solved"]


@pytest.mark.parametrize(
    ("text", "number", "precision"),
    [
        ("15", 15.0, 0.5 / 15),
        ("9.80", 9.8, 0.005 / 9.8),
        ("3 × 10^8", 3e8, 0.5 / 3),
        ("2,5", 2.5, 0.0),
    ],
)
def test_a_given_s_precision_is_half_its_last_written_place(
    text: str, number: float, precision: float
) -> None:
    from app.services.formal.solve import written_precision

    assert written_precision(text, number) == pytest.approx(precision)


def _fall(height: str, speed: str) -> dict[str, Any]:
    return {
        "givens": [
            {"symbol": "h", "value": height, "unit": "m", "quote": f"{height} m"},
            {"symbol": "v", "value": speed, "unit": "m/s", "quote": f"{speed} m/s"},
            {"symbol": "m", "value": "1", "unit": "kg", "quote": "1 kg"},
            _g("9.8"),
        ],
        "unknowns": [{"symbol": "K", "unit": "J"}],
        "equations": ["K = m*v**2/2"],
        "asked": [{"part": "", "symbol": "K", "unit": "J", "answer": float(speed) ** 2 / 2}],
        "checks": [{"relation": "v**2 = 2*g*h", "meaning": "a free fall from rest"}],
    }


@pytest.mark.parametrize(
    ("height", "speed", "breaks"),
    [
        # 15 m/s written to two figures for 15.3: rounding, never a contradiction (review).
        ("12", "15", False),
        # A 5 m fall lands at 9.9 m/s, never 15: the values contradict (physics round).
        ("5", "15", True),
    ],
)
def test_a_check_allows_the_rounding_its_values_are_written_to(
    height: str, speed: str, breaks: bool
) -> None:
    question = f"A 1 kg ball falls from rest from {height} m and lands at {speed} m/s. Its KE?"
    result = json.loads(solve_formal(json.dumps(_fall(height, speed)), question))
    assert bool(result.get("conflicts")) is breaks


@pytest.mark.parametrize(
    ("height", "speed"),
    [
        # A one-digit height is no licence: 81 against 19.6 is a contradiction (review).
        ("1", "9"),
        ("2", "15"),
    ],
)
def test_one_given_s_rounding_never_excuses_a_contradiction(height: str, speed: str) -> None:
    question = f"A 1 kg ball falls from rest from {height} m and lands at {speed} m/s. Its KE?"
    result = json.loads(solve_formal(json.dumps(_fall(height, speed)), question))
    assert result.get("conflicts")


def test_four_givens_rounding_never_adds_up_to_excuse_a_contradiction() -> None:
    """Review of #3133: a lever "balanced" with moments of 12 and 10 N m is a 17% gap. Each of
    its four one-figure givens' rounding added up came to 0.20 and excused it; the whole is
    capped at ``_MOST_PRECISION``."""
    setup = {
        "givens": [
            {"symbol": "L", "value": "4", "unit": "N", "quote": "4 N"},
            {"symbol": "d_L", "value": "3", "unit": "m", "quote": "3 m"},
            {"symbol": "E", "value": "5", "unit": "N", "quote": "5 N"},
            {"symbol": "d_E", "value": "2", "unit": "m", "quote": "2 m"},
        ],
        "unknowns": [{"symbol": "M", "unit": "N*m"}],
        "equations": ["M = L*d_L"],
        "asked": [{"part": "", "symbol": "M", "unit": "N*m", "answer": 12.0}],
        "checks": [{"relation": "L*d_L = E*d_E", "meaning": "a balanced lever"}],
    }
    question = "A lever balances a 4 N load 3 m from the pivot with 5 N at 2 m. The load's moment?"
    result = json.loads(solve_formal(json.dumps(setup), question))
    assert result.get("conflicts")


@pytest.mark.parametrize(
    ("missing", "read"),
    [
        (None, []),
        ("the launch angle", ["the launch angle"]),
        (["a", "b", "c", "d"], ["a", "b", "c"]),
        (["x" * 120, "the launch angle"], ["the launch angle"]),
    ],
)
def test_a_missing_list_out_of_shape_is_read_never_failed(missing: Any, read: list[str]) -> None:
    """Review of #3133: the reader's JSON mode holds ``missing`` to no schema."""
    from app.services.formal.problem import FormalProblem

    assert FormalProblem.model_validate({"missing": missing}).missing == read


def test_a_question_in_parts_is_never_said_to_miss_a_value() -> None:
    """One part may lack a value alone: a setup asking two values says nothing missing."""
    from app.services.formal.answer import answer_of

    setup = {
        "solvable": False,
        "missing": ["the launch angle"],
        "givens": [{"symbol": "v", "value": "15", "unit": "m/s", "quote": "15 m/s"}],
        "equations": ["R = v**2*sin(2*theta)/g", "T = 2*v*sin(theta)/g"],
        "asked": [
            {"part": "a", "symbol": "R", "unit": "m", "answer": None},
            {"part": "b", "symbol": "T", "unit": "s", "answer": None},
        ],
    }
    question = "A stone is thrown at 15 m/s. (a) Range? (b) Time of flight?"
    result = json.loads(solve_formal(json.dumps(setup), question))
    assert result["reason"] == "no setup"
    assert answer_of(result) is None
