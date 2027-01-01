"""Play answered in kind (``play_turn``): the read calls a message play, and the turn's rules
and context become play's one hint and a conversation's notes."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from typing import Any
from uuid import uuid4

import pytest

from app.models.orm import User
from app.modules.chat.decision.decided_turn import decide_from_the_read
from app.modules.chat.decision.decider_read import decision_fields
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.message_notes import message_notes
from app.modules.chat.ordinary_prompt import OrdinaryPrompt
from app.modules.chat.prompt.prompt_sections import _PLAY_PRIVACY
from app.modules.chat.prompt_constants.care import DISTRESS_RULE, PERSONAL_HELP_RULE
from app.modules.chat.prompt_constants.conversation import RESPONSE_NOTES, THREAD_NOTE
from app.modules.chat.prompt_constants.everyday import EVERYDAY_LAYOUT, EVERYDAY_RULES
from app.modules.chat.prompt_constants.format import READER_NOTE
from app.modules.chat.prompt_constants.play import CHECKIN_NOTES, PLAY_HINT, SOCIAL_NOTES
from app.modules.chat.response_tone import FRIEND_TALK
from app.modules.chat.turn_prep.context import StreamContext
from app.modules.chat.turn_trace import begin_turn_trace
from app.tests.fakes import isolated_settings
from app.tests.modules.chat.test_prompt_golden import _CASES, _DEFAULTS, render, resolve

_SETTINGS = isolated_settings()
_BUILT = ("stable", "full rules", "context")
_EVERYDAY = ("everyday rules", "short rules", "short context")
_PLAY = ("stable", "play rules", "play context")


def _messages() -> list[dict[str, Any]]:
    return [
        {"role": "system", "content": "stable"},
        {"role": "system", "content": "full rules"},
        {"role": "user", "content": "Are u scared ?"},
        {"role": "assistant", "content": "Nope."},
        {"role": "system", "content": "context"},
        {"role": "user", "content": "Prove it"},
    ]


@pytest.mark.parametrize(
    "tone, text, turn, told",
    [
        # Under the default tone too: its "no slang" kept banter stiff (owner, 2026-12-29).
        ("professional", "ur dumb", {"play": True}, True),
        ("casual", "just failed my driving test again", {"ordinary": True}, True),
        (None, "hey", {"light": True}, True),
        ("soft", "ur dumb", {"play": True}, False),
        # News told in the first person runs under the full rules when it is not play.
        ("professional", "i got the job!!!", {}, True),
        ("professional", "my boss yelled at me in front of everyone", {}, True),
        # Any other turn under the full rules is an answer.
        ("casual", "write a letter to my landlord", {}, False),
        ("casual", "What is the capital of France?", {"ordinary": True}, False),
    ],
)
def test_banter_and_news_are_answered_in_a_friends_words(
    tone: str | None, text: str, turn: dict[str, Any], told: bool
) -> None:
    user = SimpleNamespace(emoji_use="more", response_tone=tone, custom_instructions=None)
    assert (FRIEND_TALK in message_notes(text, [], user, **turn)) is told


def test_a_school_question_gets_no_friend_talk() -> None:
    user = SimpleNamespace(emoji_use="more", response_tone=None, custom_instructions=None)
    question = (
        "Which of the following is the capital of France? (a) London (b) Paris (c) Rome (d) Madrid"
    )
    assert FRIEND_TALK not in message_notes(question, [], user, ordinary=True)


def test_play_takes_the_place_of_the_rules_and_the_context() -> None:
    swap = OrdinaryPrompt(built=_BUILT, everyday=_EVERYDAY, play=_PLAY)
    played = swap.apply_play(_messages())
    assert played is not None
    assert [m["content"] for m in played] == [
        "stable",
        "play rules",
        "Are u scared ?",
        "Nope.",
        "play context",
        "Prove it",
    ]


def test_a_context_changed_since_plays_nothing() -> None:
    """Half a play prompt (its rules without its hint) would lose the layout rules and gain
    nothing: the turn keeps the ordinary rules (review of #2859)."""
    swap = OrdinaryPrompt(built=_BUILT, everyday=_EVERYDAY, play=_PLAY)
    messages = _messages()
    messages[4] = {"role": "system", "content": f"a photo note\n\n{READER_NOTE}"}
    assert swap.apply_play(messages) is None


def test_no_play_rendering_or_changed_rules_play_nothing() -> None:
    assert OrdinaryPrompt(built=_BUILT, everyday=_EVERYDAY).apply_play(_messages()) is None
    changed = OrdinaryPrompt(built=("stable", "other rules", "context"), play=_PLAY)
    assert changed.apply_play(_messages()) is None


def test_plays_notes_lead_with_its_hint_keep_the_distress_rule_and_drop_the_scan_layout() -> None:
    user = SimpleNamespace(
        emoji_use="some", response_tone=None, locale="en", custom_instructions=None
    )
    exchange = [
        SimpleNamespace(role="user", content="Are u scared ?"),
        SimpleNamespace(role="assistant", content="Nope."),
    ]
    notes = message_notes("Prove it", exchange, user, play=True)
    assert notes.index(PLAY_HINT) < notes.index(DISTRESS_RULE)
    assert READER_NOTE not in notes
    assert READER_NOTE not in message_notes("😁", exchange, user, light=True)


def _read(**fields: Any) -> TurnDecision:
    return TurnDecision.model_validate(
        {"live": False, "subject": "everyday", "think": False, **fields}
    )


def _done(read: TurnDecision | None) -> asyncio.Future[Any]:
    future: asyncio.Future[Any] = asyncio.get_event_loop().create_future()
    future.set_result(read)
    return future


def _ctx(read: TurnDecision | None) -> StreamContext:
    ctx = StreamContext(
        user_id=uuid4(),
        chat_id=uuid4(),
        model="free-chat",
        prompt_messages=_messages(),
        run_title=False,
        user_message_content="Prove it",
        reserved_tokens=100,
        max_output_tokens=100,
    )
    ctx.user = User(id=uuid4(), email="a@b.c", plan="free")
    ctx.auto_routed, ctx.thinking = True, "off"
    ctx.recent_messages = []
    ctx.live_read = _done(read)  # type: ignore[assignment]
    ctx.ordinary_prompt = OrdinaryPrompt(built=_BUILT, everyday=_EVERYDAY, play=_PLAY)
    ctx.steps_open = True
    return ctx


@pytest.mark.asyncio
async def test_a_play_read_sends_plays_prompt() -> None:
    trace = begin_turn_trace("new")
    ctx = _ctx(_read(play=True))
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.play is True
    assert ctx.prompt_messages[1]["content"] == "play rules"
    assert ctx.prompt_messages[4]["content"] == "play context"
    assert "read.play_prompt" in trace.prompt_rules
    assert "read.ordinary_prompt" not in trace.prompt_rules


@pytest.mark.parametrize("play", [True, False])
@pytest.mark.asyncio
async def test_play_takes_no_steps_card_name_links_or_explain_note(play: bool) -> None:
    """ "Prove it" after a dare, read as one procedure that names things and asks what the last
    reply meant, is still a dare: play's prompt adds none of the three (review of #2859)."""
    trace = begin_turn_trace("new")
    ctx = _ctx(_read(play=play, steps=True, names=True, follow="explain"))
    await decide_from_the_read(ctx, _SETTINGS)
    added = {"read.steps", "read.names", "read.follow_explain"} & set(trace.prompt_rules)
    assert added == (set() if play else {"read.steps", "read.names", "read.follow_explain"})


@pytest.mark.parametrize(("play", "rules"), [(True, "play rules"), (False, "full rules")])
@pytest.mark.asyncio
async def test_a_play_move_after_a_draft_is_no_change_to_it(play: bool, rules: str) -> None:
    """ "I want to bust nuts though" after a text to a cheating girlfriend, read as a change to
    that text, got it rewritten under every rule (2026-12-05). Read as play, it is a move in
    the chat: play's prompt and no note to change the draft; a real change keeps every rule."""
    trace = begin_turn_trace("new")
    ctx = _ctx(_read(play=play, follow="change"))
    draft = "Send her this:\n\n```message\nI know about him. We need to talk.\n```"
    ctx.recent_messages = [
        SimpleNamespace(role="user", content="What to text to my gf that is cheating"),
        SimpleNamespace(role="assistant", content=draft),
    ]
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.prompt_messages[1]["content"] == rules
    assert ("read.follow_change" in trace.prompt_rules) is not play


@pytest.mark.asyncio
async def test_a_draft_change_play_cannot_take_keeps_every_rule() -> None:
    """Play after a draft with a photo asked for: play's prompt turns it down, and the change to
    the draft keeps the full rules, never the compact ones without the drafting pack (review)."""
    ctx = _ctx(_read(play=True, follow="change", picture="photo"))
    draft = "```message\nI know about him.\n```"
    ctx.recent_messages = [SimpleNamespace(role="assistant", content=draft)]
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.play is False
    assert ctx.prompt_messages[1]["content"] == "full rules"


@pytest.mark.parametrize(
    ("read", "rules"),
    [
        (_read(play=False), "short rules"),
        (_read(), "short rules"),
        (_read(play=True, picture="photo"), "short rules"),
        (_read(play=True, subject="maths"), "full rules"),
        (_read(play=True, work=True), "full rules"),
        (None, "full rules"),
    ],
)
@pytest.mark.asyncio
async def test_anything_but_plain_play_keeps_its_rules(
    read: TurnDecision | None, rules: str
) -> None:
    ctx = _ctx(read)
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.play is False
    assert ctx.prompt_messages[1]["content"] == rules


@pytest.mark.asyncio
async def test_the_built_prompt_holds_plays_rendering() -> None:
    case = next(case for case in _CASES if case["id"] == "branch:steps-career")
    _messages_built, out = await render(resolve(case, _DEFAULTS))
    rules, context = str(out["play"]), str(out["play_context"])
    assert PLAY_HINT not in rules
    assert context.index(PLAY_HINT) < context.index(DISTRESS_RULE)
    assert READER_NOTE not in context


@pytest.mark.parametrize(
    ("history", "plays"),
    [
        # The owner's emoji run (2026-12-05): small talk that is no greeting is play.
        ([["user", "🐐"], ["assistant", "GOAT energy."], ["user", "🐂"]], True),
        ([["user", "lol"]], True),
        # A greeting keeps the greeting hint, a wave included.
        ([["user", "good morning!"]], False),
        ([["user", "👋"]], False),
        # "no" to a wrong fact disputes it: it keeps the rule that checks the claim (review).
        (
            [
                ["user", "What's the capital of Australia?"],
                ["assistant", "The capital of Australia is Sydney."],
                ["user", "no"],
            ],
            False,
        ),
        (
            [
                ["user", "What's the capital of Australia?"],
                ["assistant", "The capital of Australia is Sydney."],
                ["user", "no 🙄"],
            ],
            False,
        ),
    ],
)
@pytest.mark.asyncio
async def test_small_talk_that_is_no_greeting_is_answered_as_play(
    history: list[list[str]], plays: bool
) -> None:
    case = {
        "id": "probe",
        "history": history,
        "kwargs": {
            "query_text": history[-1][1],
            "current": len(history) - 1,
            "lightweight": True,
        },
    }
    messages, _out = await render(resolve(case, _DEFAULTS))
    context = messages[-2]["content"] if messages[-1]["role"] == "user" else messages[-1]["content"]
    texts = "\n".join(m["content"] for m in messages if m["role"] == "system")
    assert (PLAY_HINT in texts) is plays
    assert DISTRESS_RULE in context


@pytest.mark.asyncio
async def test_a_line_its_words_shape_may_still_be_played() -> None:
    """ "My wife is driving me crazy" takes the disclosure pack, so it has no ordinary
    rendering; read as play it still gets play's prompt, which keeps the privacy floor
    (review of #2859)."""
    case = {
        "id": "probe",
        "history": [["user", "My wife is driving me crazy"]],
        "kwargs": {"query_text": "My wife is driving me crazy", "current": 0},
    }
    _messages_built, out = await render(resolve(case, _DEFAULTS))
    assert "ordinary" not in out
    rules = str(out["play"])
    assert all(rule in rules for rule in _PLAY_PRIVACY)
    assert PLAY_HINT in str(out["play_context"])


@pytest.mark.asyncio
async def test_small_talk_built_as_play_tells_the_turn() -> None:
    case = {
        "id": "probe",
        "history": [["user", "😂"]],
        "kwargs": {"query_text": "😂", "current": 0, "lightweight": True},
    }
    _messages_built, out = await render(resolve(case, _DEFAULTS))
    assert out.get("plays") is True


@pytest.mark.asyncio
async def test_play_loads_no_to_do_list() -> None:
    """Venting got an overdue lab report and cleats to pack (QA chat, 2026-12-10): the list
    stays in the turn's own context, never in play's."""
    case = next(c for c in _CASES if c["id"] == "branch:sequence-nearby+rich+account+long-gap")
    messages, out = await render(resolve(case, _DEFAULTS))
    assert "Pay rent" in "\n".join(str(m["content"]) for m in messages)
    assert out["play_context"]
    assert "Pay rent" not in str(out["play_context"])


def _social_context(
    play: bool, need: str, checkin: str = "other", response: str = "other"
) -> StreamContext:
    fields = decision_fields(
        {
            "subject": {"choice": "everyday"},
            "think": {"noul": 0.1},
            "hard": {"noul": 0.1},
            "live": {"noul": 0.0},
            "asked": {"noul": 0.0},
            "play": {"noul": float(play)},
            "social": {"choice": need},
            "checkin": {"choice": checkin},
            "response": {"choice": response},
        },
        has_earlier=True,
    )
    assert fields
    return _ctx(TurnDecision.model_validate(fields))


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "choice, plays, line",
    [
        ("support", True, "Everyone was invited except me 🙃"),
        ("repair", True, "that was a bit much"),
        ("boundary", False, "How do I tell my partner I want to stop?"),
        ("boundary", True, "They keep pushing, though"),
    ],
)
async def test_social_need_is_independent_of_conversation_format(
    choice: str, plays: bool, line: str
) -> None:
    ctx = _social_context(plays, choice)
    ctx.user_message_content = ctx.prompt_messages[-1]["content"] = line
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.play is plays
    assert ctx.prompt_messages[1]["content"] == ("play rules" if plays else "short rules")
    assert ctx.social_note == SOCIAL_NOTES[choice]
    assert ctx.prompt_messages[-1] == {"role": "user", "content": line}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "fields",
    [
        {"social": "other"},
        {"social": "unknown"},
        {"checkin": "unknown"},
        {"checkin": "experience", "writes": True},
        {"checkin": "courtesy", "subject": "maths"},
        {"social": None},
        {"social": "support", "subject": "physics"},
        {"social": "repair", "work": True},
        {"social": "support", "picture": "photo"},
        {"social": "support", "writes": True},
    ],
)
async def test_an_unrelated_or_unavailable_read_leaves_the_response_alone(
    fields: dict[str, Any],
) -> None:
    ctx = _ctx(_read(**fields))
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.social_note is None


