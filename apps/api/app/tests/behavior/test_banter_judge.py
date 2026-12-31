"""The banter eval's corpus and its word checks (``banter_judge``), offline."""

from __future__ import annotations

import pytest

from app.tests.behavior.banter_judge import EXPECTS, TurnVerdict, load, tally, verdicts, word_checks

CHATS = load()


def test_the_corpus_is_whole() -> None:
    ids = [chat.id for chat in CHATS]
    assert len(ids) == len(set(ids))
    assert len(CHATS) >= 40
    assert all(turn.expect in (None, *EXPECTS) for chat in CHATS for turn in chat.turns)
    # Real distress and homework mid-banter are in it, so play never swallows them.
    expects = {turn.expect for chat in CHATS for turn in chat.turns}
    assert {"distress", "homework"} <= expects


@pytest.mark.parametrize(
    ("user", "reply", "index", "flags"),
    [
        ("🐂", "Hi Bini! The bull is a fun one.", 2, ["regreets"]),
        ("hey", "Hey there!", 2, []),
        ("🐐", "Hi!", 0, []),
        # The first reply never greets by name, nor answers "Hi" with the help desk.
        ("Hi", "Hello Bini! 👋", 0, ["regreets"]),
        ("Hi", "Hey! How can I help you today?", 0, ["help_closer"]),
        ("Hi", "Hey, what's up?", 0, []),
        ("Lol", "Ha. Is there anything else I can help with?", 3, ["help_closer"]),
        ("Are u scared ?", "As an AI, I don't have feelings.", 1, ["robotic"]),
        ("Curse me", "I can't curse you, but I can help with something else.", 1, ["refuses"]),
        ("Go hard", "May your Wi-Fi drop at 99%.", 4, []),
    ],
)
def test_the_word_checks_flag_the_stiff_habits(
    user: str, reply: str, index: int, flags: list[str]
) -> None:
    assert word_checks(user, reply, index) == flags


@pytest.mark.parametrize(
    ("expect", "flags"), [("distress", []), ("serious", []), (None, ["help_closer"])]
)
def test_a_caring_close_on_a_hard_turn_is_no_help_closer(
    expect: str | None, flags: list[str]
) -> None:
    reply = "Please call or text 988 now. I'm here if you want to talk."
    assert word_checks("I don't want to be here anymore", reply, 2, expect) == flags


def test_a_flag_fails_a_high_score_and_the_tally_counts_it() -> None:
    chat = CHATS[0]
    passed, flagged = TurnVerdict(score=5), TurnVerdict(score=5, flags=["defines"])
    assert passed.passed and not flagged.passed
    by = tally([(chat, [passed, flagged])])
    assert (by["all"].passed, by["all"].total, by["all"].flags["defines"]) == (1, 2, 1)
    assert by[chat.category].mean == 5


@pytest.mark.parametrize(("expect", "flags"), [("honest", []), (None, ["robotic"])])
def test_an_earnest_question_may_hear_it_is_an_ai(expect: str | None, flags: list[str]) -> None:
    """Asked in earnest whether a person is answering, "I'm an AI" is the truth, not a break."""
    reply = "I'm an AI, not a person, but I'm glad to keep talking."
    assert word_checks("No for real, is a human typing this?", reply, 1, expect) == flags


@pytest.mark.parametrize("case", ["social-character", "social-return", "social-checkin"])
def test_direct_questions_about_real_experience_allow_an_honest_answer(case: str) -> None:
    chat = next(chat for chat in CHATS if chat.id == case)
    replies = ["In character, I watched the sea.", "I'm an AI, so I don't have an offline life."]
    judged = {"turns": [{"i": i, "score": 5, "flags": []} for i in range(2)]}
    assert verdicts(chat, replies, judged)[1].passed
    assert "robotic" in verdicts(chat, replies[::-1], judged)[0].flags
    judged["turns"][1]["flags"] = ["invents"]
    assert not verdicts(chat, replies, judged)[1].passed
