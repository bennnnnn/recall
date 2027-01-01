"""The subject dispatcher: a line's subject, its solve and its direct reply.

A line's subject comes from the subject order (``services/subjects/order``), so a subject
package never decides which peer owns a turn. The solve and the direct reply are the
subject's own, asked through its adapter (``services/subjects/registry``); nothing here
reaches into a subject.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from redis.asyncio import Redis

from app.core.config import Settings
from app.core.readings import read_off_loop, reading, reads_aside
from app.core.sympy_executor import run_sympy
from app.services.solving import PartReply, SubjectAugmentation, VerifiedSolveBlock
from app.services.stem.answer_fence import ANSWER_FENCE_LANGS
from app.services.stem.problem_followup import message_role_content
from app.services.subjects.order import read_subject_reason
from app.services.subjects.registry import SUBJECTS, SubjectRequest, subject_adapter
from app.services.subjects.registry import SubjectName as SubjectName
from app.services.text.md_fence_scan import iter_fences
from app.services.worked_parts import answers_in_parts, answers_in_sections

logger = logging.getLogger(__name__)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from app.modules.math.schemas import MathImageExtract


def detect_subject(
    text: str,
    *,
    has_image_attachment: bool = False,
    image_math_extract: MathImageExtract | None = None,
    chemistry_enabled: bool = True,
) -> SubjectName | None:
    """Pick one subject for this line.

    An image math extract is math. A closed chemistry extraction wins over physics and
    math: molarity and Gibbs notation look like algebra, and a mass percent has masses
    physics would read. Otherwise physics wins over math, and a chemistry question that
    chemistry could not close (a pH, a Ka, a molarity, a formula or an equation) is still
    chemistry's, never math's. Chemistry runs for a lookup only when neither peer has
    claimed the line.
    """
    if image_math_extract is not None:
        return "math"
    return _subject_of_text(text, has_image_attachment, chemistry_enabled)


async def read_subject(
    text: str,
    settings: Settings,
    *,
    has_image_attachment: bool = False,
    image_math_extract: MathImageExtract | None = None,
) -> SubjectName | None:
    """``detect_subject`` read off the event loop, in the SymPy pool (``core/readings``)."""
    if image_math_extract is not None:
        return "math"
    return await read_off_loop(
        _subject_of_text,
        text,
        has_image_attachment,
        settings.chemistry_enabled,
        timeout=settings.subject_read_timeout_seconds,
    )


@reading(declined=None)
def _subject_of_text(
    text: str, has_image_attachment: bool, chemistry_enabled: bool
) -> SubjectName | None:
    """``detect_subject`` for a line with no image extract: a reading (``core/readings``)."""
    found = read_subject_reason(text, has_image_attachment, chemistry_enabled)
    return None if found is None else found.subject


@dataclass(frozen=True, slots=True)
class LabelledQuestions:
    """A worksheet's questions: the label each is answered under, and whether a result answers
    its question whole, as the turn judges a single question's (``chat.whole_question``)."""

    labels: tuple[str, ...]
    accepts: Callable[[str, VerifiedSolveBlock], bool]
    # The facts the questions share, said in each and in no heading.
    facts: str = ""


# How many solves' time limits a worksheet's questions share.
_QUESTIONS_TIMEOUTS = 2

# "Dilute …, and also solve …" is two problems. One failed reading of the
# whole line used to stamp "couldn't verify" under two correct answers.
_AND_ALSO = re.compile(r"(?:,\s*|\s+)\band\s+also\b\s+", re.IGNORECASE)


