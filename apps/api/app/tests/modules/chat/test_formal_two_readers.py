"""A card is checked when two models of different companies read the question alike (owner's
rule, 2026-12-18): the setup is written by a model of another company than the reply's, the
server solves it (its reader's own guessed numbers aside), has no doubt of the reading (no
number left out, no percentage change as a bare equation, no broken relation), and the card
states the server's value to its own places. A checked card is never replaced"""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any

import pytest

from app.models import model_catalog
from app.models.routing_lanes import ROUTING, lane_aliases
from app.modules.physics import formal_read
from app.services.formal.answer import FormalAnswer, answer_of
from app.services.formal.left_out import numbers_left_out
from app.services.formal.readers import first_reader, tiebreak_reader
from app.services.formal.solve import solve_formal
from app.tests.modules.chat.test_formal_turn import (
    _RANGE,
    _answer,
    _card,
    _ctx,
    _finalized,
    _read,
    _settings,
    _value,
)

_REPLY = "Kicked at 18 m/s at 35°:\n\n**Answer**\n\n"


def _reads_as(monkeypatch: pytest.MonkeyPatch, answer: FormalAnswer) -> list[str | None]:
    """The server's answer, named as read by the model the turn asks for; those models."""
    readers: list[str | None] = []

    async def worked(question: str, settings: Any, *, model_alias: str | None = None) -> Any:
        readers.append(model_alias)
        solved = answer.solved or answer.values
        return replace(answer, reader=model_alias or "", solved=solved)

    monkeypatch.setattr(formal_read, "formal_answer", worked)
    return readers


@pytest.mark.parametrize(
    ("reply", "reader"),
    [
        ("smart-chat", "free-chat"),  # the setup lane's company wrote the reply
        ("everyday-chat", "free-chat"),
        ("free-chat", "smart-chat"),
        ("tiebreak-model", "smart-chat"),
        (None, "smart-chat"),
        ("no-such-model", "smart-chat"),
    ],
)
def test_the_reader_is_of_another_company_than_the_reply(reply: str | None, reader: str) -> None:
    assert first_reader(reply) == reader


@pytest.mark.parametrize(
    ("reply", "first", "second"),
    [
        # DeepSeek's reply, read first by Claude Haiku: the third company's reader.
        ("everyday-chat", "free-chat", "tiebreak-model"),
        ("smart-chat", "free-chat", "tiebreak-model"),
        ("free-chat", "smart-chat", "tiebreak-model"),
        ("tiebreak-model", "smart-chat", "free-chat"),
        (None, "smart-chat", None),  # an unknown reply's company is no other company
        ("everyday-chat", "image-gen-model", None),  # a reader with no company is none
    ],
)
def test_the_tiebreak_reader_is_of_a_third_company(
    reply: str | None, first: str, second: str | None
) -> None:
    assert tiebreak_reader(reply, first) == second


def test_every_model_lane_that_reads_or_replies_names_its_company() -> None:
    """A company is what makes two readings independent: every alias the lanes name for
    text has one, so none counts as another company's by having none (review of #3129)."""
    text_lanes = {
        alias
        for _where, alias in lane_aliases(ROUTING)
        if model_catalog.get(alias).context_tokens > 0
    }
    assert {"smart-chat", "free-chat", "everyday-chat", "tiebreak-model"} <= text_lanes
    assert all(model_catalog.company(alias) for alias in text_lanes)
    assert model_catalog.company("image-gen-model") is None  # served only by the router


async def test_two_companies_agreeing_check_the_card(monkeypatch: pytest.MonkeyPatch) -> None:
    readers = _reads_as(monkeypatch, _RANGE)
    reply = _REPLY + _card("31.07\\ \\mathrm{m}")
    text = await _finalized(_ctx(live_read=_read()), reply)
    assert readers == ["free-chat"]
    assert text == _REPLY + "```answer\nverified: true\n31.07\\ \\mathrm{m}\n```"


async def test_a_worked_card_two_companies_agree_on_is_checked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _reads_as(monkeypatch, _RANGE)
    reply = "$R = \\frac{18^2 \\sin(2 \\times 35°)}{9.81} = 31.07$\n\n**Answer**\n\n" + _card(
        "31.07\\ \\mathrm{m}"
    )
    text = await _finalized(_ctx(live_read=_read()), reply)
    assert text.endswith("```answer\nverified: true\n31.07\\ \\mathrm{m}\n```")


