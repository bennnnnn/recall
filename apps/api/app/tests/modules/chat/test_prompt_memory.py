"""What a turn reads from memory, and what the prompt says when memory can't help.

M2 (work turns carry the stack), M8 (memory off / paused), M14 (the switch stops
past-chat recall), M16 (no record of an earlier chat), M17 (a failed read is said).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import cast
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.core.config import Settings
from app.models.orm import Chat, User
from app.modules.chat.prompt import prompt_memory
from app.modules.chat.prompt.prompt_builder import (
    PromptStats,
    _context_plan,
    build_prompt_messages,
)
from app.modules.chat.prompt.prompt_context import PromptContextBlocks
from app.modules.chat.prompt_constants import BROAD_SELF_ANSWER_HINT, PROFILE_FACT_HINT
from app.modules.memory.chat_command import ChatMemoryDone
from app.modules.memory.switch import memory_switch_on
from app.tests.modules.chat.chat_test_support import system_prompt

# The note a "remember …" line gets: Recall saves it after the reply.
_SAVING = prompt_memory.MEMORY_COMMAND_NOTES["keep"]


def _user(*, memory: bool = True) -> User:
    return User(
        id=uuid4(),
        name="Bini",
        email="bini@example.com",
        plan="free",
        response_tone="casual",
        locale="en",
        timezone="Africa/Nairobi",
        memory_enabled=memory,
    )


async def _plan(text: str, *, memory: bool = True, rich: bool = False, advice: bool = False):
    return await _context_plan(
        _user(memory=memory),
        uuid4(),
        Settings(chat_history_rag_enabled=True, attachment_rag_enabled=False),
        query_text=text,
        minimal_personal_context=False,
        lightweight=False,
        rich_context=rich,
        advice_memory=advice,
        probe_attachment_rag=False,
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "How should I structure auth in my app?",
        "How should I deploy my backend?",
        "Which state management library should I use?",
        "Write a login screen for me",
    ],
)
async def test_a_programming_turn_reads_the_work_scope(text):
    plan = await _plan(text)
    assert plan.load_memory is True
    assert plan.memory_scope == "work"
    # The stack comes without a query embed or a past-chat search.
    assert plan.history_rag is False


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["what is the capital of France", "tell me a joke"])
async def test_a_general_question_reads_memory_without_a_search(text):
    """The ambient scope: a small store whole, of a large one the profile document, and
    no query embed or past-chat search on the first token (live QA, 2026-11-22: "what
    job do i do again" read no memory at all)."""
    plan = await _plan(text)
    assert plan.load_memory is True
    assert plan.memory_scope == "ambient"
    assert plan.history_rag is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "rich", "advice"),
    [
        # Live 2026-11-06: an old recipe chat's ingredients came back as "you're bringing
        # those anyway", and an old landlord chat's draft as a new one.
        ("what can we cook at camp thats easy, we only have one pot", False, True),
        ("can u help me write an email to my landlord, the sink is leaking", True, False),
        ("whats a good plan for my trip", True, False),
    ],
)
async def test_a_personal_turn_reads_saved_memory_not_earlier_chats(text, rich, advice):
    plan = await _plan(text, rich=rich, advice=advice)
    assert plan.load_memory is True
    assert plan.history_rag is False


@pytest.mark.asyncio
async def test_memory_off_stops_saved_facts_and_past_chat_recall():
    """M14: memory_enabled=False means no saved facts and no history RAG."""
    plan = await _plan("what did we decide last time about my wedding?", memory=False, rich=True)
    assert plan.load_memory is False
    assert plan.history_rag is False
    on = await _plan("what did we decide last time about my wedding?", rich=True)
    assert on.load_memory is True and on.history_rag is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "scope"),
    [
        ("what do you know about me?", "self"),
        # Live (2026-11-02): read by query, nothing came near the question and the reply
        # said nothing was saved.
        ("What do you remember about me?", "self"),
        ("what have you saved about me", "self"),
        ("what do you remember about my trip?", "query"),
        ("what's my job?", "profile"),
        ("should I ask for a promotion?", "profile"),
        # A cover letter is written from the saved job and skills.
        ("write a cover letter for the data analyst job", "profile"),
        ("what should I cook tonight?", "query"),
    ],
)
async def test_personal_turns_pick_how_much_memory_to_read(text, scope):
    plan = await _plan(text, advice=True)
    assert plan.memory_scope == scope