async def build_subject_augmentation(
    user_content: str,
    settings: Settings,
    *,
    math_user_content: str | None = None,
    has_image_attachment: bool = False,
    image_math_extract: MathImageExtract | None = None,
    prior_user_messages: list[str] | None = None,
    response_intent_text: str | None = None,
    show_motion: bool = False,
    detected_subject: SubjectName | None = None,
    redis: Redis | None = None,
    pair: bool = True,
    parts: Sequence[str] = (),
    parts_answer_all: bool = False,
    parts_one_problem: bool = False,
    worksheet: LabelledQuestions | None = None,
) -> SubjectAugmentation:
    """The turn's subject solve.

    ``worksheet``: the parts are its questions, and "" stands for one no subject solves
    (``_solve_questions``).

    ``parts``: the separate questions the turn's plan read in the message, each with the
    setup it carries ("A ball is dropped from 20 m. What is its speed after 1 s?" and "…
    How long does it take to reach the ground?"). Each is solved on its own: when every part
    of the message is one (``parts_answer_all``) and each answers itself, the reply is the
    question in parts; otherwise the first part that verifies keeps its card, where the
    whole message read as one problem verified nothing. ``parts_one_problem``: the parts are
    questions about one problem (``TurnPlan.one_problem``), answered as one question in parts
    however the reply is written (``_in_parts``).
    """
    if worksheet is not None and not has_image_attachment:
        return await _solve_questions(parts, worksheet, settings, redis=redis)
    if len(parts) >= 2 and not has_image_attachment:
        return await _solve_parts(
            user_content,
            settings,
            parts,
            answer_all=parts_answer_all,
            one_problem=parts_one_problem,
            redis=redis,
            whole=lambda: build_subject_augmentation(
                user_content,
                settings,
                math_user_content=math_user_content,
                prior_user_messages=prior_user_messages,
                response_intent_text=response_intent_text,
                show_motion=show_motion,
                detected_subject=detected_subject,
                redis=redis,
                pair=False,
            ),
        )
    if pair and not has_image_attachment:
        paired = await _paired_direct_reply(
            user_content,
            settings,
            redis=redis,
        )
        if paired is not None:
            return SubjectAugmentation(None, None, None, direct_text=paired)
    math_text = math_user_content or user_content
    subject = detected_subject or await read_subject(
        user_content,
        settings,
        has_image_attachment=has_image_attachment,
        image_math_extract=image_math_extract,
    )
    if subject is None:
        return SubjectAugmentation(None, None, None)
    request = SubjectRequest(
        text=user_content,
        math_text=math_text,
        has_image_attachment=has_image_attachment,
        image_math_extract=image_math_extract,
        prior_user_messages=prior_user_messages,
        response_intent_text=response_intent_text,
        show_motion=show_motion,
        redis=redis,
    )
    return await subject_adapter(subject).solve(request, settings)


async def _paired_direct_reply(
    user_content: str,
    settings: Settings,
    *,
    redis: Redis | None,
) -> str | None:
    parts = [part.strip().rstrip(".").strip() for part in _AND_ALSO.split(user_content)]
    parts = [part for part in parts if part]
    if len(parts) != 2:
        return None
    replies: list[str] = []
    for part in parts:
        # One part's reads may give up without declining the other's (``reads_aside``).
        with reads_aside():
            piece = await build_subject_augmentation(part, settings, pair=False, redis=redis)
            reply = await read_direct_reply(piece.verified, part, settings)
        if reply is None:
            return None
        replies.append(reply.strip())
    # Each question worked and answered on its own, a hairline between them.
    return "\n\n---\n\n".join(replies)


async def _solve_parts(
    user_content: str,
    settings: Settings,
    parts: Sequence[str],
    *,
    answer_all: bool,
    one_problem: bool = False,
    redis: Redis | None,
    whole: Callable[[], Awaitable[SubjectAugmentation]],
) -> SubjectAugmentation:
    """Each question solved on its own (``build_subject_augmentation``'s ``parts``).

    Every read a part's solve makes, its subject's included, is one the turn can do without
    (``reads_aside``): a part whose read gives up is that part unsolved, never the turn's
    other readings declined, so the other parts and the whole message are still read. One
    part at a time: the pool runs one solve per user at once, so solved together the parts
    would only queue, and a part past the queue's wait would go unsolved."""
    pieces: list[SubjectAugmentation] = []
    replies: list[str | None] = []
    with reads_aside():
        for part in parts:
            pieces.append(await build_subject_augmentation(part, settings, pair=False, redis=redis))
        if answer_all:
            for piece, part in zip(pieces, parts, strict=True):
                replies.append(await read_direct_reply(piece.verified, part, settings))
    if answer_all:
        blocks = tuple(piece.verified for piece in pieces if piece.verified is not None)
        if all(reply is not None for reply in replies) and len(blocks) == len(pieces):
            # The first part's block stands for the turn's verified solve (the trace); the
            # reply holds every part's own card, which the fence check holds to its part.
            first = pieces[0]
            return SubjectAugmentation(
                first.subject,
                first.prompt_block,
                replace(blocks[0], question_parts=blocks),
                direct_text=answers_in_parts(parts, [r or "" for r in replies]),
            )
    verified = next((piece for piece in pieces if piece.verified is not None), None)
    found = await whole()
    if one_problem and all(piece.verified is not None for piece in pieces):
        return _in_parts(found, pieces, parts)
    if answer_all and verified is not None and any(replies) and not all(replies):
        return _partially_solved(verified, parts, replies)
    if found.verified is not None or verified is None:
        return found
    return verified


