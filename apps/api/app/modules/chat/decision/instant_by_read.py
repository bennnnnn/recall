"""An instant reply, or a solve, the turn's read says the message did not ask for gives way to
the model.

Two instant replies are decided by word rules before the read is in:

- "I don't have your location yet…", for a message the location rules call nearby. In 100
  everyday chats (QA, 2026-11-22) it answered "you think it means I am sad?" after a dream,
  "where do i find the table of contents" and "can i just check bestbuy.com", word for word.
  It stays only when the read says the answer needs facts that change (a place near them,
  today's weather): the read's ``live``; and only when the read says neither the message nor
  the chat names the place: the read's ``place``. A capital letter was the rules' only sign
  of one, so "Best nursing schools in ohio?", the app's own follow-up chip, and "a cheap oil
  change near east point" were asked for a location (500-turn chat test, 2026-12-03).
- A subject's verified reply for a message the read says asks the last answer explained or
  carried on ("explain it simpler pls", "go on"): the same working again is no explanation.

And a subject's solve of such a line's own words goes whole: its card, its pictures and its
prompt block. The line talks about the last reply, so the numbers in it are that reply's, or
the user's doubt about it, never a new problem: "where did 3.33 A come from?? … your quiz says
the answer is 3 ohm" was solved as V = IR, 3.33 A through 3 Ω, and a checked 9.99 V card and a
circuit of it stood over the reply's right working (7.2 V, 2.4 Ω); "wouldnt V_th just be 10 V?"
got "The verified answer is 3.33 A"; "compute it step by step? x = 1..5, y = 62 71 68 80 85"
got a checked "x = 0.5, y = 2.04e9" under a right trend line (500-turn chat test,
2026-12-03). A follow-up the subjects rewrote into the problem it points back to ("why?" after
a projectile) keeps its solve: that answers the problem the reply explains.

The same goes for a line the read says answers the last reply (``answer``, ``pick``): it is the
student's answer to the question or card the reply set, never a problem of its own. "x ≥ 12",
answering a practice card on 3x + 7 ≥ 19, was solved as the inequality x ≥ 12: a checked card
of x ≥ 12 stood under working that ends at x ≥ 4, its number line under it, and the solve kept
the card's grading from running, so the reply said "The first option was correct" (lena#11,
STEM round, 2026-12-06). An answer's solve goes when the reply set a practice card or ended
on a maths question, whatever numbers the answer writes, or when every number in it is the
reply's; a pick's only after a card, as a pick of a problem the reply listed is that problem.
The card is graded and the posed question keyed as for any answer (``decided_turn``).

The read is waited for at most ``live_read_wait_seconds``; with no read both stand, as before.
"""

from __future__ import annotations

import asyncio
import re

from app.core.aio import settled_result
from app.core.config import Settings
from app.modules.chat.decision.follow_kinds import ANSWERS_IT, TALKED_THROUGH
from app.modules.chat.lesson.lesson_layout import without_lesson
from app.modules.chat.message_notes import lays_out_its_own, with_reader_note
from app.modules.chat.posed_answer import poses_a_question
from app.modules.chat.practice_shown import shows_the_practice
from app.modules.chat.prompt.prompt_repeats import REPLY_POLICIES
from app.modules.chat.quiz_cards import practice_cards
from app.modules.chat.turn_prep.context import StreamContext
from app.modules.chat.turn_trace import note_prompt_rule
from app.modules.web_search import LOCATION_ASK_OPENING
from app.services.solving import VerifiedMathBlock


def _solved_its_own_words(ctx: StreamContext) -> bool:
    """A subject solved the line itself, not a problem it points back to, after earlier turns:
    the solve the read may say the line never asked for."""
    return ctx.verified_subject is not None and ctx.followup_problem is None and ctx.prior_count > 0


def _says_the_reply_back(ctx: StreamContext) -> bool:
    """Every number in the line is the last reply's: a line about that reply. A new problem
    the read takes for a follow-up keeps its check: "how do I solve 3x + 4 = 19 step by step?"
    after a reply about something else, or "2x + 5 = 21" after one that solved 2x + 5 = 17
    (review of #2746)."""
    said = _NUMBER.findall(ctx.user_message_content or "")
    shown = set(_NUMBER.findall(_last_reply(ctx)))
    return bool(said) and all(number in shown for number in said)


def _last_reply(ctx: StreamContext) -> str:
    replies = [row for row in _exchange(ctx) if getattr(row, "role", None) == "assistant"]
    last = getattr(replies[-1], "content", "") if replies else ""
    return last if isinstance(last, str) else ""


# A number as written in a line or a reply: "3.33", "10", the 2.4 of "2.4\,\Omega", the 6 of
# a sentence's "x = 6.".
_NUMBER = re.compile(r"(?<![\d.])\d+(?:\.\d+)?(?!\d|\.\d)")


def _exchange(ctx: StreamContext) -> list[object]:
    """The chat before the line, as the read and the notes see it: on a regenerate, never the
    reply being redone, which solved this same line (review of #2746)."""
    rows = list(ctx.recent_messages or [])
    line = (ctx.user_message_content or "").strip()
    own = [
        at
        for at, row in enumerate(rows)
        if getattr(row, "role", None) == "user"
        and str(getattr(row, "content", "") or "").strip() == line
    ]
    if own:
        return rows[: own[-1]]
    backup = getattr(ctx, "regenerate_backup", None)
    redone = backup.message_id if backup is not None else None
    return [row for row in rows if getattr(row, "id", None) != redone or redone is None]


