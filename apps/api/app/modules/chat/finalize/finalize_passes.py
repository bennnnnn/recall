"""Finalizing a reply: an ordered list of passes over the finished text.

``FINALIZE_PASSES`` is the order. Each pass takes the reply so far and returns it changed.
What an exception in it does follows its kind, unless its own ``on_error`` says otherwise:

- A text pass (``kind=TEXT``) goes on: the failure is logged under the pass's
  name (a timeout as a warning, any other failure captured), the turn's trace
  lists it (``passes_failed``), and the next pass gets the failed pass's input.
  One broken text pass costs its own change, never the passes after it (ST-06).
- An effect pass (``kind=EFFECT``) falls back (``FALL_BACK``): the passes stop
  and the reply is the last committed text, the text as of the last side effect
  (a linked photo, source chips), or the raw reply made safe when nothing was
  committed (ES-03). Either way the safety passes that text has not been through
  then run on it, each failing closed (``FinalizePass.closed``).
- ``OnError(log_as=step)``: goes on like a text pass, logged as ``step``.
- ``OnError(log_as=step, rewrite=fn)``: logged the same way; the next pass gets what ``fn``
  makes of that input.

A safety pass that goes on after failing hands on its closed strip of its input, never the
input itself.

Then the to-do pass (``finalize_todos``) runs on whatever text the passes leave: chat reads
to-dos and never writes them, so a question about them is answered from the saved rows and
a change asked for becomes the line and button that open To-do.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from app.core.config import Settings
from app.core.loop_budget import (
    LoopBudget,
    LoopBudgetExceeded,
    bounded,
    budget_for,
    run_bounded,
)
from app.core.timezone import local_today
from app.gateways.control_chars import without_control_chars
from app.modules.chat.chart_turn import attach_chart
from app.modules.chat.claim_check import cut_unsupported_claims
from app.modules.chat.control_tokens import drop_control_tokens, strip_control_tokens
from app.modules.chat.drawing_turn import attach_drawing
from app.modules.chat.emoji_placement import place_reply_emoji
from app.modules.chat.evaluated_end import end_on_values
from app.modules.chat.figure_turn import attach_figure
from app.modules.chat.finalize.finalize_contracts import (
    CARD_PASSES,
    EFFECT,
    EVERY_OTHER,
    FALL_BACK,
    FENCE_READERS,
    SERVER_MEDIA,
    STOPPED_REPLY_PASSES,
    TEXT,
    OnError,
    PassKind,
    fences_pass,
)
from app.modules.chat.finalize.finalize_money import attach_money_card
from app.modules.chat.finalize.finalize_parts import (
    add_settings_card,
    attach_reply_picture,
    divide_request_sections,
    place_pictures_by_part,
)
from app.modules.chat.finalize.finalize_subjects import (
    CHEMISTRY_ENRICH,
    card_left_answers,
    check_math_fences,
    check_working,
    draw_formula_charts,
    drop_check_lines,
    enrich_chemistry_fences,
    fallback_text,
    fallen_back,
    mark_server_cards,
    prepare_model_reply,
    recover_math_fences,
    recover_subject_fences,
    reply_writes_decimal_comma,
    strip_solve_markers,
    strip_text_plots,
    subject_fences,
    tidy_and_drop_unverified_notes,
    uncaptioned,
)
from app.modules.chat.finalize.finalize_text import (
    add_search_sources,
    attach_answer_photo,
    close_open_fences,
    fix_clock,
    normalize_prose,
    present_markdown,
    record_instant_usage,
    restore_case,
    sanitize_fences,
    settle_clarify,
    strip_recipient_placeholders,
)
from app.modules.chat.finalize.finalize_todos import apply_todo_pass
from app.modules.chat.finalize.missing_answers import answer_missing_questions, name_open_questions
from app.modules.chat.finalize.request_sections import check_question_sections
from app.modules.chat.formal_turn import attach_formal
from app.modules.chat.generic_closer import strip_generic_closer
from app.modules.chat.json_output import check_requested_json
from app.modules.chat.lesson.lesson_again import keep_to_lesson_again_pass
from app.modules.chat.lesson.lesson_shape import hold_lesson_shape
from app.modules.chat.loose_drafts import loose_draft_pass
from app.modules.chat.meta_notes import unwrap_meta_notes
from app.modules.chat.name_use import spare_name_pass
from app.modules.chat.option_letters import plain_options_pass
from app.modules.chat.owed_picture import settle_owed_picture
from app.modules.chat.pick_quote import quote_the_pick_pass
from app.modules.chat.practice_asked import hold_new_practice
from app.modules.chat.practice_offer import offer_practice
from app.modules.chat.practice_question import practice_question
from app.modules.chat.praise_opener import strip_praise_opener
from app.modules.chat.prompt.prompt_leaks import drop_prompt_leaks_pass, drop_prompt_lines
from app.modules.chat.quiz_check import hold_quiz_cards
from app.modules.chat.repeated_fences import drop_repeated_pictures
from app.modules.chat.reply_labels import one_answer_label
from app.modules.chat.reply_links import link_reply_names, place_marks_only
from app.modules.chat.reply_meta import without_turn_meta
from app.modules.chat.rounded_end import round_working_ends
from app.modules.chat.self_attribution import drop_self_attribution
from app.modules.chat.stray_script import cut_stray_scripts
from app.modules.chat.transport.stream_status import StreamStatusFn
from app.modules.chat.turn_deps import ChatTurnDeps
from app.modules.chat.turn_outcome import TurnOutcome
from app.modules.chat.turn_prep import StreamContext
from app.modules.chat.turn_trace import note_pass, note_pass_failed
from app.modules.chat.untrusted_media import drop_media_lines, neutralize_untrusted_media
from app.modules.chat.worked.card_numbers import format_card_numbers
from app.modules.chat.worked.money_sentence_card import money_sentence_cards
from app.modules.chat.worked.run_left_side import give_runs_their_left_side
from app.modules.chat.worked.worked_again import drop_working_again_pass
from app.modules.chat.worked.worked_language import localize_working_pass
from app.modules.chat.worked.worked_lead import drop_guessed_lead, sent_a_picture
from app.modules.chat.worked.working_comparisons import check_result_comparison
from app.services.subjects.registry import FENCE_FALLBACK, SUBJECTS

logger = logging.getLogger(__name__)


@dataclass
class FinalizeState:
    """One reply on its way through the passes."""

    deps: ChatTurnDeps
    settings: Settings
    ctx: StreamContext
    raw: str
    text: str
    usage: dict[str, int]
    outcome: TurnOutcome | None
    was_cancelled: bool
    should_cancel: Callable[[], bool] | None
    # The text as of the last side effect (a linked photo, source chips). A failed
    # pass falls back to it, never to the raw reply (ES-03).
    committed: str | None = None
    # The user stopped the reply: it saves as they saw it (STOPPED_REPLY_PASSES).
    user_stopped: bool = False
    # Tells the client what a slow pass is doing while the reply waits on it.
    on_status: StreamStatusFn | None = None
    # Safety passes that raised: whatever commits after them, a fallback runs them again.
    failed_safety: set[str] = field(default_factory=set)
    # Indexes into ``ctx.search_sources`` of the pages the reply relied on, as the claim
    # check read them: only those are chips. None: not read, and every page is one.
    sources_used: list[int] | None = None
    # A worksheet's questions the reply leaves open, as shown ("7."): its last line names them.
    open_questions: tuple[str, ...] = ()
    # When the first wait on a task started beside the reply began (``wait_beside``).
    beside_waits_from: float | None = None
    # What the passes may hold the event loop for, each step and together (``_run_pass``).
    loop_budget: LoopBudget = field(default_factory=lambda: _budget(Settings.model_construct()))

    async def wait_beside(self, task: asyncio.Future[Any], seconds: float) -> None:
        """Wait for a task started beside the reply (the figure, the data chart, the formal
        answer) at most ``seconds`` from when the first such wait began: the waits share one
        deadline, so a turn with all three waits 2 s, not 2 + 2 + 2 (audit, 2026-11-25).
        Each task has run since the turn began; a wait never cuts its own allowance short."""
        now = time.monotonic()
        if self.beside_waits_from is None:
            self.beside_waits_from = now
        left = max(0.0, self.beside_waits_from + seconds - now)
        # Waited on, never awaited: a task that failed or was stopped is no result.
        await asyncio.wait([task], timeout=left)

    @property
    def cut_off(self) -> bool:
        """The reply ended before its end: stopped, or cut by its provider at the length limit
        or a filter. That cut is no cancel (``StreamAccum.mark_truncated``): it shows only in
        ``completion``, which the phone reads to say the reply was cut off."""
        return self.was_cancelled or (
            self.outcome is not None and self.outcome.completion is not None
        )

    @property
    def server_text(self) -> bool:
        """An instant reply is wholly server text: every card in it is the server's."""
        return self.ctx.instant_reply is not None


