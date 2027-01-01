"""Finalize passes that keep the answer card the server's.

The model's reply is prepared first: it cannot forge the server's check. Then the
subject whose fence owns the turn's verified block checks the reply's fences against
it (``registry.fence_owner``: maths finishes every reply no subject verified),
and the reply gets the notes and the working check an unverified answer needs.
``chat/finalize/finalize_passes.py`` lists these passes in order.
"""

from __future__ import annotations

import functools
import logging
import re
import time
from collections.abc import Callable
from concurrent.futures.process import BrokenProcessPool
from dataclasses import replace
from typing import TYPE_CHECKING

from app.core import sympy_executor
from app.modules.chat.finalize.partial_answers import finish_partial_answers
from app.modules.chat.finalize.request_sections import map_question_sections, worksheet_parts
from app.modules.chat.maths_marks import dollar_closed_maths_fences, unglued_fence_closers
from app.modules.chat.simulation_fences import drop_open_fences, strip_model_drawn_fences
from app.modules.chat.verification_claims import strip_verification_claims
from app.modules.chat.worked.worked_lead import drop_guessed_lead, sent_a_picture
from app.modules.chat.worked.working_check import is_worked_solution
from app.modules.chat.worked.working_pass import checked_sums, checked_working
from app.modules.chat.written_numbers import reply_writes_decimal_comma as writes_comma
from app.modules.turn_reading.plan import TurnPart
from app.modules.turn_reading.turn import current_turn_reading
from app.services.part.answer_cards import (
    land_part_answer_cards,
    one_answer_heading,
    own_line_part_answers,
)
from app.services.part.fences import add_part_pictures, keep_part_fences
from app.services.part.part_cards import land_part_cards, parts_conflict
from app.services.solving import (
    VerifiedPhysicsBlock,
    VerifiedSolveBlock,
    answered_by_solver,
    strip_verified_solve_markers,
)
from app.services.stem.answer_check import (
    Number,
    VerifiedValue,
    match_values,
    read_verified_value,
)
from app.services.stem.answer_fence import (
    ANSWER_FENCE_LANGS,
    SERVER_DRAWN_LANGS,
    UNCHECKED_ANSWER_MARKER,
    VERIFIED_ANSWER_MARKER,
    answer_fence_value,
    answer_header_and_value,
    boxes_its_answer,
    demote_answer_fences,
    land_answer_card,
    mark_server_answer_fences,
    normalize_owned_fences,
    strip_forged_verified_markers,
)
from app.services.stem.card_value import final_answer_only
from app.services.stem.question_form import asks_answer_only
from app.services.stem.question_parts import labelled_parts
from app.services.stem.structure_captions import STRUCTURE_LANGS, without_structure_captions
from app.services.subjects.registry import (
    FENCE_FALLBACK,
    SUBJECTS,
    SubjectName,
    adapter_named,
    fence_owner,
    subject_adapter,
)
from app.services.text.md_fence_scan import iter_fences, map_closed_fences

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState

logger = logging.getLogger(__name__)

# A line that may say a result was checked, for when reading its claims fails.
_CHECK_WORDS = re.compile(r"checked|confirmed|sympy|[✅✔☑✓]", re.IGNORECASE)


def fallback_text(raw: str, *, server_text: bool) -> str:
    """What persists when finalizing fails: never a check the server did not write."""
    try:
        if server_text:
            return mark_server_answer_fences(raw)
        return strip_forged_verified_markers(raw)
    except Exception:
        logger.exception("answer-card fallback failed; dropping marker lines")
        return _without_marker_lines(raw)


def _without_marker_lines(text: str) -> str:
    return "\n".join(line for line in text.split("\n") if "verified" not in line.lower())


def drop_check_lines(text: str) -> str:
    """What stands in when preparing the model's reply fails: no line that could carry
    a check marker, none of its own check claims and none of its own scenes."""
    text = _without_marker_lines(text)
    try:
        return strip_model_drawn_fences(strip_verification_claims(text))
    except Exception:
        logger.exception("check-claim strip failed; dropping lines that name a check")
        return "\n".join(line for line in text.split("\n") if not _CHECK_WORDS.search(line))


