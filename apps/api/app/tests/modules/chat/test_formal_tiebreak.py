"""A worked reply the server's reading contradicts is never passed over in silence: a second,
independent reading settles it (physics round, 2026-12-17: a crowbar's 9900 N, its arms
swapped, stood under the server's 81.8 N)."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import replace
from typing import Any

import pytest

from app.modules.chat.formal_lines import SERVER_VALUE_LINES
from app.modules.chat.turn_prep.context import StreamContext
from app.modules.chat.worked.worked_render import WorkedLayout
from app.modules.math import formal_read as math_reader
from app.modules.physics import formal_read as physics_reader
from app.services.formal import readers
from app.services.formal.answer import FormalAnswer, answer_of
from app.services.formal.solve import solve_formal
from app.tests.modules.chat.test_formal_turn import _card, _finalized, _read, _settings
from app.tests.modules.chat.test_formal_turn import _ctx as _turn_ctx

_LINE = SERVER_VALUE_LINES["en"]


def _given(symbol: str, value: str, unit: str, quote: str | None = None) -> dict[str, str]:
    return {"symbol": symbol, "value": value, "unit": unit, "quote": quote or f"{value} {unit}"}


def _reading(question: str, setup: dict[str, Any]) -> FormalAnswer:
    answer = answer_of(json.loads(solve_formal(json.dumps(setup), question)))
    assert answer is not None and answer.values
    return answer


def _ctx(*args: Any, **fields: Any) -> StreamContext:
    """A turn whose reply DeepSeek wrote (everyday-chat): the first reader is Claude Haiku's
    company and the second Qwen's, a third (``formal.readers``)."""
    return _turn_ctx(*args, **{"model": "everyday-chat", **fields})


def _readers(
    monkeypatch: pytest.MonkeyPatch,
    first: FormalAnswer | None,
    second: FormalAnswer | None,
) -> list[str | None]:
    """Both subjects' readers stood in for: the first reader, then the second (another
    company's model); the aliases each was asked with."""
    asked: list[str | None] = []

    async def read(_question: str, _settings: Any, *, model_alias: str | None = None) -> Any:
        asked.append(model_alias)
        answer = first if len(asked) == 1 else second
        # As each subject's reader does, the answer names the model that read it.
        return None if answer is None else replace(answer, reader=model_alias or "")

    monkeypatch.setattr(physics_reader, "formal_answer", read)
    monkeypatch.setattr(math_reader, "formal_answer", read)
    return asked


_CROWBAR = (
    "a crowbar 1.2 m long with the pivot 10 cm from the end lifts a 900 N rock. "
    "effort needed at the other end? mechanical advantage?"
)
_CROWBAR_SETUP = {
    "givens": [
        _given("L", "1.2", "m"),
        _given("d_l", "10", "cm"),
        _given("F_l", "900", "N"),
    ],
    "unknowns": [
        {"symbol": "d_e", "unit": "m"},
        {"symbol": "F_e", "unit": "N"},
        {"symbol": "MA", "unit": ""},
    ],
    "equations": ["d_e = L - d_l", "F_e*d_e = F_l*d_l", "MA = F_l/F_e"],
    "asked": [
        {"symbol": "F_e", "unit": "N", "answer": 81.8},
        {"symbol": "MA", "unit": "", "answer": 11},
    ],
}
# The live reply (T7 #9): the arms swapped, worked through to its cards.
_CROWBAR_REPLY = (
    "**Given**  \n$L = 1.2\\,\\mathrm{m}$  \n$d_e = 10\\,\\mathrm{cm} = 0.1\\,\\mathrm{m}$  \n"
    "$F_l = 900\\,\\mathrm{N}$\n\n"
    "**Substitution**  \n$d_l = 1.2 - 0.1$  \n$d_l = 1.1\\,\\mathrm{m}$  \n"
    "$F_e = \\frac{900 \\times 1.1}{0.1}$  \n$F_e = \\frac{990}{0.1}$  \n"
    "$F_e = 9900\\,\\mathrm{N}$\n\n**Answer (a)**\n\n" + _card("9900\\,\\mathrm{N}") + "\n\n"
    "**Substitution**  \n$MA = \\frac{900}{9900}$  \n$MA = 0.0909$\n\n**Answer (b)**\n\n"
    + _card("0.0909")
)