async def _system_prompt(
    text: str,
    *,
    memory: bool = True,
    status: str = "ok",
    block: str = "",
    recent: list[SimpleNamespace] | None = None,
    holds_attachment: bool = False,
    done: object = None,
    apply: AsyncMock | None = None,
    capped: bool = False,
    saved_rows: list[SimpleNamespace] | None = None,
    about_self: bool = False,
    stats: PromptStats | None = None,
    whole: bool = False,
):
    user = _user(memory=memory)
    chat = Chat(id=uuid4(), user_id=user.id, title=None)

    async def blocks(*_args, **_kwargs):
        return PromptContextBlocks(
            memory_block=block,
            todos_section=None,
            recent_all=recent or [],
            attachment_rag_block="",
            chat=chat,
            memory_status=status,
            about_self=about_self,
            memory_whole=whole,
        )

    with (
        patch("app.modules.chat.prompt.prompt_builder._load_context_blocks", blocks),
        patch("app.services.quota.global_spend_exceeded", AsyncMock(return_value=capped)),
        # What a forget did before the reply (``memory.chat_command``).
        patch(
            "app.modules.memory.chat_command.apply_chat_command",
            apply or AsyncMock(return_value=done),
        ),
        # The exchange before the line, as the database gives it.
        patch(
            "app.modules.conversation.history.recent_messages",
            AsyncMock(return_value=saved_rows or []),
        ),
    ):
        messages = await build_prompt_messages(
            user,
            chat.id,
            Settings(chat_history_rag_enabled=False, attachment_rag_enabled=False),
            chat=chat,
            query_text=text,
            rich_context=False,
            advice_memory=True,
            holds_attachment=holds_attachment,
            stats=stats,
        )
    return "\n\n".join(m["content"] for m in messages if m["role"] == "system")


@pytest.mark.asyncio
async def test_a_line_the_self_read_takes_lists_every_fact_and_guesses_none():
    """ "what else. like school, my job, my family" missed the phrase rule; read as a question
    about the user, it gets the broad answer's rules (every fact, nothing worked out from
    one) and keeps them whole, never ordinary chat's shorter rules (live chat, 2026-12-03)."""
    line = "what else. like school, my job, my family"
    system = await _system_prompt(line, block="Known facts about the user:\n- x", about_self=True)
    assert BROAD_SELF_ANSWER_HINT in system
    assert BROAD_SELF_ANSWER_HINT not in await _system_prompt(line, block="- x")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("block", "status", "note"),
    [
        ("Known facts about the user:\n- User is 29 years old", "ok", "saved"),
        # The store holds nothing the prompt may read: nothing is saved, and the chat's own
        # facts are not called saved.
        ("", "ok", "nothing"),
        # A partial read may have missed facts: never told nothing is saved.
        ("", "partial", None),
        # A failed read says it failed (``MEMORY_UNAVAILABLE_HINT``), never which facts are saved.
        ("", "unavailable", None),
    ],
)
async def test_a_self_question_is_told_which_facts_are_saved(block, status, note):
    """ "whats in your memory about me rn" listed a cat, a city and a job said earlier in the
    same chat as what Raylem has about them, with none of them saved (QA chat, 2026-12-13):
    a self question is told, after the history, that only the saved facts are saved."""
    line = "wait did that actually save? whats in your memory about me rn"
    system = await _system_prompt(line, block=block, status=status, about_self=True)
    expected = {
        "saved": prompt_memory.saved_facts_note(["User is 29 years old"]),
        "nothing": prompt_memory.NOTHING_SAVED_NOTE,
    }
    for key, text in expected.items():
        assert (text in system) is (key == note)
    # A turn that asks nothing about the user gets neither.
    other = await _system_prompt("what's a good name for a cat?", block=block, status=status)
    assert all(text not in other for text in expected.values())


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("block", "said"),
    [
        ("Known facts about the user:\n- User is 29 years old", "saved"),
        ("", "nothing"),
    ],
)
async def test_a_store_read_whole_gets_the_self_answer_when_the_read_says_so(block, said):
    """A small store is read whole and never again for the self read, so "whats in your memory
    about me rn" (no phrase rule takes it) was built with no self rules, and four of eight app
    languages called the chat's own facts saved (2026-12-14). The prompt keeps the note; the
    turn's read adds it beside the line when the self read says yes."""
    line = "wait did that save? whats in your memory about me rn"
    stats = PromptStats()
    system = await _system_prompt(line, block=block, stats=stats, whole=True)
    assert BROAD_SELF_ANSWER_HINT not in system
    expected = {
        "saved": prompt_memory.saved_facts_note(["User is 29 years old"]),
        "nothing": prompt_memory.NOTHING_SAVED_NOTE,
    }[said]
    assert stats.self_note == f"{BROAD_SELF_ANSWER_HINT}\n{expected}"
    messages = [{"role": "system", "content": "rules"}, {"role": "user", "content": line}]
    with patch.object(prompt_memory, "asks_about_self", AsyncMock(return_value=True)):
        added = await prompt_memory.with_self_answer(
            Settings(), messages, stats.self_note, wait=1.0
        )
    assert added == [messages[0], {"role": "system", "content": stats.self_note}, messages[1]]
    with patch.object(prompt_memory, "asks_about_self", AsyncMock(return_value=False)):
        assert (
            await prompt_memory.with_self_answer(Settings(), messages, stats.self_note, wait=1.0)
            is None
        )
    # The facts nearest the question are not all that is saved: no list is offered for them.
    near = PromptStats()
    await _system_prompt(line, block=block, stats=near)
    assert near.self_note is None