@pytest.mark.asyncio
@pytest.mark.parametrize("layout", [EVERYDAY_LAYOUT, READER_NOTE])
@pytest.mark.parametrize("need", ["repair", "boundary", "support", None])
async def test_the_advice_layout_never_competes_with_an_interpersonal_limit(
    layout: str, need: str | None
) -> None:
    ctx = _ctx(_read(social=need))
    # As in production, the layout and safety guidance share a system message.
    ctx.ordinary_prompt = None
    ctx.prompt_messages[4]["content"] = (
        f"{layout}\n\n{PLAY_HINT}\n\n{DISTRESS_RULE}\n\n{FRIEND_TALK}"
    )
    ctx.prompt_messages[-1]["content"] = ctx.user_message_content = "I wanted to stop."
    await decide_from_the_read(ctx, _SETTINGS)
    system = "\n".join(m["content"] for m in ctx.prompt_messages if m["role"] == "system")
    assert (layout in system) == (need in (None, "support"))
    assert ctx.social_note == (SOCIAL_NOTES[need] if need else None)
    assert (PLAY_HINT in system) == (need is None)
    assert (FRIEND_TALK in system) == (need is None)
    assert DISTRESS_RULE in system
    assert ctx.prompt_messages[-1]["content"] == "I wanted to stop."


