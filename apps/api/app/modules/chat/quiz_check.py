"""Finalize pass: each practice card held to the server's own solve of its question.

A card's question is a problem like any the user types: the checked solvers read it, in the
SymPy pool, beside one another (``services.subjects.dispatch``), with no model asked to read
what they cannot (``math_llm_extract_enabled`` is off for it; with ``formal_reader_enabled``
off, maths still asks its word-problem reader). A solve answering only a step of the question
judges nothing (``whole_question.answers_with``). What they answer is compared with the card's options (``quiz_values``), or,
for options that are no values (antiderivatives, a factoring card's factorisations, a
balance's coefficients), read by the
solve's subject (``SubjectFence.option_holding``), and the card held to it (``quiz_hold``). The reply waits at most ``quiz_check_wait_seconds`` for them all; a
card whose solve is not in by then is held to its own working alone. When every card goes,
one fresh card on the first one's idea is asked of the background model and held the same
way, before the reply says its practice was left out. A lesson card on
Python, history or a word is read by no solver and costs only that reading. A card on a turn
that asked for none goes first (``practice_asked_for``).
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import Awaitable, Callable, Sequence
from typing import TYPE_CHECKING, Any

from app.core.config import Settings
from app.core.loop_budget import within_budget
from app.core.readings import read_aside, reads_aside
from app.modules.chat.answered_window import answered_window
from app.modules.chat.lesson.lesson_calls import fresh_practice
from app.modules.chat.practice_asked import listed_cards, repeats_asked
from app.modules.chat.practice_asked_for import unasked_cards, unasked_explanation
from app.modules.chat.practice_sections import without_cards
from app.modules.chat.quiz_cards import QUIZ_LANG, PracticeCard, practice_cards
from app.modules.chat.quiz_hold import closed_cards, held_cards
from app.modules.chat.quiz_values import Verdict, verdict
from app.modules.chat.reply_language import line_language
from app.modules.chat.turn_prep.intents import plan_turn
from app.modules.chat.whole_question import answers_with
from app.services.solving import SEVERAL_HOLD
from app.services.subjects.dispatch import build_subject_augmentation
from app.services.subjects.registry import fence_owner
from app.services.text.md_fence_scan import Fence, block_end, map_fence_blocks

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState
    from app.modules.chat.lesson.lesson_calls import QuizCard
    from app.services.solving import VerifiedSolveBlock

logger = logging.getLogger(__name__)

# At most this many cards are solved (a practice set is five; a request may ask for ten).
_MAX_SOLVED = 10


def _question(card: dict[str, Any] | None) -> str | None:
    """A card's question when it is one a solver may answer: multiple choice, no code."""
    if card is None or card.get("code"):
        return None
    question, options = card.get("question"), card.get("options")
    if not isinstance(question, str) or not question.strip():
        return None
    if not isinstance(options, list) or len(options) < 2:
        return None
    return question