def set_aside_solve(ctx: StreamContext, rule: str) -> None:
    """The line's solve goes: no card, no picture, and no result told to the reply. The
    subject's reply policy the block carried stays (the rules message gave its copy up for
    it), the scan-layout note the solve took away comes back, and the tool loop is not offered
    SymPy to solve the line again (``solve_set_aside``)."""
    verified = ctx.verified_subject
    blocks = [
        block.text.strip()
        for block in (verified, *(verified.question_parts if verified else ()))
        if block is not None and block.text.strip()
    ]
    messages: list[dict[str, str]] = []
    for message in ctx.prompt_messages:
        content = message.get("content")
        if message.get("role") == "system" and isinstance(content, str):
            if any(block in content for block in blocks):
                # The solve's message: its result and the notes about it go (the verified
                # working, the parts it answered); only the subject's reply policy stays.
                content = "\n\n".join(policy for policy in REPLY_POLICIES if policy in content)
            if not content.strip():
                continue
            message = {**message, "content": content}
        messages.append(message)
    if not lays_out_its_own(ctx.user_message_content or "", _exchange(ctx)):
        messages = with_reader_note(messages)
    ctx.prompt_messages = messages
    ctx.verified_subject = None
    ctx.solve_set_aside = True
    note_prompt_rule(rule)


def _is_a_hint_already(block: object) -> bool:
    """The server's own reply is the hint: the work checker's ("which operation would undo it?"),
    or the next move of a problem whose words ask for one, its result withheld."""
    if not isinstance(block, VerifiedMathBlock) or block.canonical_answer:
        return False
    intent = block.response_intent
    return block.grades_work or (intent is not None and not intent.reveal_answer)


def withhold_hint_results(ctx: StreamContext) -> None:
    """A hint ends before any parallel answer, whether ready or still being computed."""
    ctx.guided_hint = True
    ctx.solve_set_aside = True
    # A calculation can already be in the prompt when the decision arrives.
    # Remove the same server block inserted by with_money_block, never user text.
    if ctx.money is not None:
        block = ctx.money.block
        ctx.prompt_messages = [
            m
            for m in ctx.prompt_messages
            if not (m.get("role") == "system" and m.get("content") == block)
        ]
        ctx.money = None
    if ctx.verified_subject is not None:
        set_aside_solve(ctx, "read.hint_only")
    ctx.prompt_messages = without_lesson(ctx.prompt_messages, ctx.user_message_content or "")
    for task in (ctx.figure, ctx.chart, ctx.formal):
        if task is not None and not task.done():
            task.cancel()
    # Cancellation cannot discard completed work. Remove it from the inputs
    # to finalization too, so saved and streamed replies agree.
    ctx.figure = ctx.chart = ctx.formal = None


async def instant_reply_by_read(ctx: StreamContext, settings: Settings) -> None:
    """Drop an instant reply or a solve the read says the message did not ask for (module
    docstring)."""
    reply = ctx.instant_reply
    task = ctx.live_read
    if task is None or task.cancelled():
        return
    location_ask = bool(reply) and str(reply).startswith(LOCATION_ASK_OPENING)
    own = not location_ask and _solved_its_own_words(ctx)
    said_back = own and _says_the_reply_back(ctx)
    last = _last_reply(ctx) if own else None
    # A pick of a card's option is the student's answer; a pick of a problem the reply listed
    # ("the second one, 5x - 2 = 13" after "I can work … or …. Which one?") is the problem to
    # solve, its numbers the reply's (review of #2896).
    carded = bool(practice_cards(last))
    answered = own and (said_back or carded or poses_a_question(last))
    # Waited for only where the words leave a doubt: no other turn starts later for it. A hint
    # asked for is heeded when the read is in; a late one still holds the result back in
    # ``decided_turn``.
    waits = location_ask or answered or (bool(reply) and ctx.verified_subject is not None)
    if not waits and not task.done():
        return
    if not waits and not ctx.server_worked:
        read = settled_result(task)
        if not reply and read is not None and read.hint_only:
            ctx.solve_set_aside = True  # no result from the tool loop either
        return
    if not task.done():
        await asyncio.wait([task], timeout=settings.live_read_wait_seconds)
    read = settled_result(task)
    if read is None:
        return
    if location_ask:
        if not read.searches:
            ctx.instant_reply = None
            note_prompt_rule("read.no_location_needed")
        elif read.place:
            ctx.instant_reply = None
            note_prompt_rule("read.place_named")
        return
    if read.hint_only:
        if reply and _is_a_hint_already(ctx.verified_subject):
            return
        ctx.instant_reply = None
        withhold_hint_results(ctx)
        return
    if not answered and not reply:
        return
    if read.follow in ANSWERS_IT and (carded if read.follow == "pick" else answered):
        # The student's answer to the reply's card or question: graded, never solved.
        ctx.instant_reply = None
        set_aside_solve(ctx, "read.answer_not_solved")
        return
    # A practice problem's working asked for keeps the server's own layout, as the chat's
    # first working had it (``practice_shown``).
    if shows_the_practice(ctx):
        if read.plain_working is not True:
            ctx.instant_reply = (
                None  # The model presents the verified result as the user requested.
            )
        return
    if read.follow not in TALKED_THROUGH:
        return
    if reply:
        ctx.instant_reply = None
        note_prompt_rule("read.explain_not_instant")
    if said_back:
        set_aside_solve(ctx, "read.explain_not_solved")
