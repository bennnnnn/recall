"""Answer cards from the QA rounds of 2026-12-17: 150 homework questions sent through the
real chat, and a long student chat of follow-ups, the saved replies kept in
``worked_fixtures/stem_qa_cards_2026_12_17.json`` and ``student_chat_cards_2026_12_17.json``.

- A card shows the precision the question asks, in any wording the app reads ("Give three
  significant figures", "to the nearest kelvin", "da tres cifras significativas"), and a card
  the rule leaves as written keeps the zeros its working wrote (pH = 10.80). A follow-up
  that names no value is graded by the problem it continues.
- A setup that works a value out past the one it names asks that value only when its own
  answer is it; otherwise it is refused (the marked price carded as the selling price).
- A layout the server rebuilds is in the language of the reply's server lines (Amharic
  headings under an Amharic question), and a line naming its own language ("Back to
  English", then English) is in that language.
"""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.models.orm import User
from app.modules.chat import formal_turn
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.finalize.finalize_passes import FinalizeState
from app.modules.chat.reply_language import message_reply_language
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.chat.turn_prep import StreamContext
from app.modules.chat.worked.card_numbers import format_card_numbers
from app.modules.chat.worked.card_zeros import working_zeros
from app.modules.chat.worked.worked_language import localize_working_pass
from app.modules.math import formal_read
from app.services.formal.problem import Asked, FormalProblem, Given, PercentageChange, Unknown
from app.services.formal.solve import solve_formal
from app.services.stem.school_rounding import asked_rounding, without_asked_rounding
from app.tests.modules.chat.chat_test_support import turn_deps

_TURNS: dict[str, dict[str, str]] = json.loads(
    (Path(__file__).parent / "worked_fixtures" / "stem_qa_cards_2026_12_17.json").read_text()
)


@pytest.mark.parametrize(
    ("said", "figures", "places"),
    [
        ("Give three significant figures.", 3, -1),
        # A unit's nearest counts no card's places: it is its Precision's unit (below).
        ("Give the answer to the nearest kelvin.", 0, -1),
        ("What is 298 K on the Celsius scale, to the nearest degree?", 0, -1),
        ("Round it to the nearest percent.", 0, -1),
        ("Answer with 2 d.p.", 0, 2),
        ("Use 3 sig figs.", 3, -1),
        ("to the nearest tenth of a degree", 0, 1),
        ("Da tres cifras significativas y muestra el cálculo.", 3, -1),
        ("¿Cuál es la molaridad con tres cifras significativas?", 3, -1),
        ("Donne trois chiffres significatifs.", 3, -1),
        ("Quelle est la concentration molaire à trois chiffres significatifs ?", 3, -1),
        ("Responda com três algarismos significativos.", 3, -1),
        ("በሦስት ጉልህ አኃዞች መልስ።", 3, -1),
        ("Exprésalo con dos decimales.", 0, 2),
        ("Arrondis au dixième près.", 0, 1),
        ("Redondea al grado más cercano.", 0, -1),
        ("ao centésimo mais próximo", 0, 2),
        # A sentence about figures, or a nearest that is no place, asks none.
        ("Why does 0.500 have three significant figures?", 0, -1),
        ("El número 0,500 tiene tres cifras significativas.", 0, -1),
        ("Give the answer to the nearest 10 m.", 0, -1),
        ("Round to the nearest one hundred.", 0, -1),
    ],
)
def test_asked_rounding_reads_the_precision_asked(said: str, figures: int, places: int) -> None:
    assert asked_rounding(said)[:2] == (figures, places)


@pytest.mark.parametrize(
    ("said", "unit"),
    [
        ("Give the answer to the nearest kelvin.", "kelvin"),
        ("What is 298 K on the Celsius scale, to the nearest degree?", "degree"),
        ("Round it to the nearest percent.", "percent"),
        ("Redondea al grado más cercano.", "degree"),
    ],
)
def test_a_unit_s_nearest_is_asked_of_that_unit(said: str, unit: str) -> None:
    from app.services.stem.rounding_rule import asked_precision

    assert asked_precision(said).unit == unit


