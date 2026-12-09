"""Follow-up questions are new to the chat and fit the question asked (2026-10-24).

One study chat showed "Why use Kelvin not Celsius?" under four replies after the user
had asked it, offered "What if it was $-2x + 5 = 0$?" beside "How does it change for
$-2x + 5 = 0$?", and answered "who was Charles from Charles's law?" with "What if the
temperature doubles?". A chat the next day showed "What if perimeter was 48 cm?" after
"What if the perimeter was 48 cm?".
"""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from app.core.config import Settings
from app.modules.account.lifecycle import purge_user_redis_keys
from app.modules.chat.related import related_prompts
from app.modules.chat.related.related_prompts import (
    RelatedQuestions,
    generate_related_questions,
    schedule_related_prompts,
    shown_in_chat,
)
from app.modules.chat.related.related_questions import accepted_questions, follow_up_topic
from app.modules.chat.related.repeats import (
    changed_symbol,
    changes_a_kept_symbol,
    changes_a_kept_unit,
    repeats_earlier,
)

_ASKED = "Why is temperature in Kelvin for Charles's law?"
_BLOCK = (
    "A 2 kg block slides down a frictionless incline of angle 30 degrees. "
    "Find its acceleration and the normal force."
)
_REPLY = "Charles's law ties volume to absolute temperature, so it needs kelvin. " * 6


@pytest.mark.parametrize(
    ("candidate", "earlier"),
    [
        ("Why use Kelvin not Celsius?", ["Why use Kelvin not Celsius?"]),
        ("Why use Kelvin instead of Celsius?", ["Why use Kelvin not Celsius?"]),
        ("Why use Kelvin for Charles's Law?", [_ASKED]),
        ("How does it change for $-2x + 5 = 0$?", ["What if it was $-2x+5=0$?"]),
        ("Why do mole ratios matter?", ["How do mole ratios work?"]),
        # Without its articles and pronouns, the same question; a number is its topic too.
        ("What if perimeter was 48 cm?", ["What if the perimeter was 48 cm?"]),
        ("What if the perimeter were 48 cm?", ["What if perimeter was 48 cm?"]),
        ("How would a 48 cm perimeter change the area?", ["What if the perimeter was 48 cm?"]),
        ("Why do you divide by 6?", ["Why do we divide by 6?"]),
        ("What is the mole?", ["What is mole?"]),
        ("What if the speed was 2.5 m/s?", ["What if speed was 2.5 m/s?"]),
        ("What if the mass was 4 kg?", ["What if mass is 4 kg?"]),
        # The same number and unit written another way (second review, 2026-10-25).
        ("Why is the speed 19.6 m/s after 2 s?", ["why is the speed 19.6 m/s after 2 seconds?"]),
        (
            "How long does the stone take to fall 45 m?",
            ["how long does the stone take to fall 45 meters?"],
        ),
        ("Why is g 9.8 m/s² near the surface?", ["Why is g 9.8 m/s^2 near the surface?"]),
        (
            "What's the voltage across the 4 \u03a9 resistor?",
            ["What's the voltage across the 4 ohm resistor?"],
        ),
        ("What if the price rose to $1,200?", ["What if the price rose to $1200?"]),
        ("What if it falls from 2,000 m?", ["What if it falls from 2000 m?"]),
        (
            "How much heat melts 2 kg of ice at 0 °C?",
            ["How much heat melts 2 kg of ice at 0 degrees?"],
        ),
        # One change named two ways, a word and its symbol (live, 2026-11-02).
        ("What if t was 4 s?", ["What if the time was 4 s?"]),
        ("What if $t$ was 4 s?", ["What if the time was 4 seconds?"]),
        ("And if $v_f$ was 30 m/s?", ["What if the final speed was 30 m/s?"]),
        # One case after two openers (live chat, 2026-12-09).
        ("What happens if no oxygen?", ["What if no oxygen?"]),
        ("What would happen if the rope snapped?", ["What if the rope snapped?"]),
    ],
)
def test_a_reworded_question_repeats_the_earlier_one(candidate: str, earlier: list[str]) -> None:
    assert repeats_earlier(candidate, earlier)