def prepare_model_reply(state: FinalizeState) -> str:
    """Model text before any server card is added to it.

    The model cannot forge the server's ``verified: true`` line, every spelling
    of its answer fences is put in the one form the subject passes demote, and its own
    "✅ Verified with SymPy" claims go (on a turn that can show no card, only those naming
    the app's checker): on an unverified turn they fake the check, and on a verified one the
    card says it (a claim beside a wrong value would contradict it). A scene or a structure is the server's to
    draw, so the model's own never ships: the chemistry pass and the SMILES drawing add the
    server's after this, and a verified physics turn replaces a ```simulation in its pass.
    """
    if state.server_text:
        return state.text
    # Left open, the model's own scene or structure is never the server's, on any turn: read
    # before its spelling is normalized, which takes a quoted fence out of its quote.
    # A closer written at the end of a fence's last line closes it (``maths_marks``).
    text = drop_open_fences(
        strip_forged_verified_markers(
            unglued_fence_closers(dollar_closed_maths_fences(state.text))
        ),
        (*SERVER_DRAWN_LANGS, *STRUCTURE_LANGS),
    )
    text = normalize_owned_fences(text)
    if not _asks_in_parts(state.ctx.user_message_content or ""):
        text = one_answer_heading(text)
    text = strip_verification_claims(text, card_turn=_may_show_a_card(state))
    drawn: tuple[str, ...] = SERVER_DRAWN_LANGS
    if isinstance(state.ctx.verified_subject, VerifiedPhysicsBlock):
        drawn = tuple(lang for lang in drawn if lang != "simulation")
    if state.user_stopped:
        # A stopped reply never reaches the chemistry pass that checks a structure's name.
        text = without_structure_captions(text)
    return strip_model_drawn_fences(text, drawn)


def _asks_in_parts(question: str) -> bool:
    """The message letters its parts, or the plan reads several requests or questions in it:
    a lone "**Answer (a)**" there is part (a)'s, the others' left out."""
    reading = current_turn_reading()
    return labelled_parts(question) >= 2 or (reading is not None and reading.plan.multi)


def _may_show_a_card(state: FinalizeState) -> bool:
    """Whether the reply can carry a checked card, so any claim of a check would fake one: a
    turn a subject read or solved, a calculation laid out, a money card. On a coding or
    everyday turn only a claim naming the app's checker goes, and "Each step is checked" stays
    as written (review, 2026-11-13). A turn whose reading of its message is not known is taken
    as one."""
    ctx = state.ctx
    if ctx.verified_subject is not None or ctx.solver_unverified:
        return True
    if ctx.worked is not None or ctx.money is not None:
        return True
    reading = current_turn_reading()
    if reading is None or reading.subject_reason in ("not_read", "read_declined"):
        return True
    if not reading.reads(
        ctx.user_message_content, chemistry_enabled=state.settings.chemistry_enabled
    ):
        return True
    return reading.subject is not None


def _check_part_fences(state: FinalizeState) -> str | None:
    """A question in parts: each part's card and pictures held to that part's verified
    result, whichever subject verified it; a fence no part verified goes. ``None`` for a
    turn with one verified result, which its subject checks.

    A reply the model wrote in parts gets each part's own checked card under that part's
    Answer heading (``land_part_cards``), as a physics question in parts does: a model card
    that is no part's went, and the parts were left with none. A part whose own lines state
    another value keeps what it wrote, with no card claiming either (``parts_conflict``)."""
    verified = state.ctx.verified_subject
    if verified is not None and verified.partial_replies and not state.was_cancelled:
        return finish_partial_answers(state.text, verified.partial_replies)
    if verified is not None and verified.solved_questions and not state.server_text:
        return state.text  # each section is held to its own (``check_question_sections``)
    parts = verified.question_parts if verified is not None else ()
    if len(parts) < 2:
        return None
    by_part = [subject_adapter(part.subject).fence.cards(part) for part in parts]
    cards = [card for group in by_part for card in group]
    kept = keep_part_fences(state.text, cards)
    if state.server_text:
        return kept
    answers = [(part.display_answer or part.canonical_answer or "").strip() for part in parts]
    # The part's own card is the server's: one the model wrote goes, its value a line of the
    # part's answer, so a part that answers another value (the perimeter under the area's
    # heading) is held to it and gets no card claiming either.
    written = own_line_part_answers(keep_part_fences(_cards_as_lines(state.text), cards))
    landed = kept
    if all(answers) and not parts_conflict(written, answers):
        part_cards = land_part_cards(written, answers, stated=True)
        if part_cards is not None:
            landed = part_cards
        elif no_answer_card(kept):
            landed = land_answer_card(kept, ",\\quad ".join(answers))
    # A reply cut off (a Stop, a dropped stream, the server's stop) gets no pictures under its
    # half-written text, as no other picture pass gives one.
    if state.was_cancelled or asks_answer_only(state.ctx.user_message_content or ""):
        return landed
    pictures = [
        (letter, card)
        for letter, part, group in zip("abcdefgh", parts, by_part, strict=False)
        if part.subject == "physics"
        for card in group
        if card.startswith(("```simulation\n", "```graph\n"))
    ]
    return add_part_pictures(landed, pictures)


