"""A physics reply's cards are held to the server's answer from the model's own setup.

Measured (docs/FORMAL_READER.md, 2026-11-16): in 36 disagreements between the server's
answer and the reply model's, the server was right every time. So a card that states
another value gets the server's, unless the reply's own arithmetic works it out (the owner's
rule: the server never stamps its value over a worked answer); one that states the same value in any unit of its kind,
for any standard value of a constant (g as 10), stands; no card is ever added; and a
question whose values cannot all hold opens with a line saying so (G8 round, 2026-11-18).
"""

from __future__ import annotations

import asyncio
import json
import re
from dataclasses import replace
from typing import Any
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.models.orm import User
from app.modules.chat import formal_turn
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.finalize.finalize_passes import FinalizeState
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.chat.turn_prep import StreamContext
from app.modules.chat.worked.worked_render import WorkedLayout
from app.modules.physics import formal_read
from app.services.formal.answer import (
    FormalAnswer,
    FormalValue,
    FormalWorking,
    StatedConflict,
    answer_of,
)
from app.services.formal.solve import solve_formal
from app.services.solving import VerifiedPhysicsBlock
from app.tests.modules.chat.chat_test_support import turn_deps

_QUESTION = "A ball is kicked at 18 m/s at 35° above the ground. How far does it land?"


def _value(
    value: float,
    unit: str,
    part: str = "",
    band: tuple[float, float] | None = None,
    uses: tuple[float, ...] = (),
) -> FormalValue:
    low, high = band or (value, value)
    return FormalValue(part, "x", value, unit, low, high, uses, agrees=True)


def _answer(*values: FormalValue, conflicts: tuple[StatedConflict, ...] = ()) -> FormalAnswer:
    return FormalAnswer(values=values, conflicts=conflicts)


_RANGE = _answer(_value(31.07, "m", uses=(18.0, 35.0)))


def _card(value: str) -> str:
    return f"```answer\nverified: false\n{value}\n```"


def _settings(**overrides: Any) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[call-arg]


def _ctx(line: str = _QUESTION, locale: str = "en", **fields: Any) -> StreamContext:
    user = User(id=uuid4(), name="Bini", plan="pro", emoji_use="some", locale=locale)
    ctx = StreamContext(
        user_id=user.id,
        chat_id=uuid4(),
        model="smart-chat",
        prompt_messages=[{"role": "user", "content": line}],
        run_title=False,
        user_message_content=line,
        reserved_tokens=0,
        max_output_tokens=0,
        user_timezone="UTC",
        user=user,
    )
    for name, value in fields.items():
        setattr(ctx, name, value)
    return ctx


def _state(ctx: StreamContext, text: str, settings: Settings | None = None) -> FinalizeState:
    return FinalizeState(
        deps=turn_deps(),
        settings=settings or _settings(),
        ctx=ctx,
        raw=text,
        text=text,
        usage={},
        outcome=TurnOutcome(),
        was_cancelled=False,
        should_cancel=None,
    )


def _read(subject: Any = "physics") -> asyncio.Future[TurnDecision | None]:
    read: asyncio.Future[TurnDecision | None] = asyncio.get_event_loop().create_future()
    read.set_result(TurnDecision(live=False, think=False, subject=subject))
    return read


