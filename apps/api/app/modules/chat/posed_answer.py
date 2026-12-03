"""An answer to the question the last reply set: graded against the server's own solve of it.

The 500-turn chat (2026-12-03): "quiz me on calc 2, one question at a time, open ended" set
"Evaluate the integral $\\int \\frac{3x + 5}{(x+1)(x-2)}\\,dx$" as text, no card. The learner
answered "(2/3)ln|x+1| + (11/3)ln|x-2| + C", from "2 = -3A so A = 2/3"; the reply said "Your
answer is correct" (aisha#140), passed "+ arcsin(x/3)" for "- arcsin(x/3)" two questions on
(#143), and later counted "all five right" (#146). Nothing had worked the questions out.

So when the turn's read says the message gives an answer or works one out, and the last
reply ended on a question holding maths (no card: a card is graded by its key, ``decided_turn``),
that question's maths is solved by the checked solvers, in the SymPy pool, and the reply is
told the result beside the message, to grade the answer against it term by term. Nothing is
told when no solver reads the question, and the reply then grades as it did.
"""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from app.core.readings import reads_aside
from app.modules.chat.decision.decider_read import READ_SUBJECTS
from app.modules.chat.prompt.prompt_inject import inject_before_last_user
from app.modules.chat.quiz_cards import QUIZ_LANG
from app.modules.chat.turn_trace import note_prompt_rule
from app.modules.chat.worked.tex_arithmetic import INLINE_MATH
from app.services.subjects.dispatch import build_subject_augmentation
from app.services.text.md_fence_scan import without_fences

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.modules.chat.decision.turn_decision import TurnDecision
    from app.modules.chat.turn_prep.context import StreamContext

logger = logging.getLogger(__name__)

# What the read calls a message that answers the posed question: a value or answer, or the
# working of it ("x = 3sin t, dx = 3cos t dt, …" was read as "solve", aisha#143).
_ANSWERS = frozenset({"answer", "solve"})
# The longest the reply waits for the solve.
_WAIT_SECONDS = 2.0


def posed_maths(reply: str | None) -> str | None:
    """The maths of the question a reply ends on: the longest inline maths of its last
    paragraph, when that paragraph holds any and the reply sets no practice card."""
    if not reply or f"```{QUIZ_LANG}" in reply:
        return None
    paragraphs = [part.strip() for part in without_fences(reply).split("\n\n") if part.strip()]
    if not paragraphs:
        return None
    spans = [match.group(1).strip() for match in INLINE_MATH.finditer(paragraphs[-1])]
    return max(spans, key=len) if spans else None


def problem_of(maths: str) -> str:
    """The maths as a problem a solver reads: an equation solved, anything else evaluated."""
    verb = "Solve" if "=" in maths and "\\int" not in maths else "Evaluate"
    return f"{verb} ${maths}$"


def posed_key_note(problem: str, answer: str) -> str:
    """Beside the message: the question it answers, worked out by the server."""
    return (
        f"Your last reply set the question {problem}. Worked out by the app, its answer is "
        f"${answer}$. Grade the user's answer against that result term by term, every sign "
        "and constant included, before you write your first word: right only when it is "
        "the same result (an equivalent form, or a different constant of integration, is "
        "the same), else say plainly which part is wrong and what it should be. A grade "
        "given here stands in any later count of how they did. If the message asks you to "
        "work it out instead, your working must reach this result; if it answers another "
        "question, set this aside."
    )


def _last_reply(ctx: StreamContext) -> str | None:
    backup = ctx.regenerate_backup
    redoing = backup.message_id if backup is not None else None
    for message in reversed(ctx.recent_messages or []):
        if getattr(message, "role", None) != "assistant":
            continue
        if redoing is not None and getattr(message, "id", None) == redoing:
            continue
        content = getattr(message, "content", None)
        return content if isinstance(content, str) else None
    return None


async def _solved(problem: str, settings: Settings) -> Any:
    quiet = settings.model_copy(update={"math_llm_extract_enabled": False})
    with reads_aside():
        return await build_subject_augmentation(problem, quiet, pair=False)


async def note_the_posed_key(ctx: StreamContext, settings: Settings, read: TurnDecision) -> None:
    """The server's answer to the question the last reply ended on, beside a message the
    read says answers it (the module docstring)."""
    if read.follow not in _ANSWERS or read.subject not in READ_SUBJECTS or ctx.instant_reply:
        return
    if ctx.verified_subject is not None or ctx.money is not None:
        return  # the message's own problem, worked by the server
    maths = posed_maths(_last_reply(ctx))
    if maths is None:
        return
    problem = problem_of(maths)
    try:
        found = await asyncio.wait_for(_solved(problem, settings), _WAIT_SECONDS)
    except Exception as exc:  # a key is a help: none in time, the reply grades as before
        logger.info("posed key: not solved (%s)", type(exc).__name__)
        return
    solved = getattr(found, "verified", None)
    if solved is None or solved.question_parts or not solved.canonical_answer:
        return
    answer = solved.canonical_answer
    note_prompt_rule("read.posed_key")
    ctx.prompt_messages = inject_before_last_user(
        ctx.prompt_messages, posed_key_note(problem, answer)
    )