@dataclass(frozen=True)
class FinalizePass:
    """One pass: ``run`` returns the reply after it; ``name`` labels its timing."""

    name: str
    run: Callable[[FinalizeState], str | Awaitable[str]]
    # None: what its kind does (``failure``).
    on_error: OnError | None = None
    # Set on a safety pass, one that removes what no saved reply may keep (a forged
    # check, a URL that loads by itself, the prompt's own words). A fallback text runs
    # it too, and when it fails there this strip stands in, never the text it cleans.
    closed: Callable[[str], str] | None = None
    # Declared by every pass in FINALIZE_PASSES; test_finalize_passes holds the order to them.
    kind: PassKind | None = None
    after: frozenset[str] = frozenset()
    before: frozenset[str] = frozenset()

    def __post_init__(self) -> None:
        if self.kind not in (None, TEXT, EFFECT):
            raise ValueError(f"pass {self.name!r}: kind is TEXT or EFFECT, not {self.kind!r}")

    @property
    def failure(self) -> OnError:
        """What an exception in it does: its own ``on_error``; else a text pass goes on,
        logged under its name, and any other falls back."""
        if self.on_error is not None:
            return self.on_error
        return OnError(log_as=self.name) if self.kind == TEXT else FALL_BACK


# A failed subject pass recovers its subject's fences (no model answer card
# survives it) and logs under the name the one subject step had.
_SUBJECT_FENCES_STEP = "validate_math_fences"