@pytest.mark.parametrize(
    ("candidate", "earlier"),
    [
        ("What if pressure halves?", ["What if pressure doubles?"]),
        ("What if $3x + 3 = 7$?", ["What if $3x + 3 = 5$?"]),
        ("How does pressure affect volume?", ["What if pressure doubles and volume halves?"]),
        ("Why use Kelvin?", ["Why use Kelvin not Celsius?"]),  # one topic word decides nothing
        ("Who discovered Boyle's law?", [_ASKED, ""]),
        # A name in maths is no equation; a longer question on a shared topic is new.
        ("What if $x$ were negative?", ["Why isolate $x$ first?"]),
        (
            "What is the boiling point of water?",
            ["Why does water's boiling point drop at altitude?"],
        ),
        # A what-if on one quantity of a problem statement is the point of a follow-up.
        ("What if the angle is 45 degrees?", [_BLOCK]),
        ("How does the normal force change with angle?", [_BLOCK]),
        # Another number, sign or quantity is another question; numbers alone are no topic.
        ("What if the perimeter was 60 cm?", ["What if the perimeter was 48 cm?"]),
        ("What if the area was 48 cm²?", ["What if the perimeter was 48 cm?"]),
        ("What if the speed was -5 m/s?", ["What if the speed was 5 m/s?"]),
        ("What if $2x - 5 = 0$?", ["What if $2x + 5 = 0$?"]),
        ("What if it was dropped from 10 m?", ["What if it was dropped from 20 m?"]),
        ("What if the width was 6 cm?", ["What if the length was 6 cm?"]),
        ("What is the acceleration at 45 degrees?", ["What if the angle is 45 degrees?"]),
        ("How can 4 + 3 also make 7?", ["Why does 3 + 4 equal 7?"]),
        # A pronoun may stand for anything: "it" is not the feather.
        ("Why does the feather fall slower?", ["Why does it fall?"]),
        # Numbers in order, with their sign, root, fraction and unit (review, 2026-10-25).
        ("What if the slope was 3/2?", ["What if the slope was 2/3?"]),
        ("What if the ratio was 3:2?", ["What if the ratio was 2:3?"]),
        ("What if the slope was 1/2?", ["What if the slope was 2?"]),
        ("What if the speed was \u22125 m/s?", ["What if the speed was 5 m/s?"]),
        ("What if x were \u221a2?", ["What if x were 2?"]),
        ("What if the speed was 5 km/h?", ["What if the speed was 5 m/s?"]),
        ("What if the temperature was 300 K?", ["What if the temperature was 300 °C?"]),
        ("What if the mass was 2 kg?", ["What if the mass was 2 g?"]),
        ("What if the loan was $10,000?", ["What if the loan was $10,000 over 5 years?"]),
        # The same value for two quantities, named apart in words or by symbols.
        ("What if $v_i$ was 30 m/s?", ["What if $v_f$ was 30 m/s?"]),
        ("What if v_i was 30 m/s?", ["What if v_f was 30 m/s?"]),
        ("What if the initial speed was 30 m/s?", ["What if the final speed was 30 m/s?"]),
        ("What if x was 4 cm?", ["What if y was 4 cm?"]),
        ("What if the time was 4 s?", ["How far does it go in 4 s?"]),
        # "a" may be the variable, not an article.
        ("What if a = 2?", ["What if it = 2?"]),
        ("What if a doubled?", ["What if it doubled?"]),
        # Another case after the same opener.
        ("What if more oxygen?", ["What if no oxygen?"]),
        ("What happens if the rope holds?", ["What if the rope snapped?"]),
    ],
)
def test_a_new_question_is_not_a_repeat(candidate: str, earlier: list[str]) -> None:
    assert not repeats_earlier(candidate, earlier)