def _cards_as_lines(text: str) -> str:
    """``text`` with each answer card its value on a line of maths, the card gone."""
    for fence in reversed(list(iter_fences(text))):
        if fence.lang in ANSWER_FENCE_LANGS and fence.closed:
            value = final_answer_only(answer_fence_value(text[fence.body_start : fence.body_end]))
            text = f"{text[: fence.start]}${value.strip()}${text[fence.end :]}"
    return re.sub(r"\n{3,}", "\n\n", text)


def no_answer_card(text: str) -> bool:
    return not any(fence.lang in ANSWER_FENCE_LANGS for fence in iter_fences(text))


def subject_fences(subject: SubjectName) -> Callable[[FinalizeState], str]:
    """The fence check of a subject whose check runs in the turn (every one but maths, whose
    pass is ``check_math_fences``): a reply its fence owns, held to its block. Chemistry's
    formulas and slash-units are no algebra, and the maths rewrite would read them so."""

    def check(state: FinalizeState) -> str:
        verified = state.ctx.verified_subject
        if fence_owner(verified).name != subject:
            return state.text
        in_parts = _check_part_fences(state)
        if in_parts is not None:
            return in_parts
        # The server never corrects its own text: only model prose can state a value
        # that differs from the verified one.
        return subject_adapter(subject).fence.check(
            state.text, verified, not state.server_text, state.ctx.user_message_content
        )

    return check


def recover_subject_fences(subject: SubjectName) -> Callable[[FinalizeState], str]:
    """A subject's fence check failed: its fences closed and made safe, no solver."""

    def recover(state: FinalizeState) -> str:
        return subject_adapter(subject).fence.recover(state.text, state.ctx.verified_subject)

    return recover


async def check_math_fences(state: FinalizeState) -> str:
    verified = state.ctx.verified_subject
    if fence_owner(verified).name != FENCE_FALLBACK:
        return state.text
    in_parts = _check_part_fences(state)
    if in_parts is not None:
        return in_parts
    math_fence = state.deps.math_fence
    if state.server_text:
        # Two solved problems have no single verified subject. Their answer
        # fences are the results. The unverified rewrite unwraps every
        # ```answer, which printed "notation: chemistry" and raw LaTeX under
        # the reply.
        if verified is None:
            return state.text
        # Direct verified replies already carry ```answer. Running that rewrite
        # on the SymPy pool can queue behind an integral for no benefit — keep
        # it in-process, unless it would resample a sparse curve: that is SymPy,
        # never run on the event loop.
        if not math_fence.samples(state.text, verified):
            return math_fence.check(state.text, verified, False, state.ctx.user_message_content)
        return await sympy_executor.run_sympy(
            math_fence.check,
            state.text,
            verified,
            False,
            state.ctx.user_message_content,
            timeout=state.settings.stem_solve_timeout_seconds,
        )
    if not math_fence.needs_check(state.text, verified):
        return state.text
    if state.on_status is not None:
        # The reply has streamed; this check (up to the SymPy timeout) runs
        # before it saves, while the phone still shows it as working.
        await state.on_status("checking")
    try:
        # Through the module: tests swap the SymPy pool for an inline runner there.
        return await sympy_executor.run_sympy(
            math_fence.check,
            state.text,
            verified,
            True,
            state.ctx.user_message_content,
            timeout=state.settings.stem_solve_timeout_seconds,
        )
    finally:
        if state.on_status is not None:
            # The check is over: its label must not stay up while the reply saves.
            await state.on_status("finishing")