async def _solve_questions(
    questions: Sequence[str],
    worksheet: LabelledQuestions,
    settings: Settings,
    *,
    redis: Redis | None,
) -> SubjectAugmentation:
    """A worksheet's questions, each solved on its own. All solved and answered: the server's
    reply, each question a section under its label. Otherwise the model writes every section
    from what was solved, and each is held to its own question's result. The solves share one
    time limit, past which the rest are the model's: ten slow ones never hold the first word."""
    solved: dict[int, SubjectAugmentation] = {}
    # What the model is told of each question: its result, or why it has none ("NaCl3" is no
    # compound).
    told: dict[int, str] = {}
    unanswerable = False
    replies: list[str] = []
    limit = asyncio.timeout(_QUESTIONS_TIMEOUTS * settings.stem_solve_timeout_seconds)
    try:
        with reads_aside():
            async with limit:
                for index, question in enumerate(questions):
                    if not question:
                        continue
                    piece = await build_subject_augmentation(
                        question, settings, pair=False, redis=redis
                    )
                    if piece.unanswerable:
                        unanswerable = True
                        told[index] = piece.prompt_block or ""
                    if piece.verified is None or not worksheet.accepts(question, piece.verified):
                        continue
                    solved[index] = piece
                    told[index] = piece.prompt_block or ""
                    if len(replies) == index:
                        reply = await read_direct_reply(piece.verified, question, settings)
                        if reply is not None:
                            replies.append(reply)
    except TimeoutError:
        if not limit.expired():
            raise
        logger.info("worksheet solves out of time solved=%d of=%d", len(solved), len(questions))
    prompt = "\n\n".join(
        f"For question {worksheet.labels[index]} only:\n{block}" for index, block in told.items()
    )
    if not solved:
        return SubjectAugmentation(None, prompt or None, None, unanswerable=unanswerable)
    first = next(iter(solved.values()))
    blocks = tuple(piece.verified for piece in solved.values() if piece.verified is not None)
    verified = replace(blocks[0], question_parts=blocks, solved_questions=tuple(solved))
    if len(replies) == len(questions):
        text = answers_in_sections(worksheet.labels, questions, replies, facts=worksheet.facts)
        return SubjectAugmentation(first.subject, prompt, verified, direct_text=text)
    return SubjectAugmentation(first.subject, prompt, verified, unanswerable=unanswerable)


def _partially_solved(
    first: SubjectAugmentation, parts: Sequence[str], replies: Sequence[str | None]
) -> SubjectAugmentation:
    if first.verified is None:
        return first
    recorded = tuple(PartReply(part, reply) for part, reply in zip(parts, replies, strict=True))
    pending = [
        f"**({chr(ord('a') + index)})**\n{part.question}"
        for index, part in enumerate(recorded)
        if part.direct_text is None
    ]
    prompt = (
        "The server will insert each already solved part under its own label. "
        "Answer only the following parts. Start each section with its bold letter, "
        "with an optional short title on the same line. "
        "If a part is missing information, say exactly what is needed.\n\n" + "\n\n".join(pending)
    )
    return SubjectAugmentation(
        first.subject, prompt, replace(first.verified, partial_replies=recorded)
    )