async def test_one_company_reading_twice_checks_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    async def same(question: str, settings: Any, *, model_alias: str | None = None) -> Any:
        return replace(_RANGE, reader="smart-chat", solved=_RANGE.values)

    monkeypatch.setattr(formal_read, "formal_answer", same)
    reply = _REPLY + _card("31.07\\ \\mathrm{m}")
    assert await _finalized(_ctx(live_read=_read()), reply) == reply


@pytest.mark.parametrize(
    "answer",
    [
        replace(_RANGE, doubts=("left out 4",)),
        replace(_RANGE, doubts=("a percentage in an equation",)),
        replace(_RANGE, doubts=("a broken check",)),
    ],
    ids=["left-out", "percentage", "broken-check"],
)
async def test_a_doubted_reading_checks_nothing(
    monkeypatch: pytest.MonkeyPatch, answer: FormalAnswer
) -> None:
    _reads_as(monkeypatch, answer)
    reply = _REPLY + _card("31.07\\ \\mathrm{m}")
    assert await _finalized(_ctx(live_read=_read()), reply) == reply


async def test_a_reader_s_own_wrong_guess_does_not_cost_the_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Two readers wrote a ramp's right equations and guessed 7.07 and 6.15 m/s for 6.32 and
    5 (2026-12-18): their equations are the reading, their guesses mental arithmetic. The
    value is never used to replace a card, only to check one that states it."""
    guessed = replace(_value(31.07, "m", uses=(18.0, 35.0)), agrees=False)
    _reads_as(monkeypatch, FormalAnswer(solved=(guessed,)))
    reply = _REPLY + _card("31.07\\ \\mathrm{m}")
    text = await _finalized(_ctx(live_read=_read()), reply)
    assert text.endswith("```answer\nverified: true\n31.07\\ \\mathrm{m}\n```")
    wrong = _REPLY + _card("32.4\\ \\mathrm{m}")
    assert await _finalized(_ctx(live_read=_read()), wrong) == wrong


async def test_a_replaced_card_is_never_checked(monkeypatch: pytest.MonkeyPatch) -> None:
    """The reply's card disagrees: the server's value replaces it, unchecked, as the two
    readings do not agree."""
    _reads_as(monkeypatch, _RANGE)
    text = await _finalized(_ctx(live_read=_read()), _REPLY + _card("32.4\\ \\mathrm{m}"))
    assert _card("31.07\\ \\mathrm{m}") in text and "verified: true" not in text


async def test_a_card_inside_a_constant_s_range_is_not_checked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """36.10 m/s stands within g's range of the server's 36.06 (a book's g is an assumption),
    but it is no exact statement of it: no check (live, 2026-12-18)."""
    _reads_as(monkeypatch, _answer(_value(36.0555, "m/s", band=(35.9, 36.2), uses=(18.0, 35.0))))
    reply = _REPLY + _card("36.10\\ \\mathrm{m/s}")
    assert await _finalized(_ctx(live_read=_read()), reply) == reply


async def test_a_card_rounded_past_the_server_s_value_stays_unchecked(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One place is no statement of 31.07 to its own places: the card stands, unchecked."""
    _reads_as(monkeypatch, _RANGE)
    reply = _REPLY + _card("31.1\\ \\mathrm{m}")
    assert await _finalized(_ctx(live_read=_read()), reply) == reply


@pytest.mark.parametrize(
    ("question", "used", "left"),
    [
        ("A stone falls from 45 m. g = 10 m/s^2. Find the time to 2 decimal places.", [45, 10], ()),
        ("Q2. 5.0 g of H2O warms by 10 °C. Round to 3 s.f.", [5.0, 10], ()),
        # A setup that takes sin 37° itself leaves the question's 0.6 and 0.8 out.
        (
            "A block on a 37° slope (sin 37° = 0.6, cos 37° = 0.8) slides 5 m.",
            [37, 5],
            ("0.6", "0.8"),
        ),
        ("A block on a 37° slope (sin 37° = 0.6, cos 37° = 0.8) slides 5 m.", [0.6, 0.8, 5], ()),
        ("A ramp at 37 degrees; take sin θ as 0.60. It slides 5 m.", [0.6, 5], ()),
        ("Un bloque en un plano de 37 grados (sen 37° = 0,6) recorre 5 m.", [0.6, 5], ()),
        # Only an angle in degrees with its ratio stated is excused: a 60 s wait is no
        # angle for cos 60° = 0.5 s, nor a 30° slope for a 0.5 the question never writes.
        (
            "A car travels 30 m in 0.5 s, then waits for 60 s. Find its average speed.",
            [30, 0.5],
            ("60",),
        ),
        ("A car travels 30 m in 0.5 s, then turns 60°. Find its speed.", [30, 0.5], ("60",)),
        ("A block on a 30° slope slides 0.5 m.", [0.5, 0.5], ("30",)),
        # A temperature is no angle, however it is written: only the 60° slope is excused.
        ("Water at 60 °C runs down a 60° slope (cos 60° = 0.5) for 3 m.", [0.5, 3], ("60",)),
        (
            "Water at 60 degrees Celsius runs down a 60° slope (cos 60° = 0.5) for 3 m.",
            [0.5, 3],
            ("60",),
        ),
        ("A car moving east at 4 m/s, west positive.", [-4], ()),
        ("A jacket costs $80, then $40 more is paid.", [80], ("40",)),
        ("The rope pulls with 20 N for 3 s on a 2 kg box.", [20, 2], ("3",)),
        # Each value reads one place: a 10 written twice and used once left one out.
        ("Rides 10 km at 20 km/h and returns at 10 km/h.", [20, 10], ("10",)),
        ("Rides 10 km at 20 km/h and returns at 10 km/h.", [10, 20, 10], ()),
        ("Two 10 Ω resistors in series with 10 V.", [10, 10, 10], ()),
    ],
)
def test_the_numbers_a_reading_left_out(question: str, used: list[float], left: tuple) -> None:
    assert numbers_left_out(question, used) == left


def test_a_setup_that_drops_a_number_is_doubted() -> None:
    question = "A 2 kg box is pushed with 10 N for 3 s from rest. What is its acceleration?"
    setup = {
        "givens": [
            {"symbol": "m", "value": "2", "unit": "kg", "quote": "2 kg"},
            {"symbol": "F", "value": "10", "unit": "N", "quote": "10 N"},
            {"symbol": "t", "value": "3", "unit": "s", "quote": "3 s"},
        ],
        "unknowns": [{"symbol": "a", "unit": "m/s^2"}],
        "equations": ["a = F/m"],
        "asked": [{"symbol": "a", "unit": "m/s^2", "answer": 5}],
    }
    answer = answer_of(json.loads(solve_formal(json.dumps(setup), question)))
    assert answer is not None and answer.doubts == ("left out 3",)


def test_a_wait_left_out_is_doubted_whatever_its_cosine() -> None:
    """The 60 s wait is a value, not an angle whose cosine is the 0.5 s: a reading that drops
    it worked another question (60 m/s for about 0.496 m/s) and checks nothing (review of
    #3129)."""
    question = (
        "A car travels 30 m in 0.5 s, then waits for 60 s. "
        "Find its average speed over the entire trip."
    )
    setup = {
        "givens": [
            {"symbol": "d", "value": "30", "unit": "m", "quote": "30 m"},
            {"symbol": "t", "value": "0.5", "unit": "s", "quote": "0.5 s"},
        ],
        "unknowns": [{"symbol": "v", "unit": "m/s"}],
        "equations": ["v = d/t"],
        "asked": [{"symbol": "v", "unit": "m/s", "answer": 60}],
    }
    answer = answer_of(json.loads(solve_formal(json.dumps(setup), question)))
    assert answer is not None and answer.doubts == ("left out 60",)


def test_a_percentage_change_as_an_equation_is_doubted() -> None:
    """Two models read a price before a 20% discount as 80 * 1.2 alike (the owner's
    ``test_matching_model_equations_cannot_verify_a_wrong_answer``)."""
    from app.tests.services.test_formal_relations import DISCOUNT_QUESTION, discount_problem

    problem = discount_problem()
    problem.relations = []
    problem.equations = ["original = sale * (1 + rate)"]
    answer = answer_of(json.loads(solve_formal(problem.model_dump_json(), DISCOUNT_QUESTION)))
    assert answer is not None and answer.doubts == ("a percentage in an equation",)


def test_a_setup_that_uses_every_number_has_no_doubt() -> None:
    question = "A car speeds up from 10 m/s to 30 m/s in 4 s. How far does it go?"
    setup = {
        "givens": [
            {"symbol": "u", "value": "10", "unit": "m/s", "quote": "10 m/s"},
            {"symbol": "v", "value": "30", "unit": "m/s", "quote": "30 m/s"},
            {"symbol": "t", "value": "4", "unit": "s", "quote": "4 s"},
        ],
        "unknowns": [{"symbol": "d", "unit": "m"}],
        "equations": ["d = (u + v)/2*t"],
        "asked": [{"symbol": "d", "unit": "m", "answer": 80}],
    }
    answer = answer_of(json.loads(solve_formal(json.dumps(setup), question)))
    assert answer is not None and answer.doubts == ()


async def test_a_reading_of_another_kind_than_asked_checks_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The question asks a speed and the reading solved only a length, its own guess at it
    off: no value to replace a card with, and none of the asked kind to check one by. The
    asked-kind filter holds for the values it may check by too (review of #3129)."""
    from app.services.formal.problem import FormalProblem
    from app.services.formal.reader import FormalReading

    question = "A ball is thrown straight up at 20 m/s. How fast is it moving after 1 s? g = 10."
    setup = {
        "givens": [
            {"symbol": "u", "value": "20", "unit": "m/s", "quote": "20 m/s"},
            {"symbol": "t", "value": "1", "unit": "s", "quote": "after 1 s"},
            {"symbol": "g", "value": "10", "unit": "m/s^2", "quote": "g = 10"},
        ],
        "unknowns": [{"symbol": "h", "unit": "m"}],
        "equations": ["h = u*t - g*t**2/2"],
        "asked": [{"symbol": "h", "unit": "m", "answer": 20}],
    }
    result = json.loads(solve_formal(json.dumps(setup), question))

    async def reading(*_args: Any, **_kwargs: Any) -> FormalReading:
        return FormalReading(FormalProblem.model_validate(setup), result)

    monkeypatch.setattr(formal_read, "formal_reading", reading)
    assert answer_of(result) is not None and not answer_of(result).values  # type: ignore[union-attr]
    assert await formal_read.formal_answer(question, _settings()) is None


@pytest.mark.parametrize("status", [429, 503])
async def test_only_the_chosen_reader_writes_the_setup(
    monkeypatch: pytest.MonkeyPatch, status: int
) -> None:
    """A reading is named by the model the turn chose, so no backup stands in for it: a
    rate-limited or failing free-chat reader read through the fallback lane would be a
    reading of another company, maybe the reply's own, named free-chat's (review of #3129)."""
    from unittest.mock import AsyncMock, MagicMock

    from app.gateways import structured_completion
    from app.services import quota
    from app.services.formal.problem import FormalProblem

    class Refused(Exception):
        status_code = status

    asked: list[str] = []

    async def once(*, model_alias: str, **_kwargs: Any) -> FormalProblem:
        asked.append(model_alias)
        if model_alias == "free-chat":
            raise Refused("refused")
        return FormalProblem.model_construct()

    monkeypatch.setattr(structured_completion, "_complete_structured_once", once)
    monkeypatch.setattr("app.core.redis.get_redis_client", MagicMock())
    monkeypatch.setattr(quota, "global_spend_exceeded", AsyncMock(return_value=False))
    settings = _settings(openrouter_api_key="sk-test", formal_read_timeout_seconds=10.0)
    assert structured_completion.fallback_alias(settings, "free-chat") is not None
    read = await formal_read.read_physics_setup(settings, "A 2 kg box…", model_alias="free-chat")
    assert read is None and asked == ["free-chat"]


@pytest.mark.parametrize(
    ("unit", "server", "shown", "checked"),
    [
        ("%", 84.0, "84.00\\%\\ (0.848)", False),  # the bracket says 84.8 %
        ("%", 84.0, "84.00\\% (0.848)", False),
        ("%", 84.0, "84.00\\% (0.840)", True),
        ("%", 84.0, "84.00\\% (84.00 percent)", True),
        ("J", 1500.0, "1.50\\ \\mathrm{kJ}\\ (1510\\ \\mathrm{J})", False),
        ("J", 1500.0, "1.50\\ \\mathrm{kJ}\\ (1500\\ \\mathrm{J})", True),
    ],
)
async def test_every_form_a_card_writes_is_held_to_the_server(
    monkeypatch: pytest.MonkeyPatch, unit: str, server: float, shown: str, checked: bool
) -> None:
    """A card is checked only when each form it writes states the server's value to its own
    places: a bracket within a percent of the value is still a second value (review of
    #3129)."""
    _reads_as(monkeypatch, _answer(_value(server, unit)))
    reply = "Efficiency of the pump:\n\n**Answer**\n\n" + _card(shown)
    text = await _finalized(_ctx(live_read=_read()), reply)
    assert ("verified: true" in text) is checked
    assert shown in text  # neither form is changed