def _one(
    question: str,
    givens: list[dict[str, str]],
    equation: str,
    symbol: str,
    unit: str,
    right: float,
    working: str,
    wrong: str,
) -> tuple[str, dict[str, Any], str]:
    """A one-value question, the setup that reads it right, and a reply worked to a wrong
    value by a wrong formula, its working reaching its card."""
    unknowns = [{"symbol": symbol, "unit": unit}]
    setup = {
        "givens": givens,
        "unknowns": unknowns,
        "equations": [equation],
        "asked": [{"symbol": symbol, "unit": unit, "answer": right}],
    }
    stated = "  \n".join(f"${g['symbol']} = {g['value']}$" for g in givens)
    reply = f"**Given**  \n{stated}\n\n**Substitution**  \n{working}\n\n**Answer**\n\n"
    return question, setup, reply + _card(wrong)


_WRONG_WORKINGS = [
    _one(
        "A 2 m lever has its fulcrum 0.4 m from a 500 N load. What effort at the other end "
        "lifts it?",
        [_given("L", "2", "m"), _given("d_l", "0.4", "m"), _given("F_l", "500", "N")],
        "F_e*(L - d_l) = F_l*d_l",
        "F_e",
        "N",
        125,
        "$F_e = \\frac{500 \\times 2}{0.4}$  \n$F_e = 2500\\,\\mathrm{N}$",
        "2500\\,\\mathrm{N}",
    ),
    _one(
        "A car starts from rest and reaches 20 m/s in 5 s. How far does it go?",
        [_given("v", "20", "m/s"), _given("t", "5", "s")],
        "d = v*t/2",
        "d",
        "m",
        50,
        "$d = 20 \\times 5$  \n$d = 100\\,\\mathrm{m}$",
        "100\\,\\mathrm{m}",
    ),
    _one(
        "A 12 V battery drives current through a 4 ohm resistor. What is the current?",
        [_given("V", "12", "V"), _given("R", "4", "ohm", "4 ohm")],
        "I = V/R",
        "I",
        "A",
        3,
        "$I = 12 \\times 4$  \n$I = 48\\,\\mathrm{A}$",
        "48\\,\\mathrm{A}",
    ),
    _one(
        "A 2 kg ball moves at 3 m/s. What is its kinetic energy?",
        [_given("m", "2", "kg"), _given("v", "3", "m/s")],
        "K = m*v**2/2",
        "K",
        "J",
        9,
        "$K = 2 \\times 3^2$  \n$K = 18\\,\\mathrm{J}$",
        "18\\,\\mathrm{J}",
    ),
    _one(
        "A 500 N force acts on 0.25 m^2. What pressure does it make?",
        [_given("F", "500", "N"), _given("A", "0.25", "m^2", "0.25 m^2")],
        "p = F/A",
        "p",
        "Pa",
        2000,
        "$p = 500 \\times 0.25$  \n$p = 125\\,\\mathrm{Pa}$",
        "125\\,\\mathrm{Pa}",
    ),
    _one(
        "A train covers 120 km in 2 h. What is its average speed in km/h?",
        [_given("d", "120", "km"), _given("t", "2", "h")],
        "v = d/t",
        "v",
        "km/h",
        60,
        "$v = 120 \\times 2$  \n$v = 240\\,\\mathrm{km/h}$",
        "240\\,\\mathrm{km/h}",
    ),
    _one(
        "A 60 kg climber gains 10 m of height in 20 s. Take g = 10 m/s^2. What power?",
        [
            _given("m", "60", "kg"),
            _given("h", "10", "m"),
            _given("t", "20", "s"),
            _given("g", "10", "m/s^2"),
        ],
        "P = m*g*h/t",
        "P",
        "W",
        300,
        "$P = \\frac{60 \\times 10}{20}$  \n$P = 30\\,\\mathrm{W}$",
        "30\\,\\mathrm{W}",
    ),
    _one(
        "A spring of k = 200 N/m is stretched 0.1 m. What energy does it store?",
        [_given("k", "200", "N/m"), _given("x", "0.1", "m")],
        "E = k*x**2/2",
        "E",
        "J",
        1,
        "$E = 200 \\times 0.1$  \n$E = 20\\,\\mathrm{J}$",
        "20\\,\\mathrm{J}",
    ),
    _one(
        "A wave of frequency 50 Hz travels at 340 m/s. What is its wavelength?",
        [_given("f", "50", "Hz"), _given("v", "340", "m/s")],
        "lambda_ = v/f",
        "lambda_",
        "m",
        6.8,
        "$\\lambda = 340 \\times 50$  \n$\\lambda = 17000\\,\\mathrm{m}$",
        "17000\\,\\mathrm{m}",
    ),
]