@pytest.mark.parametrize(
    ("said", "figures", "places"),
    [
        # A precision said of the working, a constant or an instrument is not the answer's
        # (review of #3109): the one said of the answer wins, wherever it stands.
        (
            "Keep 4 significant figures during the calculation and give the final answer to"
            " 2 significant figures.",
            2,
            -1,
        ),
        (
            "Use g = 9.81 m/s² (3 s.f.). Find the speed, giving your answer to 1 decimal place.",
            0,
            1,
        ),
        ("Using 4 decimal places for intermediate steps, find x to 2 decimal places.", 0, 2),
        ("A ruler measures with 2 decimal places.", 0, -1),
        ("Use g = 9.81 m/s² (3 s.f.).", 0, -1),
        # Said alone, a precision is the answer's whatever words surround it.
        ("Do the calculation to 3 s.f.", 3, -1),
        ("Show your working to 2 d.p.", 0, 2),
        ("Usa 4 decimales durante los cálculos y da la respuesta con 2 decimales.", 0, 2),
        (
            "Garde 4 chiffres significatifs pendant les calculs et donne la réponse à 2 chiffres"
            " significatifs.",
            2,
            -1,
        ),
    ],
)
def test_the_answer_s_precision_wins_over_the_working_s(
    said: str, figures: int, places: int
) -> None:
    assert asked_rounding(said)[:2] == (figures, places)


def test_a_precision_asked_is_no_value_of_the_question() -> None:
    assert "3" not in without_asked_rounding("A gas fills 4.00 L. Use 3 sig figs.")
    assert "tres" not in without_asked_rounding("Hay 9,00 g. Da tres cifras significativas.")


def _read_as(subject: str, follow: str = "solve") -> asyncio.Future[object]:
    read: asyncio.Future[object] = asyncio.new_event_loop().create_future()
    read.set_result(SimpleNamespace(subject=subject, follow=follow))
    return read


def _shown_cards(
    question: str, reply: str, earlier: tuple[str, ...] = (), follow: str = "solve"
) -> list[str]:
    """The last line of each card of ``reply`` to ``question`` after ``earlier`` lines."""
    recent = [{"role": "user", "content": line} for line in (*earlier, question)]
    ctx = SimpleNamespace(
        user_message_content=question,
        verified_subject=None,
        photo_uncertain=None,
        live_read=_read_as("maths", follow),
        recent_messages=recent,
    )
    shown = format_card_numbers(SimpleNamespace(text=reply, ctx=ctx))  # type: ignore[arg-type]
    return [
        body.strip().split("\n")[-1] for body in re.findall(r"```answer\n(.*?)```", shown, re.S)
    ]


def _cards(turn: str, subject: str | None = None) -> list[str]:
    saved = _TURNS[turn]
    ctx = SimpleNamespace(
        user_message_content=saved["question"],
        verified_subject=None,
        photo_uncertain=None,
        live_read=_read_as(subject) if subject else None,
    )
    shown = format_card_numbers(SimpleNamespace(text=saved["reply"], ctx=ctx))  # type: ignore[arg-type]
    return [
        body.strip().split("\n")[-1] for body in re.findall(r"```answer\n(.*?)```", shown, re.S)
    ]


