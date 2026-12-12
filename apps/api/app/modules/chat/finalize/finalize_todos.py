"""The reply's to-dos: the last finalize step, on the finished text.

Chat reads to-dos and never writes them (owner, 2026-11-27): reminders and to-dos are
added and changed in the To-do screen. So:

- a question about what is saved ("what's on my to-do list?") is answered from the saved
  rows, never the model's list (``todos.read_back``): the turn's read says which message only
  asks that, in any words or language (``beside_questions.TODOS_QUESTION``), and the word rules
  decide when it has no answer. "whats on my to do list rn" went to the model, which said it
  could not see the list, or listed an item made up from the chat (2026-12-03);
- a ```todo_link button the model wrote, whole or broken ("…the allergy referral.
  ```todo_link" opened mid-line, the phone showing a stray fence), is the server's own,
  once, on its own lines at the end, after the model's line;
- a reply's old ```reminder card goes, and the server's line and the Open To-do button
  follow what is left; a ```todo_link button the model wrote stays with its own line (at the
  reply's end, below);
- every reply is kept, less any sentence saying a reminder or to-do was set,
  changed or will fire ("I'll remind you Friday", or, after an ask to change one, "your
  cleats reminder is now set for Saturday"); when one goes, the line and the button
  follow what is left (``todos.without_false_claims``). Nothing else decides it: not the
  reply before, not a title the user saved, not a question asking when;
- a question offering to set a reminder goes from every reply, and a "remember …" turn's
  reply claims no to-do (``remember_reply``).

A request the server reads before the model (``todos.todo_screen_reply``) never gets here.
"""

from __future__ import annotations

import logging
import re

from app.core.aio import settled_result
from app.core.config import Settings
from app.modules import todos as todos_service
from app.modules.chat.remember_reply import without_remember_turn_claims
from app.modules.chat.turn_deps import ChatTurnDeps
from app.modules.chat.turn_prep import StreamContext
from app.modules.chat.turn_trace import note_prompt_rule
from app.services.prompt_safety import said_by_user
from app.services.subject_scan import without_photo_reading
from app.services.text.md_fence_scan import iter_fences, strip_closed_fences

logger = logging.getLogger(__name__)

_TODO_LINK = todos_service.TODO_LINK_FENCE
# The old reminder fence: the phone hides it, and chat writes nothing from it.
_OLD_REMINDER_FENCE = "reminder"


def own_words(ctx: StreamContext) -> str:
    """What the user typed or said this turn, as their row keeps it: no attachment excerpt,
    and none of the text read off their photo, which is its content, never a request
    (audit SCAN-03, 2026-11-13). Maths' ``Solve:`` line is the prompt's alone."""
    stored, content = ctx.stored_user_message, ctx.user_message_content or ""
    if isinstance(stored, str) and stored != content:
        return said_by_user(stored)
    return without_photo_reading(content)


async def apply_todo_pass(
    deps: ChatTurnDeps, settings: Settings, ctx: StreamContext, text: str
) -> str:
    """The reply as chat may give it about to-dos: read, never written.

    A failure keeps the text it was given: the finalize passes are done with it.
    """
    try:
        message = own_words(ctx)
        if _asks_what_is_saved(ctx, message):
            return await _read_back(deps, ctx)
        text = without_remember_turn_claims(message, ctx.user, _with_one_button(text))
        text = _without_screen_names(text)
        return _without_changes(text, ctx, message)
    except Exception:
        logger.exception("To-do pass failed; keeping the finished reply")
        return text


def _asks_what_is_saved(ctx: StreamContext, message: str) -> bool:
    """The turn's read says the message only asks what the saved to-dos hold; with no answer
    from it, the word rules say (``todos.asks_to_read_reminders``). The rows are read back in
    English: a question in another language ("¿qué tengo en mi lista de tareas?") is the
    model's to answer in it, from the list in its prompt (review of #2759)."""
    read = settled_result(getattr(ctx, "live_read", None))
    if read is None or read.todos is None:
        return todos_service.asks_to_read_reminders(message)
    if not read.todos or _answer_language(ctx, message) not in {None, "en"}:
        return False
    note_prompt_rule("read.todos")
    return True


