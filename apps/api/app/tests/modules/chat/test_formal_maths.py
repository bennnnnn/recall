"""A maths word problem held to the server's answer to a model's reading (2026-11-30).

Word problems were read by rules on their words: "3 pencils cost $1.20. How many pencils can
I buy for $4?" was a checked 1.6, and "how much do 10 cost?" a checked "4" with no dollar
sign. Now a model writes the problem down beside the reply (``math.formal_read``) and the
server solves it. The reply's card is never swapped for the server's when they agree: it is
checked, and a sum of money is written in its currency to the cent. A card no right working
reaches (Free wrote "4 / 0.40", then **20 pencils**, 3 times in 10) gets the server's value;
a card the reply's own working reaches stands, unchecked (owner's rule).
"""

from __future__ import annotations

import asyncio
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
from app.modules.math import formal_read
from app.services.formal.answer import FormalAnswer, FormalValue
from app.tests.modules.chat.chat_test_support import turn_deps

_COUNT = "3 pencils cost $1.20. How many pencils can I buy for $4?"
_COST = "3 pencils cost $1.20, how much do 10 cost?"
_WORKING = (
    "**Given**\n3 pencils cost $1.20, total budget is $4\n\n**Solution**\n"
    "$c = \\frac{1.20}{3} = 0.40$\n\n$n = \\frac{4}{0.40}$\n\n**Answer**\n\n"
)


def _card(value: str) -> str:
    return f"```answer\n{value}\n```"


def _ctx(line: str, subject: str = "maths") -> StreamContext:
    user = User(id=uuid4(), name="Bini", plan="free", emoji_use="some", locale="en")
    ctx = StreamContext(
        user_id=user.id,
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=[{"role": "user", "content": line}],
        run_title=False,
        user_message_content=line,
        reserved_tokens=0,
        max_output_tokens=0,
        user_timezone="UTC",
        user=user,
    )
    read: asyncio.Future[TurnDecision | None] = asyncio.get_event_loop().create_future()
    read.set_result(TurnDecision(live=False, think=False, subject=subject))  # type: ignore[arg-type]
    ctx.live_read = read  # type: ignore[assignment]
    return ctx


def _settings(**overrides: Any) -> Settings:
    return Settings(_env_file=None, **overrides)  # type: ignore[call-arg]


def _server(monkeypatch: pytest.MonkeyPatch, value: FormalValue) -> list[str]:
    asked: list[str] = []

    async def worked(question: str, settings: Settings, **_kw: object) -> FormalAnswer:
        asked.append(question)
        return FormalAnswer(values=(value,))

    monkeypatch.setattr(formal_read, "formal_answer", worked)
    return asked


async def _finalized(ctx: StreamContext, reply: str, settings: Settings | None = None) -> str:
    settings = settings or _settings()
    ctx.formal = formal_turn.start_formal(settings, ctx)
    ctx.lane_chosen.set()  # as the turn's read does before the reply streams
    state = FinalizeState(
        deps=turn_deps(),
        settings=settings,
        ctx=ctx,
        raw=reply,
        text=reply,
        usage={},
        outcome=TurnOutcome(),
        was_cancelled=False,
        should_cancel=None,
    )
    return await formal_turn.attach_formal(state)


_TEN = FormalValue("", "n", 10.0, "", 10.0, 10.0, (1.2, 3.0, 4.0), agrees=True)
_FOUR_DOLLARS = FormalValue("", "c2", 4.0, "currency:$", 4.0, 4.0, (1.2, 3.0, 10.0), agrees=True)


