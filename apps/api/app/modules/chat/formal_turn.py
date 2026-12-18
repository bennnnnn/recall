"""The one authority for a physics answer the solvers did not check, and for a maths word
problem: the server, held to the reply's own reading.

On a physics turn the solvers did not answer, or a maths word problem (no rule reads its
words, 2026-11-30: ``math.formal_read``), the reply is the model's alone, and a model
writes the question down as maths beside the reply, in any wording and any language: its
givens, what each part asks, the equations, and the relations the values must keep. The
server solves it (``physics.formal_read``); a part whose setup answer is not the server's
is left out. Finalize waits at most ``formal_wait_seconds`` for it, once the reply's own
answers are its cards (twice that on a worked card it contests, for the second reader), and
then:

- the question's values break a relation they must keep (a lever said to balance whose
  moments differ, a mechanical advantage above the velocity ratio): the reply opens with
  one plain line per broken relation, its two sides in numbers, and no card changes, as no
  value answers a question that contradicts itself (live, 2026-11-18);
- a single-part scalar physics reply with an accepted setup and worked rows uses the
  server's givens, equations, substitutions and answer together (``formal_workout``), unless
  the reply's own working reaches its answer card and the setup is no relation the server
  checked against the question (``from_relations``): a worked answer stands; nor when the
  question asks a verdict a number does not state, or the setup's constant is not the one the
  reply wrote (``formal_workout.rebuild_fits``).
- a worked card the server's value contradicts is never passed over in silence: a second,
  independent reading settles it (``formal_tiebreak``). Sided with the server, the server's
  working takes the reply's place under one line saying so; otherwise the reply stands,
  unchecked.
  Closed app pictures already attached to the reply are preserved.
- for other replies, each card is held to the server's value for its part, card to card,
  in any unit of its kind (``formal_cards``). A card within its rounding of the server's value,
  for any standard value of a constant it uses (g as 9.8, 9.81 or 10), stands: the book's
  g is an assumption, not an error (245 Pa stamped over a working of 250 Pa at g = 10,
  G8 round, 2026-11-18). A card worked from numbers the reply never wrote read the question
  another way and stands too, and so does a card the reply's own working works out: the
  server never stamps its value over a worked answer it contradicts (owner's rule; the
  formal reading had left a rocket's weight out, 50 m/s² over a working's right 40.2,
  textbook round 2026-11-26). Any other card, one no working reaches, gets the server's
  value, with a line in the reply's language saying where it comes from. A card is never
  added: a second "Answer" card under an identical first one (50 Ω twice, G8 round) is gone.

Formal cards are unverified because a model interprets the source, and two readings by
one model can share one misreading. The one exception is two models agreeing (owner's rule,
2026-12-18): the setup is written by a model of another company than the reply's
(``_reader_for``: the setup lane, else its second), and a card is checked when the server
solved that setup (its reader's own guessed numbers aside), has no doubt of the reading (it
used every number the question writes, ``services.formal.left_out``, wrote no percentage
change as a bare equation, as two models read a price before a 20% discount as 80 * 1.2
alike, and no value breaks a relation), and the card states the server's value to its own
places (``held_to_server``'s ``certify``). On a maths word problem, agreement still lets
the server format the amount in the source currency. A complete calculation using named
server relations can rebuild the working and answer.
"""

from __future__ import annotations

