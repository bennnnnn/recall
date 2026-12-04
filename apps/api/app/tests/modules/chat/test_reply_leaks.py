"""A reply's notes to itself and its second copy come off before it saves (STEM round,
2026-12-03): every subject, every model."""

from __future__ import annotations

import pytest

from app.modules.chat.control_tokens import strip_control_tokens
from app.modules.chat.prompt.prompt_leaks import drop_prompt_leaks
from app.modules.chat.repeated_fences import last_worked_copy

_ANSWER = (
    "**Given**  \n$u = 25\\,\\mathrm{m/s}$  \n$v = 0\\,\\mathrm{m/s}$  \n$s = 400\\,\\mathrm{m}$\n\n"
    "**Required**  \n$t$ (time)\n\n**Solution**\n\n$t = \\frac{2s}{u+v}$  \n$t = 32\\,\\mathrm{s}$\n\n"
    "**Answer**\n\n```answer\nverified: false\nt = 32\\,\\mathrm{s}\n```\n"
)


def test_a_role_tag_ends_the_reply_and_its_notes_and_second_copy_go() -> None:
    reply = (
        _ANSWER
        + "\nThe deceleration's magnitude is **0.78125 m/s²**.\n</assistant>\n \n"
        + "Wait developer specifically no text after repeats answer? It says no closing "
        + "sentence repeating values. Should remove.\n\n"
        + _ANSWER
    )
    out = strip_control_tokens(reply, "train going 25m/s brakes and stops in 400m how long")
    assert "</assistant>" not in out and "developer" not in out
    assert out.count("**Given**") == 1


@pytest.mark.parametrize(
    "asked",
    [
        "what does </assistant> mean in a chat template?",
        "write an xml config with a <system> tag",
    ],
)
def test_a_role_tag_the_user_asks_about_stays(asked: str) -> None:
    reply = "A closing tag looks like </assistant> or </system>, and it ends a turn."
    assert strip_control_tokens(reply, asked) == reply


def test_a_worked_answer_written_twice_is_kept_once_the_last_copy() -> None:
    second = _ANSWER.replace("t = 32\\,\\mathrm{s}\n```", "t = 32.0\\,\\mathrm{s}\n```")
    out = last_worked_copy(_ANSWER + "\n" + second)
    assert out.count("**Given**") == 1
    assert "32.0" in out


def test_two_parts_each_with_its_own_given_stay() -> None:
    other = _ANSWER.replace("$u = 25", "$u = 30")
    text = _ANSWER + "\n---\n\n" + other
    assert last_worked_copy(text).count("**Given**") == 2


@pytest.mark.parametrize(
    "sentence",
    [
        "Let me re-read the prompt's instruction: grade the answer first.",
        "The prompt *states* as a fact for this exercise that the key is right.",
        "Since the instructions explicitly state the right answer is 5.35 m/s², I will align with that.",
        "I must follow this instruction even if my own calculation differs.",
        "Looking at that card again, I slipped: the correct distance is about 17.1 m.",
    ],
)
def test_a_sentence_about_its_own_instructions_goes(sentence: str) -> None:
    reply = f"Your working is right: 5.18 m/s².\n\n{sentence}\n\nWell done."
    out = drop_prompt_leaks(reply, "for the exercise i get 5.18 m/s²")
    assert sentence not in out
    assert "Your working is right" in out and "Well done." in out


@pytest.mark.parametrize(
    ("asked", "reply"),
    [
        (
            "how do I write a good system prompt for my bot?",
            "Follow the instructions you set in the prompt: the prompt states the role first.",
        ),
        (
            "what do the instructions on the exam paper say about calculators?",
            "The instructions say a scientific calculator is allowed.",
        ),
        (
            "my flashcards app has a card for each word",
            "Each card holds a word; I made a mistake earlier with the card count.",
        ),
    ],
)
def test_talk_of_prompts_the_user_asked_about_stays(asked: str, reply: str) -> None:
    assert drop_prompt_leaks(reply, asked) == reply