async def draw_formula_charts(state: FinalizeState) -> str:
    """A chart the model wrote as a formula (``"fn": "sin(x)"``): the phone never
    evaluates one, so SymPy samples it into a ```graph, or a note takes its place.
    After the maths pass, which would strip a ```graph no solver wrote.

    Each chart is its own pool job, within one budget for them all: in one job, a reply's
    every chart was lost when one ran out of time (audit 2026-11-25). A chart the budget
    does not reach stays as the model wrote it, as every chart did on a timeout."""
    maths = subject_adapter("math").fence
    text, settings = state.text, state.settings
    if not maths.draws(text, settings):
        return text
    deadline = time.monotonic() + settings.stem_solve_timeout_seconds
    pieces: list[str] = []
    cursor = 0
    for fence in iter_fences(text):
        chart = text[fence.start : fence.end]
        if not fence.closed or not maths.draws(chart, settings):
            continue
        left = deadline - time.monotonic()
        if left <= 0:
            break
        try:
            drawn = await sympy_executor.run_sympy(maths.draw, chart, settings, timeout=left)
        except Exception as exc:
            logger.info("formula chart not drawn (%s)", type(exc).__name__)
            continue
        pieces.extend((text[cursor : fence.start], drawn))
        cursor = fence.end
    pieces.append(text[cursor:])
    return "".join(pieces)


def recover_math_fences(state: FinalizeState) -> str:
    """The maths rewrite did not run, so the model's own answer fences are
    demoted here (no solver needed): a timed-out pool must not let a model's
    ```answer through as a card. Wholly server text keeps its cards.
    """
    text = state.deps.math_fence.recover(state.text, state.ctx.verified_subject)
    if state.server_text:
        return text
    return demote_answer_fences(text)


def mark_server_cards(state: FinalizeState) -> str:
    """Wholly server text gets the check on every card. Once every card is written (this
    pass follows each subject's), a turn whose photo the reader was not sure it read
    certifies nothing (``uncheck_cards``)."""
    text = mark_server_answer_fences(state.text) if state.server_text else state.text
    return uncheck_cards(text) if state.ctx.photo_uncertain is True else text


def card_left_answers(state: FinalizeState) -> str:
    """A checked turn's Answer left as a plain line of maths gets its card, as an unchecked
    reply's does (``working_pass``): the subject's pass cards only what it checked, so a
    part it did not solve, or an answer it did not place, kept "**Answer**" over a bare
    "$350\\,\\mathrm{m/s}$" with no card (STEM live QA, 2026-12-17: maths, physics and
    chemistry, in English, French and Amharic). The card is the reply's own value, marked
    not checked: never the server's value over the reply's.

    A reply that already holds a checked card gets none: its Answer restates the checked
    value, or answers what the subject's pass placed (review of #3116: "**Answer:** $x = 3$"
    under the checked x = 3 card). A reply whose own value contradicts a checked one keeps
    what it wrote with no card claiming either, as a part in conflict does
    (``_check_part_fences``): 35 m/s carded beside the checked 350 m/s was two answers."""
    ctx = state.ctx
    if state.server_text or state.was_cancelled:
        return state.text
    if worksheet_parts(state):
        mapped = map_question_sections(
            state, lambda body, _part, block: _carded_beside(body, block)
        )
        if mapped is not None:
            return mapped
    if ctx.verified_subject is None:
        return state.text
    return _carded_beside(state.text, ctx.verified_subject)