import asyncio
import logging
import re
import time
from collections.abc import Callable, Sequence
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from app.core.aio import settled_result
from app.core.config import Settings
from app.models import model_catalog
from app.models.routing_lanes import ROUTING
from app.modules.chat.decision.decider_read import READ_SUBJECTS
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.finalize.finalize_subjects import fallback_text
from app.modules.chat.formal_lines import SERVER_VALUE_LINES
from app.modules.chat.formal_tiebreak import settled
from app.modules.chat.picture_fences import APP_PICTURES
from app.modules.chat.reply_language import line_language
from app.modules.chat.turn_prep.clauses import (
    TASK_PATTERN,
    candidate_segments,
    is_request,
    request_body,
)
from app.modules.chat.worked.formal_cards import (
    held_to_server,
    judged,
    working_reaches_its_answer,
)
from app.modules.chat.worked.formal_workout import formal_workout, rebuild_fits
from app.modules.turn_reading.answer_form import orders_the_answer
from app.modules.turn_reading.turn import current_turn_reading
from app.services.formal.answer import FormalAnswer, StatedConflict
from app.services.solving import SubjectName
from app.services.stem.question_form import asks_answer_only, asks_for_hint
from app.services.stem.question_parts import part_labels
from app.services.stem.rounding_rule import asked_precision, data_precision
from app.services.stem.school_rounding import asked_rounding
from app.services.subjects.registry import subject_adapter
from app.services.text.md_fence_scan import iter_fences

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState
    from app.modules.chat.turn_prep.context import StreamContext
    from app.modules.chat.worked.worked_answers import WorkedLayout

logger = logging.getLogger(__name__)

# Above a card the server's value replaced, in the language of the reply.
_LINES = SERVER_VALUE_LINES
# A relation the question's values break ({meaning} is the setup's words, {sides} maths).
_CONFLICTS = {
    "en": "These values can't all be right: {meaning}, but here {sides}.",
    "es": "Estos valores no pueden ser todos correctos: {meaning}, pero aquí {sides}.",
    "fr": "Ces valeurs ne peuvent pas être toutes justes : {meaning}, mais ici {sides}.",
    "pt": "Esses valores não podem estar todos certos: {meaning}, mas aqui {sides}.",
    "ru": "Эти значения не могут быть верны одновременно: {meaning}, но здесь {sides}.",
    "tr": "Bu değerlerin hepsi doğru olamaz: {meaning}, ama burada {sides}.",
    "am": "እነዚህ እሴቶች ሁሉም ትክክል ሊሆኑ አይችሉም፦ {meaning}፣ ግን እዚህ {sides}።",
    "hi": "ये सभी मान एक साथ सही नहीं हो सकते: {meaning}, पर यहाँ {sides}।",
}
# The same, for a relation the setup gave no words for: the relation itself is said.
_CONFLICTS_BARE = {
    "en": "These values can't all be right: {relation} must hold, but here {sides}.",
    "es": "Estos valores no pueden ser todos correctos: debe cumplirse {relation}, pero aquí {sides}.",
    "fr": "Ces valeurs ne peuvent pas être toutes justes : {relation} doit être vrai, mais ici {sides}.",
    "pt": "Esses valores não podem estar todos certos: {relation} deve valer, mas aqui {sides}.",
    "ru": "Эти значения не могут быть верны одновременно: должно выполняться {relation}, но здесь {sides}.",
    "tr": "Bu değerlerin hepsi doğru olamaz: {relation} olmalı, ama burada {sides}.",
    "am": "እነዚህ እሴቶች ሁሉም ትክክል ሊሆኑ አይችሉም፦ {relation} መሆን አለበት፣ ግን እዚህ {sides}።",
    "hi": "ये सभी मान एक साथ सही नहीं हो सकते: {relation} होना चाहिए, पर यहाँ {sides}।",
}


def start_formal(settings: Settings, ctx: StreamContext) -> asyncio.Task[Any] | None:
    """The server's answer's task, on a turn whose reply is the model's alone: never when a
    solver answered (``verified_subject``) or the server wrote the reply itself."""
    line = ctx.user_message_content or ""
    fallback = _formal_fallback(ctx, settings)
    if (
        not settings.formal_reader_enabled
        or (ctx.live_read is None and fallback is None)
        or ctx.verified_subject is not None
        or ctx.instant_reply is not None
        or not line.strip()
        or asks_for_hint(line)
    ):
        return None
    return asyncio.create_task(
        _work_out(settings, ctx.live_read, line, fallback=fallback, reply=lambda: ctx.model)
    )