def test_the_saved_list_is_the_blocks_facts_and_says_how_many_are_left_out():
    """The server lists the saved facts by name, without the block's notes, and the count a
    long store's block left out (``selection.LEFT_OUT_NOTE``)."""
    from app.modules.memory.selection import LEFT_OUT_NOTE, format_memory_block

    rows = [
        SimpleNamespace(type="fact", text=f"User has fact {n}", created_at=None, confidence=None)
        for n in range(3)
    ]
    block = format_memory_block(rows, say_left_out=True) + "\n\n" + LEFT_OUT_NOTE.format(count=4)
    note = prompt_memory._saved_note(SimpleNamespace(memory_block=block, memory_status="ok"))
    assert note == prompt_memory.saved_facts_note(
        ["User has fact 0", "User has fact 1", "User has fact 2"], more=4
    )
    # A cut list never says it is all there is (review of #3062).
    assert "these facts, plus 4 more not listed here" in note
    assert "nothing else" not in note
    assert "nothing else" in prompt_memory.saved_facts_note(["User has fact 0"])


def test_the_left_out_count_reads_the_note_selection_writes():
    """One wording: the count is read back with the note's own text (review of #3062)."""
    from app.modules import memory as memory_service
    from app.modules.memory.selection import LEFT_OUT_NOTE

    assert memory_service.left_out_count(f"- x\n\n{LEFT_OUT_NOTE.format(count=12)}") == 12
    assert memory_service.left_out_count("- x") == 0


def test_the_notes_say_what_the_prompt_may_use_not_what_the_page_shows():
    """With Include sensitive topics off, private facts saved while it was on stay on the
    Memory page and out of the prompt: no note may say the page is empty or holds these
    alone (review of #3062)."""
    for note in (prompt_memory.NOTHING_SAVED_NOTE, prompt_memory.saved_facts_note(["x"])):
        assert prompt_memory._PAGE in note
        assert "is empty" not in note
        assert "Memory shows only" not in note


@pytest.mark.asyncio
async def test_a_prompt_built_with_the_self_answer_keeps_no_second_note():
    stats = PromptStats()
    await _system_prompt(
        "what's in your memory",
        block="Known facts about the user:\n- x",
        about_self=True,
        stats=stats,
        whole=True,
    )
    assert stats.self_note is None
    # Memory off: the off note answers, never a list of saved facts.
    off = PromptStats()
    await _system_prompt("whats in your memory about me", memory=False, stats=off, whole=True)
    assert off.self_note is None


@pytest.mark.asyncio
async def test_a_failed_memory_read_is_said_not_denied():
    """M17: a profile ask with memory unavailable never says "I don't have that"."""
    system = await _system_prompt("what's my second language?", status="unavailable")
    assert prompt_memory.MEMORY_UNAVAILABLE_HINT in system
    assert PROFILE_FACT_HINT not in system

    ok = await _system_prompt(
        "what's my second language?", block="Known facts about the user:\n- Speaks Amharic"
    )
    assert PROFILE_FACT_HINT in ok
    assert prompt_memory.MEMORY_UNAVAILABLE_HINT not in ok


@pytest.mark.asyncio
async def test_a_partial_read_is_said_only_when_asked_what_is_saved():
    asked = await _system_prompt("what's my job?", status="partial")
    assert prompt_memory.MEMORY_PARTIAL_HINT in asked
    advice = await _system_prompt("what should I cook tonight?", status="partial")
    assert prompt_memory.MEMORY_PARTIAL_HINT not in advice


