"""What a chat turn reads from memory, and what the prompt says when memory can't help.

Which facts load (the scope), whether a programming turn carries the user's stack,
and the one-line notes for a memory that is off, paused, unavailable or silent on
an earlier conversation. The memory-off note goes on every turn with memory off; each
other note only on a turn it bears on.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from app.core.config import Settings
from app.core.redis import REDIS_FAILURES
from app.modules import memory as memory_service
from app.modules.chat.decision.forget_read import asks_to_forget
from app.modules.chat.decision.self_read import asks_about_self
from app.modules.chat.prompt.prompt_inject import inject_before_last_user
from app.modules.chat.prompt_constants.privacy import BROAD_SELF_ANSWER_HINT
from app.modules.memory.switch import memory_switch_on
from app.modules.todos import query_implies_todos
from app.modules.turn_reading.coding import is_programming_turn
from app.modules.turn_reading.personal import (
    is_career_personal_question,
    recalls_earlier_conversation,
    refers_to_something_given,
)
from app.modules.turn_reading.profile_ask import (
    is_profile_fact_question,
    is_profile_recall_pushback,
)
from app.modules.turn_reading.routing import is_broad_self_question
from app.services.prompt_safety import block_facts, wrap_untrusted
from app.services.subject_scan import without_photo_reading

if TYPE_CHECKING:
    from app.models.orm import User
    from app.modules.chat.prompt.prompt_sections import PromptTurn
    from app.modules.memory import ChatMemoryDone, MemoryCommand, MemoryScope

logger = logging.getLogger(__name__)

# Said on every turn with memory off, not only when word rules read a memory ask: "What do
# you know about me? List everything." read as none, the reply had no note, and it said no
# memory was saved and it would "hold onto" what they told it, with 26 facts saved and memory
# off (QA walk, 2026-12-02).
MEMORY_OFF_HINT = (
    "Memory is off in the user's settings: you can't see what they saved or their earlier "
    "chats, and nothing from this chat is added to their memory. If they ask you to "
    "remember something, or what you know about them, say memory is off and that they can "
    "turn it on in Settings → Memory; never say they have nothing saved, and never say you "
    "will remember anything."
)
# What Recall does after the reply with each memory command (``memory.memory_command``).
# Nothing told the model: "Remember that I want to try cacio e pepe again" was saved, and
# the reply called it a to-do (live chat, 2026-10-25); "Forget my favorite drink" was
# deleted, and the reply said it couldn't remove saved memories from chat (2026-11-02).
# Each is (what the message asks, what Recall does, what the reply confirms). A forget
# ("stop mentioning my job" included) is done before the reply, which is told what it did
# (``memory_done_note``).
_MEMORY_COMMAND_DOES: dict[MemoryCommand, tuple[str, str, str]] = {
    "keep": (
        "what this message asks you to remember",
        "saves it to their memory",
        "you'll remember it",
    ),
    # Correction words ("actually I", "not anymore") are loose: this note is conditional.
    "correct": (
        "anything this message corrects that they told you about themselves before",
        "updates their saved memory",
        "you've noted the change, if it is one",
    ),
}
_MEMORY_NOT_TODOS = (
    " Memory is not their to-do list: don't say it was added to their to-dos or reminders."
)


def _memory_command_note(command: MemoryCommand) -> str:
    asked, does, confirm = _MEMORY_COMMAND_DOES[command]
    note = (
        f"After your reply, Raylem {does}: {asked}. Their memory is in Settings → "
        f"Memory. Say in a few words that {confirm}. Never say you can't change their memory "
        "from this chat."
    )
    return note + _MEMORY_NOT_TODOS if command == "keep" else note


MEMORY_COMMAND_NOTES: dict[MemoryCommand, str] = {
    command: _memory_command_note(command) for command in _MEMORY_COMMAND_DOES
}
# What a forget or remember did before the reply (``memory.chat_command``): the
# reply confirms only that. "Forget …" was answered "done" before anything was deleted,
# and under the spend cap nothing ever was (pre-launch review H6).
_FACTS_SHOWN = 5
_FACT_CHARS = 200
MEMORY_REMOVED_NOTE = (
    "Raylem has just deleted these saved facts, as this message asked: {facts}. Say in a "
    "few words that you've forgotten it. Never say you can't change their memory from "
    "this chat."
)
# A forget stamps the edit just before its line (``memory.chat_command``): nothing said
# before it is read for memory again, so what the last turn asked to remember, not saved
# yet, never will be.
MEMORY_FORGET_NOTHING_NOTE = (
    "No saved fact is what this message asks to forget, so nothing was deleted, and "
    "nothing they said before this message will be saved now. If it names something about "
    "them to forget, say in a few words that it isn't in their memory and won't be kept "
    '(their memory is in Settings → Memory); if it only drops a topic ("forget about it"), '
    "just move on. Never say you deleted anything."
)
MEMORY_STOP_MENTIONING_NOTHING_NOTE = (
    "No saved fact is what this message asks you to stop mentioning, so nothing was deleted. "
    "Say in a few words that you won't bring it up again, and then leave it out. Never say "
    "you deleted anything."
)
MEMORY_CHANGE_UNAVAILABLE_NOTE = (
    "Raylem couldn't change their saved memory just now, as asked. Say so in a few words, "
    "and that they can do it in Settings → Memory; never say it was forgotten or changed."
)
MEMORY_FULL_NOTE = (
    "Their memory is full, so what this message asks you to remember can't be saved. Say so "
    "in a few words, and that removing some facts in Settings → Memory makes room. Never "
    "say you'll remember it."
)
MEMORY_PAUSED_HINT = (
    "Saving to memory is paused right now. If the user asks you to remember something, say "
    "it can't be saved at the moment; never say you will remember it."
)
MEMORY_UNAVAILABLE_HINT = (
    "If they ask about something they told you before, say you couldn't load their saved "
    "memory just now (it failed to load), never that it isn't saved."
)
MEMORY_PARTIAL_HINT = (
    "Only part of the user's saved memory loaded for this turn. If a detail they ask about "
    "is not listed, say you couldn't check all of their saved memory just now, not that it "
    "isn't saved."
)
# "Whats in your memory about me rn", asked in a long chat, listed a cat, a city and a job the
# user had said in that chat as what Raylem has about them; none was on the Memory page (QA
# chat, 2026-12-13; Spanish, Russian and Hindi replies said "it's all saved", 2026-12-14). The
# chat's messages, its summary and earlier chats are not saved memory: a self question is
# told, after the history, which facts are saved. The same read can also pick up an
# ordinary follow-up about someone in the conversation. That needs no inventory.
_NOT_SAVED = (
    "Only when asked what you know or have saved about them, give the relevant saved "
    "facts first. Never call chat history or a summary saved memory. Distinguish any "
    "extra detail as coming from the conversation. Never promise to save it. When they "
    "simply ask about a person, event or decision in the conversation, answer directly "
    "from their words without mentioning storage or listing other facts."
)
# What the prompt may use, never what the Memory page shows: with Include sensitive topics off,
# a private fact saved while it was on is on the page and kept out of every prompt
# (``retrieval.usable_facts``), so "the page is empty" or "nothing else" would be false.
_PAGE = "Settings → Memory shows everything saved"
NOTHING_SAVED_NOTE = (
    f"You have no saved facts about them to use. If asked what is saved, say so and "
    f"mention that {_PAGE}. " + _NOT_SAVED
)
# The facts listed one per line, as the server read them from the block: a model told "the
# facts in this prompt" still added the chat's own (2026-12-14, Spanish, Russian, Turkish).
_SAVED_LIST = "What you have of their saved memory is {more} ({page}):\n{facts}"
_MORE = "these facts, plus {count} more not listed here"


def saved_facts_note(facts: Sequence[str], *, more: int = 0) -> str:
    """Which saved facts the reply may name, listed by the server, and that the rest is this
    chat's. ``more``: how many the block left out (``memory.left_out_count``)."""
    # The user's own facts, fenced as the block they come from is (``wrap_saved_memory``).
    listed = wrap_untrusted("saved facts", "\n".join(f"- {fact}" for fact in facts))
    tail = _MORE.format(count=more) if more else "exactly these facts, and nothing else"
    return f"{_SAVED_LIST.format(more=tail, page=_PAGE, facts=listed)}\n{_NOT_SAVED}"


