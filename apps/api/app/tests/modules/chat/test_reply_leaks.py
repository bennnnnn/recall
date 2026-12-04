"""A reply's notes to itself come off before it saves (STEM round, 2026-12-03): every
subject, every model. When in doubt the text stays: a leaked line harms less than a deleted
answer (review of #2789)."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from app.modules.chat.control_tokens import strip_control_tokens, until_control_run
from app.modules.chat.prompt.prompt_leaks import drop_prompt_leaks
from app.modules.chat.repeated_fences import drop_repeated_fences

_ANSWER = (
    "**Given**  \n$u = 25\\,\\mathrm{m/s}$  \n$v = 0\\,\\mathrm{m/s}$  \n$s = 400\\,\\mathrm{m}$\n\n"
    "**Required**  \n$t$ (time)\n\n**Solution**\n\n$t = \\frac{2s}{u+v}$  \n$t = 32\\,\\mathrm{s}$\n\n"
    "**Answer**\n\n```answer\nverified: false\nt = 32\\,\\mathrm{s}\n```\n"
)
_TRAIN = "train going 25m/s brakes and stops in 400m how long it take and whats the decel"


def test_a_role_tag_ends_the_reply_and_its_notes_and_second_copy_go() -> None:
    """p-a#88: "</assistant>" on its own line, the model's notes, the solution again."""
    reply = (
        _ANSWER
        + "\nThe deceleration's magnitude is **0.78125 m/s²**.\n</assistant>\n \n"
        + "Wait developer specifically no text after repeats answer? It says no closing "
        + "sentence repeating values. Should remove.\n\n"
        + _ANSWER
    )
    out = strip_control_tokens(reply, _TRAIN)
    assert "</assistant>" not in out and "developer" not in out
    assert out.count("**Given**") == 1


@pytest.mark.parametrize(
    ("asked", "reply"),
    [
        (
            "what does </assistant> mean in a chat template?",
            "A closing tag looks like\n</assistant>\nand it ends a turn.",
        ),
        (
            "write an xml config with a <system> tag",
            "Put the rules first.\n</assistant>\nThen close it.",
        ),
        # Review of #2789: a few-shot pair in prose, its own "<assistant>" before the close.
        (
            "how do I give my study chatbot a few examples so it answers in my style?",
            "Show it a pair first: <user>What's 2+2?</user> <assistant>It's 4!</assistant> "
            "Then add two more pairs.",
        ),
        (
            "how do I give my study chatbot a few examples so it answers in my style?",
            "Show it a pair first:\n<user>What's 2+2?</user>\n<assistant>It's 4!\n</assistant>\n"
            "Then add two more pairs.",
        ),
        # Review of #2789: an opener with attributes is the reply's own too.
        (
            "how do I give my study chatbot a few examples so it answers in my style?",
            'Show it a pair first:\n<assistant id="1">\nIt\'s 4!\n</assistant>\n'
            "Then add two more pairs.",
        ),
        # Review of #2789: a developer pair in prose, its own opener before the close.
        (
            "how should I set up my chatbot's rules?",
            "Wrap your rules like this:\n<developer>\nYou are a terse tutor.\n</developer>\n"
            "Then add the user message.",
        ),
        # A prompt's own system tags in prose.
        (
            "how should I structure a prompt for my study bot?",
            "Wrap the rules in <system>You are a tutor.</system> and put the question after "
            "them. Then test it with a few questions.",
        ),
    ],
)
def test_a_role_tag_written_on_purpose_stays(asked: str, reply: str) -> None:
    assert strip_control_tokens(reply, asked) == reply


@pytest.mark.parametrize(
    "asked",
    ["what's the price tag on a tesla?", "write an html email signature for me"],
)
def test_markup_words_spare_the_role_tag_only_never_the_turn_end_token(asked: str) -> None:
    """Review of #2789: "<|im_end|>" still ends the reply on a message with "tag" or "html"."""
    assert strip_control_tokens("4.<|im_end|>\nWait the user asked…", asked) == "4."


@pytest.mark.parametrize(
    "reply",
    [
        # Review of #2789: "solve it two ways", both methods under the same Given.
        "## Method 1: Kinematics\n\n"
        + _ANSWER
        + "\n## Method 2: Energy conservation\n\n"
        + _ANSWER,
        _ANSWER + "\n" + _ANSWER.replace("32\\,", "32.0\\,"),
    ],
)
def test_a_worked_answer_written_twice_stays_whole(reply: str) -> None:
    """No pass takes a second copy of a worked answer out: two methods or two scenarios share
    their Given, and telling them from a restart is not safe."""
    assert drop_repeated_fences(reply) == reply


async def _tokens(parts: list[str]) -> AsyncIterator[str]:
    for part in parts:
        yield part


@pytest.mark.parametrize(
    "parts",
    [
        ["The time is 32 s.", "\n</assistant>", "\nWait developer specifically", " more"],
        # Review of #2789: the gateway hands the tag over in two pieces.
        ["The time is 32 s.\n</ass", "istant>\nWait developer specifically", " more"],
        ["The time is 32 s.<|i", "m_end|>\nWait the user asked", " more"],
        # Review of #2789: the turn end shares a piece with the reply's last words.
        ["The time is", " 32 s.\n</assistant>\nWait developer specifically", " more"],
        ["The time is", " 32 s.<|im_end|>\nWait the user asked", " more"],
    ],
)
async def test_the_stream_ends_where_the_saved_reply_is_cut(parts: list[str]) -> None:
    seen = [token async for token in until_control_run(_tokens(parts), _TRAIN)]
    assert "".join(seen).strip() == "The time is 32 s."
    assert strip_control_tokens("".join(seen), _TRAIN).strip() == "The time is 32 s."


