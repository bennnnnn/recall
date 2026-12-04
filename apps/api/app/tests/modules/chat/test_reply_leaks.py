"""A reply's notes to itself and its second copy come off before it saves (STEM round,
2026-12-03): every subject, every model."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from app.modules.chat.control_tokens import strip_control_tokens, until_control_run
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


# m-a#82 (STEM round, 2026-12-03): two scenarios whose Given blocks share P and r.
_TWO_SCENARIOS = (
    "To find out how much more you would get with yearly compounding, we need to compare the "
    "final amounts from both scenarios.\n\n"
    "## Scenario 1: Quarterly Compounding (Previous Answer)\n\n"
    "**Given**\n$P = 1200\\,\\mathrm{USD}$\n$r = 3.5\\%$\n$r = 0.035$\n"
    "$n = 4$ (compounded quarterly)\n$t = 4\\,\\mathrm{years}$\n\n"
    "**Formula**\n$A_q = P \\left(1 + \\frac{r}{n}\\right)^{nt}$\n\n"
    "**Substitution**\n$A_q = 1200 \\left(1 + \\frac{0.035}{4}\\right)^{4 \\times 4}$\n"
    "$A_q \\approx 1379.48\\,\\mathrm{USD}$\n\n"
    "## Scenario 2: Yearly Compounding\n\n"
    "**Given**\n$P = 1200\\,\\mathrm{USD}$\n$r = 3.5\\%$\n$r = 0.035$\n"
    "$n = 1$ (compounded yearly)\n$t = 4\\,\\mathrm{years}$\n\n"
    "**Formula**\n$A_y = P \\left(1 + \\frac{r}{n}\\right)^{nt}$\n\n"
    "**Substitution**\n$A_y = 1200 \\left(1.035\\right)^{4}$\n"
    "$A_y \\approx 1377.02\\,\\mathrm{USD}$\n\n"
    "## Comparison\n\n$\\Delta A = 1379.48 - 1377.02$\n$\\Delta A = 2.46\\,\\mathrm{USD}$\n"
)


def test_two_scenarios_that_share_their_first_givens_stay() -> None:
    """Review of #2789: Scenario 1 was cut as a first copy of Scenario 2."""
    assert last_worked_copy(_TWO_SCENARIOS) == _TWO_SCENARIOS


def test_a_prompt_s_system_tags_in_prose_stay() -> None:
    """Review of #2789: an answer about prompting writes "<system>" and "</system>"."""
    reply = (
        "Wrap the rules in <system>You are a tutor.</system> and put the question after "
        "them. Then test it with a few questions."
    )
    assert strip_control_tokens(reply, "how should I structure a prompt for my study bot?") == reply


async def _tokens(parts: list[str]) -> AsyncIterator[str]:
    for part in parts:
        yield part


async def test_the_stream_ends_where_the_saved_reply_is_cut() -> None:
    """Review of #2789: one "</assistant>" ended the saved reply but not the stream."""
    asked = "train going 25m/s brakes and stops in 400m how long"
    parts = ["The time is 32 s.", "\n</assistant>", "\nWait developer specifically", " more"]
    seen = [token async for token in until_control_run(_tokens(parts), asked)]
    assert seen == ["The time is 32 s."]
    assert strip_control_tokens("".join(parts), asked).strip() == "The time is 32 s."


async def test_the_stream_runs_on_when_the_message_asks_about_markup() -> None:
    asked = "what does </assistant> mean in a chat template?"
    parts = ["It closes", " the turn: </assistant>", " ends it."]
    assert [token async for token in until_control_run(_tokens(parts), asked)] == parts


@pytest.mark.parametrize(
    "sentence",
    [
        "Let me re-read the prompt's instruction: grade the answer first.",
        "I must follow this instruction even if my own calculation differs.",
        "My instructions say to grade the answer first.",
        "Wait developer specifically no text after repeats answer?",
    ],
)
def test_a_sentence_about_its_own_instructions_goes(sentence: str) -> None:
    reply = f"Your working is right: 5.18 m/s².\n\n{sentence}\n\nWell done."
    out = drop_prompt_leaks(reply, "for the exercise i get 5.18 m/s²")
    assert sentence not in out
    assert "Your working is right" in out and "Well done." in out


@pytest.mark.parametrize(
    "sentence",
    [
        "Always follow the instructions on the packet, and ask a pharmacist if unsure.",
        "If it still won't start, follow the instructions in the manual.",
        "The prompt wants you to compare both poems, so start with their imagery.",
        "The instructions say to round to 2 decimal places, so the answer is 3.14.",
        "The system states at the start and end of each cycle are equal.",
        "If the developer wants stable references, pin the version.",
        "The developer explicitly has to pass the token in the header.",
        "Looking at that card again, I made a mistake: 9.81 × 0.5279 = 5.18.",
    ],
)
def test_instructions_as_a_thing_of_the_world_stay(sentence: str) -> None:
    """Review of #2789: none of these is the model speaking of its own instructions."""
    reply = f"Here's the answer.\n\n{sentence}\n\nGood luck."
    assert drop_prompt_leaks(reply, "can you help with this?") == reply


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
    ],
)
def test_talk_of_prompts_the_user_asked_about_stays(asked: str, reply: str) -> None:
    assert drop_prompt_leaks(reply, asked) == reply