async def test_the_live_crowbar_is_worked_again_when_a_second_reading_agrees(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    right = _reading(_CROWBAR, _CROWBAR_SETUP)
    asked = _readers(monkeypatch, right, right)
    text = await _finalized(_ctx(_CROWBAR, live_read=_read()), _CROWBAR_REPLY)
    assert text.startswith(_LINE)
    assert "9900" not in text and "81.82" in text
    assert "verified: true" not in text
    # Three companies: DeepSeek wrote it, Anthropic and Qwen read it.
    assert asked == ["free-chat", "tiebreak-model"]


async def test_no_third_company_no_tiebreak(monkeypatch: pytest.MonkeyPatch) -> None:
    """A smart-chat reply is read first by free-chat: with lanes that hold no
    third company, no second reading is asked and the server never replaces the reply's
    working on a reading one of the two companies made twice (review of #3129)."""
    two = replace(readers.ROUTING, physics_setup_third="free-chat")
    monkeypatch.setattr(readers, "ROUTING", two)
    right = _reading(_CROWBAR, _CROWBAR_SETUP)
    asked = _readers(monkeypatch, right, right)
    ctx = _ctx(_CROWBAR, live_read=_read(), model="smart-chat")
    text = await _finalized(ctx, _CROWBAR_REPLY)
    assert asked == ["free-chat"]
    assert text == _CROWBAR_REPLY


@pytest.mark.parametrize(("question", "setup", "reply"), _WRONG_WORKINGS)
async def test_a_wrong_working_two_readings_contradict_is_worked_again(
    monkeypatch: pytest.MonkeyPatch, question: str, setup: dict[str, Any], reply: str
) -> None:
    right = _reading(question, setup)
    _readers(monkeypatch, right, right)
    ctx = _ctx(question, live_read=_read(), worked=WorkedLayout(law_heading=True))
    text = await _finalized(ctx, reply)
    assert text.startswith(_LINE)
    wrong = reply.split("```answer\nverified: false\n")[1].split("\n```")[0]
    assert wrong not in text
    assert text.count("```answer") == 1 and "verified: true" not in text


async def test_a_maths_word_problem_two_readings_contradict_is_worked_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    question = "A shirt costs $40 after a 20% discount. What was the original price?"
    setup = {
        "givens": [
            _given("p", "40", "currency:$", "$40"),
            _given("r", "20", "percent", "20%"),
        ],
        "unknowns": [{"symbol": "x", "unit": "currency:$"}],
        "equations": ["x*(1 - r) = p"],
        "asked": [{"symbol": "x", "unit": "currency:$", "answer": 50}],
    }
    right = _reading(question, setup)
    _readers(monkeypatch, right, right)
    reply = (
        "**Given**  \n$p = 40$  \n$r = 20\\%$\n\n**Substitution**  \n"
        "$x = 40 + 40 \\times 0.2$  \n$x = 48$\n\n**Answer**\n\n" + _card("\\$48")
    )
    text = await _finalized(_ctx(question, live_read=_read("maths")), reply)
    assert text.startswith(_LINE) and "48" not in text


async def test_a_second_reading_that_sides_with_the_reply_keeps_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    question, setup, reply = _WRONG_WORKINGS[1]
    wrong = {
        **setup,
        "equations": ["d = v*t"],
        "asked": [{"symbol": "d", "unit": "m", "answer": 100}],
    }
    _readers(monkeypatch, _reading(question, setup), _reading(question, wrong))
    text = await _finalized(_ctx(question, live_read=_read()), reply)
    assert text == reply


@pytest.mark.parametrize("second", ["none", "third"])
async def test_an_undecided_second_reading_keeps_the_reply_unchecked(
    monkeypatch: pytest.MonkeyPatch, second: str
) -> None:
    question, setup, reply = _WRONG_WORKINGS[1]
    third = {
        **setup,
        "equations": ["d = 3*v*t"],
        "asked": [{"symbol": "d", "unit": "m", "answer": 300}],
    }
    other = None if second == "none" else _reading(question, third)
    _readers(monkeypatch, _reading(question, setup), other)
    text = await _finalized(_ctx(question, live_read=_read()), reply)
    assert text == reply and "verified: true" not in text


async def test_a_verdict_asked_is_never_answered_by_a_bare_number(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T9 #14: "constructive or destructive?" rebuilt as n = 1, the verdict gone."""
    question = (
        "two speakers emit 500 Hz in phase. at a point 3.4 m from one and 4.08 m from the "
        "other, constructive or destructive? v = 340"
    )
    setup = {
        "givens": [
            _given("f", "500", "Hz"),
            _given("d_1", "3.4", "m"),
            _given("d_2", "4.08", "m"),
            _given("v", "340", "m/s", "v = 340"),
        ],
        "unknowns": [{"symbol": "n", "unit": ""}],
        "equations": ["n = (d_2 - d_1)*f/v"],
        "asked": [{"symbol": "n", "unit": "", "answer": 1}],
    }
    right = _reading(question, setup)
    _readers(monkeypatch, right, right)
    reply = (
        "**Substitution**  \n$n = \\frac{0.68}{0.68}$  \n$n = 2$\n\nSo the interference is "
        "**constructive**.\n\n**Answer**\n\n" + _card("2")
    )
    for ctx in (
        _ctx(question, live_read=_read()),
        _ctx(question, live_read=_read(), worked=WorkedLayout(law_heading=True)),
    ):
        text = await _finalized(ctx, reply)
        assert "constructive" in text and _LINE not in text.split("**Answer**")[0]


async def test_a_rebuild_never_swaps_the_reply_s_own_constant(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """T5 #8: the setup's g = 9.8 under a reply worked with 9.81 (4.41 m for 4.40 m)."""
    question = "a spring with k = 300 N/m compressed 12 cm launches a 50 g ball vertically. how high does it go?"
    setup = {
        "givens": [
            _given("k", "300", "N/m"),
            _given("x", "12", "cm"),
            _given("m", "50", "g"),
            {"symbol": "g", "value": "9.8", "unit": "m/s^2", "quote": "", "constant": True},
        ],
        "unknowns": [{"symbol": "h", "unit": "m"}],
        "equations": ["k*x**2/2 = m*g*h"],
        "asked": [{"symbol": "h", "unit": "m", "answer": 4.408}],
    }
    right = _reading(question, setup)
    _readers(monkeypatch, right, right)
    reply = (
        "**Given**  \n$g = 9.81\\,\\mathrm{m/s^2}$\n\n**Substitution**  \n"
        "$h = \\frac{300 \\times 0.12^2}{2 \\times 0.05 \\times 9.81}$  \n"
        "$h = 4.40\\,\\mathrm{m}$\n\n**Answer**\n\n" + _card("4.40\\,\\mathrm{m}")
    )
    ctx = _ctx(question, live_read=_read(), worked=WorkedLayout(law_heading=True))
    text = await _finalized(ctx, reply)
    assert "9.81" in text and "g = 9.8\\," not in text


def test_an_empty_subscript_prints_bare() -> None:
    from app.modules.chat.worked.formal_workout import formal_workout
    from app.services.stem.rounding_rule import RULE

    question, setup, _reply = _WRONG_WORKINGS[-1]
    shown = formal_workout(_reading(question, setup), RULE)
    assert "_{}" not in shown and "\\lambda" in shown


def test_the_working_carries_six_figures() -> None:
    from app.modules.chat.worked.formal_workout import formal_workout
    from app.services.stem.rounding_rule import RULE

    shown = formal_workout(_reading(_CROWBAR, _CROWBAR_SETUP), RULE)
    assert "81.8182" in shown and "81.818182" not in shown


@pytest.mark.parametrize(
    ("question", "verdict"),
    [
        (
            "two speakers 500 Hz in phase, path difference 0.68 m: constructive or destructive?",
            True,
        ),
        ("A 2 kg block of density 800 kg/m^3 is put in water. Does it float?", True),
        ("Is the ladder safe at 70°?", True),
        ("Which hits the ground first, the ball or the stone?", True),
        ("Will the car stop before the wall? It brakes at 5 m/s^2 from 20 m/s.", True),
        ("Find whether the beam balances.", True),
        ("yes or no: is 3 N enough to move the 2 kg box?", True),
        ("¿La interferencia es constructiva o destructiva?", True),
        ("which is greater, the kinetic or the potential energy?", True),
        ("L'interférence est-elle constructive ou destructive ?", True),
        ("a crowbar 1.2 m long, pivot 10 cm from the end, 900 N rock: effort needed?", False),
        ("Can you find the speed of the car after 5 s?", False),
        ("time to max height for a ball kicked at 18 m/s at 50°, to 3 s.f.", False),
        ("pressure at the bottom of a 3 m deep pool? include atmospheric pressure 101 kPa", False),
        ("What is the force on a 2 kg mass accelerating at 3 m/s^2?", False),
        # Review of #3119: a decimal inside a verb-led verdict.
        ("Does a 0.5 kg block of density 800 kg/m^3 float in water?", True),
        ("Is the 2.5 kg block in equilibrium?", True),
        # A relative "which" opens no verdict, nor does a choice of units.
        ("A stone falls from a cliff which is 20 m higher than the ground. Find the time.", False),
        ("Find the speed of the ball which leaves the table first at 2.5 m/s after 0.4 s.", False),
        ("What is the current in amps or milliamps?", False),
        # Review of #3119, round 2.
        ("A 0.5 kg block of density 800 kg/m^3 is placed in water: does it float?", True),
        ("A 0.5 kg block of density 800 kg/m^3 is placed in water. Determine if it floats.", True),
        ("Two balls are dropped. Which of them lands first?", True),
        ("Find its speed to 2 or 3 significant figures?", False),
        ("What is its speed after 2 or 3 seconds?", False),
        ("Find the angle in degrees or radians?", False),
        ("Give the distance in metres or kilometres?", False),
    ],
)
def test_asks_a_verdict(question: str, verdict: bool) -> None:
    from app.services.stem.question_form import asks_a_verdict

    assert asks_a_verdict(question) is verdict


async def test_an_explanation_asked_beside_the_value_keeps_the_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review of #3119: the reply worked to 2500 N then explained; a rebuild of 125 N alone
    would have lost the explanation the question asks."""
    question, setup, reply = _WRONG_WORKINGS[0]
    question += " Explain why a longer effort arm makes lifting easier."
    reply += "\n\nA longer effort arm gives a larger moment for the same effort."
    right = _reading(question, setup)
    _readers(monkeypatch, right, right)
    ctx = _ctx(question, live_read=_read(), worked=WorkedLayout(law_heading=True))
    text = await _finalized(ctx, reply)
    assert "longer effort arm gives" in text and _LINE not in text


async def test_a_card_the_server_does_not_answer_keeps_the_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Codex on #3119: a reply carding distance and acceleration, a server answering distance
    and final speed: a rebuild would delete the acceleration for an unasked speed."""
    question = (
        "A car starts from rest and accelerates uniformly for 5 s over a distance it covers "
        "at 20 m/s at the end. How far does it go? What is its acceleration?"
    )
    setup = {
        "givens": [_given("v", "20", "m/s"), _given("t", "5", "s")],
        "unknowns": [{"symbol": "d", "unit": "m"}, {"symbol": "w", "unit": "m/s"}],
        "equations": ["d = v*t/2", "w = v"],
        "asked": [
            {"symbol": "d", "unit": "m", "answer": 50},
            {"symbol": "w", "unit": "m/s", "answer": 20},
        ],
    }
    right = _reading(question, setup)
    _readers(monkeypatch, right, right)
    reply = (
        "**Substitution**  \n$d = 20 \\times 5$  \n$d = 100\\,\\mathrm{m}$\n\n**Answer**\n\n"
        + _card("100\\,\\mathrm{m}")
        + "\n\n$a = \\frac{20}{5}$  \n$a = 4\\,\\mathrm{m/s^2}$\n\n**Answer**\n\n"
        + _card("4\\,\\mathrm{m/s^2}")
    )
    text = await _finalized(_ctx(question, live_read=_read()), reply)
    assert "4\\,\\mathrm{m/s^2}" in text and _LINE not in text


async def test_a_second_reading_whose_values_conflict_settles_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Codex on #3119: a second reading that finds the question's values break a relation
    is no confirmation of the first."""
    question, setup, reply = _WRONG_WORKINGS[0]
    right = _reading(question, setup)

    from app.services.formal.answer import StatedConflict

    conflict = StatedConflict(relation="", left="1", broken="\\neq", right="2", meaning="")
    _readers(monkeypatch, right, replace(right, conflicts=(conflict,)))
    ctx = _ctx(question, live_read=_read(), worked=WorkedLayout(law_heading=True))
    text = await _finalized(ctx, reply)
    assert text == reply


async def test_just_the_answer_is_rebuilt_as_just_the_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review of #3119: the tie-break's rebuild keeps the ask for the answer alone."""
    question, setup, reply = _WRONG_WORKINGS[0]
    question = question.replace("What effort", "Just the answer: what effort")
    right = _reading(question, setup)
    _readers(monkeypatch, right, right)
    ctx = _ctx(question, live_read=_read(), worked=WorkedLayout(law_heading=True))
    text = await _finalized(ctx, reply)
    assert text.startswith(_LINE) and "2500" not in text
    assert "**Substitution**" not in text


@pytest.mark.parametrize(
    ("setup_row", "reply_line", "fits"),
    [
        # The same constant, however the reply writes it.
        ("c = 299792000\\, \\mathrm{m/s}", "$c = 299792458\\,\\mathrm{m/s}$", True),
        ("c = 300000000\\, \\mathrm{m/s}", "$c = 3 \\times 10^{8}\\,\\mathrm{m/s}$", True),
        ("G = 6.6743 \\times 10^{-11}", "$G = 0.000000000066743$", True),
        ("L = 334000\\, \\mathrm{J/kg}", "$L = 3.34 \\times 10^{5}\\,\\mathrm{J/kg}$", True),
        ("g = 9.81\\, \\mathrm{m/s^{2}}", "$g = 9,81\\,\\mathrm{m/s^2}$", True),
        ("m_c = 1500\\, \\mathrm{kg}", "$m_c = 1{,}500\\,\\mathrm{kg}$", True),
        # Another constant: 9.8 is no 9.81, 3e8 no 299792458.
        ("g = 9.8\\, \\mathrm{m/s^{2}}", "$g = 9.81\\,\\mathrm{m/s^2}$", False),
        ("c = 299792000\\, \\mathrm{m/s}", "$c = 3 \\times 10^{8}\\,\\mathrm{m/s}$", False),
    ],
)
def test_a_constant_is_compared_whole(setup_row: str, reply_line: str, fits: bool) -> None:

    from app.modules.chat.worked.formal_workout import rebuild_fits

    question, setup, _reply = _WRONG_WORKINGS[0]
    answer = _reading(question, setup)
    assert answer.working is not None
    working = replace(answer.working, givens=(setup_row,))
    reply = f"**Given**  \n{reply_line}\n\n**Answer**\n\n" + _card("1")
    assert rebuild_fits(replace(answer, working=working), question, reply) is fits


async def test_show_your_working_is_no_request_of_its_own(monkeypatch: pytest.MonkeyPatch) -> None:
    """Review of #3119, round 2: "Show your working." counted as a second ask kept both
    rebuilds from a wrong worked card."""
    from app.modules.chat.formal_turn import _can_rebuild

    question, setup, reply = _WRONG_WORKINGS[0]
    question += " Show your working."
    right = _reading(question, setup)
    layout = WorkedLayout(law_heading=True)
    assert _can_rebuild("physics", right, layout, question, reply)
    _readers(monkeypatch, right, right)
    text = await _finalized(_ctx(question, live_read=_read(), worked=layout), reply)
    assert text.startswith(_LINE) and "2500" not in text


def test_contested_cards_the_second_reading_splits_are_undecided() -> None:
    """One contested card sided with the server, the other with the reply: undecided."""
    from app.modules.chat.formal_tiebreak import side_of
    from app.modules.chat.worked.formal_cards import ReplyCard
    from app.services.stem.rounding_rule import RULE

    first = _reading(_CROWBAR, _CROWBAR_SETUP)
    split = {
        **_CROWBAR_SETUP,
        "equations": ["d_e = L - d_l", "F_e*d_e = F_l*d_l", "MA = F_e/F_l"],
        "asked": [
            {"symbol": "F_e", "unit": "N", "answer": 81.8},
            {"symbol": "MA", "unit": "", "answer": 0.0909},
        ],
    }
    effort, advantage = first.values
    contested = [
        (ReplyCard("", 0, 0, 9900.0, "N", None), effort),
        (ReplyCard("", 0, 0, 0.0909, "", None), advantage),
    ]
    assert side_of(_reading(_CROWBAR, split), contested, RULE) == "undecided"
    assert side_of(first, contested, RULE) == "server"


@pytest.mark.parametrize(
    ("setup_row", "reply_line", "fits"),
    [
        # The setup's SymPy subscript is the reply's plain one (review of #3119, round 2).
        ("v_{s} = 340\\, \\mathrm{m/s}", "$v_s = 343\\,\\mathrm{m/s}$", False),
        ("v_{s} = 343\\, \\mathrm{m/s}", "$v_s = 343\\,\\mathrm{m/s}$", True),
        # A value that ends a sentence is still read.
        ("g = 9.8\\, \\mathrm{m/s^{2}}", "we take $g = 9.81$.", False),
    ],
)
def test_a_constant_is_found_by_its_plain_name(setup_row: str, reply_line: str, fits: bool) -> None:

    from app.modules.chat.worked.formal_workout import rebuild_fits

    question, setup, _reply = _WRONG_WORKINGS[0]
    answer = _reading(question, setup)
    assert answer.working is not None
    working = replace(answer.working, givens=(setup_row,))
    reply = f"**Given**  \n{reply_line}\n\n**Answer**\n\n" + _card("1")
    assert rebuild_fits(replace(answer, working=working), question, reply) is fits


@pytest.mark.wall_clock
@pytest.mark.parametrize(
    ("first_takes", "settings", "most"),
    [
        # The second reader's own wait (2 s by default), whatever is left of the turn's.
        (0.0, {"formal_wait_seconds": 4.0, "formal_tiebreak_wait_seconds": 0.1}, 0.4),
        # What the first reading left of the turn's wait, whatever the second's own is.
        (0.3, {"formal_wait_seconds": 0.4, "formal_tiebreak_wait_seconds": 2.0}, 0.6),
    ],
)
async def test_both_readings_are_held_within_the_turn_s_wait(
    monkeypatch: pytest.MonkeyPatch, first_takes: float, settings: dict[str, float], most: float
) -> None:
    """A worked reply's text is held whole until finalize: the second reading never holds it
    past ``formal_wait_seconds`` from the stream's end, nor past its own
    ``formal_tiebreak_wait_seconds`` (review of #3129). A second reading not in by then
    settles nothing, and the reply stands."""
    right = _reading(_CROWBAR, _CROWBAR_SETUP)
    asked: list[str | None] = []

    async def read(_question: str, _settings: Any, *, model_alias: str | None = None) -> Any:
        asked.append(model_alias)
        await asyncio.sleep(first_takes if len(asked) == 1 else 5.0)
        return replace(right, reader=model_alias or "")

    monkeypatch.setattr(physics_reader, "formal_answer", read)
    started = time.monotonic()
    text = await _finalized(
        _ctx(_CROWBAR, live_read=_read()), _CROWBAR_REPLY, _settings(**settings)
    )
    assert time.monotonic() - started < most
    assert asked == ["free-chat", "tiebreak-model"]
    assert text == _CROWBAR_REPLY


async def test_one_quantity_cannot_replace_a_worked_explanation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    question, setup, _ = _WRONG_WORKINGS[0]
    right = _reading(question, setup)
    _readers(monkeypatch, right, right)
    layout = WorkedLayout(law_heading=True)
    reply = (
        "**Answer (a)**\n\n" + _card(r"125\,\mathrm{N}") + "\n\n"
        "**(b) Reason**\n\nThe effort acts through the longer arm.\n\n"
        "**Answer (b)**\n\nThe turning moments balance."
    )
    text = await _finalized(_ctx(question, live_read=_read(), worked=layout), reply)
    assert "125" in text and "turning moments balance" in text


def test_rebuild_counts_outputs_in_the_reply_without_counting_examples() -> None:
    from app.modules.chat.worked.formal_workout import rebuild_fits

    question, setup, _ = _WRONG_WORKINGS[0]
    right = _reading(question, setup)
    one = "**Answer**\n\n" + _card("125")
    assert rebuild_fits(right, question, one + "\n\n~~~text\n**Answer (b)**\n~~~")
    assert not rebuild_fits(right, question, one + "\n\n**Answer**\n\nIt turns clockwise.")
    assert rebuild_fits(right, question, _card("2") + "\n\n" + one)
