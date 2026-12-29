"""What the model worked out reaches the student unchanged: from asking 100 algebra word
problems (2026-12-28), where every raw reply below was right and the finishing steps were not."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import cast

import pytest

from app.modules.chat.finalize.finalize_passes import FinalizeState
from app.modules.chat.finalize.finalize_subjects import check_working
from app.modules.chat.precision_reply import rounded_again
from app.modules.chat.transport.stream_accum import StreamAccum
from app.modules.chat.worked.worked_answers import WorkedLayout
from app.modules.chat.worked.worked_stream import ReplyFilter
from app.modules.chat.worked.working_pass import checked_working
from app.services.stem.answer_check import read_verified_value
from app.services.stem.rounding_rule import RULE, asked_precision, for_card


def _streamed(reply: str) -> tuple[ReplyFilter, str]:
    accum = StreamAccum()
    reply_filter = ReplyFilter(accum, WorkedLayout())
    accum.shown.append(reply_filter.feed(reply))
    accum.shown.append(reply_filter.flush())
    return reply_filter, "".join(accum.shown)  # as it ends, a block laid out again included


def _saved(question: str, records: str) -> str:
    _, text = _streamed(f"```worked\n{records}\n```")
    return checked_working(
        text, question, school=True, laid_out=True, answers_only=True, decimal_comma=False
    )


def _cards(text: str) -> list[str]:
    parts = text.split("```answer\nverified: false\n")[1:]
    return [part.split("\n```", 1)[0] for part in parts]


@pytest.mark.parametrize(
    "card",
    [
        r"a_1 = 23,\quad a_2 = 25,\quad a_3 = 27,\quad a_4 = 29",
        r"n = 25,\quad n+1 = 26",
        r"(n, n+1) = (10, 11),\quad (n, n+1) = (11, 12)",
    ],
)
def test_a_card_of_several_values_is_never_read_as_one(card: str) -> None:
    """Read as a_1 = 29 and n = 26, the server wrote its own first value over the last."""
    assert read_verified_value(f"verified: false\n{card}") is None


@pytest.mark.parametrize("card", [r"x = \frac{1}{2} = 0.5", "x = 1,234 = 1234", "x = 2, x = -2"])
def test_one_unknowns_values_are_still_read(card: str) -> None:
    read = read_verified_value(f"verified: false\n{card}")
    assert read is not None and read.label == "x"


def test_every_answer_of_the_layout_stays_on_the_card() -> None:
    question = "Two consecutive page numbers have a product of 650. Find the page numbers."
    records = """ask: n | smaller page number
step: n(n+1) = 650
step: n = 25 | take the positive root
answer: n | 25
answer: n+1 | 26"""
    [card] = _cards(_saved(question, records))
    assert "n = 25" in card and "n+1 = 26" in card


def test_unknowns_solved_together_keep_the_order_they_were_worked_in() -> None:
    question = "A teller has 160 bills in tens and fifties worth 1760 dollars. How many of each?"
    records = """ask: x | number of 10-dollar bills
ask: y | number of 50-dollar bills
step: x + y = 160
step: 10x + 50y = 1760
step: y = 4
step: x = 160 - 4
step: x = 156
answer: x | 156
answer: y | 4"""
    text = _saved(question, records)
    assert text.index("$y = 4$") < text.index("x = 160 - 4")
    [card] = _cards(text)
    assert "x = 156" in card and "y = 4" in card


@pytest.mark.parametrize(
    ("unit", "value", "places"),
    [
        ("pound", r"a = 31\,\mathrm{lb}", 0),
        ("pound", r"a = 31\,\mathrm{pounds}", 0),
        ("student", r"N = 116\,\mathrm{students}", 0),
        ("metre", r"h = 12\,\mathrm{m}", 0),
        ("pound", r"r = 3.25\,\mathrm{lb/ft}", -1),
        ("cm", r"C = 13\,\mathrm{cm}", 0),
        ("cm", r"A = 12.57\,\mathrm{cm²}", -1),
        ("cm", r"A = 12.57\,\mathrm{cm}^{2}", -1),
        ("pound", r"p = 2.50\,\mathrm{dollars}", -1),
        ("hundred", r"N = 1234\,\mathrm{students}", -1),
    ],
)
def test_the_nearest_unit_rounds_the_cards_in_that_unit(unit: str, value: str, places: int) -> None:
    asked = asked_precision(f"How many {unit}s? Round your answers to the nearest {unit}.")
    assert for_card(asked, value).places == places


def test_a_value_worked_from_rounded_ones_is_no_slip() -> None:
    question = (
        "Scores of 20,000 students are normal with mean 85 and standard deviation 5. "
        "How many scored between 90 and 95?"
    )
    records = """ask: n | number of students