def test_a_set_keeps_one_of_two_alike_and_none_asked_before() -> None:
    kept = accepted_questions(
        "wait the answer is negative, is that allowed?",
        [
            "What if it was $-2x + 5 = 0$?",
            "How does it change for $-2x + 5 = 0$?",
            "Why use Kelvin not Celsius?",
            "Can a negative answer check out in the equation?",
        ],
        problem="solve 2x + 5 = 0",
        anchors=set(),
        earlier=["Why use Kelvin not Celsius?"],
    )
    assert kept == [
        "What if it was -2x + 5 = 0?",
        "Can a negative answer check out in the equation?",
    ]


@pytest.mark.parametrize(
    ("question", "topic"),
    [
        ("who was charles from charles's law anyway?", ("general", None)),
        (_ASKED, ("general", None)),
        ("What is photosynthesis?", ("general", None)),
        # Something to vary, or a task rather than a question: the problem's why, what-if
        # and next step, as before.
        ("What is the derivative of sin x?", ("subject", None)),
        ("what is the force on a 10 kg object accelerating at 3 m/s^2", ("subject", None)),
        ("Calculate the molar mass of glucose", ("subject", None)),
        ("I don't understand Charles's law", ("subject", None)),
    ],
)
def test_a_question_with_nothing_to_change_gets_the_topics_next_questions(
    question: str, topic: tuple[str, str | None] | None
) -> None:
    got = follow_up_topic(question, _REPLY, [], allow_general=True)
    if topic is not None and topic[0] == "subject" and topic[1] is None:
        topic = ("subject", question)
    assert got == topic


def test_a_tapped_why_keeps_its_what_ifs() -> None:
    kept = accepted_questions(
        "Why does the normal force get smaller?",
        [
            "What if the angle is 45 degrees?",
            "What is the acceleration at 60 degrees?",
            "How does the normal force change with angle?",
        ],
        problem=_BLOCK,
        earlier=["Why does the normal force get smaller?"],
    )
    assert len(kept) == 3


def test_a_line_after_a_numberless_question_is_judged_as_any_question() -> None:
    prior = [
        {"role": "user", "content": "who was charles from charles's law anyway?"},
        {"role": "assistant", "content": "Jacques Charles was a French physicist."},
    ]
    assert (
        follow_up_topic("do you have a picture of him?", "Here he is.", prior, allow_general=True)
        is None
    )


async def test_the_model_reads_what_the_chat_asked_and_was_shown() -> None:
    prior = [
        {"role": "user", "content": _ASKED},
        {"role": "assistant", "content": "Because volume tracks absolute temperature."},
    ]
    with patch.object(related_prompts, "complete_structured", new_callable=AsyncMock) as complete:
        complete.return_value = RelatedQuestions(
            questions=[
                "Why use Kelvin for Charles's Law?",
                "Who was Jacques Charles?",
                "What did Gay-Lussac add to Charles's work?",
                "How was absolute zero first estimated?",
            ]
        )
        prompts = await generate_related_questions(
            Settings(),
            "who was charles from charles's law anyway?",
            _REPLY,
            prior,
            shown=["Why use Kelvin not Celsius?"],
        )
    call = complete.await_args
    assert call is not None
    sent = call.kwargs["messages"][1]["content"]
    assert "Already asked or suggested in this chat" in sent
    assert f"- {_ASKED}" in sent and "- Why use Kelvin not Celsius?" in sent
    assert prompts == [
        "Who was Jacques Charles?",
        "What did Gay-Lussac add to Charles's work?",
        "How was absolute zero first estimated?",
    ]


async def test_shown_questions_are_kept_per_chat_for_the_next_set(fake_redis) -> None:
    first = [
        "Who was Jacques Charles?",
        "What did Gay-Lussac add to Charles's work?",
        "How was absolute zero first estimated?",
    ]
    with patch.object(related_prompts, "complete_structured", new_callable=AsyncMock) as complete:
        complete.return_value = RelatedQuestions(questions=first)
        task = schedule_related_prompts(
            fake_redis,
            Settings(),
            message_id="m1",
            question="who was charles from charles's law anyway?",
            answer=_REPLY,
            chat=("u1", "c1"),
        )
        assert task is not None
        await task
    assert await shown_in_chat(fake_redis, "u1", "c1") == first
    assert await shown_in_chat(fake_redis, "u1", "c2") == []
    stored = await fake_redis.get("related_prompts:shown:u1:c1")
    assert json.loads(stored) == first


