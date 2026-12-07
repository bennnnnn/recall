"""An answer to the question the last reply set: graded against the server's own solve of it.

The 500-turn chat (2026-12-03): "quiz me on calc 2, one question at a time, open ended" set
"Evaluate the integral $\\int \\frac{3x + 5}{(x+1)(x-2)}\\,dx$" as text, no card. The learner
answered "(2/3)ln|x+1| + (11/3)ln|x-2| + C", from "2 = -3A so A = 2/3"; the reply said "Your
answer is correct" (aisha#140), passed "+ arcsin(x/3)" for "- arcsin(x/3)" two questions on
(#143), and later counted "all five right" (#146). Nothing had worked the questions out.

So when the turn's read says the message gives an answer or works one out, and the last
reply ended on a question holding maths (no card: a card is graded by its key, ``decided_turn``),
that question is solved by the checked solvers, in the SymPy pool, and the reply is told the
result beside the message, to grade the answer against it term by term. The question is read
as its sentence ("Find the x-intercepts of $y = x^2 - 4$"), else as its maths with a verb; a
result that answers part of it, or that still holds a letter for a value ("x = ±√(y + 4)"
for the intercepts), is no key. Nothing is told when no solver reads the question, and the
reply then grades as it did.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any

from app.core.readings import reads_aside
from app.modules.chat.decision.decider_read import READ_SUBJECTS
from app.modules.chat.prompt.prompt_inject import inject_before_last_user
from app.modules.chat.quiz_cards import QUIZ_LANG, practice_cards
from app.modules.chat.turn_trace import note_prompt_rule
from app.modules.chat.whole_question import answers_with
from app.modules.chat.worked.tex_arithmetic import INLINE_MATH
from app.services.subjects.dispatch import build_subject_augmentation
from app.services.text.md_fence_scan import without_fences

if TYPE_CHECKING:
    from app.core.config import Settings
    from app.modules.chat.decision.turn_decision import TurnDecision
    from app.modules.chat.turn_prep.context import StreamContext
    from app.services.solving import VerifiedSolveBlock

logger = logging.getLogger(__name__)

# What the read calls a message that answers the posed question: a value or answer, or the
# working of it ("x = 3sin t, dx = 3cos t dt, …" was read as "solve", aisha#143).
_ANSWERS = frozenset({"answer", "solve"})
# The longest the reply waits for the solves, the sentence's and the maths' together.
_WAIT_SECONDS = 2.0
# A question's own label before it: "**Question 2:**".
_LABEL = re.compile(r"^\s*(?:\*\*[^*\n]{1,40}\*\*|[^\s:]{1,20}:)\s*")
# A sentence of the paragraph, its maths whole ("$3.5$" keeps its point).
_SENTENCE = re.compile(r"(?:\$[^$\n]*\$|[^.?!$\n]|\.(?=\d))+[.?!]?")
# A result of several values ("x = -3 \\text{ or } x = 2", "x = \\pm 2").
_SEVERAL = re.compile(r"\\text\{\s*or\s*\}|\bor\b|\\pm|±")
# A question that asks only to solve its maths: a verb and a word or two ("Solve", "Find x",
# "Solve for x").
_BARE_WORDS = 3
# TeX's commands and text in a result: what is left is its letters.
_TEX_WORDS = re.compile(r"\\[A-Za-z]+|\\text\{[^{}]*\}")


def posed_question(reply: str | None) -> tuple[str, str] | None:
    """The question a reply ends on, as (its sentence, its maths): the sentence of the last
    paragraph holding that paragraph's longest inline maths, when it holds any and the reply
    sets no practice card."""
    if not reply or f"```{QUIZ_LANG}" in reply:
        return None
    paragraphs = [part.strip() for part in without_fences(reply).split("\n\n") if part.strip()]
    if not paragraphs:
        return None
    last = paragraphs[-1]
    spans = [match.group(1).strip() for match in INLINE_MATH.finditer(last)]
    if not spans:
        return None
    maths = max(spans, key=len)
    # From the sentence holding the maths to the paragraph's end: the setup and what it asks
    # ("Consider $x^2 - 5x + 6 = 0$. What is the product of its roots?", review of #2754).
    start = next(
        (found.start() for found in _SENTENCE.finditer(last) if maths in found.group(0)), 0
    )
    return _LABEL.sub("", last[start:]).strip(), maths


def poses_a_question(reply: str | None) -> bool:
    """The reply set a practice card or ended on a maths question that asks something: a line
    answering it is the student's answer, whatever numbers it writes. A reply that asks which
    problem to work ("What equation would you like to solve?") poses none, and neither does
    one that ends on maths it only states ("So the answer is $x = 4$.", review of #2896)."""
    if practice_cards(reply):
        return True
    posed = posed_question(reply)
    return posed is not None and _asks(posed[0])


# A sentence that asks: a question, or an instruction to work something out.
_ASKS_SOMETHING = re.compile(
    r"\?|(?:^|[.!:]\s+)(?:now\s+|next,?\s+|so\s+)?(?:try|solve|find|work\s+out|calculate|"
    r"compute|simplify|evaluate|factori[sz]e|expand|differentiate|integrate|prove|show|"
    r"determine|write)\b",
    re.IGNORECASE,
)


def _asks(posed: str) -> bool:
    """A sentence of ``posed`` that asks about maths it writes itself: "So $x = 4$. Does that
    make sense?" asks about no maths (review of #2896)."""
    return any(
        INLINE_MATH.search(sentence) and _ASKS_SOMETHING.search(INLINE_MATH.sub(" ", sentence))
        for sentence in (found.group(0) for found in _SENTENCE.finditer(posed))
    )


def problem_of(maths: str) -> str:
    """The maths as a problem a solver reads: an equation solved, anything else evaluated."""
    verb = "Solve" if "=" in maths and "\\int" not in maths else "Evaluate"
    return f"{verb} ${maths}$"


def holds_a_letter(answer: str) -> bool:
    """A result of the form "x = …" whose value still holds a letter: a solve for the wrong
    unknown ("x = ±\\sqrt{y + 4}") or no closed value ("x = 2W(…)")."""
    if "=" not in answer:
        return False
    value = _TEX_WORDS.sub(" ", answer.rsplit("=", 1)[1])
    return re.search(r"[A-Za-z]", value) is not None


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


def _last_reply(window: Sequence[Any]) -> str | None:
    for message in reversed(window):
        if getattr(message, "role", None) == "assistant":
            content = getattr(message, "content", None)
            return content if isinstance(content, str) else None
    return None


async def _key(problem: str, question: str, settings: Settings) -> VerifiedSolveBlock | None:
    """The checked solve of ``problem``, when it answers the whole of ``question`` with a
    value: the bare maths solved stands for the question only when it answers what the
    question asks ("the positive solution", "how many integers" are more than a solve)."""
    quiet = settings.model_copy(
        update={"math_llm_extract_enabled": False, "physics_cross_check_enabled": False}
    )
    with reads_aside():
        found = await build_subject_augmentation(problem, quiet, pair=False)
    solved = found.verified
    if solved is None or solved.question_parts or not solved.canonical_answer:
        return None
    if holds_a_letter(solved.canonical_answer) or not answers_with(question, solved):
        return None
    if _SEVERAL.search(solved.canonical_answer) and len(_words(question)) > _BARE_WORDS:
        # Several roots, and the question asks more than to solve ("the positive solution",
        # "how many integers"): which of them it asks is the question's, not the key's.
        return None
    return solved


def _words(question: str) -> list[str]:
    return [word for word in INLINE_MATH.sub(" ", question).split() if any(map(str.isalnum, word))]


async def note_the_posed_key(
    ctx: StreamContext, settings: Settings, read: TurnDecision, window: Sequence[Any]
) -> None:
    """The server's answer to the question the last reply in ``window`` (the chat the message
    answers, ``answered_window``) ended on, beside a message the read says
    answers it (the module docstring)."""
    if read.follow not in _ANSWERS or read.subject not in READ_SUBJECTS or ctx.instant_reply:
        return
    if ctx.verified_subject is not None or ctx.money is not None:
        return  # the message's own problem, worked by the server
    posed = posed_question(_last_reply(window))
    if posed is None:
        return
    sentence, maths = posed
    solved = None
    deadline = asyncio.get_running_loop().time() + _WAIT_SECONDS
    try:
        for problem in dict.fromkeys((sentence, problem_of(maths))):
            left = deadline - asyncio.get_running_loop().time()
            solved = await asyncio.wait_for(_key(problem, sentence, settings), max(left, 0.01))
            if solved is not None:
                break
    except Exception as exc:  # a key is a help: none in time, the reply grades as before
        logger.info("posed key: not solved (%s)", type(exc).__name__)
        return
    if solved is None or solved.canonical_answer is None:
        return
    note_prompt_rule("read.posed_key")
    ctx.prompt_messages = inject_before_last_user(
        ctx.prompt_messages, posed_key_note(problem, solved.canonical_answer)
    )