# "Earlier" may be this conversation: the budget said ten messages up is in the history.
NO_PAST_RECORD_HINT = (
    "No earlier chat about this was found. Answer from this conversation or saved memory "
    "when either has it; if neither does, do not invent what was said or decided before: "
    "say you can't find it and ask the user to remind you."
)

# "My app", "our backend": the user's own software.
_OWN_WORK = re.compile(
    r"\b(?:my|our)\s+(?:[\w-]+\s+){0,2}?(?:app|apps|application|project|backend|front-?end|"
    r"api|server|codebase|code|repo|repository|website|web ?app|startup|product|database|db|"
    r"schema|stack|bot|extension|platform|mvp|saas|plugin)\b",
    re.IGNORECASE,
)
# Building software, said without "my": "write a login screen", "state management".
_DEV_TASK = re.compile(
    r"\b(?:auth|authentication|oauth|login (?:screen|page|flow|form)|"
    r"sign[- ]?(?:in|up) (?:screen|page|flow|form)|state management|deploy(?:ing|ment)?|"
    r"endpoints?|database schema|data model|push notifications|ci/cd|docker|unit tests?|"
    r"refactor\w*)\b",
    re.IGNORECASE,
)
# "What's my job?", "where do I work?", "do you remember my dog's name?".
_ASKS_ABOUT_SELF = re.compile(
    r"^(?:what(?:'s| is| are| was)|where(?:'s| is| do i| did i)|who(?:'s| is)|"
    r"do you (?:know|remember))\b[^?.!]{0,40}\b(?:my|i)\b",
    re.IGNORECASE,
)
# "Which option did I pick for the database?": a decision from an earlier chat.
_RECALLS_A_DECISION = re.compile(
    r"\bdid i (?:pick|choose|decide|go with|settle on)\b", re.IGNORECASE
)
# "What was the hotel I mentioned?", "remind me what I said about the deadline": a detail
# from earlier in this chat, which a long chat may keep only in its summary.
_ASKS_WHAT_WAS_SAID = re.compile(
    r"^(?:what|which|who|where|earlier|previously|remind me|(?:can|could) you remind me)"
    r"\b[^?.!]{0,80}?\b(?:i (?:mentioned|said|told you|listed)|did i (?:say|mention|list)|"
    r"you (?:gave me|suggested|recommended|said|told me|listed|mentioned))\b",
    re.IGNORECASE,
)
# "What did we decide", "I told you", "did I pick": a conversation with Recall, not
# "what happened in the news last week".
_NAMES_OUR_CONVERSATION = re.compile(
    r"\b(?:we|us|our|you said|you told|i told|i said|i mentioned|did i|last time)\b",
    re.IGNORECASE,
)
# Career asks read memory with the profile document, so the current job stays.
_OWN_CAREER = re.compile(
    r"\b(?:career|employer|recruiter|candidacy|promotion|interview\w*|resume|cv|cover letters?|"
    r"(?:my|current) (?:job|role|company|work|experience|background|skills|profile|"
    r"responsibilities))\b",
    re.IGNORECASE,
)