@pytest.fixture
def answer(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The server's answer, stood in for; the questions it was asked."""
    asked: list[str] = []

    async def worked(question: str, settings: Settings, **_kw: object) -> FormalAnswer | None:
        asked.append(question)
        return _RANGE

    monkeypatch.setattr(formal_read, "formal_answer", worked)
    return asked


async def _finalized(ctx: StreamContext, reply: str, settings: Settings | None = None) -> str:
    ctx.formal = formal_turn.start_formal(settings or _settings(), ctx)
    ctx.lane_chosen.set()  # as the turn's read does before the reply streams
    return await formal_turn.attach_formal(_state(ctx, reply, settings))


async def test_a_card_that_states_another_value_gets_the_server_s(answer: list[str]) -> None:
    reply = "Kicked at 18 m/s at 35°, $R = 32.4\\ \\text{m}$.\n\n**Answer**\n\n" + _card(
        "32.4\\ \\mathrm{m}"
    )
    text = await _finalized(_ctx(live_read=_read()), reply)
    after = text.split("**Answer**")[1]
    assert "32.4" not in after and after.count("```answer") == 1
    assert (
        "Worked out again from the values in the question:\n\n" + _card("31.07\\ \\mathrm{m}")
        in text
    )
    assert answer == [_QUESTION]


@pytest.mark.parametrize(
    ("server", "card"),
    [
        (_value(31.07, "m", uses=(18.0, 35.0)), "31.1\\,\\mathrm{m}"),
        (_value(0.01, "m^2", uses=(18.0,)), "100\\ \\mathrm{cm}^{2}"),
        (_value(50.0, "ohm", uses=(18.0,)), "50\\,\\mathrm{Ω}"),
        (_value(0.9, "", uses=(18.0,)), "90\\,\\%"),
        (_value(90.0, "%", uses=(18.0,)), "0.9"),
        (_value(-7500.0, "N", uses=(18.0,)), "7500\\,\\mathrm{N}"),
        (_value(2.0, "delta_degC", uses=(18.0,)), "2\\,\\mathrm{K}"),
    ],
    ids=["rounded", "another-unit", "ohms", "percent", "fraction", "size", "kelvin-change"],
)
async def test_a_card_that_states_the_server_s_value_stands(
    monkeypatch: pytest.MonkeyPatch, server: FormalValue, card: str
) -> None:
    """Card to card in any unit of the kind: 100 cm² is 0.01 m², 50 Ω a resistance, 90% the
    fraction 0.9, a braking force's size its value (the sign is the reply's convention).
    Nothing is added: 50 Ω carded twice, "Worked out from …: 50 Ω" (G8 t25, t40)."""
    _answered(monkeypatch, _answer(server))
    reply = f"With 18 m/s:\n\n**Answer**\n\n{_card(card)}\n\nA closing line."
    assert await _finalized(_ctx(live_read=_read()), reply) == reply


@pytest.mark.parametrize(
    ("server", "working", "card"),
    [
        # G8 t18: the book's g = 10 gives 250 Pa; the server's 9.81 gives 245.
        (
            _value(245.25, "Pa", band=(237.9, 252.6), uses=(1.0, 2.0, 50.0)),
            "$g = 10$, $W = 50 \\times 10 = 500$, $A = 2 \\times 1 = 2$",
            "250\\,\\mathrm{Pa}",
        ),
        # G8 t24: 2560 Pa at 32 cm is 800 kg/m³ at g = 10.
        (
            _value(815.5, "kg/m^3", band=(791.7, 840.7), uses=(32.0, 2560.0)),
            "$\\rho = \\frac{2560}{10 \\times 0.32}$, 32 cm",
            "800\\,\\mathrm{kg/m^3}",
        ),
    ],
    ids=["t18-pressure", "t24-density"],
)
async def test_a_card_that_differs_only_by_the_book_s_g_stands(
    monkeypatch: pytest.MonkeyPatch, server: FormalValue, working: str, card: str
) -> None:
    _answered(monkeypatch, _answer(server))
    reply = f"{working}\n\n**Answer**\n\n{_card(card)}"
    assert await _finalized(_ctx(live_read=_read()), reply) == reply


async def test_a_reply_read_another_way_is_not_held_to_the_server_s_reading(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The server's value is worked from 2 V ("2 dry cells" read as 2 V); the reply never
    writes 2 and took two 1.5 V cells: a reading, not a slip, so its card stands."""
    _answered(monkeypatch, _answer(_value(4.0, "ohm", uses=(2.0, 0.5))))
    reply = "$V = 3$, $I = 0.5$, $R = 3/0.5$\n\n**Answer**\n\n" + _card("6\\,\\Omega")
    assert await _finalized(_ctx(live_read=_read()), reply) == reply


async def test_a_reply_with_no_card_gets_none_added(answer: list[str]) -> None:
    reply = "Kicked at 18 m/s at 35°, it lands about 32.4 m away."
    assert await _finalized(_ctx(live_read=_read()), reply) == reply


def _parts_reply(first: str, second: str) -> str:
    return (
        "Two resistors of 40 Ω at 120 V.\n\n**(a) Total resistance**\n\n$R = 40 + 40$\n\n"
        f"**Answer (a)**\n\n{_card(first)}\n\n---\n\n**(b) Current**\n\n$I = 120/80$\n\n"
        f"**Answer (b)**\n\n{_card(second)}\n"
    )


async def test_each_part_s_card_is_held_to_its_own_part(monkeypatch: pytest.MonkeyPatch) -> None:
    _answered(
        monkeypatch,
        _answer(_value(80.0, "ohm", "a", uses=(40.0,)), _value(1.5, "A", "b", uses=(40.0, 120.0))),
    )
    text = await _finalized(
        _ctx(live_read=_read()), _parts_reply("80\\,\\Omega", "2\\,\\mathrm{A}")
    )
    assert _card("80\\,\\Omega") in text
    assert _card("1.50\\ \\mathrm{A}") in text and "2\\,\\mathrm{A}" not in text
    assert text.count("Worked out again") == 1 and text.count("```answer") == 2


_LEVER = _answer(
    _value(2400.0, "N*m", "a", uses=(1200.0, 2.0)),
    conflicts=(
        StatedConflict(
            "a balanced lever has equal moments on each side",
            "2400\\ \\mathrm{N\\cdot m}",
            "\\neq",
            "240\\ \\mathrm{N\\cdot m}",
        ),
        StatedConflict("a machine's MA can't be more than its VR", "15", ">", "1.5"),
    ),
)


async def test_a_question_whose_values_cannot_all_hold_says_so_first(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Live, 2026-11-18: "a lever balances 1200 N by 80 N, 2 m from the load and 3 m from
    the effort" was worked part by part and never called broken. Its cards stay: each is
    what the numbers as written give."""
    _answered(monkeypatch, _LEVER)
    reply = _parts_reply("2000\\,\\mathrm{N\\cdot m}", "240\\,\\mathrm{N\\cdot m}")
    text = await _finalized(_ctx(live_read=_read()), reply)
    assert text.startswith(
        "These values can't all be right: a balanced lever has equal moments on each side, "
        "but here $2400\\ \\mathrm{N\\cdot m} \\neq 240\\ \\mathrm{N\\cdot m}$.\n\n"
        "These values can't all be right: a machine's MA can't be more than its VR, but here "
        "$15 > 1.5$.\n\n"
    )
    assert text.endswith(reply) and "Worked out again" not in text


async def test_the_conflict_line_is_in_the_reply_s_language(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _answered(monkeypatch, _LEVER)
    line = "Рычаг уравновешивает груз 1200 Н силой 80 Н. Найдите моменты сил."
    text = await _finalized(_ctx(line, locale="ru", live_read=_read()), "**Ответ**")
    assert text.startswith("Эти значения не могут быть верны одновременно: ")


def _answered(monkeypatch: pytest.MonkeyPatch, answer: FormalAnswer) -> None:
    async def worked(question: str, settings: Settings, **_kw: object) -> FormalAnswer:
        return answer

    monkeypatch.setattr(formal_read, "formal_answer", worked)


@pytest.mark.parametrize(
    "incorrect",
    [
        "$K = 148$\n\n" + _card("148\\,\\mathrm{J}"),
        "$K = 144$\n\n" + _card("148\\,\\mathrm{J}"),
        _card("144\\,\\mathrm{W}"),
        "$K = mv^2 = 288$\n\n" + _card("288\\,\\mathrm{J}"),
        "$a = 6/2 = 4$\n\n$K=256$\n\n" + _card("256\\,\\mathrm{J}"),
        "The block's kinetic energy is 288 J.",
        _card("144\\,\\mathrm{J}") + "\n\nThe result can also be 288 J.",
        "$F=8\\,\\mathrm{N}$\n\n$K=256$\n\n" + _card("256\\,\\mathrm{J}"),
    ],
)
async def test_the_independent_solution_replaces_the_entire_conflicting_workout(
    monkeypatch: pytest.MonkeyPatch, incorrect: str
) -> None:
    question = "A 2 kg block starts at rest. A 6 N net force acts for 4 s. Find its kinetic energy."
    setup = {
        "givens": [
            {"symbol": "m", "value": "2", "unit": "kg", "quote": "2 kg"},
            {"symbol": "F", "value": "6", "unit": "N", "quote": "6 N"},
            {"symbol": "t", "value": "4", "unit": "s", "quote": "4 s"},
        ],
        "unknowns": [
            {"symbol": "a", "unit": "m/s^2"},
            {"symbol": "v", "unit": "m/s"},
            {"symbol": "K", "unit": "J"},
        ],
        "equations": ["a=F/m", "v=a*t", "K=m*v**2/2"],
        "asked": [{"symbol": "K", "unit": "J", "answer": 144}],
    }
    answer = answer_of(json.loads(solve_formal(json.dumps(setup), question)))
    assert answer is not None and answer.working is not None
    _answered(monkeypatch, answer)
    ctx = _ctx(question, live_read=_read(), worked=WorkedLayout(law_heading=True))
    text = await _finalized(ctx, incorrect)
    assert text.count("```answer") == 1
    assert text.count("**Answer**") == 1
    assert re.search(r"a = 3[.0]*\\,", text)
    assert re.search(r"v = 12[.0]*\\,", text)
    assert "144" in text and "\\mathrm{J}" in text
    assert not re.search(r"148|256|288|\\mathrm\{W\}|F\s*=\s*8", text)


async def test_an_independent_solution_keeps_the_checked_picture(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    working = FormalWorking("R", (), (r"R = v^2\sin(2\theta)/g",), ("R = 31.07",))
    _answered(monkeypatch, replace(_RANGE, working=working))
    ctx = _ctx(live_read=_read(), worked=WorkedLayout(law_heading=True))
    picture = '```graph\n{"type":"scatter","points":[[0,0],[1,1]]}\n```'
    reply = f"{_card('32.4')}\n\n{picture}"
    text = await _finalized(ctx, reply)
    assert "31.07" in text and "32.4" not in text
    assert text.endswith(picture)


async def test_a_turn_a_solver_answered_never_asks(answer: list[str]) -> None:
    verified = VerifiedPhysicsBlock(text="")
    ctx = _ctx(live_read=_read(), verified_subject=verified)
    assert formal_turn.start_formal(_settings(), ctx) is None


@pytest.mark.parametrize(
    "fields",
    [
        {"instant_reply": "It is 3 pm."},
        {"live_read": None},
    ],
    ids=["server-wrote-the-reply", "no-read"],
)
async def test_no_answer_without_a_model_reply_to_check(
    answer: list[str], fields: dict[str, Any]
) -> None:
    turn: dict[str, Any] = {"live_read": _read(), **fields}
    assert formal_turn.start_formal(_settings(), _ctx(**turn)) is None


async def test_the_switch_turns_it_off(answer: list[str]) -> None:
    settings = _settings(formal_reader_enabled=False)
    assert formal_turn.start_formal(settings, _ctx(live_read=_read())) is None


async def test_physics_off_reads_no_physics(answer: list[str]) -> None:
    reply = "18 and 35\n\n**Answer**\n\n" + _card("32.4")
    settings = _settings(physics_enabled=False)
    assert await _finalized(_ctx(live_read=_read()), reply, settings) == reply
    assert answer == []


async def test_a_turn_the_read_calls_no_subject_is_left_alone(answer: list[str]) -> None:
    reply = "18 and 35\n\n**Answer**\n\n" + _card("32.4")
    assert await _finalized(_ctx(live_read=_read("everyday")), reply) == reply
    assert answer == []


async def test_finalize_waits_no_longer_than_its_cap(monkeypatch: pytest.MonkeyPatch) -> None:
    async def slow(question: str, settings: Settings, **_kw: object) -> FormalAnswer:
        await asyncio.sleep(5)
        return _RANGE

    monkeypatch.setattr(formal_read, "formal_answer", slow)
    reply = "18 and 35\n\n**Answer**\n\n" + _card("32.4\\ \\mathrm{m}")
    ctx = _ctx(live_read=_read())
    text = await _finalized(ctx, reply, _settings(formal_wait_seconds=0.05))
    assert text == reply
    await asyncio.sleep(0)
    assert ctx.formal is not None and ctx.formal.cancelled()


@pytest.mark.parametrize(
    ("value", "unit", "shown"),
    [
        (31.07, "m", "31.07\\ \\mathrm{m}"),
        (3.4722, "m/s^2", "3.47\\ \\mathrm{m/s^{2}}"),
        (6780.0, "N", "6780\\ \\mathrm{N}"),
        (45.0, "degC", "45\\ ^\\circ\\mathrm{C}"),
        (2.998e8, "m/s", "299800000\\ \\mathrm{m/s}"),
        (0.5, "", "0.50"),
        (12.0, "ohm", "12\\ \\Omega"),
        # A product of units is one \cdot, never a line break (review of #2465).
        (2.5, "N*m", "2.50\\ \\mathrm{N\\cdot m}"),
        (4180.0, "J/(kg*K)", "4180\\ \\mathrm{J/(kg\\cdot K)}"),
        (12000.0, "m", "12000\\ \\mathrm{m}"),
        (50000.0, "m", "50000\\ \\mathrm{m}"),
        (12345.6, "J", "12345.60\\ \\mathrm{J}"),
        (9999.9, "J", "9999.90\\ \\mathrm{J}"),
        (0.0012346, "m", "0.00123\\ \\mathrm{m}"),
        (-4.0, "m/s^2", "-4\\ \\mathrm{m/s^{2}}"),
        (5e10, "m", "5.00 \\times 10^{10}\\ \\mathrm{m}"),
        (90.0, "%", "90\\ \\%"),
    ],
)
def test_the_card_draws_the_value_and_its_unit(value: float, unit: str, shown: str) -> None:
    assert _value(value, unit).card_value == shown


async def test_a_count_named_in_words_is_compared_as_a_number(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Live G8 t43: "4000 turns" was read as 4000 angular turns (pint), 636.6 in the
    server's pure number, and replaced by "4000"."""
    _answered(monkeypatch, _answer(_value(4000.0, "", uses=(800.0,))))
    reply = "$N_s = 800 \\times 5$\n\n**Answer**\n\n" + _card("4000\\ \\text{turns}")
    assert await _finalized(_ctx(live_read=_read()), reply) == reply


async def test_a_conflict_with_no_words_of_its_own_is_still_said(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    conflict = StatedConflict("", "15", ">", "1.50", relation="MA \\le VR")
    _answered(monkeypatch, _answer(conflicts=(conflict,)))
    text = await _finalized(_ctx(live_read=_read()), "**Answer**")
    assert text.startswith(
        "These values can't all be right: $MA \\le VR$ must hold, but here $15 > 1.50$.\n\n"
    )


async def test_parts_the_reply_letters_its_own_way_are_paired_by_kind(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Live G8 t42: the reply left out the part asked in words, so its (b) was the
    setup's (c); paired by letter the resistance met the current, and no card was held.
    By kind, R = 220/0.27 = 814.8 (rounded too soon) gets the server's 806.67."""
    _answered(
        monkeypatch,
        _answer(
            _value(0.2727, "A", "b", uses=(60.0, 220.0)),
            _value(806.67, "ohm", "c", uses=(60.0, 220.0)),
        ),
    )
    reply = (
        "60 W at 220 V\n\n**(a) Current**\n\n$I = 60/220$\n\n**Answer (a)**\n\n"
        + _card("0.273\\,\\mathrm{A}")
        + "\n\n**(b) Resistance**\n\n$R = 220/0.27$\n\n**Answer (b)**\n\n"
        + _card("814.8\\,\\Omega")
    )
    text = await _finalized(_ctx(live_read=_read()), reply)
    assert _card("0.273\\,\\mathrm{A}") in text and "814.8" not in text
    assert _card("806.67\\ \\Omega") in text


async def test_a_part_no_card_letters_is_paired_by_kind(monkeypatch: pytest.MonkeyPatch) -> None:
    """Claude on #2501: the setup's parts are (a) and (c), the reply letters (a) and (b).
    (a) pairs by letter; the setup's (c) has no card of its letter, so it pairs by kind
    with the card left, (b), and a resistance rounded too soon is held to the server's."""
    _answered(
        monkeypatch,
        _answer(
            _value(0.2727, "A", "a", uses=(60.0, 220.0)),
            _value(806.67, "ohm", "c", uses=(60.0, 220.0)),
        ),
    )
    reply = (
        "60 W at 220 V\n\n**(a) Current**\n\n$I = 60/220$\n\n**Answer (a)**\n\n"
        + _card("0.273\\,\\mathrm{A}")
        + "\n\n**(b) Resistance**\n\n$R = 220/0.27$\n\n**Answer (b)**\n\n"
        + _card("814.8\\,\\Omega")
    )
    text = await _finalized(_ctx(live_read=_read()), reply)
    assert _card("0.273\\,\\mathrm{A}") in text and "814.8" not in text
    assert _card("806.67\\ \\Omega") in text


async def test_a_card_in_powers_of_ten_is_held_too(monkeypatch: pytest.MonkeyPatch) -> None:
    """Review: a card's places below 0 (1.5 x 10^6) broke the check and left every card."""
    _answered(monkeypatch, _answer(_value(1.2e6, "J", uses=(18.0,))))
    reply = "18 and 35\n\n**Answer**\n\n" + _card("E = 1.5 \\times 10^{6}\\,\\mathrm{J}")
    text = await _finalized(_ctx(live_read=_read()), reply)
    assert _card("E = 1200000\\ \\mathrm{J}") in text


async def test_two_values_of_one_kind_are_paired_by_their_own_names(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review: T_2 carded first was paired with the first asked, T_1, and both "corrected"."""
    _answered(
        monkeypatch,
        _answer(
            FormalValue("", "T1", 20.0, "N", 20.0, 20.0, (5.0,), True),
            FormalValue("", "T_2", 30.0, "N", 30.0, 30.0, (5.0,), True),
        ),
    )
    reply = "5 kg\n\n" + _card("T_2 = 30\\,\\mathrm{N}") + "\n\n" + _card("T_1 = 20\\,\\mathrm{N}")
    assert await _finalized(_ctx(live_read=_read()), reply) == reply


async def test_a_replaced_card_keeps_its_own_name(monkeypatch: pytest.MonkeyPatch) -> None:
    _answered(monkeypatch, _answer(_value(806.67, "ohm", uses=(220.0,))))
    reply = "$R = 220/0.27$\n\n" + _card("R = 814.8\\,\\Omega")
    assert _card("R = 806.67\\ \\Omega") in await _finalized(_ctx(live_read=_read()), reply)


async def test_a_card_to_the_precision_asked_stands(monkeypatch: pytest.MonkeyPatch) -> None:
    _answered(monkeypatch, _answer(_value(0.2727, "A", uses=(60.0, 220.0))))
    line = "A 60 W lamp runs on 220 V. Find the current to 1 decimal place."
    reply = "$I = 60/220$\n\n" + _card("0.3\\,\\mathrm{A}")
    assert await _finalized(_ctx(line, live_read=_read()), reply) == reply


@pytest.mark.parametrize(
    ("agrees", "said"), [((True, True), True), ((True, False), False), ((), False)]
)
def test_a_broken_check_is_said_only_of_a_setup_whose_answers_agree(
    agrees: tuple[bool, ...], said: bool
) -> None:
    """Review: a misread setup (the wrong arms) would open a right reply with a false
    contradiction and keep every card from being held."""
    conflict = {"meaning": "m", "left": "1", "broken": ">", "right": "0.5", "relation": ""}
    answers = [
        {"part": "", "symbol": "x", "value": 1.0, "unit": "", "low": 1.0, "high": 1.0,
         "uses": [], "agrees": agree}
        for agree in agrees
    ]  # fmt: skip
    answer = formal_read.answer_of({"solved": True, "answers": answers, "conflicts": [conflict]})
    assert bool(answer and answer.conflicts) is said


@pytest.mark.parametrize(
    ("card", "stands"),
    [
        ("T = -10\\,^\\circ\\mathrm{C}", True),
        ("T = 263.15\\,\\mathrm{K}", True),
        ("T = 10\\,^\\circ\\mathrm{C}", False),  # 283.15 K: another temperature
    ],
)
def test_a_temperature_on_a_scale_is_held_to_its_sign(card: str, stands: bool) -> None:
    """Review: a velocity's sign is the reply's convention, a temperature's is its value."""
    from app.modules.chat.worked.formal_cards import agrees, reply_cards

    (read,) = reply_cards(_card(card))
    assert agrees(read, _value(-10.0, "degC")) is stands


def test_a_velocity_s_sign_stays_the_reply_s_convention() -> None:
    from app.modules.chat.worked.formal_cards import agrees, reply_cards

    (read,) = reply_cards(_card("v = 12\\,\\mathrm{m/s}"))
    assert agrees(read, _value(-12.0, "m/s")) is True


@pytest.mark.parametrize(
    ("card", "server", "stands"),
    [
        # The owner's chat (2026-11-20): the setup's Q = mcΔT is -7700 J; a card of that
        # quantity (unlabelled, or under the setup's symbol) that flips it to a size is held
        # to the sign.
        ("7700\\,\\mathrm{J}", -7700.0, False),
        ("x = 7700\\,\\mathrm{J}", -7700.0, False),
        ("-7700\\,\\mathrm{J}", -7700.0, True),
        ("-7.7\\,\\mathrm{kJ}", -7700.0, True),
        # A card naming another quantity states a size (review: "Q_{lost} = 7700 J",
        # "E_{photon} = 1.89 eV" for a setup's ΔE).
        ("Q_{lost} = 7700\\,\\mathrm{J}", -7700.0, True),
        # A setup that named the heat released (+7700 J) holds no sign: sizes compare.
        ("-7700\\,\\mathrm{J}", 7700.0, True),
        ("7700\\,\\mathrm{J}", 7700.0, True),
    ],
)
def test_an_energy_the_setup_made_negative_is_held_to_its_sign(
    card: str, server: float, stands: bool
) -> None:
    from app.modules.chat.worked.formal_cards import agrees, reply_cards

    (read,) = reply_cards(_card(card))
    assert agrees(read, _value(server, "J")) is stands


@pytest.mark.parametrize(
    ("card", "read", "stands"),
    [
        # Owner's phone, 2026-11-17: an efficiency carded in two forms is one value.
        ("0.840\\ (84.0\\ \\text{percent})", 0.84, True),
        ("\\eta = 0.840", 0.84, True),
        ("84.0\\%", 84.0, True),
        # The same value twice, and wrong: held to the server's 84 %.
        ("0.79\\ (79\\%)", 0.79, False),
    ],
)
def test_a_card_in_two_forms_of_one_value_is_read_once(
    card: str, read: float, stands: bool
) -> None:
    from app.modules.chat.worked.formal_cards import agrees, reply_cards

    (found,) = reply_cards(_card(card))
    assert found.value == pytest.approx(read)
    assert agrees(found, _value(84.0, "%")) is stands


def test_a_card_whose_two_forms_disagree_is_not_read() -> None:
    """ "0.94 (84.0%)" says two things: no value is read, and nothing is replaced."""
    from app.modules.chat.worked.formal_cards import reply_cards

    assert reply_cards(_card("0.94\\ (84.0\\%)")) == []


async def test_a_card_in_two_forms_gets_no_second_card(monkeypatch: pytest.MonkeyPatch) -> None:
    """Owner's phone, 2026-11-17: "0.840 (84.0 percent)" then the server's "84 %" again."""
    _answered(monkeypatch, _answer(_value(84.0, "%", uses=(18.0,))))
    reply = "18 and 35\n\n**Answer**\n\n" + _card("0.840\\ (84.0\\ \\text{percent})")
    assert await _finalized(_ctx(live_read=_read()), reply) == reply


def test_a_last_card_left_open_is_held_to_the_server_s_value() -> None:
    """The formal pass runs before the closer: a reply cut off at the length limit ends on a
    card with no closer, which the closer then closes. That card is held like any other
    (review of #2592), and the closer still finds it open to close."""
    from app.modules.chat.worked.formal_cards import held_to_server
    from app.services.text.md_fence_scan import close_unclosed_fences

    reply = (
        "Kicked at 18 m/s at 35°, $R = 32.4\\ \\text{m}$.\n\n**Answer**\n\n"
        "```answer\nverified: false\n32.4\\ \\mathrm{m}\n"
    )
    held = held_to_server(reply, _RANGE.values, "Worked out again from the values in the question:")
    assert "31.07\\ \\mathrm{m}" in held
    after = held.split("**Answer**")[1]
    assert "32.4" not in after
    closed = close_unclosed_fences(held)
    assert closed.rstrip().endswith("```")


@pytest.mark.parametrize(
    ("server", "working", "card"),
    [
        # Thrust less weight over mass: the formal reading's 10 N / 0.2 kg = 50 m/s² left
        # the weight out (textbook round, 2026-11-26).
        (
            _value(50.0, "m/s^2", uses=(10.0, 200.0)),
            "$F = 10\\,\\mathrm{N}$, $m = 200\\,\\mathrm{g}$, $g = 9.8$\n\n"
            "$a = \\frac{10 - 0.2 \\times 9.8}{0.2}$\n\n$a = 40.2\\,\\mathrm{m/s^2}$",
            "40.2\\,\\mathrm{m/s^2}",
        ),
        # The same working with its value after "\\approx", as models often write it.
        (
            _value(50.0, "m/s^2", uses=(10.0, 200.0)),
            "$F = 10\\,\\mathrm{N}$, $m = 200\\,\\mathrm{g}$, $g = 9.8$\n\n"
            "$a = \\frac{10 - 0.2 \\times 9.8}{0.2} \\approx 40.2\\,\\mathrm{m/s^2}$",
            "40.2\\,\\mathrm{m/s^2}",
        ),
        # A couple is F times the distance between its forces: 2 x 20 N x 0.1 m.
        (
            _value(2.0, "N*m", uses=(20.0, 10.0)),
            "$F = 20\\,\\mathrm{N}$, $r = 10\\,\\mathrm{cm}$\n\n"
            "$\\tau = 2 \\times 20 \\times 0.1$\n\n$\\tau = 4\\,\\mathrm{N{\\cdot}m}$",
            "4\\,\\mathrm{N\\cdot m}",
        ),
    ],
    ids=["rocket-weight", "rocket-approx", "couple-arm"],
)
def test_a_card_its_own_working_reaches_stands_against_the_server(
    server: FormalValue, working: str, card: str
) -> None:
    """The owner's rule: the server never stamps its value over a worked answer it
    contradicts. A card the working above it works out stands; only a card no working
    reaches (a value stated alone, above) gets the server's."""
    from app.modules.chat.worked.formal_cards import held_to_server

    reply = f"{working}\n\n**Answer**\n\n{_card(card)}"
    assert held_to_server(reply, (server,), "Worked out again:") == reply


@pytest.mark.parametrize(
    "working",
    [
        # A formula in symbols, then the value stated: nothing worked out (review of #2604).
        "$v = 18$ m/s, $\\theta = 35°$\n\n$R = \\frac{v^2\\sin 2\\theta}{g}$\n\n"
        "$R = 32.4\\,\\mathrm{m}$",
        # A power of ten is a number, not arithmetic.
        "$v = 18$ m/s at 35°\n\n$R = 3.24 \\times 10^{1}\\,\\mathrm{m}$",
        # Arithmetic that does not come to the card.
        "$v = 18$ m/s at 35°\n\n$R = 18 \\times 1.75$",
    ],
    ids=["formula", "power-of-ten", "elsewhere"],
)
def test_a_card_no_arithmetic_reaches_is_the_server_s(working: str) -> None:
    from app.modules.chat.worked.formal_cards import held_to_server

    reply = f"{working}\n\n**Answer**\n\n{_card('32.4\\,\\mathrm{m}')}"
    held = held_to_server(reply, _RANGE.values, "Worked out again:")
    assert "31.07" in held and "32.4\\,\\mathrm{m}\n```" not in held


_LAMP = _answer(_value(806.67, "ohm", uses=(60.0, 220.0)))


@pytest.mark.parametrize(
    "working",
    [
        # The reviewer's input (round 2 of #2604): 0.27 is the current rounded too soon.
        "$I = \\frac{60}{220} \\approx 0.27\\,\\mathrm{A}$\n\n"
        "$R = \\frac{220}{0.27} \\approx 814.8\\,\\Omega$",
        "$I = 60/220 = 0.27\\,\\mathrm{A}$\n\n$R = 220/0.27 = 814.8\\,\\Omega$",
        "$I = \\dfrac{60}{220} ≈ 0.27$ A\n\n$R = \\dfrac{220}{0.27} ≈ 814.8$ Ω",
        "\\[ I = \\frac{60}{220} \\approx 0.27 \\]\n\n\\[ R = \\frac{220}{0.27} \\approx 814.8 \\]",
        "$$\nI = \\frac{60}{220} \\approx 0.27\\,\\mathrm{A}\n$$\n\n"
        "$$\nR = \\frac{220}{0.27} \\approx 814.8\\,\\Omega\n$$",
    ],
    ids=["approx", "equals", "dfrac", "brackets", "dollars"],
)
def test_a_value_rounded_too_soon_is_a_slip_the_server_corrects(working: str) -> None:
    from app.modules.chat.worked.formal_cards import held_to_server

    reply = f"60 W at 220 V\n\n{working}\n\n**Answer**\n\n{_card('814.8\\,\\Omega')}"
    held = held_to_server(reply, _LAMP.values, "Worked out again:")
    assert "806.67" in held


@pytest.mark.parametrize(
    "working",
    [
        "\\[ a = \\frac{10 - 0.2 \\times 9.8}{0.2} = 40.2 \\]",
        "$$\na = \\frac{10 - 0.2 \\times 9.8}{0.2}\n$$\n\n$$\na = 40.2\\,\\mathrm{m/s^2}\n$$",
    ],
    ids=["brackets", "dollars"],
)
def test_right_working_in_display_maths_stands(working: str) -> None:
    from app.modules.chat.worked.formal_cards import held_to_server

    reply = (
        "$F = 10\\,\\mathrm{N}$, $m = 200\\,\\mathrm{g}$, $g = 9.8$\n\n"
        f"{working}\n\n**Answer**\n\n{_card('40.2\\,\\mathrm{m/s^2}')}"
    )
    server = _value(50.0, "m/s^2", uses=(10.0, 200.0))
    assert held_to_server(reply, (server,), "Worked out again:") == reply


async def test_a_working_that_changes_unit_on_the_way_is_no_slip(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A right chain through two units ("6 kWh = 6 x 3.6 x 10^6 J") reaches its card: the
    server's other reading is never stamped over it (review of #2641)."""
    question = "A 2 kW heater runs for 3 h. How much energy does it use, in joules?"
    _answered(monkeypatch, _answer(_value(7.2e6, "J", uses=(2.0, 3.0))))
    reply = (
        "**Given**\n$P = 2\\,\\text{kW}$, $t = 3\\,\\text{h}$\n\n**Substitution**\n"
        "$E = 2\\,\\text{kW}\\times 3\\,\\text{h} = 6\\,\\text{kWh} = 6\\times 3.6\\times10^{6}"
        "\\,\\text{J} = 2.16\\times10^{7}\\,\\text{J}$\n\n**Answer**\n\n"
        + _card("2.16 \\times 10^{7}\\,\\mathrm{J}")
    )
    text = await _finalized(_ctx(question, live_read=_read()), reply)
    assert "2.16 \\times 10^{7}" in text.split("**Answer**")[1]


@pytest.mark.parametrize("has_live_read", [False, True])
async def test_recognized_motion_corrects_the_reply_without_a_live_subject(
    monkeypatch: pytest.MonkeyPatch,
    has_live_read: bool,
) -> None:
    from app.modules.chat.formal_turn import start_formal
    from app.modules.physics import formal_read as physics_reader
    from app.tests.behavior.cases import Case, Expect
    from app.tests.behavior.harness import battery_settings, route_case, saved_reply
    from app.tests.services.test_formal_relations import TRIP_QUESTION, multipart_trip_problem

    setup = multipart_trip_problem()
    setup.unknowns = [setup.unknowns[1]]
    setup.asked = [setup.asked[1].model_copy(update={"part": "", "answer": None})]
    setup.relations = [setup.relations[1]]

    async def read(*args, **kwargs):
        return setup

    monkeypatch.setattr(physics_reader, "read_physics_setup", read)
    settings = battery_settings()
    route = await route_case(
        Case("average-velocity", "physics", TRIP_QUESTION, Expect(), ""), settings
    )
    assert not route.instant_text

    async def everyday() -> TurnDecision | None:
        return TurnDecision(live=False, subject="everyday")

    route.context.live_read = asyncio.create_task(everyday()) if has_live_read else None
    route.context.formal = start_formal(settings, route.context)
    route.context.lane_chosen.set()  # as the turn's read does before the reply streams
    assert route.context.formal is not None
    wrong = (
        "**Given**\n60 m east and 60 m west in 20 s."
        "\n\n**Solution**\n$ v = (60 + 60) / 20 = 6 $"
        "\n\n**Answer**\n\n" + _card(r"6\, \mathrm{m/s}")
    )
    reply = await saved_reply(replace(route, instant_text=wrong), settings)
    assert _card(r"0\, \mathrm{m/s}") in reply
    assert "(60 + 60) / 20" not in reply


async def test_formal_fallback_does_not_run_for_ordinary_chat() -> None:
    from app.modules.chat.formal_turn import start_formal
    from app.tests.behavior.cases import Case, Expect
    from app.tests.behavior.harness import battery_settings, route_case

    settings = battery_settings()
    route = await route_case(
        Case("cat-name", "chat", "What is a good name for my cat?", Expect(), ""), settings
    )
    route.context.live_read = None
    assert start_formal(settings, route.context) is None


@pytest.mark.parametrize(
    ("question", "direct"),
    [
        (
            "A runner travels 60 m west in 20 s. Taking east as positive, find average velocity.",
            False,
        ),
        (
            "A runner travels 60 m south in 20 s. Taking north as positive, find average velocity.",
            False,
        ),
        ("A runner travels 60 m west in 20 s. Taking east as positive, find average speed.", True),
    ],
)
async def test_scalar_speed_does_not_verify_velocity_in_a_signed_frame(
    question: str, direct: bool
) -> None:
    from app.tests.behavior.cases import Case, Expect
    from app.tests.behavior.harness import route_case

    route = await route_case(Case("signed-velocity", "physics", question, Expect(), ""))
    assert bool(route.instant_text) is direct
    if not direct:
        assert route.context.verified_subject is None


async def test_a_worked_reply_is_never_rebuilt_from_a_model_written_equation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The owner's rule: a reply whose own arithmetic reaches its card keeps it over a solve of
    the equations a model wrote. A reader that took "from rest to 20 m/s in 5 s" as d = vt made
    the server rebuild a right 50 m working as 100 m (review, 2026-12-17)."""
    import json

    from app.modules.chat.worked.worked_render import WorkedLayout
    from app.modules.physics import formal_read as physics_reader
    from app.services.formal.answer import answer_of
    from app.services.formal.solve import solve_formal

    question = (
        "A car starts from rest and accelerates uniformly to 20 m/s in 5 s. "
        "How far does it travel in this time?"
    )
    setup = {
        "givens": [
            {"symbol": "v", "value": "20", "unit": "m/s", "quote": "20 m/s"},
            {"symbol": "t", "value": "5", "unit": "s", "quote": "5 s"},
        ],
        "unknowns": [{"symbol": "d", "unit": "m"}],
        "equations": ["d=v*t"],
        "asked": [{"symbol": "d", "unit": "m", "answer": 100}],
    }
    misread = answer_of(json.loads(solve_formal(json.dumps(setup), question)))
    assert misread is not None and not misread.from_relations

    async def read(*_args: object, model_alias: str | None = None) -> object:
        # The first reader misreads; the second, another company's, has no reading in time.
        return misread if model_alias is None else None

    monkeypatch.setattr(physics_reader, "formal_answer", read)
    reply = (
        "**Given**\n\n$u = 0$, $v = 20\\,\\mathrm{m/s}$, $t = 5\\,\\mathrm{s}$\n\n"
        "$s = \\frac{u+v}{2} t = \\frac{0+20}{2} \\times 5 = 50\\,\\mathrm{m}$\n\n**Answer**\n\n"
        + _card("50\\,\\mathrm{m}")
    )
    ctx = _ctx(question, live_read=_read(), worked=WorkedLayout(law_heading=True))
    text = await _finalized(ctx, reply)
    assert "50\\,\\mathrm{m}" in text.split("**Answer**")[1]
    assert "100" not in text


@pytest.mark.parametrize(
    "last_card",
    ["100\\,\\mathrm{m}", "100\\,\\mathrm{m} = 0.1\\,\\mathrm{km}"],
)
async def test_a_worked_step_card_does_not_keep_a_slipped_answer(
    monkeypatch: pytest.MonkeyPatch, last_card: str
) -> None:
    """Only the answer card's own working keeps it: a reply that cards a worked step (a = 4)
    and then slips (s = 4 * 5^2 / 2 = 100 m) is rebuilt on the server's 50 m, its last card one
    value or two (review, 2026-12-17)."""
    import json

    from app.modules.chat.worked.worked_render import WorkedLayout
    from app.modules.physics import formal_read as physics_reader
    from app.services.formal.answer import answer_of
    from app.services.formal.solve import solve_formal

    question = (
        "A car starts from rest and accelerates uniformly to 20 m/s in 5 s. "
        "How far does it travel in this time?"
    )
    setup = {
        "givens": [
            {"symbol": "v", "value": "20", "unit": "m/s", "quote": "20 m/s"},
            {"symbol": "t", "value": "5", "unit": "s", "quote": "5 s"},
        ],
        "unknowns": [{"symbol": "d", "unit": "m"}],
        "equations": ["d=v*t/2"],
        "asked": [{"symbol": "d", "unit": "m", "answer": 50}],
    }
    read_right = answer_of(json.loads(solve_formal(json.dumps(setup), question)))
    assert read_right is not None

    async def read(*_args: object, **_kwargs: object) -> object:
        return read_right

    monkeypatch.setattr(physics_reader, "formal_answer", read)
    reply = (
        "**Given**\n\n$u = 0$, $v = 20\\,\\mathrm{m/s}$, $t = 5\\,\\mathrm{s}$\n\n"
        "$a = \\frac{v-u}{t} = \\frac{20-0}{5} = 4\\,\\mathrm{m/s^2}$\n\n"
        + _card("a = 4\\,\\mathrm{m/s^2}")
        + "\n\n$s = \\frac{1}{2} a t^2 = \\frac{1}{2} \\times 4 \\times 5^2 = 100\\,\\mathrm{m}$"
        "\n\n**Answer**\n\n" + _card(last_card)
    )
    ctx = _ctx(question, live_read=_read(), worked=WorkedLayout(law_heading=True))
    text = await _finalized(ctx, reply)
    assert "50" in text.split("```answer")[-1]
    assert "= 100" not in text


# Physics round, 2026-12-18: "a rough 25° incline" worked with a friction coefficient of 0.20
# the reply made up, and "thrown at 15 m/s" at a 45° it assumed, each said as the answer.
_NO_FRICTION = FormalAnswer(missing=("the coefficient of friction",), asked_unit="m/s**2")


async def test_a_number_the_question_cannot_give_is_said_to_rest_on_an_assumption(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _answered(monkeypatch, _NO_FRICTION)
    line = "A 3 kg box slides down a rough 25° incline. What is its acceleration?"
    reply = "$a = 9.81(\\sin 25° - 0.2\\cos 25°)$\n\n" + _card("2.37\\,\\mathrm{m/s^2}")
    text = await _finalized(_ctx(line, live_read=_read()), reply)
    assert text == (
        "The question doesn't state the coefficient of friction, so the number below rests "
        "on an assumption.\n\n" + reply
    )


async def test_an_answer_in_terms_of_what_is_missing_stands(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _answered(monkeypatch, _NO_FRICTION)
    line = "A 3 kg box slides down a rough 25° incline. What is its acceleration?"
    reply = "No coefficient is given.\n\n" + _card("9.81(0.4226 - 0.9063\\mu)\\,\\mathrm{m/s^2}")
    assert await _finalized(_ctx(line, live_read=_read()), reply) == reply


async def test_the_missing_line_is_in_the_reply_s_language(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _answered(monkeypatch, FormalAnswer(missing=("el ángulo de lanzamiento",), asked_unit="m"))
    line = "Se lanza una piedra a 15 m/s desde suelo plano. ¿Cuál es su alcance?"
    text = await _finalized(_ctx(line, locale="es", live_read=_read()), _card("22.96 m"))
    assert text.startswith("La pregunta no indica el ángulo de lanzamiento, así que")


async def test_a_formula_card_read_as_a_value_of_another_kind_stands(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ "a = 40/m" reads as 40 per metre: no acceleration, so no value of the asked quantity,
    and the line that the number rests on an assumption is false above it (live, 2026-12-18)."""
    _answered(
        monkeypatch,
        FormalAnswer(missing=("the mass of the sled",), asked_unit="m/s**2"),
    )
    line = "A sled is pushed across snow with a force of 40 N. Find its acceleration."
    reply = "The mass is not given.\n\n" + _card("a = \\frac{40}{m}")
    assert await _finalized(_ctx(line, live_read=_read()), reply) == reply


async def test_two_missing_values_are_named_together(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _answered(
        monkeypatch,
        FormalAnswer(missing=("the launch angle", "the launch height"), asked_unit="m"),
    )
    line = "A ball is kicked at 20 m/s. How far does it go?"
    text = await _finalized(_ctx(line, live_read=_read()), _card("40.77\\,\\mathrm{m}"))
    assert text.startswith("The question doesn't state the launch angle or the launch height,")


@pytest.mark.parametrize(
    ("missing", "asked_unit", "card"),
    [
        # Review of #3133: the symbol stuck to the number is no unit prefix (9.81 mN, 49.05 hJ).
        ("the mass of the block", "N", "W = 9.81m\\,\\mathrm{N}"),
        ("the height", "J", "E = 49.05h\\,\\mathrm{J}"),
    ],
)
async def test_a_card_in_terms_of_a_symbol_stands(
    monkeypatch: pytest.MonkeyPatch, missing: str, asked_unit: str, card: str
) -> None:
    _answered(monkeypatch, FormalAnswer(missing=(missing,), asked_unit=asked_unit))
    line = "A block hangs from a rope. What is its weight?"
    reply = "No value is given.\n\n" + _card(card)
    assert await _finalized(_ctx(line, live_read=_read()), reply) == reply


async def test_a_missing_symbol_is_said_as_maths(monkeypatch: pytest.MonkeyPatch) -> None:
    """Review of #3133: "\\mu_k" read as "muk"; the line is markdown, its symbols maths."""
    _answered(
        monkeypatch, FormalAnswer(missing=("\\mu_k", "the angle \\theta"), asked_unit="m/s**2")
    )
    line = "A box slides down a rough incline. What is its acceleration?"
    text = await _finalized(_ctx(line, live_read=_read()), _card("2.37\\,\\mathrm{m/s^2}"))
    assert text.startswith("The question doesn't state $\\mu_k$ or the angle $\\theta$,")


@pytest.mark.asyncio
@pytest.mark.parametrize("guide", [True, False])
@pytest.mark.parametrize("late", [True, False])
async def test_only_a_full_solution_can_rebuild_a_completed_word_problem(
    guide: bool, late: bool
) -> None:
    from app.modules.chat.decision.decided_turn import decide_from_the_read
    from app.tests.services.test_formal_relations import DISCOUNT_QUESTION, discount_problem

    line = DISCOUNT_QUESTION + " Let me try the calculations myself."
    answer = answer_of(json.loads(solve_formal(discount_problem().model_dump_json(), line)))
    assert answer and answer.from_relations and answer.working
    read = TurnDecision(live=False, think=False, subject="maths", hint_only=guide)
    task = asyncio.create_task(asyncio.sleep(0, result=answer))
    await task
    ctx = _ctx(line, live_read=asyncio.create_task(asyncio.sleep(0, result=read)), formal=task)
    settings = _settings()
    if not late:
        assert ctx.live_read
        await ctx.live_read
    await decide_from_the_read(ctx, settings)
    assert ctx.live_read
    await ctx.live_read
    hint = "What fraction of the original price did you pay?"
    final = await formal_turn.attach_formal(_state(ctx, hint, settings))
    if guide:
        assert final == hint
    else:
        assert "100.00" in final