async def test_a_card_that_agrees_remains_unverified(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = _server(monkeypatch, _TEN)
    text = await _finalized(_ctx(_COUNT), _WORKING + _card("10\\ \\text{pencils}"))
    assert text.endswith(_card("verified: false\n10\\ \\text{pencils}"))
    assert asked == [_COUNT]


@pytest.mark.parametrize(
    "card", ["\\$4", "4", "\\$4.00", "4\\ \\text{dollars}", "C = 4\\,\\mathrm{USD}"]
)
async def test_an_unverified_sum_of_money_keeps_its_currency(
    monkeypatch: pytest.MonkeyPatch, card: str
) -> None:
    _server(monkeypatch, _FOUR_DOLLARS)
    reply = (
        "**Given**\n3 pencils cost $1.20\n\n**Solution**\n$1.20 \\div 3 = 0.40$\n\n"
        "$0.40 \\times 10 = 4$\n\n**Answer**\n\n" + _card(card)
    )
    text = await _finalized(_ctx(_COST), reply)
    label = "C = " if card.startswith("C = ") else ""
    assert text.endswith(_card(f"verified: false\n{label}\\$4.00"))


async def test_a_result_written_down_wrong_gets_the_server_s(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Free's slip: working right to 4 / 0.40, then **20 pencils**."""
    _server(monkeypatch, _TEN)
    text = await _finalized(_ctx(_COUNT), _WORKING + _card("20\\ \\text{pencils}"))
    assert "20" not in text.split("**Answer**")[1]
    assert text.endswith(_card("verified: false\n10"))


async def test_a_broken_chain_is_a_slip_not_a_working(monkeypatch: pytest.MonkeyPatch) -> None:
    _server(monkeypatch, _TEN)
    reply = (
        "**Given**\n3 pencils cost $1.20, budget $4\n\n**Solution**\n$c = 1.20 \\div 3 = 0.40$"
        "\n\n$n = \\frac{4}{0.40} = 10 \\times 2 = 20$\n\n**Answer**\n\n" + _card("20")
    )
    text = await _finalized(_ctx(_COUNT), reply)
    assert text.endswith(_card("verified: false\n10"))


async def test_a_card_its_own_working_reaches_stands(monkeypatch: pytest.MonkeyPatch) -> None:
    """The reply read the problem its own way and worked it right: never stamped over."""
    _server(monkeypatch, _TEN)
    reply = (
        "**Given**\n3 pencils cost $1.20, budget $4, sold in packs of 6\n\n**Solution**\n"
        "$c = \\frac{1.20}{6} = 0.20$\n\n$n = \\frac{4}{0.20} = 20$\n\n**Answer**\n\n" + _card("20")
    )
    assert await _finalized(_ctx(_COUNT), reply) == reply


async def test_the_maths_switch_turns_it_off(monkeypatch: pytest.MonkeyPatch) -> None:
    asked = _server(monkeypatch, _TEN)
    reply = _WORKING + _card("20")
    settings = _settings(math_formal_reader_enabled=False)
    assert await _finalized(_ctx(_COUNT), reply, settings) == reply
    assert asked == []


def _value(value: float, unit: str = "", uses: tuple[float, ...] = (1.2, 3.0, 4.0)) -> FormalValue:
    return FormalValue("", "x", value, unit, value, value, uses, agrees=True)


@pytest.mark.parametrize(
    ("server", "card"),
    [
        # Within physics' drift, but not the value: never checked (review of #2641).
        (_value(210.0), "209"),
        # A sign is a maths answer's own: 5 is no -5.
        (_value(-5.0), "5"),
        # A unit of another kind answers something else.
        (_value(60.0, "km/h"), "60\\,\\mathrm{km}"),
    ],
    ids=["209-for-210", "5-for-minus-5", "km-for-km/h"],
)
async def test_a_card_that_is_not_the_value_is_never_checked(
    monkeypatch: pytest.MonkeyPatch, server: FormalValue, card: str
) -> None:
    _server(monkeypatch, server)
    text = await _finalized(_ctx(_COUNT), _WORKING + _card(card))
    assert "verified: true" not in text


async def test_a_sign_flipped_card_gets_the_server_s_value(monkeypatch: pytest.MonkeyPatch) -> None:
    _server(monkeypatch, _value(-5.0))
    text = await _finalized(_ctx(_COUNT), _WORKING + _card("5"))
    assert text.endswith(_card("verified: false\n-5"))


_SHEET = "A pack of 500 sheets costs $2. What is the cost of one sheet?"
_ONE_SHEET = FormalValue("", "c", 0.004, "currency:$", 0.004, 0.004, (500.0, 2.0), agrees=True)
_SHEET_WORKING = (
    "**Given**\n500 sheets cost $2\n\n**Solution**\n$c = \\frac{2}{500}$\n\n**Answer**\n\n"
)


async def test_money_below_a_cent_keeps_its_real_value(monkeypatch: pytest.MonkeyPatch) -> None:
    """Never a checked $0.00 for a sheet of a $2 pack of 500 (review of #2641)."""
    _server(monkeypatch, _ONE_SHEET)
    text = await _finalized(_ctx(_SHEET), _SHEET_WORKING + _card("\\$0.004"))
    assert text.endswith(_card("verified: false\n\\$0.004"))
    wrong = await _finalized(_ctx(_SHEET), _SHEET_WORKING + _card("\\$0.04"))
    assert wrong.endswith(_card("verified: false\n\\$0.004"))


@pytest.mark.parametrize("read", [None, "money", "everyday"])
async def test_maths_left_to_the_model_is_read_whatever_the_read_says(
    monkeypatch: pytest.MonkeyPatch, read: str | None
) -> None:
    """A word problem asks no model before the reply, so the reader runs whenever maths
    left the turn to the model, with no read in time or one naming no subject of a
    reading (review of #2641)."""
    asked = _server(monkeypatch, _TEN)
    ctx = _ctx(_COUNT, subject=read or "maths")
    if read is None:
        ctx.live_read = None
    ctx.unverified_subject = "math"
    text = await _finalized(ctx, _WORKING + _card("10"))
    assert text.endswith(_card("verified: false\n10"))
    assert asked == [_COUNT]


async def test_of_several_cards_only_the_exact_value_is_normalized(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A step's value carded, then the answer: the answer's card is checked, the step's left."""
    _server(monkeypatch, _value(2366.4, "currency:shillings", uses=(2400.0, 15.0, 16.0)))
    question = (
        "A jacket costs 2400 shillings, 15% off, then 16% VAT on the sale price. What do I pay?"
    )
    reply = (
        "**Given**\n2400 shillings, 15% off, 16% VAT\n\n**Solution**\n$D = 2400 \\times 0.85$\n\n"
        + _card("D = 2040")
        + "\n\n$F = 2040 \\times 1.16$\n\n"
        + _card("F = 2366.4")
    )
    text = await _finalized(_ctx(question), reply)
    assert _card("D = 2040") in text
    assert text.endswith(_card("verified: false\nF = 2{,}366.40\\ \\text{shillings}"))


async def test_a_server_relation_rebuilds_the_wrong_model_working(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.tests.services.test_formal_relations import DISCOUNT_QUESTION, discount_problem

    async def setup(*args, **kwargs):
        return discount_problem()

    monkeypatch.setattr(formal_read, "read_math_setup", setup)
    wrong = (
        "**Given**\nSale price $80, rate 20%\n\n**Solution**\n"
        "$P = S(1+r)$\n\n$P = 80(1+0.2) = 96$\n\n**Answer**\n\n" + _card("96")
    )
    text = await _finalized(_ctx(DISCOUNT_QUESTION), wrong)
    assert text.endswith(_card("verified: false\n\\$100.00"))
    assert "1 - rate" in text
    assert "96" not in text
    assert "S(1+r)" not in text


async def test_matching_model_equations_cannot_verify_a_wrong_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.tests.services.test_formal_relations import DISCOUNT_QUESTION, discount_problem

    async def setup(*args, **kwargs):
        problem = discount_problem()
        problem.relations = []
        problem.equations = ["original = sale * (1 + rate)"]
        return problem

    monkeypatch.setattr(formal_read, "read_math_setup", setup)
    wrong = (
        "**Given**\nSale price $80, rate 20%\n\n**Solution**\n"
        "$P = 80(1+0.2) = 96$\n\n**Answer**\n\n" + _card("96")
    )
    text = await _finalized(_ctx(DISCOUNT_QUESTION), wrong)
    assert text.endswith(_card("verified: false\n\\$96.00"))


async def test_rounding_does_not_block_rebuilding_a_supported_answer(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.tests.services.test_formal_relations import DISCOUNT_QUESTION, discount_problem

    async def setup(*args, **kwargs):
        return discount_problem()

    monkeypatch.setattr(formal_read, "read_math_setup", setup)
    line = f"{DISCOUNT_QUESTION} Give your answer to 2 decimal places."
    wrong = "Working from $80 and 20%.\n\n" + _card("96")
    text = await _finalized(_ctx(line), wrong)
    assert text.endswith(_card("verified: false\n\\$100.00"))


async def test_a_numeric_relation_keeps_a_requested_explanation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import json

    from app.modules.physics import formal_read as physics_reader
    from app.services.formal.answer import answer_of
    from app.services.formal.solve import solve_formal
    from app.tests.services.test_formal_relations import MULTIPART_TRIP, multipart_trip_problem

    line = MULTIPART_TRIP.replace(
        "average speed and (b)",
        "average speed and explain the difference between speed and velocity, and (b)",
    )
    answer = answer_of(json.loads(solve_formal(multipart_trip_problem().model_dump_json(), line)))
    assert answer is not None and answer.from_relations and answer.working is not None

    async def worked(question, settings, **_kw):
        return answer

    monkeypatch.setattr(physics_reader, "formal_answer", worked)
    reply = (
        "**Answer (a)**\n\n"
        + _card("6 m/s")
        + "\n\nSpeed uses distance. Velocity uses displacement.\n\n**Answer (b)**\n\n"
        + _card("0 m/s")
    )
    text = await _finalized(_ctx(line, "physics"), reply)
    assert "Speed uses distance. Velocity uses displacement." in text


async def test_a_localized_percentage_can_rebuild_the_reply(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.tests.services.test_formal_relations import discount_problem

    problem = discount_problem()
    problem.givens[0].unit, problem.givens[0].quote = "currency:€", "80 €"
    problem.givens[1].quote = "20 pour cent"
    problem.unknowns[0].unit = "currency:€"
    problem.asked[0].unit = "currency:€"
    problem.relations = [
        problem.relations[0].model_copy(update={"quote": "remise de 20 pour cent"})
    ]

    async def setup(*args, **kwargs):
        return problem

    monkeypatch.setattr(formal_read, "read_math_setup", setup)
    line = "Une veste coûte 80 € après une remise de 20 pour cent. Quel était son prix initial ?"
    text = await _finalized(_ctx(line), _card("96"))
    assert text.endswith(_card("verified: false\n€100.00"))


async def test_explicit_rounding_overrides_the_default_money_precision(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.tests.services.test_formal_relations import DISCOUNT_QUESTION, discount_problem

    problem = discount_problem()
    problem.givens[0].value = "81"
    problem.givens[0].quote = "$81"

    async def setup(*args, **kwargs):
        return problem

    monkeypatch.setattr(formal_read, "read_math_setup", setup)
    line = (
        DISCOUNT_QUESTION.replace("$80", "$81") + " Give your answer to the nearest whole number."
    )
    text = await _finalized(_ctx(line), _card("101"))
    assert text.endswith(_card("verified: false\n\\$101"))


@pytest.mark.parametrize("hint", ["Hint only.", "Give me a nudge without giving the solution."])
async def test_formal_read_never_reveals_the_solution_to_a_hint_request(
    monkeypatch: pytest.MonkeyPatch, hint: str
) -> None:
    from app.tests.services.test_formal_relations import DISCOUNT_QUESTION, discount_problem

    async def setup(*args, **kwargs):
        return discount_problem()

    monkeypatch.setattr(formal_read, "read_math_setup", setup)
    reply = "Start by finding the percentage of the original price that remains."
    text = await _finalized(_ctx(f"{DISCOUNT_QUESTION} {hint}"), reply)
    assert text == reply