@pytest.mark.parametrize(
    ("turn", "subject", "cards"),
    [
        # "to the nearest kelvin" under a working of 298.15 K ≈ 298 K.
        ("64", None, [r"298\,\mathrm{K}"]),
        ("66", None, [r"25\,^\circ\mathrm{C}"]),
        # "Give three significant figures" of a formal rebuild's 8 L.
        ("68", None, [r"8.00\, \mathrm{L}"]),
        # A pH the rule leaves as written keeps its working's 10.80 (14.00 - 3.20).
        ("76", None, ["pH = 10.80"]),
        (
            "94",
            None,
            [r"P_2 = 2.00\,\mathrm{atm}", r"P_3 = 1.00\,\mathrm{atm}", r"V_3 = 4.00\,\mathrm{L}"],
        ),
        # The working's 0.2500, read past a line of words after it, keeps the data's figures.
        (
            "98",
            "chemistry",
            [
                r"V_1 = 0.200\,\mathrm{L}",
                r"c_1 = 0.500\,\mathrm{mol/L}",
                r"c_2 = 0.250\,\mathrm{mol/L}",
            ],
        ),
        ("142", None, [r"n = 0.500\,\mathrm{mol}"]),
        ("143", None, [r"n = 0.500\,\mathrm{mol}"]),
    ],
)
def test_a_card_shows_the_precision_asked_or_worked(
    turn: str, subject: str | None, cards: list[str]
) -> None:
    assert _cards(turn, subject) == cards


def test_a_card_gains_no_zero_past_the_question_s_places() -> None:
    """A pH from 1.0e-3 M is 3.00: a working's 3.000 adds no place the data lack."""
    reply = "$pH = 3.000$\n\n**Answer**\n\n```answer\nverified: false\npH = 3.00\n```"
    question = "Find the pH of 1.0e-3 M HCl."
    assert working_zeros(reply, question, lambda body: None) == reply


@pytest.mark.parametrize(
    ("question", "reply", "cards"),
    [
        # A nearest degree rounds the angle's card, never the height beside it.
        (
            "A 5 m ladder leans on a wall with its foot 2 m out. Find the angle with the "
            "ground to the nearest degree, and how high up the wall it reaches.",
            "**Answer (a)**\n\n```answer\nverified: false\n\\theta = 66.42^\\circ\n```\n\n"
            "**Answer (b)**\n\n```answer\nverified: false\nh = 4.583\\,\\mathrm{m}\n```",
            [r"\theta = 66^\circ", r"h = 4.58\,\mathrm{m}"],
        ),
        # A nearest percent leaves a probability written as a decimal by the rule.
        (
            "Two fair coins are tossed. What is the probability of at least one head, to the "
            "nearest percent?",
            "**Answer**\n\n```answer\nverified: false\nP = 0.75\n```",
            ["P = 0.75"],
        ),
    ],
)
def test_a_nearest_unit_rounds_only_the_cards_in_that_unit(
    question: str, reply: str, cards: list[str]
) -> None:
    """Review of #3109: h = 4.583 m was carded 5 m and P = 0.75 was carded 1."""
    assert _shown_cards(question, reply) == cards


def test_an_asked_precision_beats_the_working_s_zeros() -> None:
    """Review of #3109: "to one decimal place" keeps pH = 10.8 under a working of 10.80."""
    question = "Using pKw = 14.00 and a pOH of 3.20, find the pH to one decimal place."
    reply = (
        "$pH = 14.00 - 3.20$  \n$pH = 10.80$\n\n**Answer**\n\n"
        "```answer\nverified: false\npH = 10.8\n```"
    )
    assert _shown_cards(question, reply) == ["pH = 10.8"]


@pytest.mark.parametrize(
    ("question", "follow"),
    [
        ("What is the square root of 2?", "solve"),  # a number of its own
        ("And what is the square root of two?", "none"),  # the read: a new question
    ],
)
def test_a_new_question_keeps_its_own_precision(question: str, follow: str) -> None:
    """Review of #3109: after "Round 22/7 to the nearest whole number", the square root of
    2 was carded 1."""
    reply = "**Answer**\n\n```answer\nverified: false\nx = 1.41421356\n```"
    earlier = ("Round 22/7 to the nearest whole number.",)
    assert _shown_cards(question, reply, earlier, follow) == ["x = 1.41"]


_SALE = (
    "A backpack is marked up 25% from its $40 cost, then discounted 20% from the marked price."
    " What is the selling price?"
)