_AFTER_CLOSER = frozenset({"close_fences"})
# The most the passes run back to back before the loop gets a turn (``run_finalize_passes``),
# and the turn: a timer, not ``sleep(0)``, whose call comes back ahead of the timers already
# due and so ran the next pass before them.
_HOLD_SLICE_SECONDS = 0.01
_TURN_SECONDS = 0.0005

FINALIZE_PASSES: tuple[FinalizePass, ...] = (
    # First: no other pass reads a leaked end-of-turn token as the reply's text.
    FinalizePass(
        "control_tokens",
        lambda s: strip_control_tokens(s.text, s.ctx.user_message_content or ""),
        closed=drop_control_tokens,
        kind=TEXT,
        before=EVERY_OTHER,
    ),
    # No control character but a newline is saved: "\x0crac" is "\frac" (``control_chars``).
    FinalizePass(
        "control_chars",
        lambda s: without_control_chars(s.text),
        closed=without_control_chars,
        kind=TEXT,
    ),
    # Model text before any server card is added to it.
    FinalizePass(
        "prepare_model_reply",
        prepare_model_reply,
        closed=drop_check_lines,
        kind=TEXT,
        before=CARD_PASSES | {"server_answer_cards", "settings_card", "money_card"},
    ),
    # Working the model wrote again outside its laid-out ```worked block, while the block
    # reads exactly as it was laid out: before a recap's own "**Answer:**" can take the
    # place of the block's Answer heading (review of #2602), and before its answer is a card.
    FinalizePass(
        "worked_again",
        drop_working_again_pass,
        kind=TEXT,
        after=frozenset({"prepare_model_reply"}),
        before=frozenset({"answer_labels", "working_check"}),
    ),
    # No paragraph bold end to end; a prose request's piece in its card.
    FinalizePass(
        "loose_draft",
        loose_draft_pass,
        kind=TEXT,
        after=frozenset({"prepare_model_reply"}),
    ),
    # Before a subject lands its card under the reply's Answer heading.
    FinalizePass(
        "answer_labels",
        lambda s: one_answer_label(s.text),
        kind=TEXT,
        before=CARD_PASSES,
    ),
    # A changed reply commits; before the server's own pictures and chips are added.
    FinalizePass(
        "untrusted_media",
        neutralize_untrusted_media,
        closed=drop_media_lines,
        kind=EFFECT,
        before=SERVER_MEDIA,
    ),
    # After untrusted_media, whose image-made links are no source claims.
    FinalizePass(
        "reply_links",
        link_reply_names,
        closed=place_marks_only,
        kind=TEXT,
        after=frozenset({"untrusted_media"}),
    ),
    FinalizePass("generic_closer", strip_generic_closer, kind=TEXT),
    FinalizePass("praise_opener", strip_praise_opener, kind=TEXT),
    FinalizePass("meta_notes", lambda s: unwrap_meta_notes(s.text), kind=TEXT),
    FinalizePass("prompt_leaks", drop_prompt_leaks_pass, closed=drop_prompt_lines, kind=TEXT),
    # The model's picture written twice (a pie chart, stray tokens between the copies).
    FinalizePass("repeated_fences", drop_repeated_pictures, kind=TEXT),
    FinalizePass("self_attribution", lambda s: drop_self_attribution(s.text), kind=TEXT),
    FinalizePass(
        "turn_meta",
        lambda s: without_turn_meta(
            s.text, s.ctx.user_message_content or "", local_today(s.ctx.user_timezone)
        ),
        kind=TEXT,
    ),
    FinalizePass("lesson_again", keep_to_lesson_again_pass, kind=TEXT),
    FinalizePass("quoted_pick", quote_the_pick_pass, kind=TEXT),
    # Before the emoji pass, which took 🅰️'s variation mark and the space after it.
    FinalizePass("option_letters", plain_options_pass, kind=TEXT),
    FinalizePass("name_use", spare_name_pass, kind=TEXT),
    FinalizePass("emoji_use", place_reply_emoji, kind=TEXT),
    # A linked photo commits the text, so a later failure keeps its marker.
    FinalizePass("answer_photo", attach_answer_photo, kind=EFFECT),
    # After the answer photo's pass, which sets the list the picture joins.
    FinalizePass(
        "reply_picture",
        attach_reply_picture,
        kind=EFFECT,
        after=frozenset({"answer_photo"}),
    ),
    # A worksheet's sections, each held to its own question's result before the subjects'
    # passes, which leave them so.
    FinalizePass(
        "question_sections",
        check_question_sections,
        OnError(log_as="question_sections"),
        kind=TEXT,
        after=frozenset({"prepare_model_reply", "answer_labels", "untrusted_media"}),
    ),
    # One per subject whose fence check runs in the turn, by name; at most one owns a reply,
    # so their order changes no reply.
    *(
        FinalizePass(
            fences_pass(adapter.name),
            subject_fences(adapter.name),
            OnError(log_as=_SUBJECT_FENCES_STEP, rewrite=recover_subject_fences(adapter.name)),
            kind=TEXT,
        )
        for adapter in sorted(SUBJECTS, key=lambda adapter: adapter.name)
        if adapter.name != FENCE_FALLBACK
    ),
    FinalizePass(
        fences_pass(FENCE_FALLBACK),
        check_math_fences,
        OnError(log_as=_SUBJECT_FENCES_STEP, rewrite=recover_math_fences),
        kind=EFFECT,  # the status callback: "checking", then "finishing"
    ),
    # After the maths pass: it strips a ```graph that no solver wrote.
    FinalizePass(
        "formula_charts",
        draw_formula_charts,
        kind=TEXT,
        after=frozenset({fences_pass(FENCE_FALLBACK)}),
    ),
    # The pictures beside the reply (each commits; a failure keeps the text), after the passes
    # that strip a picture no solver wrote: the reply's own maths picture, else the read's; a chart.
    *(
        FinalizePass(name, attach, OnError(log_as=name), kind=EFFECT, after=after)
        for name, attach, after in (
            ("drawing", attach_drawing, frozenset({"math_fences", "formula_charts"})),
            ("figure", attach_figure, frozenset({"drawing"})),
            ("data_chart", attach_chart, frozenset({"figure"})),
        )
    ),
    # After every subject's cards: a checked turn's Answer its subject left uncarded. Before
    # an uncertain photo's cards lose their check, which marks the one the subject placed.
    FinalizePass("left_answers", card_left_answers, kind=TEXT),
    FinalizePass("server_answer_cards", mark_server_cards, kind=TEXT),
    FinalizePass("unverified_notes", tidy_and_drop_unverified_notes, kind=TEXT),
    # A section of working that opens on a bare "=" gets the left side it continues, before
    # the check reads its chains: "= (3^2 + 3) - (1^2 + 1)" under **Substitution** (owner,
    # 2026-12-14).
    FinalizePass("working_left_side", lambda s: give_runs_their_left_side(s.text), kind=TEXT),
    FinalizePass("working_check", check_working, kind=TEXT),
    # Once the working's own Answer has become its card: a lead above the working that
    # guesses or repeats that card goes (a model's "**x = 3**" over its steps). The
    # working's last line, worked to its value, stays above the card, as a textbook's does.
    FinalizePass(
        "worked_lead",
        lambda s: (
            s.text
            if getattr(getattr(s, "ctx", None), "grading", False)
            else drop_guessed_lead(
                s.text,
                laid_out=getattr(getattr(s, "ctx", None), "worked", None) is not None,
                decimal_comma=reply_writes_decimal_comma(getattr(s, "ctx", None), s.text),
                question=getattr(getattr(s, "ctx", None), "user_message_content", None) or "",
                photo=sent_a_picture(getattr(s, "ctx", None)),
            )
        ),
        kind=TEXT,
        after=frozenset({"working_check"}),
    ),
    # Once every answer of the reply's own is a card (working_check lands them): each card
    # is held to the server's value for its part, card to card, and a question whose
    # values cannot all hold opens with a line saying so, above the working.
    FinalizePass(
        "formal_answer",
        attach_formal,
        OnError(log_as="formal_answer"),
        kind=EFFECT,
        after=frozenset({"working_check", "worked_lead", "data_chart"}),
    ),
    # Before the source chips: it reads the reply's prose, and a failure keeps it whole.
    FinalizePass(
        "claim_check",
        cut_unsupported_claims,
        OnError(log_as="claim_check"),
        kind=EFFECT,  # a model call that adds to the turn's usage, and a status
        before=frozenset({"search_sources"}),
    ),
    FinalizePass("text_plots", strip_text_plots, kind=TEXT),
    FinalizePass("solve_markers", strip_solve_markers, kind=TEXT),
    FinalizePass(
        CHEMISTRY_ENRICH,
        enrich_chemistry_fences,
        OnError(log_as="enrich_chemistry_fences", rewrite=uncaptioned),
        kind=TEXT,
    ),
    # Every picture attached and every card landed: a part's own picture goes after its card.
    FinalizePass(
        "pictures_by_part",
        place_pictures_by_part,
        kind=TEXT,
        after=frozenset({"formal_answer", "worked_lead", "data_chart", CHEMISTRY_ENRICH}),
    ),
    FinalizePass("settings_card", add_settings_card, kind=EFFECT),
    FinalizePass("money_card", attach_money_card, kind=EFFECT),
    FinalizePass("request_sections", divide_request_sections, kind=TEXT),
    FinalizePass("search_sources", add_search_sources, kind=EFFECT),
    FinalizePass("instant_usage", record_instant_usage, kind=EFFECT),
    # Layout, after the passes that read the model's fences as it wrote them.
    FinalizePass("close_fences", close_open_fences, kind=TEXT, after=FENCE_READERS),
    # Every card written, whoever wrote it, closed or left open by the model: its numbers
    # by the one rule (rounding_rule), save a chemistry card, the solver's or the model's,
    # and a gas law's, which keep their data's figures. After the closer, so an open card is
    # one too.
    FinalizePass(
        "card_numbers",
        format_card_numbers,
        kind=TEXT,
        after=frozenset({"formal_answer", "server_answer_cards", "working_check", "close_fences"}),
    ),
    # Once the cards' numbers are final: the working's last line above a card that rounds it
    # ends on that rounding, "t = 4.82488 s ≈ 4.82 s" (owner, 2026-11-23).
    # Once the cards' numbers are final: a working that stops on a sum it never works out
    # gets the row that reaches the card's value ("v_a = \\sqrt{784}", then "v_a = 28 m/s").
    FinalizePass("evaluated_end", end_on_values, kind=TEXT, after=frozenset({"card_numbers"})),
    FinalizePass("rounded_end", round_working_ends, kind=TEXT, after=frozenset({"evaluated_end"})),
    FinalizePass(
        "result_comparison", check_result_comparison, kind=TEXT, after=frozenset({"rounded_end"})
    ),
    # Once every picture pass is done and every fence closed (a molecule's enrichment too):
    # what was asked and not drawn is said in one line, never stood in for (``owed_picture``).
    FinalizePass(
        "owed_picture",
        settle_owed_picture,
        OnError(log_as="owed_picture"),
        kind=EFFECT,
        after=frozenset({"close_fences", "formal_answer", CHEMISTRY_ENRICH}),
    ),
    # After the closer, so a card the model left open is whole: a clarify card is read; a
    # practice card the chat's cards already showed goes, or a model call writes a fresh one;
    # a model call when the reply left out a lesson's title and card.
    FinalizePass("clarify_card", settle_clarify, kind=EFFECT, after=_AFTER_CLOSER),
    *(
        FinalizePass(name, hold, OnError(log_as=name), kind=EFFECT, after=_AFTER_CLOSER)
        for name, hold in (("new_practice", hold_new_practice), ("lesson_shape", hold_lesson_shape))
    ),
    FinalizePass("requested_json", check_requested_json, kind=TEXT),
    FinalizePass("recipient_placeholders", strip_recipient_placeholders, kind=TEXT),
    # Chinese (or Burmese) letters the turn has no use for, out of the prose: before the
    # prose pass, which tidies what is left (owner, 2026-12-14).
    FinalizePass("stray_scripts", cut_stray_scripts, kind=TEXT),
    # After all fence enrichment, so it never interferes with fence parsing.
    FinalizePass(
        "prose",
        normalize_prose,
        kind=TEXT,
        after=FENCE_READERS | SERVER_MEDIA | {"close_fences", "settings_card", "money_card"},
    ),
    FinalizePass("chart_and_mermaid", sanitize_fences, kind=TEXT),
    # Every card written (the reply's, a fresh practice's, a lesson's), each repaired: right
    # or gone, its options in no fixed place, numbered on from the chat's (``quiz_hold``).
    FinalizePass(
        "quiz_cards",
        hold_quiz_cards,
        OnError(log_as="quiz_cards"),
        kind=EFFECT,
        after=frozenset({"new_practice", "lesson_shape", "chart_and_mermaid"}),
    ),
    # A practice turn's cards, held, are plain questions to answer in the chat.
    FinalizePass(
        "practice_question", practice_question, kind=TEXT, after=frozenset({"quiz_cards"})
    ),
    FinalizePass("proper_case", restore_case, kind=TEXT),
    FinalizePass("presentation", present_markdown, kind=TEXT),
    FinalizePass("clock", fix_clock, kind=TEXT),
    # After every picture: a worked school answer ends on its offer, in the reply's language.
    # A worksheet left open offers to go on with it, and nothing else: "yes" means one thing.
    FinalizePass("open_questions", name_open_questions, kind=TEXT),
    FinalizePass("practice_offer", offer_practice, kind=TEXT, after=frozenset({"open_questions"})),
    # After the offer, which reads the card: a sentence about money in a card is its bold
    # line, drawn as maths its "$" read as delimiters (``worked.money_sentence_card``).
    FinalizePass("money_sentence_card", lambda s: money_sentence_cards(s.text), kind=TEXT),
    # Last: every pass above reads the worked layout's words in English.
    FinalizePass("worked_language", localize_working_pass, kind=TEXT),
)