async def test_the_account_purge_drops_what_a_chat_was_shown(fake_redis) -> None:
    user_id = uuid4()
    await fake_redis.set(f"related_prompts:shown:{user_id}:{uuid4()}", json.dumps(["q?"]))
    assert await purge_user_redis_keys(fake_redis, user_id) == 1


@pytest.mark.parametrize(
    ("text", "numbers"),
    [
        ("slope 3/2, ratio 3:2", ["3/2", "3:2"]),
        # A spaced slash divides two numbers: the problem's 45 and 9.8 stay its own.
        ("about 153.9 / 100 tiles", ["153.9", "100"]),
        ("t = √(2 × 45 / 9.8)", ["2", "45", "9.8"]),
        ("−5 m/s² and $1,200", ["-5 m/s^2", "1200 $"]),
    ],
)
def test_numbers_are_read_one_way(text: str, numbers: list[str]) -> None:
    from app.modules.chat.follow_up_units import quantities

    assert [str(quantity) for quantity in quantities(text)] == numbers


@pytest.mark.parametrize(
    "text, symbol",
    [
        ("What if $v_0$ was 30 m/s?", "v0"),
        ("What if $v_0 = 10\\text{ m/s}$?", "v0"),
        ("What if v0 was 40 m/s?", "v0"),
        ("What if v_{0} was 5 m/s?", "v0"),
        ("What if $\\theta$ was 45°?", "\\theta"),
        ("What if x was 4?", "x"),
        ("How high with $v_0 = 30\\text{ m/s}$?", "v0"),
        ("How long to rise with $g = 10$?", "g"),
        # Words, an equation, another kind of question: nothing to compare by symbol.
        ("What if air resistance mattered?", None),
        ("What if a ball was heavier?", None),
        ("What if it took 2 s?", None),
        ("What if $3x + 3 = 5$?", None),
        ("Why use $v_0^2$ in the formula?", None),
        ("Why does $v^2 = v_0^2 - 2gh$ hold?", None),
        # An explanation names a value; an equation or a parity is no new number.
        ("Why is $g = 9.8$ m/s² here?", None),
        ("What if $y = 3x + 1$?", None),
        ("What if $x \\geq 3$?", None),
        ("What if n is even?", None),
        ("How high with $v_0 = 15\\text{ m/s}$?", "v0"),
        # An evaluation at a value asks about the variable; it changes nothing (#2345 review).
        ("What is the speed at $t = 2$ s?", None),
        ("What is the sum for $n = 5$?", None),
    ],
)
def test_changed_symbol_reads_one_name_however_written(text: str, symbol: str | None) -> None:
    assert changed_symbol(text) == symbol


def test_one_set_varies_each_quantity_once() -> None:
    """Live (2026-11-07): three chips were v_0 at 30, 40 and 50 m/s under a thrown ball."""
    question = "A ball is thrown straight up at 20 m/s. How high does it go?"
    kept = accepted_questions(
        question,
        [
            "What if $v_0$ was 30 m/s?",
            "What if $v_0$ was 40 m/s?",
            "What if v0 was 50 m/s?",
            "What if $g$ was $1.6\\text{ m/s}^2$?",
            "How long does it take to rise?",
        ],
    )
    assert kept == [
        "What if v₀ was 30 m/s?",
        "What if g was 1.6 m/s²?",
        "How long does it take to rise?",
    ]


def test_one_set_sets_each_unit_once() -> None:
    """Round 2 (2026-12-06, jordan #86): "What if mass was 23 g?" and "What if mass was 20 g?"
    were one set: a quantity named in words is no symbol. A what-if naming it another way
    ("propane") may be another quantity, so it stays."""
    question = "how many grams of co2 if i burn 22 g of propane"
    kept = accepted_questions(
        question,
        [
            "What if mass was 23 g?",
            "What if propane was 11 g?",
            "What if mass was 20 g?",
            "Why multiply moles of propane by 3?",
            "What if oxygen ran out first?",
        ],
    )
    assert kept == [
        "What if mass was 23 g?",
        "What if propane was 11 g?",
        "Why multiply moles of propane by 3?",
    ]


