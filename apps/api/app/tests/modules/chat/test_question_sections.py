"""A worksheet's reply: each section held to its own question, under its own label.

One solve stood for the whole reply, so question 1's answers were carded again under question
2, the others got no card, and none kept the student's number (live, 2026-12-25).
"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any

import pytest

from app.core import readings
from app.core.config import Settings
from app.modules.chat.finalize.finalize_subjects import card_left_answers
from app.modules.chat.finalize.request_sections import check_question_sections, label_sections
from app.modules.chat.prompt_constants.multi_part import multi_part_contract
from app.modules.chat.turn_prep.intents import plan_turn
from app.modules.chat.turn_prep.reading import read_turn_message
from app.modules.chat.whole_question import answers_with
from app.modules.chat.worked.card_numbers import format_card_numbers
from app.services.stem.answer_fence import VERIFIED_ANSWER_MARKER
from app.services.subjects import dispatch
from app.services.subjects.dispatch import LabelledQuestions, build_subject_augmentation
from app.services.worked_parts import answers_in_sections
from app.tests.behavior.cases import Case, Expect
from app.tests.behavior.finalize_probe import finalize_reply
from app.tests.behavior.harness import route_case

_SETTINGS = Settings.model_validate({})
_CAR = "A car goes 300 m in 10 s. What is its speed?"
_WAVE = "A wave has frequency 5 Hz and wavelength 2 m. What is its speed?"
_CIRCLE = "Find the area of a circle with radius 7 cm."


def _labelled(*labels: str) -> LabelledQuestions:
    return LabelledQuestions(labels, answers_with)


async def _state(message: str, reply: str, **changes: Any) -> Any:
    """A finalize state for ``message``, its questions read and solved as a turn does."""
    readings.begin_turn()
    await read_turn_message(message, [], _SETTINGS)
    plan = plan_turn(message)
    solved = await build_subject_augmentation(
        message,
        _SETTINGS,
        parts=tuple(part.text if part.kind == "solve" else "" for part in plan.parts),
        worksheet=_labelled(*(part.shown_label for part in plan.parts)),
    )
    ctx = SimpleNamespace(
        user_message_content=message, verified_subject=solved.verified, photo_uncertain=False
    )
    fields = {"server_text": False, "was_cancelled": False, "settings": _SETTINGS, **changes}
    return SimpleNamespace(text=reply, ctx=ctx, **fields)


def _section(text: str, label: str) -> str:
    return text.split(f"### {label}. ", 1)[1].split("\n### ", 1)[0]


@pytest.mark.asyncio
async def test_each_section_gets_its_own_questions_card(thread_sympy_executor: None) -> None:
    state = await _state(
        f"1. {_CAR}\n2. What is osmosis?\n3. {_WAVE}",
        "### Car\n\n$v = 30$\n\n**Answer**\n$30\\ \\text{m/s}$\n\n---\n\n### Osmosis\n\nWater "
        "moves.\n\n---\n\n### Wave\n\n$v = 10$\n\n**Answer**\n$10\\ \\text{m/s}$",
    )

    text = label_sections(state, await check_question_sections(state))

    assert VERIFIED_ANSWER_MARKER in _section(text, "1") and "30\\," in _section(text, "1")
    assert "```" not in _section(text, "2")
    assert VERIFIED_ANSWER_MARKER in _section(text, "3") and "10\\," in _section(text, "3")
    assert text.count(VERIFIED_ANSWER_MARKER) == 2
    assert text.count("\n---\n") == 2


@pytest.mark.asyncio
async def test_a_reply_with_a_question_missing_is_matched_by_its_labels(
    thread_sympy_executor: None,
) -> None:
    state = await _state(
        f"1. {_CAR}\n2. What is osmosis?\n3. {_WAVE}",
        "### 1. Car\n\n**Answer**\n$30\\ \\text{m/s}$\n\n### 3. Wave\n\n**Answer**\n"
        "$10\\ \\text{m/s}$",
    )

    text = await check_question_sections(state)

    assert "10\\," in _section(text, "3") and "30\\," not in _section(text, "3")


@pytest.mark.asyncio
async def test_sections_that_name_no_question_are_left_as_written(
    thread_sympy_executor: None,
) -> None:
    reply = "### Everything\n\n$30\\ \\text{m/s}$"
    state = await _state(f"1. {_CAR}\n2. {_WAVE}", reply)

    assert await check_question_sections(state) == reply
    assert label_sections(state, reply) == reply


@pytest.mark.asyncio
async def test_a_stopped_reply_adds_nothing_to_its_unfinished_section(
    thread_sympy_executor: None,
) -> None:
    reply = "### 1. Car\n\n**Answer**\n$30\\ \\text{m/s}$\n\n### 2. Wave\n\nThe wave"
    state = await _state(f"1. {_CAR}\n2. {_WAVE}", reply, was_cancelled=True)

    text = await check_question_sections(state)

    assert VERIFIED_ANSWER_MARKER in _section(text, "1")
    assert _section(text, "2") == "Wave\n\nThe wave"


@pytest.mark.asyncio
async def test_an_answer_nothing_solved_gets_a_card_too(thread_sympy_executor: None) -> None:
    state = await _state(
        "1. What is osmosis?\n2. A 5 kg rock falls 3 m. How much energy does it lose?",
        "### Osmosis\n\nWater moves.\n\n### Rock\n\n**Answer**\n$147.15\\ \\text{J}$",
    )

    assert "```answer\nverified: false\n147.15" in card_left_answers(state)


@pytest.mark.asyncio
async def test_a_card_is_rounded_by_its_own_question(thread_sympy_executor: None) -> None:
    """Beside a chemistry question the circle's 154 was carded 150."""
    card = "```answer\nverified: false\n154\\ \\text{cm}^2\n```"
    state = await _state(
        f"1. Balance H2 + O2 -> H2O\n2. {_CIRCLE}",
        f"### 1. Water\n\nBalanced.\n\n### 2. Circle\n\n$A = 154$\n\n**Answer**\n\n{card}",
    )

    assert "\n154\\" in format_card_numbers(state)