async def _run_pass(finalize_pass: FinalizePass, state: FinalizeState) -> str:
    on_error = finalize_pass.failure
    started = time.perf_counter()
    budget = state.loop_budget
    try:
        # Each step on the loop is held to the budget: a pattern that grows with the square of
        # a hostile text is stopped there and fails as the pass's kind does (``loop_budget``).
        text = run_bounded(finalize_pass.run, state, budget=budget)
        done = text if isinstance(text, str) else await bounded(text, budget=budget)
        note_pass(finalize_pass.name, state.text, done)
        return done
    except Exception as exc:
        note_pass_failed(finalize_pass.name)
        if finalize_pass.closed is not None:
            state.failed_safety.add(finalize_pass.name)
        if on_error.log_as is None:
            raise
        # A safety pass fails closed: its strip goes on, never the text it cleans.
        kept = "stripping closed" if finalize_pass.closed else "keeping the text before it"
        if isinstance(exc, TimeoutError):
            logger.warning("%s timed out; %s", on_error.log_as, kept)
        else:
            logger.exception("%s failed; %s", on_error.log_as, kept)
        # The safety net runs unbounded: past the budget a strip would save no text at all.
        if finalize_pass.closed is not None:
            return finalize_pass.closed(state.text)
        return on_error.rewrite(state) if on_error.rewrite is not None else state.text
    finally:
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.debug("finalize pass %s took %.1f ms", finalize_pass.name, elapsed_ms)