@pytest.mark.asyncio
async def test_remember_with_memory_off_says_so():
    """M8: memory off + "remember that I'm vegetarian" → the reply can't promise it. Every
    memory-off turn is told, whatever its words: "What do you know about me? List
    everything." read as no memory ask, and the reply said nothing was saved (QA walk,
    2026-12-02). With memory on, no turn is."""
    for line in (
        "remember that I'm vegetarian",
        "What do you know about me? List everything.",
        "what should I cook tonight?",
    ):
        assert prompt_memory.MEMORY_OFF_HINT in await _system_prompt(line, memory=False), line
    on = await _system_prompt("What do you know about me? List everything.")
    assert prompt_memory.MEMORY_OFF_HINT not in on


@pytest.mark.asyncio
async def test_a_remember_turn_is_told_recall_saves_it():
    """Live (2026-10-25): "remember that…" was saved, and the reply called it a to-do,
    then said it couldn't save to memory."""
    saving = await _system_prompt("remember that I want to try cacio e pepe again")
    assert _SAVING in saving
    for line in (
        # Memory drops one-off dated items and errands: no promise to remember them.
        "remember that my dentist appointment is tomorrow at 3pm",
        "please remember to buy milk",
        "don't forget to call mom tomorrow at 5pm",
        # A reminder asked on the same line gets its card.
        "Remember that I have a dentist appointment tomorrow at 3pm. Remind me at 2pm.",
        "forget that I like sushi",
        "best memory foam mattress?",
        "I forget things a lot",
        "do you remember my dog's name?",
        "what should I cook tonight?",
    ):
        system = await _system_prompt(line)
        assert _SAVING not in system, line
    off = await _system_prompt("remember that I want to try cacio e pepe again", memory=False)
    assert prompt_memory.MEMORY_OFF_HINT in off
    assert _SAVING not in off


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("line", "command"),
    [
        ("Actually I live in Lisbon now, not Nairobi", "correct"),
        ("remember that I want to try cacio e pepe again", "keep"),
    ],
)
async def test_each_memory_command_is_told_what_recall_does_with_it(line, command):
    """Live (2026-11-02): "Forget my favorite drink" was deleted after the reply, which said
    it couldn't remove saved memories from this chat. One note per command, one template."""
    system = await _system_prompt(line)
    assert prompt_memory.MEMORY_COMMAND_NOTES[command] in system
    others = set(prompt_memory.MEMORY_COMMAND_NOTES.values()) - {
        prompt_memory.MEMORY_COMMAND_NOTES[command]
    }
    assert not any(note in system for note in others)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "line",
    [
        # Chat does not reset memory: the reply is canned and points to Settings.
        "forget everything you know about me",
        "I always forget my keys",
        "what should I cook tonight?",
        # A reminder change gets its card.
        "forget the reminder to call mom",
    ],
)
async def test_a_line_that_is_no_memory_command_gets_no_command_note(line):
    system = await _system_prompt(line)
    assert not any(note in system for note in prompt_memory.MEMORY_COMMAND_NOTES.values())


@pytest.mark.asyncio
@pytest.mark.parametrize("spend, paused", [("capped", True), ("down", False)])
async def test_remember_while_saving_is_paused_says_so(spend: str, paused: bool):
    """Redis down at the spend read is no cap: the reply said saving was paused."""
    user = _user()
    chat = Chat(id=uuid4(), user_id=user.id, title=None)
    redis = MagicMock()
    redis.get = (
        AsyncMock(return_value=str(10**12))
        if spend == "capped"
        else AsyncMock(side_effect=RedisConnectionError("Error 111 connecting to redis"))
    )
    # A capped day's spend alert is one SET NX (``spend_alerts``).
    redis.set = AsyncMock(return_value=True)

    async def blocks(*_args, **_kwargs):
        return PromptContextBlocks("", None, [], "", chat)

    with (
        patch("app.modules.chat.prompt.prompt_builder._load_context_blocks", blocks),
        patch("app.core.redis.get_redis_client", return_value=redis),
    ):
        messages = await build_prompt_messages(
            user,
            chat.id,
            Settings(daily_global_spend_usd=1.0),
            chat=chat,
            query_text="remember that I'm vegetarian",
        )
    redis.get.assert_awaited()
    assert (prompt_memory.MEMORY_PAUSED_HINT in system_prompt(messages)) is paused
    if paused:
        assert _SAVING not in system_prompt(messages)