async def test_a_held_back_start_that_is_no_token_is_shown() -> None:
    parts = ["x <", "5 and y </b", "> done"]
    seen = [token async for token in until_control_run(_tokens(parts), _TRAIN)]
    assert "".join(seen) == "".join(parts)


@pytest.mark.parametrize(
    "asked",
    [
        "what does </assistant> mean in a chat template?",
        # Review of #2789: markup words alone spare the role tag in the stream too.
        "write an xml config with a <system> tag",
    ],
)
async def test_the_stream_runs_on_when_the_message_asks_about_markup(asked: str) -> None:
    parts = ["It closes", " the turn:\n</assistant>", " ends it."]
    assert "".join([t async for t in until_control_run(_tokens(parts), asked)]) == "".join(parts)


@pytest.mark.parametrize(
    "parts",
    [
        # Review of #2789: a full-width end token split anywhere, its closing bar included.
        ["The time is 32 s.<\uff5cend\u2581of", "\u2581sentence\uff5c>\nWait notes"],
        ["The time is 32 s.<\uff5cend\u2581of\u2581sentence\uff5c", ">\nWait notes"],
        # A role opener whose role word comes in the next piece.
        ["The time is 32 s.\n<|im_start|>", "user\nWhat else"],
        # Review of #2789: and one whose role word is split too.
        ["The time is 32 s.\n<|im_start|>us", "er\nWhat else"],
    ],
)
async def test_a_split_turn_end_is_held_back_until_it_is_whole(parts: list[str]) -> None:
    """Review of #2789: the token's start was shown, then the saved reply dropped it."""
    seen = [token async for token in until_control_run(_tokens(parts), _TRAIN)]
    assert "".join(seen).strip() == "The time is 32 s."


@pytest.mark.parametrize(
    "parts",
    [
        # Review of #2789: a turn end quoted in code is text, open fence or closed span.
        ["The template ends:\n```\n<|im_end|>\n", "Then the next turn.", "\n```"],
        ["Write `<|im_end|>` at", " the end of each turn."],
        # Review of #2789: the span closes in a later piece, after the token.
        ["Add `", "<|eot_id|>", "` as a stop string."],
        ["Add `", "<|eot_id|>", "` as a stop string.\nThen restart it."],
    ],
)
async def test_a_turn_end_in_code_does_not_stop_the_stream(parts: list[str]) -> None:
    seen = [token async for token in until_control_run(_tokens(parts), _TRAIN)]
    assert "".join(seen) == "".join(parts)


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
        # Review of #2789: a system of equations.
        "Let me re-read the system: 2x + y = 5 and x - y = 1.",
        "Let me re-read the system of equations to be sure.",
        # Review of #2789: an essay's prompt, and a character's own words in a story.
        "Let me re-read the prompt: it asks you to compare how both poets use imagery.",
        '"I must obey my instructions," the robot whispered.',
        "Looking at that card again, I made a mistake: 9.81 × 0.5279 = 5.18.",
    ],
)
def test_instructions_as_a_thing_of_the_world_stay(sentence: str) -> None:
    """Review of #2789: none of these is the model speaking of its own instructions."""
    reply = f"Here's the answer.\n\n{sentence}\n\nGood luck."
    assert drop_prompt_leaks(reply, "can you help with this?") == reply


@pytest.mark.parametrize(
    "parts",
    [
        ["Press Ctrl+` to open it.", "<|im_end|>\nWait notes", " more"],
        # The line ends with the backtick unclosed, or the stream ends there.
        ["Press Ctrl+` to open it.", "<|im_end|>", " Wait notes\nmore"],
        ["Press Ctrl+` to open it.", "<|im_end|>", " Wait notes"],
        # A line that runs on long past the turn end still ends at it.
        ["Press Ctrl+` to open it.", "<|im_end|>", *[" Wait notes about it"] * 15],
        ["Press Ctrl+` to open it.", "<|im_end|>", *[" Wait notes about it"] * 15, "\nmore"],
    ],
)
async def test_a_stray_backtick_is_no_code_to_the_stream(parts: list[str]) -> None:
    """Review of #2789: the saved cut reads a stray backtick as no code; so does the stream,
    once its line or the reply has ended."""
    seen = "".join([token async for token in until_control_run(_tokens(parts), _TRAIN)])
    assert seen == "Press Ctrl+` to open it."
    assert strip_control_tokens("".join(parts), _TRAIN) == seen


@pytest.mark.parametrize(
    "parts",
    [
        ["Add `", "<|eot_id|>", "` as a stop string."],
        ["Press Ctrl+` to open it.", "<|im_end|>", " Wait notes\nmore"],
        ["The time is", " 32 s.\n</assistant>\nWait notes", " more"],
    ],
)
async def test_the_stream_shows_what_the_saved_reply_keeps(parts: list[str]) -> None:
    """The stream and the saved cut read every piece the same way (review of #2789)."""
    seen = "".join([token async for token in until_control_run(_tokens(parts), _TRAIN)])
    assert seen.rstrip() == strip_control_tokens("".join(parts), _TRAIN).rstrip()