step: P = 0.97725 - 0.841345
step: P = 0.135905
step: n = 0.135905 \\times 20000
step: n = 2718.104
answer: n | 2718 | students"""
    assert "does not follow" not in _saved(question, records)


def test_a_solution_that_stops_at_its_givens_is_asked_for_again() -> None:
    givens = "```worked\ngiven: N | 100 | | upper limit\ngiven: q_7 | 5 | | quotient\n```"
    assert _streamed(givens)[0].malformed_worked_block
    assert _streamed("Let us solve it step by step.\n\n" + givens)[0].malformed_worked_block
    assert not _streamed(givens + "\n\nThe number is 35.")[0].malformed_worked_block
    solved = givens.replace("\n```", "\nanswer: n | 35\n```")
    assert not _streamed(solved)[0].malformed_worked_block


def test_working_under_a_plain_answer_heading_stays_working() -> None:
    """Asked for a worked block, the model wrote Markdown: its steps are no answers."""
    reply = "**Answer**\n\n$x + 2 = 5$\n$x = 5 - 2$\n$x = 3$"
    state = SimpleNamespace(
        text=reply,
        server_text=False,
        was_cancelled=False,
        settings=SimpleNamespace(stem_solve_timeout_seconds=10.0),
        ctx=SimpleNamespace(
            verified_subject=None,
            solver_unverified=None,
            user_message_content="Solve x + 2 = 5",
            worked=WorkedLayout(),
            worked_layouts=(),
        ),
    )
    text = asyncio.run(check_working(cast(FinalizeState, state)))
    assert _cards(text) == ["x = 3"]


def test_asks_worked_out_of_order_never_swap_their_cards() -> None:
    """The exterior angle, asked last, is worked first: its card stood under "(a) Number of
    sides"."""
    question = "Find the number of sides, the sum of its interior angles and each exterior angle."
    records = """required: n | number of sides
required: S | sum of interior angles
required: E | each exterior angle
formula: Exterior angle | E = 180^\\circ - I
substitution: E = 180^\\circ - 150^\\circ
formula: Number of sides | n = \\frac{360^\\circ}{E}
substitution: n = \\frac{360}{30}
formula: Sum of interior angles | S = n \\times I
substitution: S = 12 \\times 150
answer: n | 12
answer: S | 1800 | °
answer: E | 30 | °"""
    text = _saved(question, records)
    assert "**(a)" not in text
    assert text.index("E = 180") < text.index("n = \\frac{360")
    [card] = _cards(text)
    assert all(value in card for value in ("n = 12", "S = 1800", "E = 30"))


@pytest.mark.parametrize("word", ["hundred", "ten", "town", "pound"])
def test_a_nearest_no_card_can_take_is_no_new_card(word: str) -> None:
    prior = "```answer\nverified: true\nN = 3456.78\n```"
    assert rounded_again(f"Round it to the nearest {word}", prior) is None


def test_the_nearest_town_is_no_precision() -> None:
    question = "She rides 12.5 km to the nearest town in 0.75 h. Find her speed{}."
    assert asked_precision(question.format(" to 3 significant figures")).figures == 3
    assert asked_precision(question.format("")) == RULE
    # A unit's name that is a place too ("barn") gives way to the figures asked.
    barn = question.replace("town", "barn").format(" to 3 significant figures")
    assert asked_precision(barn).figures == 3