@pytest.mark.asyncio
async def test_a_recalled_past_with_no_record_is_not_invented():
    """M16: "what did we decide last time" with no earlier chat found."""
    system = await _system_prompt("What did we decide about the database last time?")
    assert prompt_memory.NO_PAST_RECORD_HINT in system
    other = await _system_prompt("what should I cook tonight?")
    assert prompt_memory.NO_PAST_RECORD_HINT not in other
    # The news last week is not a conversation the user had with Recall.
    news = await _system_prompt("what happened in the news last week?")
    assert prompt_memory.NO_PAST_RECORD_HINT not in news


@pytest.mark.asyncio
@pytest.mark.parametrize("text", ["Summarize the pdf I attached", "review the file I uploaded"])
async def test_a_file_sent_with_the_message_is_not_a_missing_past(text):
    """Sent with the file, "the pdf I attached" is this message's own: never "can't find it"."""
    assert prompt_memory.NO_PAST_RECORD_HINT not in await _system_prompt(
        text, holds_attachment=True
    )
    # Sent with nothing, it points back at an earlier chat, which holds no record here.
    assert prompt_memory.NO_PAST_RECORD_HINT in await _system_prompt(text)


@pytest.mark.asyncio
async def test_no_past_record_still_answers_from_this_conversation():
    """The budget said a few messages up is "earlier" too: no other chat holds it, and the
    note must not tell the model to say it can't find what the history shows."""
    said = "For the Lisbon trip my budget is 1500 euros, flights included."
    recent = [
        SimpleNamespace(id=uuid4(), role="user", content=said),
        SimpleNamespace(id=uuid4(), role="assistant", content="That works for five days."),
    ]
    system = await _system_prompt("what did I say earlier about the budget?", recent=recent)
    assert prompt_memory.NO_PAST_RECORD_HINT in system
    assert "Answer from this conversation" in system  # safety phrase


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("text", "recalls"),
    [
        # A detail said earlier in this chat: a long chat may hold it only in its summary,
        # so the turn also searches the chat's older messages.
        ("what was the hotel I mentioned earlier?", True),
        ("can you remind me what I said about the deadline?", True),
        ("what restaurant did I say I liked?", True),
        ("what was that recipe you gave me earlier?", True),
        ("earlier I mentioned a book, what was it?", True),
        ("what were the three options I listed before?", True),
        # Talk about something said elsewhere.
        ("I said hello to my neighbour and he ignored me, what should I do?", False),
        ("When I said no to my friend she got upset, was I wrong?", False),
        ("Who said 'I think therefore I am'?", False),
        ("what did the article say about inflation?", False),
    ],
)
async def test_asking_what_was_said_earlier_searches_the_chat(text, recalls):
    plan = await _plan(text)
    assert plan.recalls_shared_past is recalls
    assert plan.history_rag is recalls
    # Saved memory is read either way; only a recall searches past chats.
    assert plan.load_memory is True


def test_the_saved_memory_block_says_it_may_be_stale():
    """M4/M9/M21: dated, overridden by this conversation, not a source for code state."""
    from app.services.prompt_safety import wrap_earlier_chats, wrap_saved_memory

    memory = wrap_saved_memory("Known facts about the user:\n- Uses FastAPI")
    assert memory.startswith("[BEGIN UNTRUSTED CONTENT — saved memory]")
    assert "what the user says in this conversation overrides it" in memory  # safety phrase
    assert "comes from the current source" in memory  # safety phrase
    chats = wrap_earlier_chats("[1] (2026-05-03) User: we picked Neon")
    assert "not this conversation and not saved memory" in chats  # safety phrase


@pytest.mark.parametrize(
    ("text", "work"),
    [
        ("How should I structure auth in my app?", True),
        ("fix the bug in our backend", True),
        ("what is recursion", True),
        ("find the derivative of the function f(x) = x^2 + 3x", False),
        ("write a python function that reverses a list", True),
        ("my history project is due friday, any tips?", True),
        ("plan my weekend", False),
        ("what's a good name for a cat", False),
        ("a key component of happiness", False),
    ],
)
def test_work_turns_are_about_building_software(text, work):
    assert prompt_memory.is_work_turn(text) is work


def test_memory_switch_counts_an_unloaded_row_as_on():
    assert memory_switch_on(cast(User, SimpleNamespace(memory_enabled=None)))
    assert not memory_switch_on(cast(User, SimpleNamespace(memory_enabled=False)))
    assert memory_switch_on(None)