def _in_parts(
    found: SubjectAugmentation, pieces: Sequence[SubjectAugmentation], parts: Sequence[str]
) -> SubjectAugmentation:
    """One problem's questions, each verified on its own, that the reply's model writes: the
    turn holds every part's block (``question_parts``), so each part's own card is checked
    under its own Answer, as a lettered question's are. "A rectangle has sides 3 and 4. What
    is the area? And what is the perimeter?" verified as one problem had one card holding
    both values, under the last part (owner's chat, 2026-12-14). The whole question's solve
    stays when it already answers every part in a card of its own (physics' parts), and
    its block is what the model reads, as it reads the problem whole."""
    blocks = tuple(piece.verified for piece in pieces if piece.verified is not None)
    whole = found.verified
    if whole is not None and len(_answer_cards(whole)) >= len(blocks):
        return found
    if whole is not None:
        prompt = found.prompt_block
    else:
        prompt = "\n\n".join(
            f"Part ({chr(ord('a') + index)}): {part}\n{piece.prompt_block or ''}"
            for index, (part, piece) in enumerate(zip(parts, pieces, strict=True))
        )
    first = pieces[0]
    return SubjectAugmentation(first.subject, prompt, replace(blocks[0], question_parts=blocks))


def _answer_cards(verified: VerifiedSolveBlock) -> list[str]:
    cards = subject_adapter(verified.subject).fence.cards(verified)
    return [card for card in cards if any(f.lang in ANSWER_FENCE_LANGS for f in iter_fences(card))]


async def read_direct_reply(
    verified: VerifiedSolveBlock | None,
    user_text: str,
    settings: Settings,
    *,
    has_image_attachment: bool = False,
    verified_request_text: str | None = None,
) -> str | None:
    """``maybe_direct_subject_reply`` off the event loop: its checks parse with SymPy."""
    if verified is None:
        return None
    return await read_off_loop(
        maybe_direct_subject_reply,
        verified,
        user_text,
        has_image_attachment=has_image_attachment,
        verified_request_text=verified_request_text,
        timeout=settings.stem_solve_timeout_seconds,
    )


def maybe_direct_subject_reply(
    verified: VerifiedSolveBlock | None,
    user_text: str,
    *,
    has_image_attachment: bool = False,
    verified_request_text: str | None = None,
) -> str | None:
    if verified is None:
        return None
    return subject_adapter(verified.subject).direct_reply(
        verified,
        user_text,
        has_image_attachment=has_image_attachment,
        verified_request_text=verified_request_text,
    )


# The order subjects are asked whether they show a line. Any one that shows it settles it,
# so the answer never depends on the order, but the cost does: each look is a read in the
# SymPy pool on the path before the model, and the first subject that shows the line saves
# the reads after it. A "show it" after a curve or a shape is maths' far more often than
# physics', so maths is asked first and such a line pays one read, not two. Chemistry's
# molecules ("show me both") come before either. Every subject is here
# (``test_subject_shows_it_order``).
SHOWING: tuple[SubjectName, ...] = ("chemistry", "math", "physics")


def asks_a_subject_to_show(line: str) -> bool:
    """A cheap look, with no chat read: some subject could show what the line asks to see."""
    return any(adapter.followups.asks_to_see(line) for adapter in SUBJECTS)


async def subject_shows_it(
    settings: Settings, line: str, recent: Sequence[Any], referent: str | None = None
) -> bool:
    """A line asking to see what the chat is on, which a subject shows: neither a photo
    search nor a generated picture takes it. "can u show me both" after a shape answer is
    chemistry's molecules; "show it" or "a picture of it" when the message a model read as
    "it" (``referent``) is a curve or a shape is maths' graph or figure (live, 2026-11-09,
    "show it" after sin(x) searched photos for "it"); a projectile is physics' scene.

    The cheap looks come first, on the line and the chat, so a photo turn in any other chat
    ("show me her") never waits on the pool. A pool that cannot read it leaves the line to
    the photo path and does not decline the turn's other readings.
    """
    turns = [
        {"role": role, "content": content}
        for role, content in map(message_role_content, recent)
        if role is not None and content is not None
    ]
    for name in SHOWING:
        adapter = subject_adapter(name)
        followups = adapter.followups
        if not adapter.enabled(settings) or not followups.asks_to_see(line, recent):
            continue
        try:
            problem = await run_sympy(
                followups.shown_problem,
                line,
                turns,
                referent,
                timeout=settings.subject_read_timeout_seconds,
            )
        except Exception:
            logger.info(
                "a shown-problem read gave up; the line stays a photo lookup", exc_info=True
            )
            continue
        if problem is not None:
            return True
    return False