async def _server_verdict(
    card: dict[str, Any],
    question: str,
    settings: Settings,
    *,
    confirm_key: bool,
    deadline: float | None = None,
) -> Verdict | None:
    """The server's word on one card, or None when no solver checked its question. With
    ``confirm_key`` its key, one of several options holding the value, may be confirmed by
    the server's written form: for holding a card, never for grading a pick, where 6/8 is as
    right as 3/4 (review of #2831)."""
    with reads_aside():
        # Read in the pool, as every reading of a text is (``core/readings``).
        plan = await read_aside(
            plan_turn,
            question,
            chemistry_enabled=settings.chemistry_enabled,
            timeout=settings.subject_read_timeout_seconds,
        )
        if plan is None or plan.multi:
            # "Solve 2x + 1 = 7. What is x squared?" asks two things; the solve answers the
            # first (review of #2745).
            return None
        found = await build_subject_augmentation(question, settings, pair=False)
    solved = found.verified
    if solved is None or solved.question_parts or not solved.canonical_answer:
        return None
    # The solve answers the whole question, never a step of it: "Solve 2x + 1 = 7. What is x
    # squared?" solves to x = 3, which is not what the card asks (review of #2745).
    if not answers_with(question, solved):
        return None
    options = [str(option) for option in card.get("options") or []]
    key = card.get("answer")
    if not confirm_key or not isinstance(key, int) or isinstance(key, bool):
        key = None
    valued = verdict(solved.canonical_answer, options, key)
    if valued is not None:
        return valued
    # Options that are no values (antiderivatives, factorisations, a balance's coefficients):
    # the subject reads them, in the pool, and names the one that says its answer
    # (``option_holding``).
    # Never for a question asking which option is not the answer: the one that is would be
    # named its key (review of #2877).
    if _NEGATED.search(question):
        return None
    holding_read = asyncio.create_task(
        read_aside(
            option_holding_of,
            solved,
            question,
            options,
            timeout=settings.subject_read_timeout_seconds,
        )
    )
    # Grading a pick, what each option works out to is read beside the key, and waited on
    # only for what is left of the grading's time: a slow one drops only the slip, never
    # the verdict (review of #2969).
    workings = None
    if not confirm_key:
        workings = asyncio.create_task(
            read_aside(
                option_workings_of,
                solved,
                question,
                options,
                timeout=settings.subject_read_timeout_seconds,
            )
        )
    try:
        holding = await holding_read
        if workings is not None and deadline is not None:
            left = deadline - asyncio.get_running_loop().time() - _MARGIN_SECONDS
            if left > 0:
                await asyncio.wait({workings}, timeout=left)
    finally:
        worked = _done_or_dropped(workings)
    if holding == SEVERAL_HOLD:
        # More than one right option: holding it, the card cannot stand; grading an answer to
        # one already shown, no option is wrong to say so of (review of #2962).
        return Verdict(None) if confirm_key else None
    if holding is None:
        return None
    return Verdict(holding, worked)


# How long before the grading's deadline a slip stops being waited on.
_MARGIN_SECONDS = 0.1


def _done_or_dropped(task: asyncio.Task[Any] | None) -> tuple[str | None, ...]:
    """A finished workings read's answer; an unfinished one is cancelled, and says nothing."""
    if task is None:
        return ()
    if not task.done():
        task.cancel()
        return ()
    if task.cancelled() or task.exception() is not None:
        return ()
    return tuple(task.result() or ())


# A question that asks for the option that is not the answer: "Which is NOT an
# antiderivative of 2x?", "Which set of coefficients is incorrect?".
_NEGATED = re.compile(
    r"\b(?:not|cannot|incorrect|except|false|wrong|untrue|never)\b|n['\u2019]t\b", re.IGNORECASE
)


def option_holding_of(solved: VerifiedSolveBlock, question: str, options: list[str]) -> int | None:
    """The one option the solve's subject reads as its answer, or None. Run in the pool."""
    return fence_owner(solved).fence.option_holding(solved, question, options)


def option_workings_of(
    solved: VerifiedSolveBlock, question: str, options: list[str]
) -> tuple[str | None, ...]:
    """What each option works out to, as the solve's subject says (``option_workings``). Run
    in the pool."""
    return fence_owner(solved).fence.option_workings(solved, question, options)


async def server_verdicts(
    cards: list[dict[str, Any] | None], settings: Settings, *, confirm_keys: bool = False
) -> list[Verdict | None]:
    """The server's word on each card, in order; None for a card it has none on in time.
    ``confirm_keys``: the finalize hold's reading (``_server_verdict``)."""
    # No model reads beside the solvers: maths' extract, physics' cross-check reader.
    quiet = settings.model_copy(
        update={"math_llm_extract_enabled": False, "physics_cross_check_enabled": False}
    )
    tasks: dict[int, asyncio.Task[Verdict | None]] = {}
    deadline = asyncio.get_running_loop().time() + settings.quiz_check_wait_seconds
    for index, card in enumerate(cards[:_MAX_SOLVED]):
        question = _question(card)
        if card is not None and question is not None:
            # Each card's own task, held to the quiz pass's budget on the loop.
            tasks[index] = asyncio.create_task(
                within_budget(
                    _server_verdict(
                        card, question, quiet, confirm_key=confirm_keys, deadline=deadline
                    )
                )
            )
    if not tasks:
        return [None] * len(cards)
    done, pending = await asyncio.wait(tasks.values(), timeout=settings.quiz_check_wait_seconds)
    for task in pending:
        task.cancel()
    if pending:
        logger.info("quiz check: %d of %d cards not solved in time", len(pending), len(tasks))
    found: list[Verdict | None] = [None] * len(cards)
    for index, task in tasks.items():
        if task in done and not task.cancelled() and task.exception() is None:
            found[index] = task.result()
    return found


