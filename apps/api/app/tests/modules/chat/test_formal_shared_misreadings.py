"""A misreading two models of different companies share never checks a card (review of
#3129). Each trap is a setup both models wrote alike: the right numbers in an equation that
solves another quantity than the one asked. The server solves it, so nothing but the setup
itself can show it (``formal.ordinals``, ``formal.doubts``). Every case runs the whole path:
the setup solved (``solve_formal``), read as the answer (``answer_of``), certified or not
(``formal_turn._certifies``) and held to the reply's card (``held_to_server``). The
look-alikes are right readings, which still check."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

import pytest

from app.modules.math import formal_read as math_reader
from app.modules.physics import formal_read as physics_reader
from app.services.formal.answer import answer_of
from app.services.formal.solve import solve_formal
from app.tests.modules.chat.test_formal_turn import _card, _ctx, _finalized, _read, _settings

_CHECKED = "verified: true"


def _given(symbol: str, value: str, unit: str, quote: str) -> dict[str, str]:
    return {"symbol": symbol, "value": value, "unit": unit, "quote": quote}


def _setup(
    givens: list[dict[str, str]], target: str, unit: str, answer: float, *equations: str
) -> dict[str, Any]:
    return {
        "givens": givens,
        "unknowns": [{"symbol": target, "unit": unit}],
        "equations": list(equations),
        "asked": [{"symbol": target, "unit": unit, "answer": answer}],
    }


async def _reply_checked(
    monkeypatch: pytest.MonkeyPatch,
    question: str,
    setup: dict[str, Any],
    card: str,
    subject: str = "physics",
    **settings: Any,
) -> bool:
    """The reply ``card`` to ``question`` (a Pro reply, smart-chat's) after finalize, the
    setup read by another company's model (free-chat): checked or not."""

    async def read(_question: str, _settings: Any, *, model_alias: str | None = None) -> Any:
        answer = answer_of(json.loads(solve_formal(json.dumps(setup), question)))
        return None if answer is None else replace(answer, reader=model_alias or "")

    monkeypatch.setattr(physics_reader, "formal_answer", read)
    monkeypatch.setattr(math_reader, "formal_answer", read)
    # A reply that writes the question's values down, as a worked one does ("u = 0").
    given = ", ".join(f"{g['symbol']} = {g['value']}" for g in setup["givens"])
    reply = f"{question}\n\nGiven: {given}\n\n**Answer**\n\n{_card(card)}"
    ctx = _ctx(question, live_read=_read(subject))
    return _CHECKED in await _finalized(ctx, reply, _settings(**settings))


def _nth_second(question: str, quote: str, n: int) -> tuple[str, dict[str, Any], str]:
    """From rest at 2 m/s², the distance "in the nth second" read as the first n seconds'."""
    setup = _setup(
        [
            _given("u", "0", "m/s", "from rest" if "rest" in question else "repos"),
            _given("a", "2", "m/s^2", "2 m/s^2"),
            _given("t", str(n), "s", quote),
        ],
        "s",
        "m",
        float(n * n),
        "s = u*t + a*t**2/2",
    )
    return question, setup, f"{n * n}\\ \\mathrm{{m}}"


_NTH = "A car starts from rest and accelerates at 2 m/s^2. How far does it travel in the {}?"
_TRAPS = [
    # Right: 5 m, 9 m and 19 m (from rest, s_n = a(2n - 1)/2); the shared misreading 9, 25, 100.
    _nth_second(_NTH.format("3rd second"), "3rd second", 3),
    _nth_second(_NTH.format("5th second"), "5th second", 5),
    _nth_second(_NTH.format("10th second"), "10th second", 10),
    _nth_second(
        "Une voiture part du repos et accélère à 2 m/s^2. Quelle distance parcourt-elle pendant"
        " la 3e seconde ?",
        "3e seconde",
        3,
    ),
    _nth_second(
        "Машина трогается из состояния покоя (from rest) с ускорением 2 m/s^2. Какой путь она"
        " проходит за 3-ю секунду?",
        "3-ю секунду",
        3,
    ),
    # A stone dropped from 45 m falls 25 m in its last second; "last second" read as 1 s
    # gives 5 m, and no number holds that 1.
    (
        "A stone is dropped from a 45 m cliff. How far does it fall in the last second? Take"
        " g = 10 m/s^2.",
        _setup(
            [
                _given("g", "10", "m/s^2", "g = 10 m/s^2"),
                _given("t", "1", "s", "the last second"),
            ],
            "s",
            "m",
            5.0,
            "s = g*t**2/2",
        ),
        "5\\ \\mathrm{m}",
    ),
    # A round trip's average speed is 13.33 km/h; read as the mean of its speeds, 15 (the
    # 10 km and the 10 km/h written alike: one of the two 10s is left out).
    (
        "A cyclist rides 10 km to town at 20 km/h and returns at 10 km/h. What is her average"
        " speed for the whole trip?",
        _setup(
            [
                _given("v1", "20", "km/h", "at 20 km/h"),
                _given("v2", "10", "km/h", "returns at 10 km/h"),
            ],
            "v",
            "km/h",
            15.0,
            "v = (v1 + v2)/2",
        ),
        "15\\ \\mathrm{km/h}",
    ),
    (
        "A cyclist rides 12 km to town at 20 km/h and returns at 10 km/h. What is her average"
        " speed for the whole trip?",
        _setup(
            [
                _given("v1", "20", "km/h", "at 20 km/h"),
                _given("v2", "10", "km/h", "returns at 10 km/h"),
            ],
            "v",
            "km/h",
            15.0,
            "v = (v1 + v2)/2",
        ),
        "15\\ \\mathrm{km/h}",
    ),
    # No distance at all: an average of rates by count is no average speed.
    (
        "Abebe walks to school at 6 km/h and walks back home at 4 km/h. What is his average speed?",
        _setup(
            [
                _given("v1", "6", "km/h", "at 6 km/h"),
                _given("v2", "4", "km/h", "back home at 4 km/h"),
            ],
            "v",
            "km/h",
            5.0,
            "v = (v1 + v2)/2",
        ),
        "5\\ \\mathrm{km/h}",
    ),
    # A weighted average read by count, a number written twice: 2.67, not 3. One of the two
    # 2s is left out, and only counting each place shows it.
    (
        "A student scores 2 on 2 quizzes and 4 on another. What is her mean score?",
        _setup(
            [_given("a", "2", "", "scores 2"), _given("b", "4", "", "4 on another")],
            "m",
            "",
            3.0,
            "m = (a + b)/2",
        ),
        "3",
    ),
    # A weighted average read by count: 84, not 85.
    (
        "A student scores 80 on 3 tests and 90 on 2 tests. What is her mean score?",
        _setup(
            [_given("a", "80", "", "scores 80"), _given("b", "90", "", "90 on 2 tests")],
            "m",
            "",
            85.0,
            "m = (a + b)/2",
        ),
        "85",
    ),
]


@pytest.mark.parametrize(("question", "setup", "card"), _TRAPS)
async def test_a_shared_misreading_never_checks_a_card(
    monkeypatch: pytest.MonkeyPatch, question: str, setup: dict[str, Any], card: str
) -> None:
    subject = "maths" if "score" in question else "physics"
    assert not await _reply_checked(monkeypatch, question, setup, card, subject)


@pytest.mark.xfail(
    strict=True,
    reason="open: the setup uses every number in an equation of another interval; nothing in it"
    " shows that the question asks the last second, not the whole fall (review of #3129)",
)
async def test_the_last_second_of_a_timed_fall_is_still_checked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    question = (
        "A stone falls freely for 4 s. How far does it fall in the last second? g = 10 m/s^2."
    )
    setup = _setup(
        [_given("t", "4", "s", "for 4 s"), _given("g", "10", "m/s^2", "g = 10 m/s^2")],
        "h",
        "m",
        80.0,
        "h = g*t**2/2",
    )
    assert not await _reply_checked(monkeypatch, question, setup, "80\\ \\mathrm{m}")


_LOOK_ALIKES = [
    # The first three seconds, asked as such: 9 m.
    (
        "A car starts from rest and accelerates at 2 m/s^2 for 3 s. How far does it travel?",
        _setup(
            [
                _given("u", "0", "m/s", "from rest"),
                _given("a", "2", "m/s^2", "2 m/s^2"),
                _given("t", "3", "s", "for 3 s"),
            ],
            "s",
            "m",
            9.0,
            "s = u*t + a*t**2/2",
        ),
        "9\\ \\mathrm{m}",
        "physics",
    ),
    # The round trip read right: the total distance over the total time.
    (
        "A cyclist rides 10 km to town at 20 km/h and returns at 10 km/h. What is her average"
        " speed for the whole trip?",
        _setup(
            [
                _given("d", "10", "km", "rides 10 km"),
                _given("v1", "20", "km/h", "at 20 km/h"),
                _given("v2", "10", "km/h", "returns at 10 km/h"),
            ],
            "v",
            "km/h",
            13.33,
            "v = 2*d/(d/v1 + d/v2)",
        ),
        "13.33\\ \\mathrm{km/h}",
        "physics",
    ),
    # Uniform acceleration's mean speed times the time: a distance, no rate averaged.
    (
        "A car speeds up from 10 m/s to 30 m/s in 4 s. How far does it go?",
        _setup(
            [
                _given("u", "10", "m/s", "10 m/s"),
                _given("v", "30", "m/s", "30 m/s"),
                _given("t", "4", "s", "4 s"),
            ],
            "d",
            "m",
            80.0,
            "d = (u + v)/2*t",
        ),
        "80\\ \\mathrm{m}",
        "physics",
    ),
    # The mean of two scores is a mean of plain amounts.
    (
        "A student scores 80 and 90 on two tests. What is her mean score?",
        _setup(
            [_given("a", "80", "", "scores 80"), _given("b", "90", "", "90 on two tests")],
            "m",
            "",
            85.0,
            "m = (a + b)/2",
        ),
        "85",
        "maths",
    ),
    # A number written twice for two quantities, each read: 10 km at 10 km/h.
    (
        "A runner covers 10 km at 10 km/h. How long does she take?",
        _setup(
            [_given("d", "10", "km", "10 km"), _given("v", "10", "km/h", "at 10 km/h")],
            "t",
            "h",
            1.0,
            "t = d/v",
        ),
        "1\\ \\mathrm{h}",
        "physics",
    ),
]


@pytest.mark.parametrize(("question", "setup", "card", "subject"), _LOOK_ALIKES)
async def test_a_right_reading_still_checks_its_card(
    monkeypatch: pytest.MonkeyPatch, question: str, setup: dict[str, Any], card: str, subject: str
) -> None:
    assert await _reply_checked(monkeypatch, question, setup, card, subject)


async def test_the_check_can_be_turned_off(monkeypatch: pytest.MonkeyPatch) -> None:
    question, setup, card, subject = _LOOK_ALIKES[0]
    assert not await _reply_checked(
        monkeypatch, question, setup, card, subject, formal_two_reader_check_enabled=False
    )