def _sale(answer: float | None) -> FormalProblem:
    """Turn 55's setup: cost → marked price → selling price, the marked price named."""
    return FormalProblem(
        givens=[
            Given(symbol="c", value="40", unit="currency:$", quote="$40"),
            Given(symbol="m", value="25", unit="%", quote="25%"),
            Given(symbol="d", value="20", unit="%", quote="20%"),
        ],
        unknowns=[Unknown(symbol="P", unit="currency:$"), Unknown(symbol="S", unit="currency:$")],
        asked=[Asked(symbol="P", unit="currency:$", answer=answer)],
        relations=[
            PercentageChange(
                kind="percentage_change",
                before="c",
                after="P",
                rate="m",
                direction="increase",
                quote="marked up 25%",
            ),
            PercentageChange(
                kind="percentage_change",
                before="P",
                after="S",
                rate="d",
                direction="decrease",
                quote="discounted 20%",
            ),
        ],
    )


def test_a_setup_whose_answer_is_its_last_value_asks_that_value() -> None:
    result = json.loads(solve_formal(_sale(40).model_dump_json(), _SALE))
    assert [(found["symbol"], found["value"]) for found in result["answers"]] == [("S", 40.0)]


@pytest.mark.parametrize("answer", [50.0, None])
def test_a_setup_naming_a_value_on_the_way_is_refused(answer: float | None) -> None:
    result = json.loads(solve_formal(_sale(answer).model_dump_json(), _SALE))
    assert not result["solved"]


def test_a_chain_ending_on_the_asked_value_is_unchanged() -> None:
    setup = {
        "givens": [
            {"symbol": "m", "value": "2", "unit": "kg", "quote": "2 kg"},
            {"symbol": "F", "value": "6", "unit": "N", "quote": "6 N"},
            {"symbol": "t", "value": "4", "unit": "s", "quote": "4 s"},
        ],
        "unknowns": [{"symbol": "a", "unit": "m/s^2"}, {"symbol": "v", "unit": "m/s"}],
        "equations": ["a=F/m", "v=a*t"],
        "asked": [{"symbol": "v", "unit": "m/s", "answer": 12}],
    }
    question = "A 2 kg block starts at rest. A 6 N net force acts for 4 s. Find its speed."
    result = json.loads(solve_formal(json.dumps(setup), question))
    assert [(found["symbol"], found["value"]) for found in result["answers"]] == [("v", 12.0)]


def _formal_ctx(line: str, locale: str = "en") -> StreamContext:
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
    read: asyncio.Future[TurnDecision | None] = asyncio.get_event_loop().create_future()
    read.set_result(TurnDecision(live=False, think=False, subject="maths"))
    ctx.live_read = read  # type: ignore[assignment]
    return ctx


async def _rebuilt(
    monkeypatch: pytest.MonkeyPatch, ctx: StreamContext, currency: str, reply: str
) -> str:
    """The reply to an 80-off-25% sale question, rebuilt by the server and then put in the
    reply's language by the last pass, as finalize runs them."""

    async def setup(*args: Any, **kwargs: Any) -> FormalProblem:
        return FormalProblem(
            givens=[
                Given(symbol="p0", value="80", unit=f"currency:{currency}", quote=f"80 {currency}"),
                Given(symbol="r", value="25", unit="%", quote="25%"),
            ],
            unknowns=[Unknown(symbol="p1", unit=f"currency:{currency}")],
            asked=[Asked(symbol="p1", unit=f"currency:{currency}", answer=60)],
            relations=[
                PercentageChange(
                    kind="percentage_change",
                    before="p0",
                    after="p1",
                    rate="r",
                    direction="decrease",
                    quote="25%",
                )
            ],
        )

    monkeypatch.setattr(formal_read, "read_math_setup", setup)
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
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
    state.text = await formal_turn.attach_formal(state)
    return localize_working_pass(state)