# The subjects a model's setup is read for: physics, and a maths word problem
# (``math.formal_read``, 2026-11-30).
_FORMAL_SUBJECTS: frozenset[SubjectName] = frozenset({"physics", "math"})


def _formal_fallback(ctx: StreamContext, settings: Settings) -> SubjectName | None:
    """Reuse the turn's subject reading when Auto has no STEM prediction."""
    hint = getattr(ctx, "unverified_subject", None)
    if hint == "math":
        return "math"
    if hint == "physics":
        return "physics"
    kept = current_turn_reading()
    line = ctx.user_message_content or ""
    if kept is None or not kept.reads(line, chemistry_enabled=settings.chemistry_enabled):
        return None
    if kept.solve_subject == "physics" or (kept.subject == "physics" and ctx.worked is not None):
        return "physics"
    return None


def _subject(
    read: asyncio.Task[TurnDecision | None] | None,
    settings: Settings,
    *,
    fallback: SubjectName | None = None,
) -> SubjectName | None:
    """Use the model's STEM classification when present, else the turn's existing reading."""
    decision = settled_result(read) if read is not None else None
    read_subject = decision.subject if decision is not None else None
    named = READ_SUBJECTS.get(read_subject) if read_subject is not None else None
    subject: SubjectName | None = named if named in _FORMAL_SUBJECTS else None
    if subject is None:
        subject = fallback
    if subject == "physics" and settings.physics_enabled:
        return subject
    if subject == "math" and settings.math_tools_enabled and settings.math_formal_reader_enabled:
        return subject
    return None


async def _work_out(
    settings: Settings,
    read: asyncio.Task[TurnDecision | None] | None,
    line: str,
    *,
    fallback: SubjectName | None,
    reply: Callable[[], str | None] = lambda: None,
) -> Any:
    if read is not None:
        # Waited on, never awaited: the reply may cancel the read when it stops waiting.
        await asyncio.wait([read])
    subject = _subject(read, settings, fallback=fallback)
    formal = subject_adapter(subject).formal if subject is not None else None
    if formal is None:
        return None
    # The read has set the reply's lane by now; a later fallback only costs the check.
    return await formal.answer(line, settings, model_alias=_reader_for(reply()))


def _provider(alias: str | None) -> str | None:
    if not alias or alias not in model_catalog.known_ids():
        return None
    return model_catalog.get(alias).provider


def _reader_for(reply: str | None) -> str:
    """The model that writes the question down: the setup lane, or its second when the
    setup lane's company wrote the reply, so the two readings are independent."""
    first, second = ROUTING.physics_setup, ROUTING.physics_setup_second
    company = _provider(reply)
    if company is not None and _provider(first) == company and _provider(second) != company:
        return second
    return first


def _certifies(answer: FormalAnswer, reply: str | None) -> bool:
    """Two models of different companies read the question alike, as the module docstring
    says: the reader is named and not the reply's company, the server solved its setup and
    has no doubt of the reading (``FormalAnswer.doubts``). The reader's own numbers are not
    asked: two readers wrote a ramp's right equations and guessed 7.07 and 6.15 m/s for
    6.32 and 5 (2026-12-18)."""
    reader, company = _provider(answer.reader), _provider(reply)
    return (
        reader is not None
        and company is not None
        and reader != company
        and not answer.doubts
        and not answer.conflicts
        and bool(answer.solved)
    )


def stop_formal(ctx: StreamContext) -> None:
    if ctx.formal is not None and not ctx.formal.done():
        ctx.formal.cancel()


async def _waited(state: FinalizeState) -> FormalAnswer | None:
    """The server's answer, if it is in within ``formal_wait_seconds``."""
    task = state.ctx.formal
    if task is None:
        return None
    started = time.monotonic()
    await state.wait_beside(task, state.settings.formal_wait_seconds)
    if not task.done():
        stop_formal(state.ctx)
        logger.info(
            "formal answer: not in after %.2f s, the reply stands", time.monotonic() - started
        )
        return None
    answer: FormalAnswer | None = settled_result(task)
    logger.info("formal answer: finalize waited %.2f s", time.monotonic() - started)
    return answer