def _carded_beside(text: str, verified: VerifiedSolveBlock | None) -> str:
    """``text`` with its Answer carded, unless that would contradict what ``verified`` checked."""
    landed = _carded_answer(text)
    if verified is None:
        return landed
    new = _card_bodies(landed) - _card_bodies(text)
    checked = _checked_values(verified)
    if any(_contradicts(body, checked) for body in new):
        return text
    return landed


def _carded_answer(text: str) -> str:
    """``text`` with its Answer, or each part's, in a card of the reply's own value."""
    if any(VERIFIED_ANSWER_MARKER in body for body in _card_bodies(text)):
        return text
    landed = land_part_answer_cards(text) or land_answer_card(text, None, school=True)
    # A sentence around its maths is no card's; a short label or note beside each value is
    # ("Time in the air: $5.08 s$", "$J = -2.7 N·s$ away from the wall"; physics round,
    # 2026-12-17). A card that leaves a value of its Answer under it holds half the answer
    # ("Vertex: $(2, -9)$" over the intercepts' line): the section stays as written.
    new = _card_bodies(landed) - _card_bodies(text)
    if any(_a_sentence(body) for body in new) or _leaves_a_value(landed, new):
        return text
    return landed


def _checked_values(verified: object) -> list[VerifiedValue]:
    """Each value the turn's solve checked: its answer and each part's."""
    answers = [verified, *getattr(verified, "question_parts", ())]
    bodies = [
        getattr(answer, "display_answer", None) or getattr(answer, "canonical_answer", None)
        for answer in answers
    ]
    return [read for body in bodies if body and (read := read_verified_value(body)) is not None]


def _contradicts(body: str, checked: list[VerifiedValue]) -> bool:
    """A card the checks may not stand beside: one with a value every checked value it can
    be compared with says otherwise (35 m/s beside a checked 350 m/s), or one whose values
    cannot be read to compare. A number with no unit is held to every checked number, as
    ``stated_verdict`` holds one: "T = 0.005" beside a checked 0.004 s (review of #3116)."""
    numbers = _card_values(answer_header_and_value(body)[1])
    if not numbers:
        return True
    targets = [number for value in checked for number in value.numbers]
    for number in numbers:
        # A number with no unit is read in each checked number's unit.
        grades = [
            match_values([number if number.unit else replace(number, unit=target.unit)], (target,))
            for target in targets
        ]
        kind = [grade for grade in grades if grade != "incomparable"]
        if kind and all(grade == "different" for grade in kind):
            return True
    return False


def _card_values(value: str) -> list[Number]:
    """The numbers a card's value holds: its maths whole, or each piece of maths beside a
    label or a note ("Time in the air: $5.08 s$, Horizontal distance: $207.22 m$"). A list
    of maths ("N = 468.60, \\quad m = 47.77") is each of its values, never the last alone."""
    pieces = re.findall(r"\$([^$]+)\$", value) if "$" in value else re.split(r",\s*\\quad", value)
    reads = [read_verified_value(piece) for piece in pieces]
    return [number for read in reads if read is not None for number in read.numbers]


def _leaves_a_value(text: str, bodies: set[str]) -> bool:
    """A card of ``bodies`` with a line of maths, not a heading, right under it."""
    for fence in iter_fences(text):
        if text[fence.body_start : fence.body_end] not in bodies:
            continue
        under = text[fence.end :].lstrip("\n").partition("\n")[0].strip()
        if "$" in under and not under.startswith(("**", "#", "---")):
            return True
    return False


# Words outside a card's maths, each value's label or note at most this many.
_NOTE_WORDS = 6


def _a_sentence(body: str) -> bool:
    """A card body whose words outside its maths are more than a label or note per value."""
    value = answer_header_and_value(body)[1]
    spans = value.count("$") // 2
    words = len(re.sub(r"\$[^$]*\$", " ", value).split()) if spans else 0
    return spans > 0 and words > _NOTE_WORDS * spans


def _card_bodies(text: str) -> set[str]:
    return {
        text[fence.body_start : fence.body_end]
        for fence in iter_fences(text)
        if fence.lang in ANSWER_FENCE_LANGS
    }


# The scenes a solver samples: drawn from what may be a misread problem, they are no
# picture of the photo's.
_SOLVER_SCENES = ("simulation", "chem_scene")