def _without_screen_names(text: str) -> str:
    """The reply without the list of the To-do screen's names the rule gives the model, copied
    whole ("…in To-do (in the app: To-do, Tareas, Tâches, …)"; QA chat, 2026-12-11)."""
    names = todos_service.TODO_SCREEN_NAMES
    return text.replace(f" {names}", "").replace(names, "") if names in text else text


def _with_one_button(text: str) -> str:
    """The reply with the model's ```todo_link fences, whole or broken, as one button at its
    end on lines of its own; a reply without one as it was. A closed one goes whole. A broken
    one goes with the lines it owns: opened mid-line ("…the allergy referral. ```todo_link")
    with the bare closing line right after it, or closed on its own line ("Tap ```todo_link```
    to open it"). Then, and only then, a fence left open and empty at the reply's end, the
    stray a close-fences pass added after such a closer, goes too (review of #2759)."""
    opener = f"```{_TODO_LINK}"
    if opener not in text:
        return text
    lines = strip_closed_fences(text, _TODO_LINK).split("\n")
    kept: list[str] = []
    broken = False
    skip_closer = False
    for line in lines:
        if skip_closer and line.strip() == "```":
            skip_closer = False
            continue
        skip_closer = False
        if opener not in line:
            kept.append(line)
            continue
        broken = True
        before, _, after = line.partition(opener)
        closed_here = after.lstrip(" \t")[:3] == "```"
        rest = after.lstrip(" \t")[3:] if closed_here else after
        joined = " ".join(part for part in (before.strip(), rest.strip()) if part)
        if joined:
            kept.append(f"{before[: len(before) - len(before.lstrip())]}{joined}")
        skip_closer = not closed_here
    out = "\n".join(kept)
    if broken:
        out = _without_open_empty_tail(out)
    out = re.sub(r"\n{3,}", "\n\n", out).strip()
    button = f"{opener}\n```"
    return f"{out}\n\n{button}" if out else button


def _without_open_empty_tail(text: str) -> str:
    """``text`` without a fence left open and empty at its end: the stray closer of a broken
    button, which the close-fences pass had paired with one it added. Any other fence stays."""
    last = None
    for fence in iter_fences(text):
        last = fence
    if last is None or last.lang or last.closed:
        return text
    if text[last.body_start : last.body_end].strip():
        return text
    return text[: last.start]


def _without_changes(text: str, ctx: StreamContext, message: str) -> str:
    """The model's reply kept, less any sentence claiming a change: a dropped claim, an old
    card or a reply that was only an offer gets the To-do line and button once. A button the
    model wrote stays with its own line, at the reply's end (``_with_one_button``)."""
    langs = {fence.lang for fence in iter_fences(text)}
    had_card = _OLD_REMINDER_FENCE in langs
    body = strip_closed_fences(text, _OLD_REMINDER_FENCE).strip() if had_card else text
    kept, dropped = todos_service.without_false_claims(body, message)
    kept = todos_service.without_reminder_offers(kept)
    if (not (dropped or had_card) and kept.strip()) or _TODO_LINK in langs:
        return kept
    answer = _answer(ctx, message)
    return f"{kept}\n\n{answer}" if kept.strip() else answer


def _answer(ctx: StreamContext, message: str) -> str:
    return todos_service.todo_screen_answer(_answer_language(ctx, message))


def _answer_language(ctx: StreamContext, message: str) -> str | None:
    locale = ctx.user.locale if ctx.user else None
    return todos_service.answer_language(
        message, prior_user=_prior_text(ctx, "user"), locale=locale
    )


async def _read_back(deps: ChatTurnDeps, ctx: StreamContext) -> str:
    """The saved to-dos, as the reply to a question about them."""
    timezone = ctx.user_timezone or (ctx.user.timezone if ctx.user else None)
    async with deps.session_factory() as session:
        return await deps.todos.read_back(session, ctx.user_id, timezone)


def _prior_text(ctx: StreamContext, role: str) -> str:
    """The latest earlier message from ``role`` ("" when none). A user's is their own words:
    the prompt frames a photo's text as an untrusted block, and that block asks nothing."""
    for message in reversed(ctx.prompt_messages[:-1]):
        if message.get("role") == role:
            content = message.get("content")
            if not isinstance(content, str):
                return ""
            return said_by_user(content) if role == "user" else content
    return ""