@pytest.mark.asyncio
async def test_all_solved_is_the_servers_reply_under_the_labels(
    thread_sympy_executor: None,
) -> None:
    solved = await build_subject_augmentation(
        "",
        _SETTINGS,
        parts=("Solve x + 5 = 7", "Solve 2x = 10"),
        worksheet=_labelled("1.", "2."),
    )

    assert solved.direct_text is not None
    assert "x = 2" in _section(solved.direct_text, "1")
    assert "x = 5" in _section(solved.direct_text, "2")
    assert "(a)" not in solved.direct_text


@pytest.mark.asyncio
async def test_a_solve_still_running_at_the_shared_limit_is_the_models(
    thread_sympy_executor: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    solve = dispatch.build_subject_augmentation
    monkeypatch.setattr(dispatch, "_QUESTIONS_TIMEOUTS", 1)

    async def slow_wave(text: str, *args: Any, **kwargs: Any) -> Any:
        if text == _WAVE:
            await asyncio.sleep(60)
        return await solve(text, *args, **kwargs)

    monkeypatch.setattr(dispatch, "build_subject_augmentation", slow_wave)
    settings = _SETTINGS.model_copy(update={"stem_solve_timeout_seconds": 2})
    solved = await solve("", settings, parts=(_CAR, _WAVE), worksheet=_labelled("1.", "2."))

    assert solved.verified is not None and solved.verified.solved_questions == (0,)
    assert solved.direct_text is None


def test_the_contract_lists_the_questions_under_their_labels() -> None:
    contract = multi_part_contract(plan_turn(f"4. {_CAR}\n5. {_WAVE}"), [])

    assert f'4. "{_CAR}"' in contract and f'5. "{_WAVE}"' in contract


@pytest.mark.parametrize("labels", [("(a)", "(b)", "(c)"), ("1.", "2.", "3.")])
@pytest.mark.asyncio
async def test_a_turn_keeps_what_solved_each_question(labels: tuple[str, ...]) -> None:
    """The lettered list's results were dropped: one answers no whole list (2026-12-25)."""
    asks = ("What is the molar mass of H2O?", "What is osmosis?", "Solve 2x + 1 = 9")
    message = "\n".join(f"{label} {ask}" for label, ask in zip(labels, asks, strict=True))
    route = await route_case(Case("labelled", "math", message, Expect(), ""))

    assert route.context.verified_subject.solved_questions == (0, 2)


@pytest.mark.asyncio
async def test_a_result_that_answers_part_of_its_question_is_not_kept(
    thread_sympy_executor: None,
) -> None:
    solved = await build_subject_augmentation(
        "",
        _SETTINGS,
        parts=(_CAR, _WAVE),
        worksheet=LabelledQuestions(("1.", "2."), lambda question, _block: question == _WAVE),
    )

    assert solved.verified is not None and solved.verified.solved_questions == (1,)


@pytest.mark.asyncio
async def test_a_title_left_plain_beside_headings_becomes_one(thread_sympy_executor: None) -> None:
    state = await _state(
        f"1. {_CAR}\n2. {_WAVE}\n3. What is osmosis?",
        "1. Car\n\n**Answer**\n$30\\ \\text{m/s}$\n\n---\n\n### 2. Wave\n\n**Answer**\n"
        "$10\\ \\text{m/s}$\n\n---\n\n### 3. Osmosis\n\n1. Water moves.\n\n2. It evens out.",
    )

    text = await check_question_sections(state)

    assert VERIFIED_ANSWER_MARKER in _section(text, "1")
    assert text.count("### ") == 3


_THREE = f"1. {_CAR}\n2. {_WAVE}\n3. What is osmosis?"


async def test_a_worksheet_partly_solved_is_never_answered_by_its_first_question() -> None:
    message = "1. Solve x + 5 = 7\n2. Solve sin(x)*e^x = x^7 + log(x)"
    route = await route_case(Case("partly", "math", message, Expect(), ""))

    assert not route.instant


@pytest.mark.parametrize(
    "reply",
    [
        # A label that says another place than its order.
        "### 2. Wave speed\n\n10 m/s\n\n### Car speed\n\n30 m/s\n\n### 3. Osmosis\n\nWater.",
        # A question skipped, the others unlabelled.
        "### Wave speed\n\n10 m/s\n\n### Osmosis\n\nWater.",
    ],
)
async def test_a_reply_whose_sections_are_unclear_claims_no_result(
    thread_sympy_executor: None, reply: str
) -> None:
    scene = "\n\n```simulation\n{}\n```"

    text = await check_question_sections(await _state(_THREE, reply + scene))

    assert VERIFIED_ANSWER_MARKER not in text and "simulation" not in text


async def test_a_line_of_working_titles_no_question(thread_sympy_executor: None) -> None:
    reply = (
        "### 1. Car speed\n\n1. Distance is 300 m.\n\n2. Speed is distance over time.\n\n"
        "**Answer**\n$30\\ \\text{m/s}$\n\n### 3. Osmosis\n\nWater."
    )

    text = await check_question_sections(await _state(_THREE, reply))

    assert "### 2." not in text and "10" not in text


async def test_a_title_above_the_sections_and_a_summary_below_are_neither(
    thread_sympy_executor: None,
) -> None:
    reply = (
        "## Worksheet\n\n### 1. Car\n\n**Answer**\n$30\\ \\text{m/s}$\n\n### 2. Wave\n\n"
        "**Answer**\n$10\\ \\text{m/s}$\n\n### 3. Osmosis\n\nWater.\n\n### Summary\n\nDone."
    )
    text = await check_question_sections(await _state(_THREE, reply))

    assert text.count(VERIFIED_ANSWER_MARKER) == 2
    assert text.endswith("### Summary\n\nDone.")


async def test_a_picture_the_model_drew_for_an_unsolved_question_goes(
    thread_sympy_executor: None,
) -> None:
    reply = (
        "### 1. Car\n\n30\n\n### 2. Wave\n\n10\n\n### 3. Osmosis\n\n"
        "```simulation\n{}\n```\n\nWater."
    )
    text = await check_question_sections(await _state(_THREE, reply))

    assert "simulation" not in _section(text, "3") and "Water." in _section(text, "3")


@pytest.mark.parametrize(
    "title",
    ["**2. Mitosis**", "Q2 Mitosis", "Question 2 - Mitosis", "**2.** Mitosis", "2) Mitosis"],
)
async def test_a_heading_shows_its_label_once(thread_sympy_executor: None, title: str) -> None:
    message = "1. What is osmosis?\n2. What is mitosis?"
    reply = f"### 1. Osmosis\n\nWater.\n\n### {title}\n\nCells divide."

    text = label_sections(await _state(message, reply), reply)

    assert "### 2. Mitosis\n" in text


@pytest.mark.parametrize(
    ("question", "heading"),
    [
        ("A ball of mass 3 kg moves along the road at 4.5 m/s. Find its energy.", "Find its energy."),
        ("A car goes 300 m in 10 s along a very straight road. What is its speed? (3 marks)", "What is its speed?"),
        ("Find the kinetic energy of a ball of mass 3 kg moving at a speed of 4.5 m/s.", "Find the kinetic energy of a ball of mass 3 kg moving at a …"),
    ],
)  # fmt: skip
def test_a_server_heading_is_a_whole_thought(question: str, heading: str) -> None:
    text = answers_in_sections(["1."], [question], ["x"])

    assert text.splitlines()[0] == f"### 1. {heading}"


async def test_a_saved_worksheet_is_checked_and_labelled_by_question(
    thread_sympy_executor: None,
) -> None:
    """Through every finalize pass: the wrong card goes, each question keeps its own."""
    reply = (
        "### 1. Car\n\n**Answer**\n```answer\n35 m/s\n```\n\n---\n\n### 2. Wave\n\n"
        "**Answer**\n$10\\ \\text{m/s}$\n\n---\n\n### 3. Osmosis\n\nWater moves."
    )
    _route, text = await finalize_reply(_THREE, reply)

    assert "30" in _section(text, "1") and "35 m/s\n" not in _section(text, "1")
    assert "10" in _section(text, "2") and "answer" not in _section(text, "3")


async def test_a_mistyped_label_the_model_copied_is_its_places_question(
    thread_sympy_executor: None,
) -> None:
    message = f"1. {_CAR}\nw. {_WAVE}\n3. What is osmosis?"
    reply = "### 1. Car\n\n30 m/s\n\n### w. Wave\n\n10 m/s\n\n### 3. Osmosis\n\nWater."

    text = label_sections(await _state(message, reply), reply)

    assert "### 2. Wave" in text and "w." not in text