def _unchecked(body: str) -> str:
    headers, value = answer_header_and_value(body)
    kept = [UNCHECKED_ANSWER_MARKER if line == VERIFIED_ANSWER_MARKER else line for line in headers]
    return "```answer\n" + "\n".join([*kept, value]).strip() + "\n```\n"


def uncheck_cards(text: str) -> str:
    """A photo read uncertainly keeps its solve and its answer, never the server's check:
    each card shows "not checked" and a solver's scene goes. At Mathpix confidence 0.31 a
    misread "2x + 3 = 1" was solved and shown checked (audit SCAN-02, 2026-11-13). Nothing
    says what was read: the owner removed the read-back (#2263); only the check goes."""
    if VERIFIED_ANSWER_MARKER in text:
        ended_open = not text.endswith("\n")
        for lang in ANSWER_FENCE_LANGS:
            # The scan consumes the closer's newline, so the replacement restores it.
            text = map_closed_fences(text, lang, _unchecked)
        text = text.rstrip("\n") if ended_open else text
    for lang in _SOLVER_SCENES:
        text = map_closed_fences(text, lang, lambda _body: "")
    return text


def tidy_and_drop_unverified_notes(state: FinalizeState) -> str:
    """Every reply, checked or not, loses a couldn't-verify note and is tidied (maths'
    step: straight apostrophes, one blank line at most, stripped ends): the check mark is
    the only signal. A declined solve of another subject drops that subject's own note
    too (chemistry's; physics states its note in the prompt)."""
    text = subject_adapter("math").fence.drop_unverified_note(state.text)
    ctx = state.ctx
    declined = adapter_named(ctx.unverified_subject)
    if ctx.solver_unverified is True and declined is not None and declined.name != "math":
        text = declined.fence.drop_unverified_note(text)
    return text


def drop_worked_leads(state: FinalizeState) -> str:
    """The reply without a result stated above its working (``worked_lead``): a worksheet's
    question by question, for what stands above one's working is another's answer ("NaCl3
    does not exist" over "2. Solve 3x - 1 = 11", 2026-12-25)."""
    ctx = getattr(state, "ctx", None)
    if getattr(ctx, "grading", False):
        return state.text
    comma = reply_writes_decimal_comma(ctx, state.text)

    def dropped(text: str, question: str) -> str:
        return drop_guessed_lead(
            text,
            laid_out=getattr(ctx, "worked", None) is not None,
            decimal_comma=comma,
            question=question,
            photo=sent_a_picture(ctx),
        )

    if ctx is not None and worksheet_parts(state):

        def below_heading(body: str, part: TurnPart, _block: VerifiedSolveBlock | None) -> str:
            # "### 1. Momentum at 4 m/s" ends on a value and is still the question's heading.
            heading, line_end, rest = body.partition("\n")
            return f"{heading}{line_end}{dropped(rest, part.text)}"

        mapped = map_question_sections(state, below_heading)
        return state.text if mapped is None else mapped
    return dropped(state.text, getattr(ctx, "user_message_content", None) or "")


async def check_working(state: FinalizeState) -> str:
    """Working the model wrote with no verified result behind it, checked line by line and
    card by card (``working_pass``). The check reads every line's arithmetic and units, so it
    runs in the SymPy pool, off the event loop; with no slot free right now it runs here,
    rather than hold the reply's finish behind another user's solve."""
    ctx = state.ctx
    text = state.text
    if state.server_text or answered_by_solver(ctx.verified_subject) or state.was_cancelled:
        return text
    school = school_question(ctx)
    worked = is_worked_solution(text, school=school)
    question = ctx.user_message_content or ""
    job: Callable[[str, str], str]
    if ctx.solver_unverified is True or worked or boxes_its_answer(text):
        job = functools.partial(
            checked_working,
            school=school,
            laid_out=getattr(ctx, "worked", None) is not None,
            # A block the server laid out, not only one asked for: a reply in plain
            # Markdown may write its working under Answer.
            answers_only=bool(getattr(ctx, "worked_layouts", ())),
            decimal_comma=reply_writes_decimal_comma(ctx, text),
            by_question=bool(worksheet_parts(state)),
        )
    elif school:
        # A school reply with no working of its own (an explanation, "I don't get why it
        # works"): its sums, in maths or in its sentences, are still held to their values.
        job = checked_sums
    else:
        return text
    if sympy_executor.get_sympy_executor().can_start_now() is False:
        return job(text, question)
    try:
        return await sympy_executor.run_sympy(
            job, text, question, timeout=state.settings.stem_solve_timeout_seconds
        )
    except (TimeoutError, BrokenProcessPool, OSError):
        # A busy pool (``WorkerBusyError`` is a ``TimeoutError``), a job past its deadline or
        # a worker that died: the reply still gets its check, here.
        logger.warning("working check ran inline: the SymPy pool could not run it")
        return job(text, question)