async def run_finalize_passes(state: FinalizeState) -> bool:
    """Every pass in order (a stopped reply's own list). False when one failed and
    the text fell back. The tasks a pass starts are held to the reply's budget too."""
    with budget_for(state.loop_budget):
        return await _run_passes(state)


async def _run_passes(state: FinalizeState) -> bool:
    # How many passes the committed text has been through: its fallback runs the
    # safety passes from there on, and any that failed before.
    passed = 0
    held_since = time.perf_counter()
    try:
        for index, finalize_pass in enumerate(FINALIZE_PASSES):
            if state.user_stopped and finalize_pass.name not in STOPPED_REPLY_PASSES:
                continue
            committed = state.committed
            try:
                state.text = await _run_pass(finalize_pass, state)
            finally:
                if state.committed is not committed:
                    passed = index + 1
            # Text passes run back to back without awaiting: past a slice, the loop gets a
            # turn between two of them, so it is held for one pass at a time, not all of them.
            if time.perf_counter() - held_since > _HOLD_SLICE_SECONDS:
                await asyncio.sleep(_TURN_SECONDS)
                held_since = time.perf_counter()
    except Exception:
        logger.exception("Post-stream enrichment failed; persisting the last committed text")
        if state.committed is None:
            state.committed = fallback_text(state.raw, server_text=state.server_text)
            state.ctx.answer_photo_ids = []
        unclean = tuple(
            finalize_pass
            for index, finalize_pass in enumerate(FINALIZE_PASSES)
            if index >= passed or finalize_pass.name in state.failed_safety
        )
        state.committed = await _made_safe(state, state.committed, unclean)
        state.committed = fallen_back(state, state.committed, {item.name for item in unclean})
        state.text = state.committed
        return False
    return True