def stated_conflicts(text: str, conflicts: Sequence[StatedConflict], language: str) -> str:
    """The reply opened by one line for each relation the question's values break."""
    lines = []
    for conflict in conflicts:
        sides = f"${conflict.left} {conflict.broken} {conflict.right}$"
        templates = _CONFLICTS if conflict.meaning else _CONFLICTS_BARE
        template = templates.get(language, templates["en"])
        relation = f"${conflict.relation}$" if conflict.relation else ""
        lines.append(template.format(meaning=conflict.meaning, relation=relation, sides=sides))
    return "\n\n".join([*lines, text]) if lines else text


_TASK_START = re.compile(rf"^(?:{TASK_PATTERN})\b", re.IGNORECASE)
_ROUNDING_ONLY = re.compile(
    r"(?:round|give|report|express|write)(?: (?:your|the|it|answer|result))*"
)


def _request_count(text: str) -> int | None:
    segments = candidate_segments(text)
    if not segments:
        return None
    count = 0
    for segment, cut in segments:
        if orders_the_answer(segment.strip()):
            continue  # "Show your working.": how the answer is given, what a rebuild gives
        _, _, span = asked_rounding(segment)
        if span is not None:
            rest = (segment[: span[0]] + segment[span[1] :]).strip(" .?!").casefold()
            if not rest or _ROUNDING_ONLY.fullmatch(rest):
                continue
        if is_request(segment, cut) or _TASK_START.match(request_body(segment)):
            count += 1
    return count


def _covers_requests(question: str, answer: FormalAnswer, reply: str) -> bool:
    parts = part_labels(question, inline=True)
    cards = sum(fence.lang == "answer" for fence in iter_fences(reply))
    if len(answer.values) == 1:
        count = _request_count(question)
        return (
            not parts
            and cards <= 1
            and count is not None
            and count <= 1
            and question.count("?") + question.count("؟") <= 1
        )
    if [part.name for part in parts] != [value.part for value in answer.values] or cards > len(
        parts
    ):
        return False
    head = question[: parts[0].start].strip()
    head_count = _request_count(head) if head else 0
    ends = [*(part.start for part in parts), len(question)]
    return (
        head_count is not None
        and head_count <= 1
        and all(
            _request_count(f"Find {question[part.end : end]}") == 1
            for part, (_, end) in zip(parts, pairwise(ends), strict=True)
        )
    )


def _answers_every_ask(question: str, answer: FormalAnswer) -> bool:
    """The server's values answer every request the question makes: each labelled part, or
    each ask written one after another ("effort needed? mechanical advantage?"). An "Explain
    why …" beside the asked value is a request no working of the server's answers, and a
    rebuild would delete the reply's answer to it (review of #3119)."""
    parts = part_labels(question, inline=True)
    if parts and any(value.part for value in answer.values):
        return [part.name for part in parts] == [value.part for value in answer.values]
    asks = max(_request_count(question) or 0, question.count("?") + question.count("؟"))
    return asks <= len(answer.values)


def _rebuildable(
    answer: FormalAnswer, layout: WorkedLayout | None, question: str, reply: str
) -> bool:
    """The one test both rebuilds pass, the direct one and the second reading's
    (``formal_tiebreak``): a working, not in column vectors, in the chat's terms
    (``rebuild_fits``), answering every request the question makes."""
    return (
        answer.working is not None
        and not (layout is not None and layout.column_vectors)
        and rebuild_fits(answer, question, reply)
        and _answers_every_ask(question, answer)
    )