def is_work_turn(text: str | None) -> bool:
    """A programming turn, or one about the user's own app, project or backend.

    "Find the derivative of the function f(x)" uses a programming word but is a
    maths problem: a turn a subject solver owns is not a work turn.
    """
    if not text or not text.strip():
        return False
    if _OWN_WORK.search(text) or _DEV_TASK.search(text):
        return True
    from app.modules.chat.turn_prep.reading import subject_of

    return is_programming_turn(text) and subject_of(text) is None


def memory_scope_for(text: str | None) -> MemoryScope:
    """Which saved facts a personal turn reads: everything, query + profile, or by query."""
    if not text:
        return "query"
    if is_broad_self_question(text):
        return "self"
    if (
        is_profile_fact_question(text)
        or is_profile_recall_pushback(text)
        or is_career_personal_question(text)
        or _OWN_CAREER.search(text)
    ):
        return "profile"
    return "query"


def recalls_shared_past(text: str | None) -> bool:
    """The user plainly asks about something said or decided in an earlier chat, or earlier
    in this one.

    A preload, not the gate: these turns read saved facts and past-chat snippets before the
    reply, so the answer needs no search round, and a search that found nothing gets the
    "no record" note. A recall this misses ("what did i ask you earlier about a lens") is
    the model's to search for with ``recall_chats`` (``memory.recall_tool``)."""
    if not text:
        return False
    return (
        recalls_earlier_conversation(text)
        or bool(_RECALLS_A_DECISION.search(text))
        or bool(_ASKS_WHAT_WAS_SAID.search(text.strip()))
    )


