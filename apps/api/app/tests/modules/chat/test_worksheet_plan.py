"""A message of labelled questions is planned question by question, whatever its labels.

Three physics problems numbered 1 to 3 were one request, ten were one with the last three
answers in part (h), and one problem's parts 1 to 4 were two unrelated requests (2026-12-25).
"""

from __future__ import annotations

import time
from collections.abc import Callable

import pytest

from app.modules.chat.turn_prep.intents import plan_turn
from app.modules.chat.turn_prep.worksheet import read_worksheet
from app.modules.turn_reading.question_outline import MAX_QUESTIONS, question_outline

_PROBLEMS = (
    "A car goes 300 m in 10 s. What is its speed?",
    "A 2 kg box is pushed with 10 N. What is its acceleration?",
    "A 5 kg rock falls 3 m. How much energy does it lose?",
    "A wave has frequency 5 Hz and wavelength 2 m. What is its speed?",
    "A 12 V battery drives a 4 ohm resistor. What is the current?",
    "A 3 kg cart moves at 4 m/s. What is its momentum?",
    "A force of 20 N moves a crate 5 m. What is the work done?",
    "A 60 W bulb runs for 10 s. How much energy does it use?",
    "A spring with k = 200 N/m is stretched 0.1 m. What is the force?",
    "A lens has focal length 10 cm and an object at 30 cm. Where is the image?",
)
_EQUATIONS = ("x + 5 = 7", "2x = 10", "3x - 4 = 11", "x/2 = 6", "5x = 45", "x - 9 = 1")
_BALL = "A 2 kg ball is dropped from a height of 20 m."
_ROMAN = "i ii iii iv v vi vii viii ix x".split()
_STYLES: dict[str, Callable[[int], str]] = {
    "1.": lambda index: f"{index + 1}.",
    "1)": lambda index: f"{index + 1})",
    "**1.**": lambda index: f"**{index + 1}.**",
    "a.": lambda index: f"{chr(97 + index)}.",
    "(a)": lambda index: f"({chr(97 + index)})",
    "i.": lambda index: f"{_ROMAN[index]}.",
    "(i)": lambda index: f"({_ROMAN[index]})",
    "Q1.": lambda index: f"Q{index + 1}.",
    "Question 1:": lambda index: f"Question {index + 1}:",
}


def _labelled(questions: tuple[str, ...], style: str, joined: str = "\n") -> str:
    return joined.join(f"{_STYLES[style](at)} {words}" for at, words in enumerate(questions))


@pytest.mark.parametrize("count", [3, 6, 10])
@pytest.mark.parametrize("style", _STYLES)
def test_separate_problems_are_each_a_request(style: str, count: int) -> None:
    plan = plan_turn(_labelled(_PROBLEMS[:count], style))

    assert plan.several_requests
    assert plan.texts() == _PROBLEMS[:count]


@pytest.mark.parametrize("labels", ["1w3", "1b3", "1a3", "134", "122", "456"])
def test_a_mislabelled_run_is_still_its_questions(labels: str) -> None:
    message = "\n".join(
        f"{label}. {words}" for label, words in zip(labels, _PROBLEMS, strict=False)
    )

    assert plan_turn(message).texts() == _PROBLEMS[:3]


def test_labels_run_on_one_line() -> None:
    assert plan_turn("1. What is 2+2? 2. What is 3+3? 3. What is 5+5?").texts() == (
        "What is 2+2?",
        "What is 3+3?",
        "What is 5+5?",
    )


@pytest.mark.parametrize("style", ["1.", "(a)", "i."])
def test_equations_take_the_order_before_them(style: str) -> None:
    plan = plan_turn("Solve the following equations:\n" + _labelled(_EQUATIONS, style))

    assert plan.texts() == tuple(f"Solve {equation}" for equation in _EQUATIONS)
    assert {part.kind for part in plan.parts} == {"solve"}


def test_an_order_no_verb_list_holds_is_a_question_beside_others() -> None:
    message = "1. What is osmosis?\n2. State Newton's first law\n3. Differentiate x^3 + 2x"

    assert len(plan_turn(message).parts) == 3


def test_a_question_keeps_its_own_parts() -> None:
    message = (
        "1. A car starts from rest and accelerates at 2 m/s^2 for 5 s.\n(a) Find its final "
        "speed.\n(b) Find the distance.\n2. A 3 kg box is pushed with 12 N.\n(a) Find its "
        "acceleration.\n(b) Find its speed after 4 s."
    )
    outline = question_outline(message)

    assert outline is not None
    assert [[part.label for part in item.parts] for item in outline.items] == [["a", "b"]] * 2
    first, second = plan_turn(message).texts()
    assert first.startswith("A car") and first.endswith("(b) Find the distance.")
    assert second.startswith("A 3 kg box") and second.endswith("after 4 s.")


def test_a_question_about_the_facts_before_it_carries_them() -> None:
    plan = plan_turn(
        "1. A 3 kg cart moves at 4 m/s. What is its momentum?\n2. What is its kinetic energy?\n"
        "3. Solve 2x = 8."
    )

    assert plan.parts[1].text == "A 3 kg cart moves at 4 m/s. What is its kinetic energy?"
    assert [part.label for part in plan.parts] == ["1", "2", "3"]


def test_a_question_that_uses_an_answer_is_its_own_without_the_facts() -> None:
    uses = "Using your answer from question 1, find the force that stops it in 2 s."
    plan = plan_turn(f"1. A 3 kg cart moves at 4 m/s. What is its momentum?\n2. {uses}")

    assert plan.parts[1].text == uses


