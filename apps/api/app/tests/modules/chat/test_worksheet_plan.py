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
from app.modules.turn_reading.question_kinds import asks_in_words
from app.modules.turn_reading.question_outline import MAX_QUESTIONS, question_outline
from app.tests.behavior.cases import Case, Expect
from app.tests.behavior.harness import route_case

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


@pytest.mark.parametrize("count", [3, 6, 8, 10])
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


def test_a_question_that_uses_an_answer_further_up_is_its_own() -> None:
    plan = plan_turn("1. Solve 2x=8.\n2. Solve 3y=9.\n3. Using your answer from 1, find x squared.")

    assert plan.parts[1].text == "Solve 3y=9."
    assert plan.parts[2].text == "Using your answer from 1, find x squared."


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
def test_numbered_parts_of_one_problem_keep_their_labels(style: str) -> None:
    """They came back as (a), (b), (c) (owner, 2026-12-25)."""
    asks = ("Find the time to land.", "Find the final speed.", "Find its momentum then.")
    plan = plan_turn(f"{_BALL}\n{_labelled(asks, style)}")

    assert plan.worksheet
    assert plan.texts() == tuple(f"{_BALL} {ask}" for ask in asks)
    assert [part.label for part in plan.parts] == (
        ["i", "ii", "iii"] if style == "i." else ["1", "2", "3"]
    )


def test_numbered_parts_each_solved_carry_the_setup() -> None:
    plan = plan_turn(
        "A rectangle has sides 3 cm and 4 cm.\n1. What is the area?\n2. What is the perimeter?"
    )

    assert plan.worksheet and not plan.one_problem
    assert all("3 cm and 4 cm" in text for text in plan.texts())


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


def test_questions_past_the_limit_are_left_over() -> None:
    asks = tuple(f"What is {number} + 1?" for number in range(MAX_QUESTIONS + 1))
    message = "\n".join(f"{at}. {ask}" for at, ask in enumerate(asks, start=1))

    plan = plan_turn(message)

    assert plan.texts() == asks[:MAX_QUESTIONS]
    assert plan.left_over == (str(MAX_QUESTIONS + 1),)


