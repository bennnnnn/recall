"""The user's name now and then, and a frightening turn met plainly.

The owner's Greeting chat (2026-11-15): "bini" in 94 of 100 replies, every line of an
emergency role-play included, which also told the user when to fire a gun.
"""

from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from app.modules.chat.message_notes import message_notes
from app.modules.chat.name_use import named_lately, without_name
from app.modules.chat.prompt.prompt_sections import STABLE_SECTIONS
from app.modules.chat.prompt_constants.care import DISTRESS_RULE, PERSONAL_HELP_RULE


@pytest.mark.parametrize(
    "reply, without",
    [
        ("Hey bini! 👋 What's on your mind?", "Hey! 👋 What's on your mind?"),
        ("**A is correct, bini!** 🎉 France.", "**A is correct!** 🎉 France."),
        ("Sorry, bini, that's fair.", "Sorry, that's fair."),
        ("Bini, call 911 now.", "Call 911 now."),
        ('Bini, "To eat" is a plot twist.', '"To eat" is a plot twist.'),
        ("Alright, Bini — round two.", "Alright — round two."),
        ("Great question, bini!", "Great question!"),
        # Between commas inside a sentence (the 80-message replay, 2026-11-19).
        (
            "That's a lot to take in, Bini, and it makes sense.",
            "That's a lot to take in, and it makes sense.",
        ),
        ("I hear you, Bini, and I won't bring it up.", "I hear you, and I won't bring it up."),
        # Not where it addresses them (review, 2026-11-15): kept.
        ("I'm glad. Bini, rest well.", None),
        ("Bini is a lovely name.", None),
        ("Bini, Anna and Carl are on the team.", None),
        ("Invite Anna, Bini, and Carl.", None),
        ("I told my sister, Bini, and Carl.", None),
        ("Call Bini.", None),
        ("Head down Bini Street, then turn left.", None),
        ("Here's your email:\n\nDear Bini,\n\nThanks for the invite.", None),
        ("Hi Bini, thanks for yesterday!", None),
        ("Best,\nBini", None),
        ("- Great work, Bini!", None),
        ("> Great work, Bini!", None),
        ("Run `print('Hi, Bini!')` to test.", None),
        ("```copy\nHi Sam, it's Bini, see you soon.\n```", None),
        # Another case, or another word that holds the name.
        ("Great question, BINI!", None),
        ("Try the binicorn app, sir.", None),
    ],
)
def test_the_name_goes_from_where_it_addresses_them(reply: str, without: str | None) -> None:
    # The owner's profile spells it "bini"; "Bini" is the same name capitalised.
    assert without_name(reply, "bini") == (reply if without is None else without)


@pytest.mark.parametrize(
    ("name", "reply"),
    [
        ("Max", "Use 8 GB, max."),
        ("Will", "Free will."),
        ("Joy", "Pure joy!"),
        ("Grace", "Saving grace."),
        ("May", "Last May."),
        ("Summer", "Hello summer!"),
        ("Hope", "Lost hope."),
    ],
)
def test_a_name_that_is_a_word_stays_a_word(name: str, reply: str) -> None:
    # Matched as the profile spells it or capitalised, and only where it addresses them.
    assert without_name(reply, name) == reply


def test_the_name_waits_two_replies_after_one_used_it() -> None:
    def row(role: str, text: str) -> SimpleNamespace:
        return SimpleNamespace(role=role, content=text)

    named = [row("assistant", "Hey bini!"), row("user", "hi"), row("assistant", "Sure.")]
    assert named_lately("bini", named)
    assert not named_lately("bini", [*named, row("user", "x"), row("assistant", "Okay.")])
    assert not named_lately("bini", [])


def test_personal_help_and_the_distress_rule_are_in_every_prompt() -> None:
    stable = [section for section in STABLE_SECTIONS if section.name == "tone"]
    user = SimpleNamespace(response_tone="casual", emoji_use="some")
    turn = SimpleNamespace(user=user)
    assert PERSONAL_HELP_RULE in stable[0].render(turn)  # type: ignore[arg-type]
    # Beside the message: with it only at the top, the free model said when to fire a gun.
    reader = SimpleNamespace(
        response_tone="casual", emoji_use="more", locale="en", custom_instructions=""
    )
    assert DISTRESS_RULE in message_notes("I have a gun. Can I shoot", [], reader)


@pytest.mark.parametrize(
    ("asked", "kept"),
    [("what's my name?", True), ("is Bini a nice name", True), ("thanks", False)],
)
def test_a_reply_about_the_name_keeps_it(asked: str, kept: bool) -> None:
    from app.modules.chat.name_use import spare_name_pass

    ctx = SimpleNamespace(
        user=SimpleNamespace(name="Bini"),
        user_message_content=asked,
        recent_messages=[SimpleNamespace(role="assistant", content="Hey Bini!")],
    )
    state = SimpleNamespace(server_text=False, ctx=ctx, text="Bini, of course!")
    out = spare_name_pass(state)  # type: ignore[arg-type]
    assert out == ("Bini, of course!" if kept else "Of course!")