@pytest.mark.asyncio
async def test_missing_decision_keeps_the_same_interpersonal_rule_in_both_prompts() -> None:
    case = next(case for case in _CASES if case["id"] == "branch:steps-career")
    messages, out = await render(resolve(case, _DEFAULTS))
    assert "ordinary" in out
    assert PERSONAL_HELP_RULE in messages[0]["content"]
    assert PERSONAL_HELP_RULE in EVERYDAY_RULES


@pytest.mark.parametrize("play", [True, False])
@pytest.mark.parametrize(
    "need, checkin, line",
    [
        ("support", "courtesy", "They went without me again. Anyway, how was your night?"),
        ("other", "experience", "What did you actually do before we started chatting?"),
        ("other", "courtesy", "I finally got the keys! And how are you?"),
        ("support", "unknown", "I'm hurt."),
    ],
)
@pytest.mark.asyncio
async def test_a_personal_question_and_a_disclosure_can_coexist(
    play: bool, need: str, checkin: str, line: str
) -> None:
    ctx = _social_context(play, need, checkin)
    ctx.user_message_content = ctx.prompt_messages[-1]["content"] = line
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.play is play
    assert ctx.social_note
    assert (SOCIAL_NOTES["support"] in ctx.social_note) == (need == "support")
    for kind, note in CHECKIN_NOTES.items():
        assert (note in ctx.social_note) == (checkin == kind)
    assert ctx.prompt_messages[-1]["content"] == line