async def _made_safe(state: FinalizeState, text: str, passes: tuple[FinalizePass, ...]) -> str:
    """``text`` through each safety pass in ``passes``; one that fails there gives way
    to its closed strip, and a strip that fails too leaves nothing."""
    for finalize_pass in passes:
        if finalize_pass.closed is None:
            continue
        state.text = text
        budget = state.loop_budget
        try:
            cleaned = run_bounded(finalize_pass.run, state, budget=budget)
            text = cleaned if isinstance(cleaned, str) else await bounded(cleaned, budget=budget)
        except Exception:
            logger.exception("%s failed on the fallback text; stripping closed", finalize_pass.name)
            try:
                text = finalize_pass.closed(text)
            except Exception:
                logger.exception("%s closed strip failed; saving no text", finalize_pass.name)
                return ""
    return text


def _budget(settings: Settings) -> LoopBudget:
    """What a reply's passes may hold the loop for (``finalize_step_seconds``,
    ``finalize_cpu_seconds``)."""
    return LoopBudget(step=settings.finalize_step_seconds, total=settings.finalize_cpu_seconds)


async def _todo_pass(state: FinalizeState) -> str:
    """The to-do pass, its steps on the loop held to the passes' budget; past it the
    finished reply stands."""
    try:
        return await bounded(
            apply_todo_pass(state.deps, state.settings, state.ctx, state.text),
            budget=state.loop_budget,
        )
    except LoopBudgetExceeded:
        logger.warning("to-do pass timed out; keeping the finished reply")
        return state.text