@pytest.mark.parametrize(
    ("asked", "reply", "out"),
    [
        # A few words back to a few words: no name (100 texted chats, 2026-11-21).
        ("ok", "Got it, Sam 👍", "Got it 👍"),
        ("thanks", "You're welcome, Sam!", "You're welcome!"),
        ("night", "Night, Sam 🌙", "Night 🌙"),
        ("thanks", "Anytime, Sam", "Anytime"),
        ("cool", "Glad you liked it, Sam", "Glad you liked it"),
        # A greeting may answer with it, and a list names them (review, #2526).
        ("hi", "Hey Sam!", "Hey Sam!"),
        ("whos coming", "Just Anna, Sam", "Just Anna, Sam"),
        ("whos coming", "Anna, Sam & Max", "Anna, Sam & Max"),
        # Code is data: a fence's line keeps its name.
        ("csv example?", "```csv\nid, Sam\n```", "```csv\nid, Sam\n```"),
        # A long reply keeps the rule of the last two replies.
        (
            "ok",
            "Great, Sam. " + "Here is the whole plan for the week, day by day. " * 6,
            "Great, Sam. " + "Here is the whole plan for the week, day by day. " * 6,
        ),
    ],
)
def test_a_short_reply_to_a_short_message_names_no_one(asked: str, reply: str, out: str) -> None:
    from app.modules.chat.name_use import spare_name_pass

    ctx = SimpleNamespace(
        user=SimpleNamespace(name="Sam"), user_message_content=asked, recent_messages=[]
    )
    state = SimpleNamespace(server_text=False, ctx=ctx, text=reply)
    assert spare_name_pass(state) == out  # type: ignore[arg-type]


def _streamed(
    name: str, tokens: list[str], *, short_message: bool = False, lately: bool = True
) -> tuple[str, list[str]]:
    from app.modules.chat.name_use import NameSpare, OpeningNameHold

    hold = OpeningNameHold(NameSpare(name, short_message, lately))
    sent = [hold.feed(token) for token in tokens]
    sent.append(hold.flush())
    return "".join(sent), sent


@pytest.mark.parametrize(
    ("tokens", "shown"),
    [
        (["Hi", " Bi", "ni", "! Here", "'s the", " plan."], "Hi! Here's the plan."),
        (["Bini", ", here", "'s what", " I found."], "Here's what I found."),
        (["Hey", " bini", "!", " Sure", " thing."], "Hey! Sure thing."),
        (
            ["Sure", " thing", " — here", " are three", " ideas."],
            "Sure thing — here are three ideas.",
        ),
        # The name as the fifth word, split across tokens (review, #2554).
        (
            ["Okay,", " that", " makes", " sense,", " Bi", "ni.", " Next", " step."],
            "Okay, that makes sense. Next step.",
        ),
    ],
)
def test_a_spared_name_never_streams_in_the_opening(tokens: list[str], shown: str) -> None:
    """The phone showed "Hi Bini" and then swapped in "Hi" (the owner, 2026-11-23): the
    opening is held until it is clear, so the name is never sent."""
    text, sent = _streamed("bini", tokens)
    assert text == shown
    assert not any("ini" in piece.lower() for piece in sent)


def test_an_opening_with_no_name_is_held_for_a_few_words_only() -> None:
    _, sent = _streamed(
        "bini", ["Sure", " thing", " here", " are", " three", " ideas", " for", " you."]
    )
    # Past four finished words with no name, the rest passes straight through.
    assert sent[5] and sent[6:8] == [" for", " you."]


_LONG = " Here is the whole plan for the week, day by day, with every stop on the way." * 4


def _pieces(text: str, size: int) -> list[str]:
    if size == 0:  # word tokens, the space leading each
        return [m.group(0) for m in re.finditer(r"\s*\S+", text)]
    return [text[i : i + size] for i in range(0, len(text), size)]


@pytest.mark.parametrize("size", [0, 1, 2, 3, 5, 8])
@pytest.mark.parametrize(
    ("asked", "lately", "reply"),
    [
        ("allow", False, "Hi Bini! Done, it's on."),
        ("allow", False, "Hi Bini!" + _LONG),  # a long reply keeps the name
        ("ok", False, "Got it, Bini 👍"),
        ("thanks", False, "Anytime, Bini"),
        ("ok", True, "Great, Bini." + _LONG),
        ("can you help me plan a trip to lisbon next month", True, "Bini, here's a plan." + _LONG),
        (
            "can you help me plan a trip to lisbon next month",
            True,
            "Okay, that makes sense, Bini." + _LONG,
        ),
        (
            "can you help me plan a trip to lisbon next month",
            True,
            "Sure thing, here it is." + _LONG,
        ),
    ],
)
def test_the_stream_shows_what_the_finalize_pass_saves(
    asked: str, lately: bool, reply: str, size: int
) -> None:
    """However the reply's tokens split, the streamed text is the saved text, so nothing on
    the phone changes when the reply is done (review, #2554)."""
    from app.modules.chat.name_use import name_to_spare, spare_name_pass

    recent = [SimpleNamespace(role="assistant", content="Sure, Bini!" if lately else "Sure!")]
    user = SimpleNamespace(name="Bini")
    spare = name_to_spare(user, asked, recent)  # type: ignore[arg-type]
    assert spare is not None
    from app.modules.chat.name_use import OpeningNameHold

    hold = OpeningNameHold(spare)
    streamed = "".join(hold.feed(piece) for piece in _pieces(reply, size)) + hold.flush()
    ctx = SimpleNamespace(user=user, user_message_content=asked, recent_messages=recent)
    state = SimpleNamespace(server_text=False, ctx=ctx, text=reply)
    assert streamed == spare_name_pass(state)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("asked", "lately", "spared"),
    [
        ("allow", False, True),
        ("can you help me plan a trip to lisbon next month", True, True),
        ("can you help me plan a trip to lisbon next month", False, False),
        ("hi", False, False),
        ("what's my name?", True, False),
    ],
)
def test_the_stream_spares_the_name_when_the_finalize_pass_would(
    asked: str, lately: bool, spared: bool
) -> None:
    from app.modules.chat.name_use import name_to_spare

    user = SimpleNamespace(name="Bini")
    recent = [SimpleNamespace(role="assistant", content="Sure, Bini!" if lately else "Sure!")]
    spare = name_to_spare(user, asked, recent)  # type: ignore[arg-type]
    assert (spare is not None and spare.name == "Bini") is spared