@pytest.mark.parametrize(
    ("first", "second"),
    [
        (  # under "A car speeds up from 5 m/s to 25 m/s in 4 s"
            "What if the initial speed was 10 m/s?",
            "What if the final speed was 30 m/s?",
        ),
        (  # under "A $15,000 car loan at 6% for 5 years with 20% down"
            "What if the rate was 5%?",
            "What if I put 25% down?",
        ),
        (  # under "Two blocks: m_1 = 2 kg and m_2 = 4 kg" (review round 2)
            "What if m₁ = 4 kg?",
            "What if m₂ = 8 kg?",
        ),
        ("What if v₀ = 30 m/s?", "What if v = 20 m/s?"),
        # Review round 3: a symbol and words name two quantities.
        ("What if $v_0$ was 30 m/s?", "What if the final speed was 5 m/s?"),
        ("What if propane was 11 g?", "What if O₂ was 50 g?"),
        (
            "What if the car cost $12,000?",
            "What if I put $4,000 down?",
        ),
    ],
)
def test_two_what_ifs_in_one_unit_on_two_named_quantities_both_stay(
    first: str, second: str
) -> None:
    """Review (2026-12-06): one unit is not one quantity; the names in words tell them apart."""
    assert not changes_a_kept_unit(second, [first])


def test_an_explanation_or_an_equation_never_blocks_a_what_if() -> None:
    """Review (2026-11-07): "Why is $g = 9.8$ m/s² here?" dropped "What if $g$ was 1.6 m/s²
    on the Moon?", and "What if $y = 3x + 1$?" dropped "What if $y = 2x - 4$?"."""
    assert not changes_a_kept_symbol(
        "What if $g$ was 1.6 m/s² on the Moon?", ["Why is $g = 9.8$ m/s² here?"]
    )
    assert not changes_a_kept_symbol("What if $y = 2x - 4$?", ["What if $y = 3x + 1$?"])
    assert not changes_a_kept_symbol("What if n is odd?", ["What if n is even?"])
    assert changes_a_kept_symbol("How high with $v_0 = 30$ m/s?", ["What if $v_0$ was 40 m/s?"])


def test_two_evaluations_of_one_variable_are_two_chips() -> None:
    """Review (#2345): "the speed at $t = 2$ s" dropped "the height at $t = 4$ s"."""
    assert not changes_a_kept_symbol(
        "What is the height at $t = 4$ s?", ["What is the speed at $t = 2$ s?"]
    )
    assert not changes_a_kept_symbol(
        "What is the sum for $n = 10$?", ["What is the sum for $n = 5$?"]
    )


@pytest.mark.parametrize(
    ("candidate", "kept"),
    [
        ("What if a₁ = 7?", "What if a₁ = 5?"),
        ("What if a₁ = 7?", "What if $a_1 = 5$?"),
        ("What if λ = 600 nm?", "What if λ = 500 nm?"),
    ],
)
def test_a_symbol_written_as_characters_is_changed_once(candidate: str, kept: str) -> None:
    """Review round 2 (2026-12-06): the chips write a₁ now, and "What if a₁ = 5?" beside
    "What if a₁ = 7?" (a sequence with a_1 = 2) is the 2026-11-07 repeat again."""
    assert changes_a_kept_symbol(candidate, [kept])


def test_two_equation_what_ifs_in_plain_text_both_stay() -> None:
    """Review round 3: written bare, "y = 2x - 4" sets no value, so it changes no symbol."""
    assert accepted_questions(
        "Find the slope and intercept of y = 3x + 1",
        [
            "What if $y = 2x - 4$?",
            "What if $y = -x + 1$?",
            "Why is the slope 3 here?",
        ],
    ) == ["What if y = 2x - 4?", "What if y = -x + 1?", "Why is the slope 3 here?"]


def test_a_what_if_naming_nothing_repeats_the_one_before() -> None:
    assert changes_a_kept_unit("What if it was 10 m/s?", ["What if v₀ = 30 m/s?"])