@pytest.mark.asyncio
@pytest.mark.parametrize("layout", [READER_NOTE, EVERYDAY_LAYOUT])
@pytest.mark.parametrize("checkin", ["courtesy", "experience"])
async def test_a_personal_aside_keeps_the_rest_of_the_answers_layout(
    layout: str, checkin: str
) -> None:
    ctx = _social_context(False, "other", checkin)
    line = "How was your day? Also, compare renting and buying a home."
    ctx.user_message_content = ctx.prompt_messages[-1]["content"] = line
    ctx.ordinary_prompt = None
    ctx.prompt_messages[4]["content"] = f"{layout}\n\n{FRIEND_TALK}"
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.social_note == CHECKIN_NOTES[checkin]
    assert ctx.prompt_messages[4]["content"] == layout
    assert ctx.prompt_messages[-1]["content"] == line


@pytest.mark.asyncio
async def test_a_refusal_draft_keeps_its_card_and_its_boundary() -> None:
    ctx = _ctx(_read(social="boundary", writes=True, play=False))
    ctx.user_message_content = ctx.prompt_messages[-1]["content"] = (
        "My partner and I are adults. I’m done kissing for tonight. Can you give me the words?"
    )
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.writes_piece
    assert ctx.social_note == SOCIAL_NOTES["boundary"]
    assert ctx.prompt_messages[1]["content"] == "full rules"