@pytest.mark.parametrize("style", ["1.", "(a)"])
def test_more_parts_than_a_working_letters_are_questions_with_the_facts(style: str) -> None:
    asks = tuple(f"Find its speed after {second} s." for second in range(1, 11))
    plan = plan_turn(f"{_BALL}\n{_labelled(asks, style)}")

    assert plan.worksheet
    assert plan.texts() == tuple(f"{_BALL} {ask}" for ask in asks)


def test_a_mistyped_label_is_shown_as_the_one_it_stands_for() -> None:
    message = "\n".join(f"{at}. {words}" for at, words in zip("1w3", _PROBLEMS, strict=False))

    assert [part.label for part in plan_turn(message).parts] == ["1", "2", "3"]


@pytest.mark.parametrize("style", ["1.", "i.", "Q1."])
def test_numbered_parts_of_one_problem_are_its_parts(style: str) -> None:
    asks = ("Find the time to land.", "Find the final speed.", "Find its momentum then.")
    message = f"{_BALL}\n{_labelled(asks, style)}"

    plan = plan_turn(message)
    assert not plan.several_requests
    assert plan.questions() == asks


def test_numbered_parts_each_solved_carry_the_setup() -> None:
    plan = plan_turn(
        "A rectangle has sides 3 cm and 4 cm.\n1. What is the area?\n2. What is the perimeter?"
    )

    assert plan.one_problem
    assert plan.questions() == ("What is the area?", "What is the perimeter?")


def test_what_was_said_before_separate_questions_is_their_context() -> None:
    plan = plan_turn("I'm in 9th grade.\n1. What is osmosis?\n2. What is mitosis?")

    assert plan.context == "I'm in 9th grade."
    assert len(plan.parts) == 2


@pytest.mark.parametrize(
    "message",
    [
        # One question's lettered parts, its facts before them, in the first, or in a figure.
        f"{_BALL} (a) Find the time to land. (b) Find its speed.",
        f"{_BALL}\n(a) Find its speed.\n(b) Using your answer from (a), find its energy.",
        "(a) What is the molar mass of NH3? (b) How many moles are in 34 g of it?",
        "A train has a constant acceleration of 0.5 m/s2\na) What is its speed after 15 s?\n"
        "b) What time would it take to reach 25 m/s?",
        "From the graph of Fig 2.15\na) Calculate the acceleration.\nb) What is the slope?",
        # Answers to choose from.
        "What is the SI unit of force?\nA) joule\nB) newton\nC) watt\nD) pascal",
        # The list is used for something else.
        "Translate these to French:\n1. What time is it?\n2. Where is the station?",
        "Build me a page that does this:\n1. Find the user by id\n2. Show their orders",
        "I got these wrong, make me a study plan:\n1. What is torque?\n2. What is inertia?",
        "Here's my recipe, is it healthy?\n1. Preheat the oven to 180.\n2. Mix the flour.",
        "Which should I buy?\n1. MacBook Air\n2. ThinkPad",
        "Mum's bread:\n1. Add the yeast\n2. Knead the dough\n3. Add the flour\n4. Bake",
        # It asks nothing.
        "my list today:\n1. buy milk\n2. call mom\n3. gym",
        "1. Paris\n2. b\n3. 42",
        "In part (a) I got 5 m/s, how do I do part (b)?",
        "```\n1. What is x?\n2. What is y?\n```",
    ],
)
def test_other_labelled_text_stays_whole(message: str) -> None:
    assert not plan_turn(message).multi


def test_more_questions_than_the_limit_stay_whole() -> None:
    asks = tuple(f"What is {number} + 1?" for number in range(MAX_QUESTIONS + 1))
    message = "\n".join(f"{at}. {ask}" for at, ask in enumerate(asks, start=1))

    assert not plan_turn(message).multi
    assert len(plan_turn(message.rsplit("\n", 1)[0]).parts) == MAX_QUESTIONS


@pytest.mark.parametrize(
    "order, first",
    [
        ("Solve the following equations over the reals:", "Solve x^2+1=0 over the reals"),
        ("Solve for x:", "Solve x^2+1=0 for x"),
        ("Solve these:", "Solve x^2+1=0"),
    ],
)
def test_an_order_keeps_how_to_answer(order: str, first: str) -> None:
    """Without its "over the reals" the first was solved as ±i (review of #3244)."""
    assert plan_turn(f"{order}\n(a) x^2+1=0\n(b) x^2-4=0").texts()[0] == first


def test_a_condition_said_above_the_order_keeps_the_list_whole() -> None:
    message = "Work over the reals.\nSolve:\n(a) x^2+1=0\n(b) x^2-4=0"

    assert not plan_turn(message).several_requests


def test_a_new_time_leans_on_the_question_before() -> None:
    plan = plan_turn(
        "1. A car starts from rest and accelerates at 2 m/s^2. Find its speed after 3 s.\n"
        "2. What is its speed after 5 s?\n3. Solve 2x=8."
    )

    assert "2 m/s^2" in next(part.text for part in plan.parts if "5 s" in part.text)


def test_any_spaces_stand_before_a_label_inside_a_line() -> None:
    plan = plan_turn("1. What is 2+2? 2. What is 3+3?  3. What is 4+4? \t4. What is 5+5?")

    assert len(plan.parts) == 4


@pytest.mark.wall_clock
def test_many_labels_are_read_quickly() -> None:
    text = "A ball is dropped from 20 m.\n" + " (a) x? (b) y?\n" * 2000
    started = time.process_time()
    read_worksheet(text)

    assert time.process_time() - started < 0.5