def _can_rebuild(
    subject: SubjectName,
    answer: FormalAnswer,
    layout: WorkedLayout | None,
    question: str,
    reply: str,
) -> bool:
    """A rebuild with no second reading: relations the server checked against the question,
    or one physics value set out in a worked layout."""
    if not _rebuildable(answer, layout, question, reply):
        return False
    if answer.from_relations:
        return _covers_requests(question, answer, reply)
    return (
        subject == "physics"
        and layout is not None
        and not layout.question_parts
        and len(answer.values) == 1
        and not answer.values[0].part
    )


async def attach_formal(state: FinalizeState) -> str:
    """The reply held to the server's answer, as the module docstring says."""
    ctx = state.ctx
    if ctx.formal is None:
        return state.text
    subject = _subject(
        ctx.live_read, state.settings, fallback=_formal_fallback(ctx, state.settings)
    )
    if state.was_cancelled or subject is None:
        stop_formal(ctx)
        return state.text
    answer = await _waited(state)
    if answer is None:
        return state.text
    locale = ctx.user.locale if ctx.user is not None else None
    language = line_language(ctx.user_message_content or "", locale, state.text)
    if answer.conflicts:
        # The question's values cannot all hold: no value is the answer, so no card changes.
        logger.info("formal answer: %d stated values conflict", len(answer.conflicts))
        text = stated_conflicts(state.text, answer.conflicts, language)
    else:
        line = _LINES.get(language, _LINES["en"])
        # No solver read the question's values: the data's figures are unknown here.
        asked = data_precision(asked_precision(ctx.user_message_content or ""), 0)
        # Model interpretations can agree on the same wrong equation.
        layout = ctx.worked
        # The owner's rule (2026-11-18, 2026-11-30): a model's reading of the question never
        # replaces a worked answer. A reply whose own arithmetic reaches its card keeps its
        # working and its card, unchecked, over a solve of equations a model wrote (a "from
        # rest to 20 m/s in 5 s" reply worked to 50 m was rebuilt as d = vt = 100 m,
        # 2026-12-17). Relations the server checked clause by clause against the question
        # (``from_relations``) still correct a worked slip of formula (80(1 + 0.2) for a
        # price before a 20% discount).
        worked_kept = (
            working_reaches_its_answer(state.text, answer.values) and not answer.from_relations
        )
        question = ctx.user_message_content or ""
        check = subject == "math"
        rebuilt: str | None = None
        # One test for both rebuilds: what the question asks, its parts, the chat's terms.
        answer_only = asks_answer_only(question)
        formal = subject_adapter(subject).formal
        if not worked_kept and _can_rebuild(subject, answer, layout, question, state.text):
            rebuilt = formal_workout(answer, asked, answer_only=answer_only)
        elif formal is not None and _rebuildable(answer, layout, question, state.text):
            # A worked card the server's value contradicts: a second reading settles it.
            rebuilt = await settled(
                formal,
                answer,
                judged(state.text, answer.values, asked, check=check),
                question=question,
                reply=state.text,
                settings=state.settings,
                asked=asked,
                line=line,
                signed=check,
                answer_only=answer_only,
            )
        if rebuilt is not None:
            # The drawing passes have already attached their pictures.
            pictures = [
                state.text[fence.start : fence.end].strip()
                for fence in iter_fences(state.text)
                if fence.closed and fence.lang in APP_PICTURES
            ]
            text = "\n\n".join([rebuilt, *pictures])
        else:
            certify = _certifies(answer, ctx.model)
            reader, doubts = answer.reader or "?", len(answer.doubts)
            logger.info(
                "formal answer: read by %s for a reply by %s, %d doubts, certify=%s",
                reader,
                ctx.model,
                doubts,
                certify,
            )
            # Checked against every value solved; replaced only by those that agree.
            text = held_to_server(
                state.text,
                answer.values,
                line,
                asked,
                check=check,
                solved=answer.solved if certify else (),
            )
    if text != state.text:
        # Committed, so a later pass that falls back keeps the server's value.
        state.committed = fallback_text(text, server_text=state.server_text)
    return text