async def test_a_rebuilt_layout_is_in_the_question_s_language(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Turn 126: an Amharic percent question asking Amharic headings got English ones, after
    Spanish lines that named Spanish."""
    question = _TURNS["126"]["question"]
    ctx = _formal_ctx(question)
    ctx.recent_messages = [
        {"role": "user", "content": "Muestra el cálculo con encabezados en español."},
        {"role": "user", "content": question},
    ]
    reply = "**ስሌት**\n\n$p_1 = 80 \\times 0.75 = 60$\n\n**መልስ**\n\n```answer\n60 ዩሮ\n```"
    text = await _rebuilt(monkeypatch, ctx, "ዩሮ", reply)
    assert "**የተሰጠ**" in text and "**መልስ**" in text
    assert not re.search(r"\*\*(?:Given|Required|Solution|Substitution|Answer)\*\*", text)


async def test_a_rebuilt_layout_follows_the_message_not_the_app_s_language(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An English question from a French app is laid out in English (review of #3109)."""
    question = "What does an 80 euro jacket cost after a 25% discount?"
    ctx = _formal_ctx(question, locale="fr")
    reply = "**Working**\n\n$p_1 = 80 \\times 0.75 = 60$\n\n**Answer**\n\n```answer\n60 euro\n```"
    text = await _rebuilt(monkeypatch, ctx, "euro", reply)
    assert "**Given**" in text and "**Answer**" in text
    assert "**Required**" in text
    assert not re.search(r"\*\*(?:Données|Inconnue|Réponse)\*\*", text)


# The student chat round of the same day: follow-ups in one long chat.
_CHAT: dict[str, dict[str, Any]] = json.loads(
    (Path(__file__).parent / "worked_fixtures" / "student_chat_cards_2026_12_17.json").read_text()
)


@pytest.mark.parametrize(
    ("turn", "card"),
    [
        # "What if I genuinely double the absolute temperature?" after "Give three
        # significant figures": its working's 4.00 L.
        ("93", r"4.00\,\mathrm{L}"),
        # "Can we do it by counting moles first?" after 25.0 mL of 2.00 M: 0.400 M.
        ("107", r"c = 0.400\,\mathrm{mol/L}"),
        ("133", r"n = 0.500\,\mathrm{mol}"),  # "I need three significant figures"
        ("135", r"n = 0.5\,\mathrm{mol}"),  # "measured as 9 g, one significant figure"
    ],
)
def test_a_follow_up_s_card_is_graded_by_the_problem_it_continues(turn: str, card: str) -> None:
    saved = _CHAT[turn]
    recent = [{"role": "user", "content": line} for line in saved["earlier"]]
    ctx = SimpleNamespace(
        user_message_content=saved["question"],
        verified_subject=None,
        photo_uncertain=None,
        live_read=_read_as("chemistry"),
        recent_messages=[*recent, {"role": "user", "content": saved["question"]}],
    )
    shown = format_card_numbers(SimpleNamespace(text=saved["reply"], ctx=ctx))  # type: ignore[arg-type]
    assert re.findall(r"```answer\n(.*?)```", shown, re.S)[-1].strip().endswith(card)


def _prior(lines: list[str]) -> list[tuple[str, str]]:
    return [("user", line) for line in lines]


def test_an_english_line_after_back_to_english_is_english() -> None:
    """Turn 266 got the earlier Amharic turns' headings after "Back to English"."""
    saved = _CHAT["266"]
    prior = _prior(["ስሌቱን በአማርኛ ርዕሶች አሳየኝ።", *saved["earlier"]])
    assert message_reply_language(saved["question"], prior, None) == "en"


def test_a_line_naming_its_own_language_is_that_language() -> None:
    """Turn 126: an Amharic question asking Amharic headings, after Spanish lines naming
    Spanish."""
    prior = _prior(["Muestra el cálculo con encabezados en español."])
    assert message_reply_language(_TURNS["126"]["question"], prior, None) == "am"


@pytest.mark.parametrize(
    ("query", "prior"),
    [
        # A language named for the reply stays the user's choice.
        ("What is the boiling point of water?", ["Reply in Spanish from now on."]),
        ("How do you say thank you in Spanish?", []),
        ("Explain photosynthesis in Amharic please", []),
    ],
)
def test_a_language_named_for_another_reply_gives_no_plain_language(
    query: str, prior: list[str]
) -> None:
    assert message_reply_language(query, _prior(prior), None) is None