def school_question(ctx: object) -> bool:
    """The turn's reading calls its message a school question: maths, physics or chemistry,
    as the read decided it, else as the pool read its subject."""
    from app.core.aio import settled_result
    from app.modules.chat.decision.decider_read import READ_SUBJECTS
    from app.modules.turn_reading.turn import current_turn_reading

    read = getattr(ctx, "live_read", None)
    decision = settled_result(read) if read is not None and read.done() else None
    subject = getattr(decision, "subject", None)
    if subject is not None:
        return subject in READ_SUBJECTS
    reading = current_turn_reading()
    return reading is not None and reading.subject is not None


def reply_writes_decimal_comma(ctx: object, reply: str = "") -> bool:
    """Whether the turn's reply writes a decimal comma ("3,7 m/s"): its language's, or its
    working's own (``written_numbers.reply_writes_decimal_comma``)."""
    user = getattr(ctx, "user", None)
    locale = user.locale if user is not None else None
    question = getattr(ctx, "user_message_content", None) or ""
    return writes_comma(question, locale if isinstance(locale, str) else None, reply)


def strip_text_plots(state: FinalizeState) -> str:
    """What each subject's prompt forbids and the phone shows as broken rows of symbols:
    maths' graph drawn in text characters on a graph turn, physics' picture drawn in
    characters. Every subject is asked, by name order, through its fence (``tidy``)."""
    ctx = state.ctx
    text = state.text
    for adapter in sorted(SUBJECTS, key=lambda adapter: adapter.name):
        text = adapter.fence.tidy(text, ctx.user_message_content or "", ctx.verified_subject)
    return text


def strip_solve_markers(state: FinalizeState) -> str:
    """Prompt scaffolding must never survive into the reply. The model is told
    not to mention a system block, but instruction is not enforcement — this is
    the enforcement."""
    return strip_verified_solve_markers(state.text)


async def enrich_chemistry_fences(state: FinalizeState) -> str:
    chemistry = subject_adapter("chemistry").fence
    if not chemistry.draws(state.text, state.settings):
        # Chemistry off: nothing checks a structure's name, so none the model wrote ships.
        return without_structure_captions(state.text)
    # A molecule keeps the name it is labelled with only when the app's data gives that name
    # this structure; the look-up may wait on PubChem, so it runs before the pool's drawing.
    named = await chemistry.named(state.text, state.settings)
    return await sympy_executor.run_sympy(
        chemistry.draw,
        state.text,
        state.settings,
        named,
        timeout=state.settings.stem_solve_timeout_seconds,
    )


# The chemistry pass's name: a text it never ran on keeps no structure name (``fallen_back``).
CHEMISTRY_ENRICH = "chemistry_enrich"


def uncaptioned(state: FinalizeState) -> str:
    """What the chemistry pass hands on when it fails: no name it could not check."""
    return without_structure_captions(state.text)


def fallen_back(state: FinalizeState, text: str, missed: set[str]) -> str:
    """A fallback text, past the safety passes: an unsure photo's cards unchecked, and no
    structure name the chemistry pass (in ``missed``, the passes it has not been through)
    did not check."""
    if state.ctx.photo_uncertain is True:
        # A text committed before the cards were unchecked keeps no check either.
        text = uncheck_cards(text)
    return without_structure_captions(text) if CHEMISTRY_ENRICH in missed else text