@pytest.mark.parametrize(
    "order, first",
    [
        ("Solve the following equations over the reals:", "Solve x^2+1=0 over the reals"),
        ("Solve for x:", "Solve x^2+1=0 for x"),
        ("Solve these:", "Solve x^2+1=0"),
        ("Solve these graphically:", "Solve x^2+1=0 graphically"),
        ("Answer the following equations over the reals:", "Work out x^2+1=0 over the reals"),
        ("Can you solve these over the reals for me?", "solve x^2+1=0 over the reals"),
        ("Find the sum of the roots of each of these:", "Find the sum of the roots of x^2+1=0"),
        ("Find x in each of the following:", "Find x in x^2+1=0"),
        ("Solve these, show all steps:", "Solve x^2+1=0, show all steps"),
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


@pytest.mark.parametrize(
    "order, first",
    [
        ("Calculate these in degrees:", "Calculate arcsin(0.5) in degrees"),
        ("Calculate these as percentages:", "Calculate arcsin(0.5) as percentages"),
    ],
)
def test_an_orders_unit_reaches_every_question(order: str, first: str) -> None:
    """ "in degrees" was lost, and the first answered as 0.52 radians (review of #3244)."""
    assert plan_turn(f"{order}\n1. arcsin(0.5)\n2. arccos(0)").texts()[0] == first


@pytest.mark.parametrize(
    "message",
    [
        "Find (a) the area and (b) the perimeter of a 3 by 4 rectangle.",
        "Which should I pick: (a) the red one or (b) the blue one?",
        "Solve these simultaneous equations:\n1. x=2\n2. x=3",
        "Solve:\n1. x+y=3\n2. x-y=1",
        "Calculate the mean of the following:\n1. 2\n2. 4\n3. 6",
        "1. Solve x^2+1=0.\n2. Solve x^2-4=0.\n\nx is a real number.",
        "Find x and y:\n1. 2x+y=3\n2. x-y=1",
        "Q1 2025 revenue for Apple?\nQ2 2025 revenue for Apple?",
        "1. What is the capital of France?\n2. What is the capital of Spain?\n"
        "Which of these is harder for a quiz?",
        "1. Calculate arcsin(0.5)\n2. Calculate arccos(0)\n\nGive the answers in degrees.",
        "Explain what each of these commands does:\n(a) Switch to dark mode.\n"
        "(b) Switch to light mode.",
    ],
)
def test_a_list_no_question_of_which_stands_alone_is_whole(message: str) -> None:
    assert not plan_turn(message).several_requests


@pytest.mark.parametrize(
    "opening", ["I have 2 questions.", "Unit 4 review:", "I'm in grade 9, 15 years old."]
)
def test_a_count_of_questions_is_no_fact(opening: str) -> None:
    assert len(plan_turn(f"{opening}\n1. What is osmosis?\n2. Who wrote Hamlet?").parts) == 2


def test_an_order_to_answer_opens_lettered_questions() -> None:
    plan = plan_turn("Answer the following questions:\n(a) What is torque?\n(b) What is inertia?")

    assert plan.texts() == ("What is torque?", "What is inertia?")


def test_a_word_after_the_list_is_no_part_of_the_last_question() -> None:
    plan = plan_turn("1. What is osmosis?\n2. Who wrote Hamlet?\n\nThanks!")

    assert plan.texts() == ("What is osmosis?", "Who wrote Hamlet?")


def test_everyday_questions_without_labels_keep_their_own_limit() -> None:
    asks = (
        "I'm planning a trip to Japan. Where should I stay in Tokyo? What should I eat? How do I "
        "get from Narita to Shinjuku? Do I need a JR pass? What's the weather in April? How much "
        "cash should I bring?"
    )
    assert not plan_turn(asks).several_requests


def test_a_polite_order_works_out_bare_sums() -> None:
    plan = plan_turn("Hi! can you do these for me?\n1. 5+7\n2. 8*3\nthank you so much")

    assert plan.texts() == ("Work out 5+7", "Work out 8*3")


@pytest.mark.parametrize("condition", ["Take g = 10 m/s^2.", "Ignore air resistance."])
def test_a_condition_said_once_reaches_every_question(condition: str) -> None:
    """Without its "g = 10" each weight was worked with 9.81 (review of #3244)."""
    asks = ("A ball has mass 2 kg. Find its weight.", "A box has mass 3 kg. Find its weight.")
    plan = plan_turn(f"{condition}\n1. {asks[0]}\n2. {asks[1]}")

    assert plan.texts() == tuple(f"{condition} {ask}" for ask in asks)


def test_a_question_about_an_equations_unknown_carries_it() -> None:
    plan = plan_turn("1. Solve 2x=8.\n2. What is x squared?\n3. Solve 3y=9.")

    assert plan.texts() == ("Solve 2x=8.", "Solve 2x=8. What is x squared?", "Solve 3y=9.")


@pytest.mark.parametrize(
    "aside",
    [
        "Show your working please",
        "Thanks in advance!",
        "I need to submit this tonight.",
        "Thanks! I have to hand this in tomorrow.",
    ],
)
def test_an_aside_below_the_list_keeps_its_questions_apart(aside: str) -> None:
    assert len(plan_turn(f"1. Solve 2x=8.\n2. Solve 3y=9.\n\n{aside}").parts) == 2


def test_exercises_in_one_variable_stay_apart() -> None:
    plan = plan_turn("Find the derivative of each of the following functions:\n1. x^2\n2. sin x")

    assert plan.texts() == ("Find the derivative of x^2", "Find the derivative of sin x")


def test_a_unit_is_no_unknown_of_the_equation_before() -> None:
    plan = plan_turn("1. A ball has s = 5 m. Find its time.\n2. What is the area after 2 s?")

    assert len(plan.parts) == 2


def test_how_long_it_takes_is_asked_of_the_thing_before() -> None:
    ball = "1. A ball is dropped from 20 m. What is its speed on landing?\n"
    lands = "How long does it take to land?"
    carried = f"A ball is dropped from 20 m. {lands}"

    assert plan_turn(f"{ball}2. What is its speed after 1 s?\n3. {lands}").texts()[-1] == carried
    piano = "How long does it take to learn piano?"
    assert plan_turn(f"{ball}2. {lands}\n3. {piano}").texts()[1:] == (carried, piano)


@pytest.mark.parametrize(
    ("message", "last"),
    [
        (
            "1. Solve 2x=8.\n2. What is x squared?\n3. What is x cubed?",
            "Solve 2x=8. What is x cubed?",
        ),
        (
            "1. A 3 kg cart moves at 4 m/s. What is its momentum?\n"
            "2. Using your answer from question 1, find the force.\n3. What is its kinetic energy?",
            "A 3 kg cart moves at 4 m/s. What is its kinetic energy?",
        ),
        (
            "1. What is the momentum of a 3 kg cart moving at 4 m/s?\n2. What is its kinetic energy?",
            "What is the momentum of a 3 kg cart moving at 4 m/s? What is its kinetic energy?",
        ),
    ],
)
def test_a_question_carries_only_what_it_is_about(message: str, last: str) -> None:
    assert plan_turn(message).texts()[-1] == last


@pytest.mark.parametrize(
    "message", ["1. What is the capital of France?\n2. Paris", "1. What is 7 times 8?\n2. 56"]
)
def test_an_answer_is_no_question(message: str) -> None:
    assert not plan_turn(message).multi


@pytest.mark.parametrize(
    "message",
    [
        "Solve:\n1. x^2+1=0\n2. x^2-4=0\nover the reals",
        "1. Solve sin x = 0.5\n2. Solve cos x = 0.5\nGive answers in degrees",
        "1. Good morning.\n2. See you soon.\nTranslate to French.",
        "1. Define a verb.\n2. Find the verbs in this passage:\n\nThe dog barked. The cat ran.",
        "1. What is a noun?\n2. Which word is the odd one out?\n\napple banana carrot potato",
        "1. What is 2 + 2?\n2. What is 3 + 3?\n3. Find the cost of 5 pens.\nEach pen costs $2.",
        "1. Draw me a cat\n2. Draw me a dog",
        "Which of the following is a noble gas\n1. Oxygen\n2. Neon\n3. Nitrogen",
        "Explain the difference between:\n1. mitosis\n2. meiosis",
        "Give me a recipe using:\n1. chicken\n2. rice\n3. broccoli",
        "Who would win: (1) Batman or (2) Superman?",
        "What's the difference between (i) Weather and (ii) Climate?",
        "Explain (1) Mitosis and (2) Meiosis",
        "Explain the difference between:\n1. a virus\n2. a bacterium",
        "Solve:\n1. x1 + x2 = 3\n2. x1 - x2 = 1",
        "He sent me this:\n> 1. Switch to dark mode.\n> 2. What is 2+2?",
        "1. Calculate arcsin(0.5)\n2. Calculate arccos(0)\n\nNo rush; use degrees.",
        "Solve:\n1. x + y = 10\n2. x = 3",
        "Solve (a) x+y+z=6 (b) x-y=0 (c) y-z=0 (d) x+z=4 (e) 2x-y=1 (f) x+y-z=2",
        "Q3 Earnings for Apple?\nQ4 Earnings for Apple?",
    ],
)
def test_a_line_that_belongs_to_the_list_keeps_it_whole(message: str) -> None:
    """Its words are never dropped, nor given to the last question alone."""
    assert plan_turn(message).texts() == (message,)


@pytest.mark.parametrize(
    ("message", "kinds"),
    [
        ("1. What is osmosis?\n2. Who wrote Hamlet?\nAlso, switch to dark mode.", "ask ask settings"),
        ("A car travels 300 m in 10 s.\n1. Find its speed.\n2. Switch to dark mode.", "solve settings"),
        ("1. Solve 2x=8.\n2. Solve 3y=9.\n\nSolve 4z=8.", "solve solve solve"),
        ("1. What is osmosis?\n2. Who wrote Hamlet?\nUse dark mode please.", "ask settings"),
        ("Turn on dark mode. Also calculate the mean of the following:\n1. 2\n2. 4\n3. 6", "settings solve"),
        ("1. What is osmosis?\n2. What does DNA stand for\n3. Who wrote Hamlet?", "ask ask ask"),
        ("Calculate the mean of the following:\n1. 2\n2. 4\n3. 6\n4. Switch to dark mode.", "solve settings"),
        ("Due at 5 pm.\n1. Solve 2x=8.\n2. Solve 3y=9.", "solve solve"),
        ("Maths quiz, 20 marks.\n1. What is 2+2?\n2. What is 3+3?", "solve solve"),
        ("1. Solve 2x=8.\n2. Solve 3y=9.\n\nGive me a recipe for pasta.", "solve solve ask"),
        ("Answer these:\n1. 2x + 1 = 7\n2. 3x = 9", "solve solve"),
        ("Solve:\n(a) e^x = 5\n(b) e^(2x) = 7", "solve solve"),
        ("1. Solve 2x=4\n2. Switch to dark mode\nMy teacher gave this today.", "solve settings"),
        ("Remind me at 6pm to study. Here is my homework:\n1. Solve 2x+1=7\n2. What is x squared?", "reminder solve"),
        ("1. Solve 2x=8 and also switch to dark mode.\n2. Solve 3y=9.", "solve settings solve"),
        ("1. What is osmosis?\n2. Who wrote Hamlet?\nAlso, what is the capital of Peru?", "ask ask ask"),
    ],
)  # fmt: skip
def test_one_more_request_beside_the_list_is_a_request(message: str, kinds: str) -> None:
    assert [part.kind for part in plan_turn(message).parts] == kinds.split()


def test_a_setting_asked_above_the_list_is_not_dropped() -> None:
    plan = plan_turn("Turn on dark mode. And:\n1. What is osmosis?\n2. Who wrote Hamlet?")

    assert not plan.context and "dark mode" in " ".join(plan.texts())


def test_a_number_a_sentence_runs_on_to_is_no_label() -> None:
    message = (
        "1. Solve 2x+3=7.\n2. A rectangle has a perimeter of 30 cm and its length is\n"
        "10. Find its width."
    )
    outline = question_outline(message)

    assert outline is not None and [item.label for item in outline.items] == ["1", "2"]
    assert outline.items[1].text.endswith("10. Find its width.")


def test_a_question_about_the_solution_before_it_carries_the_equation() -> None:
    plan = plan_turn("1. Solve x^2-5x+6=0.\n2. Which root is larger?")

    assert plan.texts() == ("Solve x^2-5x+6=0.", "Solve x^2-5x+6=0. Which root is larger?")


@pytest.mark.parametrize(
    "message",
    [
        "Solve:\n(a) x+y+z=6\n(b) x-y=0\n(c) y-z=0\n(d) x+z=4\n(e) 2x-y=1\n(f) x+y-z=2",
    ],
)
def test_one_problem_in_a_list_stays_whole(message: str) -> None:
    assert not plan_turn(message).multi


def test_a_repeated_number_is_no_part_of_the_words() -> None:
    plan = plan_turn(
        "1a) What is the capital of France?\n1b) What is the capital of Spain?\n"
        "2a) Who wrote Hamlet?\n2b) Who wrote Emma?"
    )

    assert plan.texts() == (
        "a) What is the capital of France?\nb) What is the capital of Spain?",
        "a) Who wrote Hamlet?\nb) Who wrote Emma?",
    )


def test_an_expression_that_opens_on_a_number_names_no_question() -> None:
    plan = plan_turn("1. Solve 3x = 6.\n2. Find the value of x in 1 + x = 5.\n3. Solve 2y = 8.")

    assert len(plan.parts) == 3


def test_a_formula_before_a_question_is_no_equation_it_asks_of() -> None:
    message = "1. What is the molar mass of H2O?\n2. What is osmosis?\n3. Solve 2x + 1 = 9"

    assert len(plan_turn(message).parts) == 3


def test_a_request_above_the_list_is_not_dropped() -> None:
    plan = plan_turn("Tell me a joke.\n1. What is 2+2?\n2. What is 3+3?")

    assert "joke" in " ".join(plan.texts())


@pytest.mark.parametrize(
    "opening", ["Help me with my homework", "Answer these questions:", "Quiz:"]
)
def test_an_order_about_the_list_is_no_request_of_its_own(opening: str) -> None:
    assert len(plan_turn(f"{opening}\n1. What is osmosis?\n2. Who wrote Hamlet?").parts) == 2


@pytest.mark.parametrize(
    ("message", "last"),
    [
        (
            "1. Who invented the telephone?\n2. In what year?",
            "Who invented the telephone? In what year?",
        ),
        (
            "1. What is a haiku?\n2. Write one about autumn.",
            "What is a haiku? Write one about autumn.",
        ),
        (
            "Q1. A car goes 300 m in 10 s. What is its speed?\nQ2. Who wrote Hamlet?\n"
            "Q3. Using your answer from Q1, find the time to go 600 m.",
            "Using your answer from Q1, find the time to go 600 m.",
        ),
        (
            "1. What is the derivative of x^2?\n2. What is the integral of it?",
            "What is the derivative of x^2? What is the integral of it?",
        ),
        (
            "1. A ball of mass 2 kg moves at 3 m/s. Find its momentum.\n"
            "2. Find the kinetic energy of the ball.\n3. Find the weight of the ball.",
            "A ball of mass 2 kg moves at 3 m/s. Find the weight of the ball.",
        ),
        ("1. Solve 2x=8\n2. What is x squared?", "Solve 2x=8 What is x squared?"),
        (
            "1. A ball has mass 2 kg. Find its weight.\n"
            "2. Its speed is 3 m/s. Find its kinetic energy.\n3. Find its momentum.",
            "A ball has mass 2 kg. Its speed is 3 m/s. Find its momentum.",
        ),
    ],
)
def test_a_question_that_only_adds_to_the_one_before_carries_it(message: str, last: str) -> None:
    plan = plan_turn(message)

    assert plan.multi and plan.texts()[-1] == last


@pytest.mark.parametrize(
    "setup", ["A shop sells pens at $2 each.", "There are 30 students in a class."]
)
def test_an_unrelated_question_is_no_part_of_a_problem(setup: str) -> None:
    plan = plan_turn(
        f"{setup}\n1. What is the capital of France?\n2. Who wrote Hamlet?\n3. What is osmosis?"
    )
    assert plan.texts()[:2] == ("What is the capital of France?", "Who wrote Hamlet?")
    assert not plan.of_kind("solve")


def test_a_condition_on_the_list_holds_for_items_that_are_orders() -> None:
    plan = plan_turn(
        "Solve the following equations over the reals:\n1. Solve x^2+1=0\n2. Solve x^2-4=0"
    )
    assert plan.texts() == ("Solve x^2+1=0 over the reals", "Solve x^2-4=0 over the reals")


@pytest.mark.parametrize(("below", "instant"), [("Explain every step.", False), ("Thanks!", True)])
async def test_working_asked_for_below_a_worksheet_is_not_skipped(
    thread_sympy_executor: None, below: str, instant: bool
) -> None:
    message = f"1. What is 2+2?\n2. What is 3+3?\n\n{below}"
    route = await route_case(Case("working", "math", message, Expect(), ""))

    assert bool(route.instant) is instant


def test_a_reminder_above_a_problem_is_not_lost() -> None:
    plan = plan_turn(
        "Remind me at 6 pm to call mom. A ball is dropped from a height of 20 m.\n"
        "1. How long does it take to land?\n2. What is its speed when it lands?"
    )
    assert "reminder" in [part.kind for part in plan.parts]


def test_an_item_that_is_an_order_keeps_its_own_words() -> None:
    texts = plan_turn("Do these:\n1. Solve 2x = 8\n2. Integrate 2x").texts()

    assert "Integrate 2x" in texts[-1] and "Work out" not in texts[-1]


def test_the_same_noun_asked_of_two_things_is_two_questions() -> None:
    plan = plan_turn("1. What is the capital of Chile?\n2. What is the capital of Peru?")

    assert len(plan.parts) == 2


def test_a_condition_on_the_list_holds_for_items_that_ask() -> None:
    plan = plan_turn(
        "Solve the following equations over the reals:\n1. Can you solve x^2+1=0?\n"
        "2. Can you solve x^2-4=0?"
    )
    assert plan.texts()[0] == "Can you solve x^2+1=0 over the reals?"


_CAR = "A car goes 300 m in 10 s. What is its speed?"


@pytest.mark.parametrize("opening", ["**Physics homework**", "Here are questions I need help with"])
def test_a_title_takes_no_question_into_itself(opening: str) -> None:
    plan = plan_turn(f"{opening}\n1. {_CAR}\n2. What is osmosis?\n3. Who wrote Hamlet?")

    assert plan.texts() == (_CAR, "What is osmosis?", "Who wrote Hamlet?")


@pytest.mark.parametrize(
    ("first", "kept"),
    [
        ("Find the number of moles in a sample of NaCl of mass\n5 g. Show your steps.", "5 g."),
        (
            "A rectangle has a perimeter of 30 cm and a length that measures\n10. Find its width.",
            "10.",
        ),
        (
            "The class starts at\n8 a.m. sharp.\n(a) When should I wake?\n(b) When should I leave?",
            "8 a.m.",
        ),
    ],
)
def test_a_number_a_line_wraps_to_is_no_label(first: str, kept: str) -> None:
    texts = plan_turn(f"1. {first}\n2. What is osmosis?").texts()

    assert len(texts) == 2 and kept in texts[0]


def test_a_letter_after_its_number_in_capitals_is_a_part() -> None:
    plan = plan_turn("1A. Find 2+2.\n1B. Find 3+3.\n2. What is osmosis?")

    assert "1B" not in " ".join(plan.texts())


def test_a_function_is_no_answer_named() -> None:
    plan = plan_turn("1. What is osmosis?\n2. Find the value of g(t) when g(t) = 2t and t = 3.")

    assert len(plan.parts) == 2


@pytest.mark.parametrize(
    "opening",
    ["Remind me at 6pm to practice:", "Draw a cat.", "Explain each step:", "Show your working:"],
)
def test_an_opening_of_another_kind_is_not_said_over_the_questions(opening: str) -> None:
    plan = plan_turn(f"{opening}\n1. 2x+1=7\n2. 3x-2=10")

    assert not (plan.multi and all(opening[:6] in text for text in plan.texts()))


def test_an_introduction_is_not_said_twice() -> None:
    plan = plan_turn("Let me ask you some questions:\n1. What is osmosis?\n2. Who wrote Hamlet?")

    assert "Let me" not in " ".join(plan.texts())


async def test_working_asked_for_above_a_worksheet_is_not_skipped(
    thread_sympy_executor: None,
) -> None:
    message = "Show your working:\n1. What is 2+2?\n2. What is 3+3?"
    route = await route_case(Case("above", "math", message, Expect(), ""))

    assert not route.instant


def test_question_labels_on_one_line_are_read() -> None:
    plan = plan_turn("Q1: What is osmosis? Q2: Who wrote Hamlet?")

    assert plan.texts() == ("What is osmosis?", "Who wrote Hamlet?")


def test_a_function_given_above_the_list_belongs_to_its_questions() -> None:
    plan = plan_turn("f(x) = x^2 + 1\n1. Find f(3)\n2. Find f(5)")

    assert plan.worksheet
    assert plan.texts() == ("f(x) = x^2 + 1. Find f(3)", "f(x) = x^2 + 1. Find f(5)")


@pytest.mark.parametrize("opening", ["Answer in Spanish:", "Answers only please"])
async def test_how_to_answer_said_above_a_worksheet_is_not_skipped(
    thread_sympy_executor: None, opening: str
) -> None:
    message = f"{opening}\n1. What is 2+2?\n2. What is 3+3?"
    route = await route_case(Case("how", "math", message, Expect(), ""))

    assert not route.instant


@pytest.mark.parametrize(
    "message",
    [
        f"1. {_CAR}\n2. Using your answer above, find the time to go 600 m.",
        "1. Solve 2x=8.\n2. Solve 3y=9.\n3. Using your answer from (1), find x squared.",
    ],
)
def test_a_question_on_an_earlier_answer_is_one_of_the_list(message: str) -> None:
    plan = plan_turn(message)

    assert len(plan.parts) == message.count("\n") + 1 and "answer" in plan.texts()[-1]


@pytest.mark.parametrize(
    "asked", ["What is its momentum at twice the speed?", "What is its momentum if it stops?"]
)
def test_a_question_that_changes_the_facts_does_not_carry_them(asked: str) -> None:
    plan = plan_turn(
        f"1. A 3 kg cart moves at 4 m/s. What is its momentum?\n2. {asked}\n3. Solve 2x=8."
    )
    assert plan.texts()[1] == asked and plan.parts[1].kind != "solve"


@pytest.mark.parametrize(
    "message",
    [
        "Notes from class:\n1. Mitochondria is the powerhouse of the cell\n2. What does the nucleus do?",
        "1. What is 7 times 8?\n2. I got 54 for this",
    ],
)
def test_a_note_or_an_answer_in_a_list_is_no_question(message: str) -> None:
    assert not plan_turn(message).multi


def test_a_restriction_in_brackets_is_not_dropped() -> None:
    message = "Solve (real roots only):\n1. Solve x^2+1=0\n2. Solve x^2-4=0"
    plan = plan_turn(message)

    assert "real roots" in f"{plan.context} {plan.texts()}"


def test_no_question_after_a_change_carries_the_facts_it_changed() -> None:
    plan = plan_turn(
        "1. A 3 kg cart moves at 4 m/s. What is its momentum?\n"
        "2. Its speed doubles. What is its momentum?\n3. What is its kinetic energy now?"
    )
    assert "4 m/s" in plan.texts()[0] and "4 m/s" not in "".join(plan.texts()[1:])


def test_a_question_about_a_change_leaves_the_facts_for_the_next() -> None:
    plan = plan_turn(
        "1. A ball of mass 2 kg is dropped from 20 m. How long does it take to land?\n"
        "2. By how much does its potential energy decrease as it falls?\n"
        "3. What is the speed of the ball just before it lands?"
    )
    assert "20 m" in plan.texts()[2]


async def test_numbered_parts_are_answered_under_their_numbers(
    thread_sympy_executor: None,
) -> None:
    message = (
        "A car starts from rest and accelerates at 3 m/s^2 for 8 s.\n"
        "1. What is its final speed?\n2. How far does it travel?"
    )
    reply = (await route_case(Case("numbers", "physics", message, Expect(), ""))).instant_text or ""

    assert "### 1. What is its final speed?" in reply and "### 2. How far does it travel?" in reply
    assert "(a)" not in reply and "(b)" not in reply


async def test_a_part_asked_in_words_is_never_answered_with_a_sum(
    thread_sympy_executor: None,
) -> None:
    message = "A 2 kg ball moves at 3 m/s.\n1. Find its momentum.\n2. Explain what momentum means."
    route = await route_case(Case("words", "physics", message, Expect(), ""))

    assert not route.instant
    assert route.context.verified_subject is not None
    assert route.context.verified_subject.solved_questions == (0,)


@pytest.mark.parametrize(
    "question, in_words",
    [
        ("A 2 kg ball moves at 3 m/s. Explain what momentum means.", True),
        ("A 2 kg ball moves at 3 m/s: Explain what momentum means.", True),
        ("Why is the sky blue?", True),
        ("A 2 kg ball moves at 3 m/s. Please explain what momentum means.", True),
        ("Why does a 2.5 kg ball moving at 3 m/s have momentum?", True),
        ("Explain the momentum of a 2 kg ball moving at 3 m/s.", True),
        ("A 2 kg ball. Explain what momentum means. Keep the explanation brief.", True),
        ("Explain what momentum means. Use 2 sentences. Avoid jargon.", True),
        ("A ball, which has a mass of 2 kg, moves at 3 m/s. Explain what momentum means.", True),
        ("A gas in its solid state is cooled. Explain what freezing means.", True),
        ("A 2 kg ball moves. Which is larger, its weight or its mass? Explain.", False),
        ("Find its momentum. Keep it brief.", False),
        ("State its acceleration using Newton's second law.", False),
        ("How does its momentum depend on speed?", True),
        ("How do mass and speed affect its kinetic energy?", True),
        ("How do you find its momentum?", False),
        ("How does its speed change in 4 s?", False),
        ("State the value given by applying the principle of moments.", False),
        ("State and explain Newton's second law.", True),
        ("State, in your own words, Newton's second law.", True),
        ("State the law of conservation of energy.", True),
        ("Why does it slow down, and what is its deceleration?", False),
        ("Why does it slow down, and what does that tell us?", True),
        ("Why do we calculate momentum?", True),
        ("Explain what makes a gas expand and the factors behind it.", True),
        ("Explain how we find its speed.", False),
        ("Explain what its momentum means. Why does it have momentum?", True),
        ("Explain momentum and find its value. Why does it have momentum?", False),
        ("Explain what momentum means. Be sure to state its value.", False),
        ("Deduce its momentum. Explain your answer.", False),
        ("Obtain its speed after 8 s. Explain your answer.", False),
        ("Why does a gas cool and expand?", True),
        ("Describe its motion and determine its momentum.", False),
        ("Explain what momentum is. Write down its value.", False),
        ("Explain what speed is. Use it to find the time.", False),
        ("Explain momentum and compute its value.", False),
        ("Explain what momentum means. Write down its momentum in SI units.", False),
        ("Explain what momentum means. Write it in simple words.", True),
        ("Explain what weight is. Use g = 9.8 and a mass of 2 kg.", False),
        ("Explain how far a ball falls in 4 s.", False),
        ("Explain how to solve 2x + 1 = 7.", False),
        ("Give its momentum. Explain your working.", False),
        ("What is its momentum. Explain your working.", False),
        ("Tell me its momentum. Explain your working.", False),
        ("A 2 kg ball moves at 3 m/s. Find its momentum. Explain your working.", False),
        ("Solve 2x + 1 = 7. Explain each step.", False),
        ("Please calculate its momentum. Explain your working.", False),
        ("Estimate its momentum. Explain your working.", False),
        ("Is 7 prime? Why?", False),
    ],
)
def test_only_a_question_for_words_alone_is_left_to_the_model(
    question: str, in_words: bool
) -> None:
    assert asks_in_words(question) is in_words


@pytest.mark.wall_clock
def test_many_orders_after_a_question_are_read_quickly() -> None:
    started = time.process_time()
    assert not asks_in_words("Find its kinetic energy." + " Keep it brief." * 2000)

    assert time.process_time() - started < 0.5


def test_something_asked_above_one_problems_list_is_no_fact_of_it() -> None:
    message = f"Turn on dark mode. {_BALL}\n1. Find the time to land.\n2. Find its speed."
    assert not plan_turn(message).worksheet


@pytest.mark.parametrize(
    "change",
    ["Its speed doubles.", "Its speed doubles;", "Its speed is now 8 m/s.", "It comes to rest."],
)
@pytest.mark.parametrize("above", [True, False])
@pytest.mark.parametrize("last", ["What is its kinetic energy?", "What is its kinetic energy now?"])
def test_no_part_after_a_change_carries_the_problems_old_facts(
    change: str, above: bool, last: str
) -> None:
    cart = "A 3 kg cart moves at 4 m/s."
    plan = plan_turn(
        f"{f'{cart}{chr(10)}1.' if above else f'1. {cart}'} What is its momentum?\n"
        f"2. {change} What is its momentum?\n3. {last}"
    )
    assert plan.worksheet and "4 m/s" in plan.texts()[0]
    assert "4 m/s" not in "".join(plan.texts()[1:])


@pytest.mark.parametrize(
    "order",
    [
        f"{_BALL} Answer in Spanish.",
        "Answer in Spanish:",
        "Answer in Dutch please:",
        "Answer with emojis:",
        "Answer in Spanish in 2 sentences:",
        f"Answer in Spanish: {_BALL}",
    ],
)
async def test_an_order_above_a_problem_is_left_to_the_model(
    thread_sympy_executor: None, order: str
) -> None:
    facts = order if _BALL in order else f"{order}\n{_BALL}"
    message = f"{facts}\n1. Find the time to land.\n2. Find its speed when it lands."
    assert plan_turn(message).context == order.replace(_BALL, "").strip()
    route = await route_case(Case("order", "physics", message, Expect(), ""))
    assert not route.instant and route.context.verified_subject.solved_questions == (0, 1)


@pytest.mark.parametrize(
    ("condition", "answers"),
    [
        ("Do these on Mars, with no air:", ["3.28 s", "12.18 m/s"]),
        ("Use the gravity on the Moon for this one.", ["4.97 s", "8.05 m/s"]),
    ],
)
async def test_a_condition_worded_like_an_order_reaches_the_solvers(
    thread_sympy_executor: None, condition: str, answers: list[str]
) -> None:
    """Both parts were checked with the Earth's gravity."""
    message = (
        f"{condition}\nA ball is dropped from 20 m.\n1. How long does it take to land?\n"
        "2. What is its speed when it lands?"
    )
    route = await route_case(Case("mars", "physics", message, Expect(), ""))
    block = route.context.verified_subject
    assert block.solved_questions == (0, 1)
    assert [part.canonical_answer for part in block.question_parts] == answers


def test_an_assumed_acceleration_is_no_second_speed() -> None:
    ball = "A ball is thrown straight up at 20 m/s."
    plan = plan_turn(f"{ball}\n1. Take g = 10 m/s^2. How high does it go?\n2. How long is it up?")
    assert plan.texts()[0] == f"{ball} Take g = 10 m/s^2. How high does it go?"
    car = "A car speeds up at 3 m/s^2 from rest."
    plan = plan_turn(f"{car}\n1. Take g = 10 m/s^2. What is its weight?\n2. How fast is it?")
    assert plan.texts()[0].startswith(car)


def test_a_new_quantity_in_a_powered_unit_adds_to_the_facts() -> None:
    plan = plan_turn(
        "A car moves at 20 m/s.\n1. It brakes at 4 m/s^2. How long does it take to stop?\n"
        "2. What is its speed at the start?"
    )
    assert plan.texts()[0].startswith("A car moves at 20 m/s. It brakes")


def test_a_changed_acceleration_drops_the_facts_however_it_is_written() -> None:
    plan = plan_turn(
        "A car starts from rest and accelerates at 3 m/s^2 for 8 s.\n1. How far does it go?\n"
        "2. Its acceleration is 5 m/s². How far does it go?"
    )
    assert plan.texts()[1] == "Its acceleration is 5 m/s². How far does it go?"


@pytest.mark.parametrize("above", [True, False])
@pytest.mark.parametrize(
    ("said", "kept"),
    [
        ("It comes to rest.", False),
        ("Its speed is then 8 m/s.", False),
        ("(2 marks)", True),
        ("(2 pts)", True),
        ("[3 pt]", True),
        ("Keep it brief.", True),
        ("Show your working.", True),
        ("Take g = 10 m/s^2.", True),
    ],
)
def test_a_statement_after_a_question_changes_the_facts_below_it(
    said: str, kept: bool, above: bool
) -> None:
    cart = "A 3 kg cart moves at 4 m/s."
    plan = plan_turn(
        f"{f'{cart}{chr(10)}1.' if above else f'1. {cart}'} What is its momentum? {said}\n"
        "2. What is its kinetic energy?"
    )
    assert cart in plan.texts()[0]
    assert (cart in plan.texts()[1]) is kept


def test_a_change_on_a_line_of_its_own_drops_the_facts() -> None:
    plan = plan_turn(
        "A 3 kg cart moves at 4 m/s.\n1. What is its momentum?\n"
        "2. It comes to rest\nWhat is its momentum?\n3. What is its kinetic energy?"
    )
    assert "4 m/s" not in "".join(plan.texts()[1:])


def test_a_part_the_facts_left_out_takes_no_part_before_it() -> None:
    plan = plan_turn("Let x = 3.\n1. What is x squared?\n2. If x is doubled, what is x squared?")
    assert plan.texts()[1] == "If x is doubled, what is x squared?"


@pytest.mark.parametrize("moment", ["before it stops", "until the car comes to rest"])
def test_the_end_of_the_stated_motion_changes_nothing(moment: str) -> None:
    car = "A car moves at 20 m/s and brakes at 4 m/s^2."
    plan = plan_turn(f"1. {car} How long does it take to stop?\n2. How far does it go {moment}?")
    assert plan.texts()[1] == f"{car} How far does it go {moment}?"


@pytest.mark.parametrize("order", ["estimate", "compute", "approximate", "work out"])
async def test_a_value_ordered_beside_an_explanation_is_solved(
    thread_sympy_executor: None, order: str
) -> None:
    message = (
        "A 2 kg ball moves at 3 m/s.\n1. Find its kinetic energy.\n"
        f"2. Explain momentum and {order} its value."
    )
    route = await route_case(Case("explain-and", "physics", message, Expect(), ""))
    assert route.context.verified_subject.solved_questions == (0, 1)


_TOWER = "A ball is thrown down at 10 m/s from a 20 m tower."
_DROP = "A ball is dropped from a height of 20 m."
_ROLLS = "A 2 kg ball moves at 3 m/s."


@pytest.mark.parametrize(
    ("message", "answers"),
    [
        # Alone, part 2 was checked from rest as 9.90 m/s; the answer is 14.07 m/s.
        (
            f"{_TOWER}\n1. How long does it take to land?\n2. How fast is it moving after it falls 5 m?",
            {0: "1.24 s"},
        ),
        (
            f"1. {_TOWER} How long does it take to land?\n2. Its speed is 8 m/s. How fast is it moving after it falls 5 m?",
            {0: "1.24 s"},
        ),
        (
            f"{_ROLLS}\n1. Deduce its momentum. Explain your answer.\n2. Find its kinetic energy.",
            {0: "6 kg", 1: "9 J"},
        ),
        (
            f"{_DROP}\n1. Air resistance is negligible. Find the time to land.\n2. Find its speed when it lands.\n3. What is its speed if air resistance is neglected?",
            {0: "2.02 s", 1: "19.81 m/s", 2: "19.81 m/s"},
        ),
        (
            "A ball moves at 3 m/s.\n1. Find its momentum if its mass is 2 kg.\n2. Find its kinetic energy if its mass is 2 kg.",
            {0: "6 kg", 1: "9 J"},
        ),
        (
            "A ball is thrown horizontally at 5 m/s from a height of 20 m.\n1. How long does it take to land?\n2. How far does it travel horizontally while in the air?",
            {0: "2.02 s", 1: "10.10 m"},
        ),
        (
            "1. A car accelerates from rest at 2 m/s^2. How far does it go in 5 s?\n2. What is its speed when it has gone 100 m?",
            {0: "25 m", 1: "20 m/s"},
        ),
        (
            "1. A 3 kg cart moves at 4 m/s. What is its momentum?\n2. What is its kinetic energy then?",
            {0: "12 kg", 1: "24 J"},
        ),
        (
            f"{_ROLLS}\n1. Find its momentum.\n2. Explain what momentum means. Be sure to state its value.",
            {0: "6 kg", 1: "6 kg"},
        ),
        (
            "A car starts from rest and accelerates at 3 m/s^2 for 8 s.\n1. How far does it go?\n2. Predict its speed after 8 s. Explain your answer.",
            {0: "96 m", 1: "24 m/s"},
        ),
        (
            "1. It takes a car 5 s to go 100 m. What is its speed?\n2. Solve 2x = 8.",
            {0: "20 m/s", 1: "x = 4"},
        ),
        # A value of g said in one question holds for the next: with the Earth's, 19.81 m/s.
        (
            f"{_DROP}\n1. Take g = 1.6 m/s^2 throughout. Find the time to land.\n"
            "2. Find the final speed.",
            {0: "5 s", 1: "8 m/s"},
        ),
        (
            f"1. {_DROP} Find the time to land. Take g = 1.6 m/s^2.\n2. Find its final speed.",
            {0: "5 s", 1: "8 m/s"},
        ),
        (
            f"{_DROP}\n1. Take g = 10 m/s^2. Find the time to land.\n"
            "2. Take g = 1.6 m/s^2. Find the final speed.",
            {0: "2 s", 1: "8 m/s"},
        ),
        (
            f"{_ROLLS}\n1. Find its kinetic energy.\n"
            "2. Explain what its momentum means. Why does it have momentum?",
            {0: "9 J"},
        ),
        (
            "A body falls freely from rest for 2 s.\n1. How far does it fall?\n"
            "2. What is its final velocity? [g = 10 m/s^2]",
            {0: "20 m", 1: "20 m/s"},
        ),
        # Said of one question alone, it holds for no other.
        (
            f"On Earth, {_DROP[0].lower()}{_DROP[1:]}\n1. Take g = 1.6 m/s^2 for this part only. "
            "Find the time to land.\n2. Find its final speed.",
            {0: "5 s", 1: "19.81 m/s"},
        ),
        (
            f"1. {_DROP} In this part, take g = 1.6 m/s^2. Find the time to land.\n"
            "2. Find its final speed.",
            {0: "5 s", 1: "19.81 m/s"},
        ),
        (
            f"{_DROP}\n1. Take g = 10 m/s^2. Find the time to land.\n2. Take g = 1.6 m/s^2 for "
            "this part only. Find the time to land.\n3. Find the final speed.",
            {0: "2 s", 1: "5 s", 2: "20 m/s"},
        ),
        (
            f"{_DROP}\n1. Find the time to land.\n"
            "2. What is its final speed? [g = 1.6 m/s^2 for this part only]",
            {0: "2.02 s", 1: "8 m/s"},
        ),
        # A part's own g stands in place of the shared one, for that part.
        (
            "A ball is dropped from a height of 20 m. Take g = 10.\n1. Take g = 1.6 for this "
            "part only. Find the time to land.\n2. Find its final speed.",
            {0: "5 s", 1: "20 m/s"},
        ),
        (
            f"{_DROP} Take g = 10 m/s^2.\n1. Find the time to land using g = 1.6 m/s^2.\n"
            "2. Find its final speed.",
            {0: "5 s", 1: "20 m/s"},
        ),
        (
            f"{_DROP} Take g = 10 m/s^2.\n1. Take g = 1.6 m/s^2 throughout. Find the time to "
            "land.\n2. Find its final speed.",
            {0: "5 s", 1: "8 m/s"},
        ),
        (
            f"1. {_DROP} Take g = 10 m/s^2. Find the time to land.\n2. How long does it take to "
            "land? Take g = 1.6 m/s^2 for this part only.\n3. Find its final speed.",
            {0: "2 s", 1: "5 s", 2: "20 m/s"},
        ),
        (
            "Take g = 10 m/s^2.\n1. A ball is dropped from a height of 20 m. Take g = 1.6 m/s^2 "
            "for this part only. Find the time to land.\n2. A ball is dropped from a height of "
            "45 m. Find the time to land.",
            {0: "5 s", 1: "3 s"},
        ),
        # With its own unit, too.
        (
            "A ball is dropped from a height of 20 m. Take g = 32 ft/s^2.\n1. Take g = 1.6 m/s^2 "
            "for this part only. Find the time to land.\n2. Find its final speed.",
            {0: "5 s", 1: "19.75"},
        ),
        (
            "A ball is dropped from a height of 20 m. Take g = 32 ft/s^2.\n1. Take g = 1.6 N kg^-1 "
            "for this part only. Find the time to land.\n2. Find its final speed.",
            {0: "5 s", 1: "19.75"},
        ),
        (
            f"{_ROLLS}\n1. Solve 2x + 1 = 9.\n2. Using your answer above as its speed in m/s, "
            "find its momentum.",
            {0: "x = 4"},
        ),
        # What a part says of it without a number is true of the parts below, too.
        (
            "A 3 kg cart moves at 4 m/s.\n1. What is its momentum?\n2. It is stationary. What is "
            "its momentum?\n3. What is its kinetic energy?",
            {0: "12 kg"},
        ),
        (
            "1. A 3 kg cart moves at 4 m/s. What is its momentum?\n2. It is stationary. What is "
            "its momentum?\n3. What is its kinetic energy?",
            {0: "12 kg"},
        ),
        # A part that uses an answer nothing checked is not checked with the facts before it.
        (
            f"{_ROLLS}\n1. What is its momentum at twice the speed?\n2. Using your answer from "
            "question 1, find its kinetic energy.\n3. What is its momentum?",
            {2: "6 kg"},
        ),
        (
            f"{_ROLLS}\n1. Find its kinetic energy.\n2. How does its momentum depend on speed?",
            {0: "9 J"},
        ),
        (
            "A 2 kg box is pushed with 10 N.\n1. Find the work done over 2 m.\n"
            "2. State its acceleration using Newton's second law.",
            {0: "20 J", 1: "5 m/s"},
        ),
        # Brought to rest, by itself or not, it moves no more for the questions below.
        (
            "A 3 kg cart moves at 4 m/s.\n1. What is its momentum?\n"
            "2. What is its momentum? It is brought to rest.\n3. What is its kinetic energy?",
            {0: "12 kg", 1: "12 kg"},
        ),
        (
            "A 3 kg cart moves at 4 m/s.\n1. What is its momentum?\n"
            "2. A wall stops it. What is its momentum?\n3. What is its kinetic energy?",
            {0: "12 kg"},
        ),
        (
            "A 3 kg cart moves at 4 m/s.\n1. What is its momentum?\n"
            "2. The cart is stopped by a wall. What is its momentum?\n"
            "3. What is its kinetic energy?",
            {0: "12 kg"},
        ),
        (
            "A 3 kg cart moves at 4 m/s.\n1. What is its momentum?\n"
            "2. It is brought to rest in 2 s. What is the force on it?\n"
            "3. What is its kinetic energy?",
            {0: "12 kg", 1: "6 N"},
        ),
        # A value told beside the words is a value asked for.
        (
            "A 2 kg ball moves at 3 m/s.\n1. Find its kinetic energy.\n"
            "2. Explain momentum and tell me the momentum of this ball.",
            {0: "9 J", 1: "6 kg"},
        ),
        (
            "A 2 kg ball moves at 3 m/s.\n1. Find its kinetic energy.\n"
            "2. Explain momentum and tell me what its momentum is.",
            {0: "9 J", 1: "6 kg"},
        ),
        # An equation of its own is no system with the facts.
        ("x = 3 and y = 4.\n1. Find x + y.\n2. Solve 2x + 1 = 9.", {1: "x = 4"}),
        (
            "Let a = 5 and b = 2.\n1. Find a + b.\n2. Solve x^2 - 5x + 6 = 0.",
            {0: "7", 1: "x = 2"},
        ),
        (
            f"{_ROLLS}\n1. Find its kinetic energy.\n2. Define momentum.\n3. State Newton's "
            "second law.\n4. What is momentum?",
            {0: "9 J"},
        ),
        (
            f"Can you help me with these? {_ROLLS}\n1. Find its kinetic energy.\n"
            "2. Explain what momentum means.",
            {0: "9 J"},
        ),
        (
            "A 200 mg sample of iodine-131 has a half-life of 8 days.\n"
            "1. How much remains after 24 days?\n2. How much remains after 16 days?\n"
            "3. How much is left after 3 half-lives?",
            {0: "25 mg", 1: "50 mg", 2: "25 mg"},
        ),
        (
            "A car moving at 20 m/s brakes at 4 m/s^2.\n1. How far does it go before it stops?\n"
            "2. How far has it travelled when it comes to rest?",
            {1: "50 m"},
        ),
        # Another case than the facts', which a solver would answer with the facts' own value.
        (f"{_ROLLS}\n1. Find its momentum.\n2. What is its momentum when it stops?", {0: "6 kg"}),
        (
            f"{_ROLLS}\n1. Find its momentum.\n2. What is its momentum once it slows down?",
            {0: "6 kg"},
        ),
        (
            f"{_DROP}\n1. Find the time to land.\n2. What is its speed if it is thrown upwards?",
            {0: "2.02 s"},
        ),
    ],
)
async def test_each_part_is_checked_with_its_own_facts_or_not_at_all(
    thread_sympy_executor: None, message: str, answers: dict[int, str]
) -> None:
    block = (
        await route_case(Case("facts", "physics", message, Expect(), ""))
    ).context.verified_subject
    checked = dict(zip(block.solved_questions, block.question_parts or (block,), strict=True))
    assert checked.keys() == answers.keys()
    assert all(checked[at].canonical_answer.startswith(value) for at, value in answers.items())


@pytest.mark.parametrize(
    ("facts", "part", "kept"),
    [
        ("Let a = 5.", "Factor x^2 - a^2.", True),
        ("Let a = 5.", "Solve ax = 10.", True),
        ("Let a = 5.", "Solve x^2 - a^2 = 0.", True),
        ("x = 3.", "If y = 2x + 1, find y.", True),
        ("x = 3 and y = 4.", "Is x + y = 7?", True),
        ("f(x) = x^2 - 4.", "Solve f(x) = 0.", True),
        ("x + y = 10.", "Find x when y = 4.", True),
        ("x = 3 and y = 4.", "Work out z if z = x + y.", True),
        ("F = ma and a = 2 m/s^2.", "Find F if m = 5 kg.", True),
        ("x + y = 10.", "Solve 2x + 1 = 9.", False),
        ("x = 3 and y = 4.", "Find x + y if x = 10.", False),
        (
            "A 200 mg sample has a half-life of 8 days.",
            "How much is left after 3 half-lives?",
            True,
        ),
        (
            "A 12 V battery is connected to a 4 ohm resistor.",
            "How much charge flows in 1 minute?",
            True,
        ),
    ],
)
def test_a_part_keeps_the_facts_it_is_about(facts: str, part: str, kept: bool) -> None:
    plan = plan_turn(f"{facts}\n1. What is the first value?\n2. {part}")
    assert plan.worksheet and plan.texts()[1] == (f"{facts} {part}" if kept else part)


def test_a_part_at_this_speed_keeps_the_facts() -> None:
    car = "A car travels 300 km in 4 h."
    plan = plan_turn(
        f"{car}\n1. What is its speed?\n2. How far does it go in 5 hours at this speed?"
    )
    assert plan.texts()[1].startswith(car)


async def test_a_value_asked_for_beside_a_why_is_solved(thread_sympy_executor: None) -> None:
    message = (
        "A car brakes from 20 m/s to rest in 4 s.\n1. How far does it go?\n"
        "2. Why does it slow down, and what is its deceleration?"
    )
    route = await route_case(Case("why-and", "physics", message, Expect(), ""))
    assert route.context.verified_subject.solved_questions == (0, 1)


async def test_the_facts_open_no_heading(thread_sympy_executor: None) -> None:
    message = "A 2 kg ball moves at 3 m/s.\n1. Find its momentum.\n2. Find its kinetic energy."
    reply = (await route_case(Case("short", "physics", message, Expect(), ""))).instant_text or ""
    assert "### 1. Find its momentum." in reply and "### 2. Find its kinetic energy." in reply


async def test_a_fact_worded_like_an_order_stays_a_fact(thread_sympy_executor: None) -> None:
    """Without its rolling line a sphere's energy came out as a sliding body's 9 J."""
    message = (
        "A solid sphere rolls without slipping.\nIts mass is 2 kg and its speed is 3 m/s.\n"
        "1. What is its kinetic energy?\n2. What is its momentum?"
    )
    plan = plan_turn(message)
    assert all("rolls without slipping" in text for text in plan.texts())
    route = await route_case(Case("rolling", "physics", message, Expect(), ""))
    assert "9\\" not in route.verified_answer and "= 9 " not in route.verified_answer


def test_facts_with_no_full_stop_end_before_the_question() -> None:
    plan = plan_turn(
        "A 2 kg ball moves at 3 m/s\n1. Find its momentum.\n2. Explain what momentum means."
    )
    assert asks_in_words(plan.texts()[1]) and not asks_in_words(plan.texts()[0])


async def test_facts_ending_in_a_colon_are_no_heading(thread_sympy_executor: None) -> None:
    message = (
        "A car starts from rest and accelerates at 3 m/s^2 for 8 s:\n"
        "1. What is its final speed?\n2. How far does it travel?"
    )
    reply = (await route_case(Case("colon", "physics", message, Expect(), ""))).instant_text or ""

    assert "### 1. What is its final speed?" in reply and "### 2. How far does it travel?" in reply


def test_a_setting_among_a_problems_parts_is_still_a_setting() -> None:
    plan = plan_turn(f"{_BALL}\n1. Find the time to land.\n2. Can you switch to dark mode?")
    assert plan.parts[1].kind == "settings" and _BALL not in plan.parts[1].text


def test_the_weather_among_a_problems_parts_is_searched_for() -> None:
    plan = plan_turn(f"{_BALL}\n1. Find the time to land.\n2. What is the weather in Paris today?")
    assert [part.kind for part in plan.parts] == ["solve", "ask"]
    assert plan.parts[1].text == "What is the weather in Paris today?"


@pytest.mark.parametrize(
    "question",
    [
        "What is the capital of Kenya?",
        "Who wrote Hamlet?",
        "After it stops, how fast is it?",
        "What is its speed when it stops?",
        "What is its speed if it is thrown upwards?",
        "What is its speed if 50% of its mass is removed?",
        "What is its speed if it falls from 45 m?",
    ],
)
def test_a_question_the_facts_do_not_answer_goes_without_them(question: str) -> None:
    plan = plan_turn(f"{_BALL}\n1. Find the time to land.\n2. {question}")
    assert plan.worksheet and plan.texts()[1] == question


@pytest.mark.parametrize("when", ["after 1 s", "when it hits the ground", "when the ball lands"])
def test_a_moment_the_facts_reach_keeps_them(when: str) -> None:
    plan = plan_turn(f"{_BALL}\n1. Find the time to land.\n2. What is its speed {when}?")
    assert plan.texts()[1] == f"{_BALL} What is its speed {when}?"


def test_a_change_holds_for_every_later_part() -> None:
    plan = plan_turn(
        "A 3 kg cart moves at 4 m/s.\n1. What is its momentum?\n"
        "2. It comes to rest. What is its momentum?\n3. What is its kinetic energy?"
    )
    assert plan.texts()[2] == "What is its kinetic energy?"


@pytest.mark.parametrize("time", [8, 4])
def test_a_part_that_asks_of_a_moment_keeps_the_facts(time: int) -> None:
    car = "A car starts from rest and accelerates at 3 m/s^2 for 8 s."
    plan = plan_turn(f"{car}\n1. How far does it travel?\n2. What is its speed after {time} s?")
    assert plan.texts()[1] == f"{car} What is its speed after {time} s?"


async def test_a_moment_within_the_problem_is_never_checked_with_its_whole_time(
    thread_sympy_executor: None,
) -> None:
    """The 8 s would have given 24 m/s: the solver leaves the 4 s question to the reply."""
    message = (
        "A car starts from rest and accelerates at 3 m/s^2 for 8 s.\n"
        "1. How far does it travel?\n2. What is its speed after 4 s?"
    )
    route = await route_case(Case("moment", "physics", message, Expect(), ""))
    assert route.context.verified_subject is not None
    assert route.context.verified_subject.solved_questions == (0,)


def test_working_asked_for_below_one_problems_parts_is_kept() -> None:
    plan = plan_turn(
        f"{_BALL}\n1. Find the time to land.\n2. Find the final speed.\n\nExplain every step."
    )
    assert plan.worksheet and plan.context == "Explain every step."


@pytest.mark.parametrize(
    "facts, second",
    [
        ("A ball is thrown straight up at 20 m/s.", "When does it reach its highest point?"),
        ("A car travels 300 km in 4 h.", "At this rate, how long will 600 km take?"),
        ("A car accelerates from rest at 3 m/s^2 for 8 s.", "After 4 s, what is its speed?"),
        ("A car at 20 m/s brakes at 4 m/s^2.", "How far does it travel while stopping?"),
    ],
)
def test_a_question_about_a_moment_of_the_facts_keeps_them(facts: str, second: str) -> None:
    plan = plan_turn(f"{facts}\n1. What is its mean speed?\n2. {second}")
    assert plan.texts()[1] == f"{facts} {second}"


@pytest.mark.parametrize(
    "assumed", ["Neglect air resistance.", "Take g = 10 m/s^2.", "Assume there is no friction."]
)
def test_an_assumption_leaves_the_facts_true(assumed: str) -> None:
    ball = "A 2 kg ball is dropped from a height of 20 m."
    plan = plan_turn(f"{ball}\n1. {assumed} Find the time to land.\n2. Find the final speed.")
    assert plan.texts() == (
        f"{ball} {assumed} Find the time to land.",
        f"{ball} {assumed + ' ' if 'g =' in assumed else ''}Find the final speed.",
    )


def test_a_reminder_above_a_problem_is_no_fact_of_it() -> None:
    plan = plan_turn(
        "Remind me tomorrow to revise for my exam\nA 2 kg ball is dropped from a height of 20 m.\n"
        "1. Find the time to land.\n2. Find the final speed."
    )
    assert "reminder" in [part.kind for part in plan.parts]


async def test_a_car_speeding_up_is_never_solved_as_steady(thread_sympy_executor: None) -> None:
    """Its first line went as an order on how to answer, and 20 m/s for 5 s gave 100 m."""
    message = (
        "A car accelerates uniformly from rest.\nIt reaches 20 m/s in 5 s.\n"
        "1. What is its acceleration?\n2. How far does it travel?"
    )
    assert all("from rest" in text for text in plan_turn(message).texts())
    route = await route_case(Case("from-rest", "physics", message, Expect(), ""))
    block = route.context.verified_subject
    answers = [part.canonical_answer or "" for part in (block.question_parts or (block,))]
    assert not any("100" in answer for answer in answers), answers
