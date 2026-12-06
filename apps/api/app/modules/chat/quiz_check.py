"""Finalize pass: each practice card held to the server's own solve of its question.

A card's question is a problem like any the user types: the checked solvers read it, in the
SymPy pool, beside one another (``services.subjects.dispatch``), with no model asked to read
what they cannot (``math_llm_extract_enabled`` is off for it; with ``formal_reader_enabled``
off, maths still asks its word-problem reader). A solve answering only a step of the question
judges nothing (``whole_question.answers_with``). What they answer is compared with the card's options (``quiz_values``), or,
for options that are no values (antiderivatives, a balance's coefficients), read by the
solve's subject (``SubjectFence.option_holding``), and the card held to it (``quiz_hold``). The reply waits at most ``quiz_check_wait_seconds`` for them all; a
card whose solve is not in by then is held to its own working alone. A lesson card on
Python, history or a word is read by no solver and costs only that reading. A card on a turn
that asked for none goes first (``practice_asked_for``).
"""

from __future__ import annotations

import asyncio
import logging
import re
from typing import TYPE_CHECKING, Any

from app.core.config import Settings
from app.core.readings import read_aside, reads_aside
from app.modules.chat.answered_window import answered_window
from app.modules.chat.practice_asked_for import unasked_cards
from app.modules.chat.practice_sections import without_cards
from app.modules.chat.quiz_hold import closed_cards, held_cards
from app.modules.chat.quiz_values import Verdict, verdict
from app.modules.chat.reply_language import line_language
from app.modules.chat.turn_prep.intents import plan_turn
from app.modules.chat.whole_question import answers_with
from app.services.subjects.dispatch import build_subject_augmentation
from app.services.subjects.registry import fence_owner

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState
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
    card: dict[str, Any], question: str, settings: Settings, *, confirm_key: bool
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
    # Options that are no values (antiderivatives, a balance's coefficients): the subject
    # reads them, in the pool, and names the one that says its answer (``option_holding``).
    # Never for a question asking which option is not the answer: the one that is would be
    # named its key (review of #2877).
    if _NEGATED.search(question):
        return None
    holding = await read_aside(
        option_holding_of,
        solved,
        question,
        options,
        timeout=settings.subject_read_timeout_seconds,
    )
    return Verdict(holding) if holding is not None else None


# A question that asks for the option that is not the answer: "Which is NOT an
# antiderivative of 2x?", "Which set of coefficients is incorrect?".
_NEGATED = re.compile(
    r"\b(?:not|cannot|incorrect|except|false|wrong|untrue|never)\b|n['\u2019]t\b", re.IGNORECASE
)


def option_holding_of(solved: VerifiedSolveBlock, question: str, options: list[str]) -> int | None:
    """The one option the solve's subject reads as its answer, or None. Run in the pool."""
    return fence_owner(solved).fence.option_holding(solved, question, options)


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
    for index, card in enumerate(cards[:_MAX_SOLVED]):
        question = _question(card)
        if card is not None and question is not None:
            tasks[index] = asyncio.create_task(
                _server_verdict(card, question, quiet, confirm_key=confirm_keys)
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


async def hold_quiz_cards(state: FinalizeState) -> str:
    """Pass entry: the reply's practice cards as the module docstring says."""
    text = state.text
    if "```quiz" not in text or state.was_cancelled:
        return text
    if unasked_cards(state.ctx, text):
        # A worked answer nobody asked practice on ends on the offer, never a card.
        return without_cards(text)
    cards = closed_cards(text)
    if state.settings.quiz_check_enabled:
        verdicts = await server_verdicts(cards, state.settings, confirm_keys=True)
    else:
        verdicts = [None] * len(cards)
    user = state.ctx.user
    language = line_language(state.ctx.user_message_content or "", user.locale if user else None)
    return held_cards(text, verdicts, earlier=_earlier_replies(state), language=language)