async def _completed(state: FinalizeState) -> str:
    """The reply with the worksheet questions it left out answered; as it is when that fails."""
    try:
        return await bounded(answer_missing_questions(state), budget=state.loop_budget)
    except (Exception, LoopBudgetExceeded):
        logger.exception("worksheet answers failed; keeping the reply as written")
        return state.text


async def enrich_final_content(
    deps: ChatTurnDeps,
    settings: Settings,
    ctx: StreamContext,
    *,
    assistant_text: str,
    usage: dict[str, int],
    outcome: TurnOutcome | None,
    was_cancelled: bool,
    should_cancel: Callable[[], bool] | None,
    user_stopped: bool = False,
    replace_streamed_text: bool = False,
    on_status: StreamStatusFn | None = None,
) -> str:
    """The reply as it persists: the finalize passes, then the to-do pass.

    A reply the user stopped runs only ``STOPPED_REPLY_PASSES`` and no to-do pass:
    ``done`` carries the text the user saw, made safe, never a longer one.
    """
    state = FinalizeState(
        deps=deps,
        settings=settings,
        ctx=ctx,
        raw=assistant_text,
        text=assistant_text,
        usage=usage,
        outcome=outcome,
        was_cancelled=was_cancelled,
        should_cancel=should_cancel,
        user_stopped=user_stopped,
        on_status=on_status,
        loop_budget=_budget(settings),
    )
    # First: a reply short of an answer is not finished, and the passes read it whole.
    state.raw = state.text = await _completed(state)
    await run_finalize_passes(state)
    # Last, on the finished text: a read-back stands in for the whole reply.
    text = state.text if user_stopped else await _todo_pass(state)

    # Withheld or replaced drafts need a full snapshot even when the passes left them alone.
    # A changed reply can be empty: the client must clear what it already drew.
    if outcome is not None and (
        replace_streamed_text or text != assistant_text or (was_cancelled and text)
    ):
        outcome.final_content = text
    return text