def asks_about_saved(text: str) -> bool:
    """The user asks what Recall knows: a profile detail, "what do you know", "last time"."""
    return bool(
        is_profile_fact_question(text)
        or is_profile_recall_pushback(text)
        or is_broad_self_question(text)
        or recalls_shared_past(text)
        or _ASKS_ABOUT_SELF.search(text)
    )


async def memory_saving_paused(settings: Settings, query_text: str | None) -> bool:
    """True when the user asks to remember something while saving is paused (spend cap).
    Text read off a photo asks nothing (``without_photo_reading``)."""
    said = without_photo_reading(query_text or "")
    if not said or not memory_service.is_explicit_memory_command(said):
        return False
    return await _spend_capped(settings)


async def apply_memory_command(
    user: User,
    settings: Settings,
    query_text: str | None,
    *,
    chat_id: UUID,
    recent_messages: Sequence[Any] | None,
) -> ChatMemoryDone | None:
    """A forget or remember in the user's own words, done before the reply so the
    reply says what happened (``memory.chat_command``). None for any other line, with
    memory off, or for a line that also asks for a reminder (its card answers it)."""
    said = without_photo_reading(query_text or "")
    if not said or not memory_switch_on(user) or query_implies_todos(said):
        return None
    command = memory_service.memory_command(said)
    if command not in ("forget", "keep") and await asks_to_forget(settings):
        # "ok. also forget the thing about my niece": the forget read, not the rule's words.
        command = "forget"
    if command not in ("forget", "keep"):
        return None
    capped = await _spend_capped(settings)
    if capped and command == "keep":
        # Saving is paused: the paused note says so (``MEMORY_PAUSED_HINT``).
        return None
    recent = await _recent(chat_id, recent_messages)
    return await memory_service.apply_chat_command(
        settings,
        user,
        said,
        chat_id=chat_id,
        earlier=_earlier_exchange(recent),
        spend_capped=capped,
        said_at=_line_time(recent),
        command=command,
    )


async def _spend_capped(settings: Settings) -> bool:
    """Whether memory saving is paused by the spend cap; an unreadable cap pauses nothing."""
    from app.core.redis import get_redis_client
    from app.services import quota as quota_service

    try:
        return bool(await quota_service.global_spend_exceeded(get_redis_client(), settings))
    except REDIS_FAILURES:
        logger.info("spend-cap read for memory failed", exc_info=True)
        return False


_EARLIER_CHARS = 400


async def _recent(chat_id: UUID, recent: Sequence[Any] | None) -> Sequence[Any]:
    """The chat's last messages, this turn's line last: the turn's own, or read here."""
    if recent is not None:
        return recent
    from app.core.db import SessionLocal
    from app.modules.conversation import history as conversation_history

    try:
        async with SessionLocal() as session:
            return await conversation_history.recent_messages(session, chat_id, limit=3)
    except Exception:
        logger.info("earlier exchange read failed chat_id=%s", chat_id, exc_info=True)
        return []


def _line_time(recent: Sequence[Any]) -> datetime | None:
    """When this turn's line (the chat's last message) was written: the forget's cut-off
    for memory's passes. None when the last message is no line of the user's."""
    last = recent[-1] if recent else None
    at = getattr(last, "created_at", None) if getattr(last, "role", "") == "user" else None
    return at if isinstance(at, datetime) else None


def _earlier_exchange(recent: Sequence[Any]) -> str:
    """The two messages before this line, "User: …" and "Assistant: …": what a bare
    "forget that" points at."""
    said = [
        (str(getattr(m, "role", "")), str(getattr(m, "content", "") or ""))
        for m in recent
        if getattr(m, "role", "") in ("user", "assistant")
    ]
    if said and said[-1][0] == "user":
        said = said[:-1]  # this turn's own line
    return "\n".join(
        f"{role.capitalize()}: {' '.join(text.split())[:_EARLIER_CHARS]}"
        for role, text in said[-2:]
    )


def memory_done_note(done: ChatMemoryDone) -> str:
    """The reply's note for what a chat line's memory command did."""
    if done.outcome == "unavailable":
        return MEMORY_CHANGE_UNAVAILABLE_NOTE
    if done.outcome == "full":
        return MEMORY_FULL_NOTE
    if done.outcome == "nothing":
        if done.command == "stop_mentioning":
            return MEMORY_STOP_MENTIONING_NOTHING_NOTE
        return MEMORY_FORGET_NOTHING_NOTE
    facts = "; ".join(
        f'"{" ".join(fact.split())[:_FACT_CHARS]}"' for fact in done.facts[:_FACTS_SHOWN]
    )
    return MEMORY_REMOVED_NOTE.format(facts=facts)