def _earlier_replies(state: FinalizeState) -> list[str]:
    """The chat's earlier replies, but the one a regenerate redoes."""
    return [
        content
        for message in answered_window(state.ctx)
        if getattr(message, "role", None) == "assistant"
        and isinstance(content := getattr(message, "content", None), str)
    ]


# Writes a card on a card's idea that asks none of the listed questions (``fresh_practice``).
FreshCard = Callable[["FinalizeState", PracticeCard, Sequence[str]], Awaitable["QuizCard | None"]]


async def hold_quiz_cards(state: FinalizeState, *, fresh: FreshCard = fresh_practice) -> str:
    """Pass entry: the reply's practice cards as the module docstring says. ``fresh`` writes
    the one card asked when every card went."""
    text = state.text
    if "```quiz" not in text or state.was_cancelled:
        return text
    if unasked_cards(state.ctx, text):
        # A worked answer nobody asked practice on ends on the offer, never a card; an
        # explanation nobody asked practice on ends on the explanation.
        return without_cards(text, closing=unasked_explanation(state.ctx, text))
    cards = closed_cards(text)
    if state.settings.quiz_check_enabled:
        verdicts = await server_verdicts(cards, state.settings, confirm_keys=True)
    else:
        verdicts = [None] * len(cards)
    user = state.ctx.user
    language = line_language(
        state.ctx.user_message_content or "", user.locale if user else None, state.text
    )
    earlier = _earlier_replies(state)
    held = held_cards(text, verdicts, earlier=earlier, language=language)
    asked = practice_cards(text)
    if not asked or practice_cards(held):
        return held
    # Every card went: one fresh card on the first one's idea, held the same way, in the
    # first card's place, before the reply says its practice was left out (19 of ~250
    # practice replies ended on that line, 2026-11-24 to 2026-12-07).
    logger.info("quiz check: all %d cards went; asking one fresh card", len(asked))
    found = await _fresh_card(state, fresh, asked[0], earlier, language)
    if found is None:
        return held
    card, fresh_verdict = found
    swapped = _first_card_swapped(text, card)
    return held_cards(swapped, [fresh_verdict, *verdicts[1:]], earlier=earlier, language=language)


async def _fresh_card(
    state: FinalizeState, fresh: FreshCard, gone: PracticeCard, earlier: list[str], language: str
) -> tuple[dict[str, Any], Verdict | None] | None:
    """A new card on ``gone``'s idea that stands the same hold, with the server's word on it,
    or None."""
    listed = listed_cards(state)
    quiz = await fresh(state, gone, [*listed, gone.question])
    if quiz is None:
        return None
    if repeats_asked(state, quiz, listed):
        # The same guarantee ``hold_new_practice`` gives every card: never one asked before.
        logger.info("quiz check: the fresh card asks again what the chat asked")
        return None
    card = {"label": gone.label, **quiz.model_dump()}
    if state.settings.quiz_check_enabled:
        [found] = await server_verdicts([card], state.settings, confirm_keys=True)
    else:
        found = None
    fence = f"```{QUIZ_LANG}\n{json.dumps(card, ensure_ascii=False)}\n```"
    if not practice_cards(held_cards(fence, [found], earlier=earlier, language=language)):
        logger.info("quiz check: the fresh card went too")
        return None
    return card, found


def _first_card_swapped(text: str, card: dict[str, Any]) -> str:
    """``text`` with its first closed card's body replaced by ``card``."""
    swapped = False

    def swap(fence: Fence, _body: str) -> str:
        nonlocal swapped
        original = text[fence.start : block_end(text, fence)]
        if swapped:
            return original
        swapped = True
        opener = text[fence.start : fence.body_start]
        closer = text[fence.body_end : block_end(text, fence)]
        # A card in a quote or a list keeps its line's "> " or indent.
        body = json.dumps(card, ensure_ascii=False)
        return f"{opener}{fence.opener.prefix}{body}\n{closer}"

    return map_fence_blocks(text, swap, lang=QUIZ_LANG)