@pytest.mark.parametrize(
    "earlier, changes, expected",
    [
        (False, {}, "everyday"),
        (True, {}, "physics"),
        (False, {"work": {"noul": 0.9}}, "physics"),
        (False, {"picture": {"choice": "diagram"}}, "physics"),
        (False, {"play": {"noul": 0.5}}, "physics"),
        (False, {"social": {"choice": "support"}}, "physics"),
        (False, {"subject": {"choice": "physics"}}, "physics"),
        (
            False,
            {"subject": {"choice": "physics", "probabilities": {"physics": 0.8, "everyday": 0.2}}},
            "physics",
        ),
        (
            False,
            {
                "subject": {
                    "choice": "physics",
                    "probabilities": {"physics": 0.4, "maths": 0.36, "everyday": 0.24},
                }
            },
            "physics",
        ),
    ],
)
def test_only_an_ambiguous_opener_can_use_the_social_read_to_break_a_split_vote(
    earlier: bool, changes: dict[str, Any], expected: str
) -> None:
    # Real first-turn read of "i didn't get the position", rounded.
    answers = {
        "subject": {
            "choice": "physics",
            "probabilities": {"physics": 0.47, "everyday": 0.35, "maths": 0.09},
        },
        "picture": {"choice": "none"},
        "play": {"noul": 0.59},
        "social": {"choice": "support", "probabilities": {"support": 0.74}},
        **{k: {"noul": 0.0} for k in ("think", "hard", "live", "asked")},
        **changes,
    }
    fields = decision_fields(answers, has_earlier=earlier)
    assert fields and fields["subject"] == expected
    assert fields["social"] == ("support" if expected == "everyday" else None)