def memory_status_note(turn: PromptTurn) -> str | None:
    """Unavailable on any memory turn; partial only when the user asks what is saved."""
    if turn.memory_status == "unavailable":
        return MEMORY_UNAVAILABLE_HINT
    if turn.memory_status == "partial" and turn.query and asks_about_saved(turn.query):
        return MEMORY_PARTIAL_HINT
    return None


def saved_memory_note(turn: PromptTurn) -> str | None:
    """On a turn that asks what Recall knows about the user (``minimal_personal_context``: the
    words or the self read), which facts are saved."""
    return _saved_note(turn) if turn.minimal_personal_context else None


def _saved_note(turn: PromptTurn) -> str | None:
    """Which facts are saved: the block's, or none when the read found none. A failed read
    says so instead (``memory_status_note``), and a partial one may have missed some, so it
    is never told nothing is saved."""
    if turn.memory_status == "unavailable":
        return None
    facts = block_facts(turn.memory_block)
    if facts:
        return saved_facts_note(facts, more=memory_service.left_out_count(turn.memory_block))
    return NOTHING_SAVED_NOTE if turn.memory_status == "ok" else None


def late_self_note(turn: PromptTurn) -> str | None:
    """The self answer's rules and which facts are saved, for a turn whose prompt was built
    without them: the turn's read adds them when the self read says the line asks what Recall
    knows (``with_self_answer``). A store read whole is never read again for the self read
    (``prompt_context``), so nothing waits for it there: "whats in your memory about me rn"
    over three saved facts got no self rules, and four of eight app languages called the
    chat's own facts saved (2026-12-14). None unless the turn read the whole store: a block of
    the facts nearest the question is not all that is saved."""
    if turn.minimal_personal_context or not turn.memory_whole or turn.plays:
        return None
    # Memory off reads no store today; the off note answers, never a list, if one ever did.
    if not memory_switch_on(turn.user):
        return None
    note = _saved_note(turn)
    return f"{BROAD_SELF_ANSWER_HINT}\n{note}" if note else None


async def with_self_answer(
    settings: Settings, messages: list[dict[str, str]], note: str | None, *, wait: float
) -> list[dict[str, str]] | None:
    """``messages`` with ``late_self_note``'s note before the user's line, when the self read
    says the line asks what Recall knows about them; None otherwise. ``wait``: how long to
    wait for the self read (0: only one already in)."""
    if not note or not await asks_about_self(settings, wait=wait):
        return None
    return inject_before_last_user(messages, note)


def memory_notes(turn: PromptTurn) -> list[str]:
    """Notes for a memory that is off, paused, failed, or has no record of the past. A memory
    command is read from the user's own words: a photographed "Forget that I am vegetarian."
    is the photo's text, and its note would have the reply say it was forgotten."""
    query = without_photo_reading(turn.query) if turn.query else turn.query
    if not memory_switch_on(turn.user):
        return [MEMORY_OFF_HINT]
    notes: list[str] = []
    if turn.memory_done is not None:
        notes.append(memory_done_note(turn.memory_done))
    elif turn.memory_paused:
        notes.append(MEMORY_PAUSED_HINT)
    # A line that also asks for a reminder gets its card; memory drops one-off dated items.
    elif query and not query_implies_todos(query):
        command = memory_service.memory_command(query)
        note = MEMORY_COMMAND_NOTES.get(command) if command is not None else None
        if note is not None:
            notes.append(note)
    status = memory_status_note(turn)
    if status:
        notes.append(status)
    saved = saved_memory_note(turn)
    if saved:
        notes.append(saved)
    if (
        turn.recalls_shared_past
        and not turn.chat_history_rag_block
        # "The timetable I sent you" names a thing the user gave Recall before; "summarize the
        # pdf I attached", sent with the file, names this message's own, which is not missing.
        and (
            _NAMES_OUR_CONVERSATION.search(turn.query)
            or (refers_to_something_given(turn.query) and not turn.holds_attachment)
        )
    ):
        notes.append(NO_PAST_RECORD_HINT)
    return notes