@pytest.mark.asyncio
async def test_asking_which_option_i_picked_reads_memory_and_earlier_chats():
    """M16: "which option did I pick?" recalls a decision from an earlier chat."""
    assert prompt_memory.recalls_shared_past("which option did I pick for the database?")
    assert not prompt_memory.recalls_shared_past("did it rain in Paris yesterday?")
    plan = await _plan("which option did I pick for the database?")
    assert plan.load_memory is True
    assert plan.history_rag is True


_DRINK = "User's favorite drink is mango juice"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("line", "done", "says", "never"),
    [
        (
            "Forget my favorite drink",
            ChatMemoryDone(command="forget", outcome="removed", facts=(_DRINK,)),
            [_DRINK, "you've forgotten it"],
            [],
        ),
        (
            # A forget in other words (owner, 2026-12-05): the reply says the fact is gone.
            "stop mentioning my job",
            ChatMemoryDone(
                command="stop_mentioning", outcome="removed", facts=("User works as a nurse",)
            ),
            ["just deleted", "User works as a nurse", "you've forgotten it"],
            ["stopped using these saved facts"],
        ),
        (
            # Nothing saved is what it names: the reply still leaves it out (review, #2866).
            "stop mentioning my typos",
            ChatMemoryDone(command="stop_mentioning", outcome="nothing"),
            ["won't bring it up again", "nothing was deleted"],
            ["isn't in their memory and won't be kept"],
        ),
        (
            "Forget that I live in Paris",
            ChatMemoryDone(command="forget", outcome="nothing"),
            ["nothing was deleted"],
            ["you've forgotten it"],
        ),
        (
            "Forget my favorite drink",
            ChatMemoryDone(command="forget", outcome="unavailable"),
            ["couldn't change their saved memory just now"],
            ["you've forgotten it"],
        ),
        (
            "remember that I'm vegetarian",
            ChatMemoryDone(command="keep", outcome="full"),
            ["memory is full"],
            [_SAVING],
        ),
    ],
)
async def test_a_memory_command_reply_says_only_what_was_done(line, done, says, never):
    """H6: "Forget X" was answered "done" before anything was deleted. The forget runs
    first, and the reply is told what it removed, or that nothing matched or changed."""
    system = await _system_prompt(line, done=done)
    assert prompt_memory.memory_done_note(done) in system
    for words in says:
        assert words in system
    for words in never:
        assert words not in system


@pytest.mark.asyncio
async def test_a_forget_under_the_spend_cap_still_forgets_and_says_so():
    """H6: under the spend cap the post-turn pass never ran, so nothing was deleted. The
    forget runs before the reply without the model, and no "paused" note stands in."""
    done = ChatMemoryDone(command="forget", outcome="removed", facts=(_DRINK,))
    apply = AsyncMock(return_value=done)
    system = await _system_prompt(
        "forget my favorite drink",
        apply=apply,
        capped=True,
        saved_rows=[
            SimpleNamespace(role="user", content="my favorite drink is mango juice"),
            SimpleNamespace(role="assistant", content="Noted!"),
            SimpleNamespace(role="user", content="forget my favorite drink"),
        ],
    )
    assert apply.await_args.kwargs["spend_capped"] is True
    assert apply.await_args.kwargs["earlier"] == (
        "User: my favorite drink is mango juice\nAssistant: Noted!"
    )
    assert prompt_memory.memory_done_note(done) in system
    assert prompt_memory.MEMORY_PAUSED_HINT not in system


_SAID_AT = datetime(2026, 12, 1, 9, 0, 20, tzinfo=UTC)


@pytest.mark.asyncio
async def test_a_forget_is_given_its_own_lines_time_for_the_cut_off():
    """S7: the forget stamps the edit just before its own line, so the "remember …" line
    before it is never read again and the forget line still is."""
    apply = AsyncMock(return_value=ChatMemoryDone(command="forget", outcome="removed"))
    await _system_prompt(
        "forget that I am studying for the national exam",
        apply=apply,
        saved_rows=[
            SimpleNamespace(
                role="user",
                content="remember that I am studying for my grade 12 national exam in June",
                created_at=_SAID_AT - timedelta(seconds=20),
            ),
            SimpleNamespace(role="assistant", content="Got it!", created_at=_SAID_AT),
            SimpleNamespace(
                role="user",
                content="forget that I am studying for the national exam",
                created_at=_SAID_AT,
            ),
        ],
    )
    assert apply.await_args.kwargs["said_at"] == _SAID_AT