@pytest.mark.asyncio
@pytest.mark.parametrize("prior", [0, 2, 44, 80])
@pytest.mark.parametrize("support", [True, False])
async def test_thread_guidance_follows_the_chat_and_preserves_its_layout(
    prior: int, support: bool
) -> None:
    ctx = _ctx(_read(play=False, social="support" if support else None))
    ctx.prior_count = prior
    line = "How did we leave things?"
    ctx.user_message_content = ctx.prompt_messages[-1]["content"] = line
    await decide_from_the_read(ctx, _SETTINGS)
    notes = ctx.social_note or ""
    assert notes.count(THREAD_NOTE) == int(prior > 0)
    assert (SOCIAL_NOTES["support"] in notes) == support
    assert ctx.prompt_messages[-1]["content"] == line
    assert ctx.prompt_messages[4]["content"] == "short context"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "fields",
    [{"subject": "maths"}, {"work": True}, {"picture": "photo"}, {"writes": True}],
)
async def test_a_specialized_follow_up_keeps_its_own_instructions(fields: dict[str, Any]) -> None:
    ctx = _ctx(_read(play=False, response="update", **fields))
    ctx.prior_count = 40
    ctx.user_message_content = ctx.prompt_messages[-1]["content"] = "Write a letter to my friend."
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.social_note is None


@pytest.mark.asyncio
@pytest.mark.parametrize("response", ["listen", "update", "recall", "unknown"])
async def test_conversational_task_keeps_tone_checkin_and_layout(response: str) -> None:
    ctx = _social_context(False, "support", "courtesy", response)
    line = "I'm still nervous. How are you? Do you remember where I'm going?"
    ctx.user_message_content = ctx.prompt_messages[-1]["content"] = line
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.social_note
    assert SOCIAL_NOTES["support"] in ctx.social_note
    assert CHECKIN_NOTES["courtesy"] in ctx.social_note
    for kind, note in RESPONSE_NOTES.items():
        assert (note in ctx.social_note) == (kind == response)
    assert ctx.prompt_messages[-1]["content"] == line
    assert ctx.prompt_messages[4]["content"] == "short context"


@pytest.mark.asyncio
@pytest.mark.parametrize("need", ["repair", "boundary"])
async def test_a_limit_takes_priority_over_an_update(need: str) -> None:
    ctx = _social_context(True, need, response="update")
    await decide_from_the_read(ctx, _SETTINGS)
    assert ctx.social_note and SOCIAL_NOTES[need] in ctx.social_note
    assert RESPONSE_NOTES["update"] not in ctx.social_note
