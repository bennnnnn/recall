"""The turn's read, applied before the reply's call: Auto's lane, the thinking, the layout.

The read (``chat.decision.turn_decision``) starts when the turn loads and answers in about a
second. The turn's lane was chosen by word rules then, and the prep ran beside the read; by the
reply's call the read says the subject and how hard the question is. Its answer replaces the rules'
(``model_routing.decided``):

- the thinking level follows the effort, question by question (maths, physics and chemistry think
  only when the read calls them hard);
- Auto's lane follows the subject and the effort through catalog data;
- a maths, physics or chemistry calculation no solver verified gets the ```worked block's contract,
  as one the subject readers recognised does, when the readers missed it; a message the read says
  works nothing out loses the contract the readers gave it for its number ("Translate the algebraic
  expression 7x in different word phrases");
- a message the read calls one procedure done in order, whose words left its layout open, gets the
  ```steps card's layout beside it (``steps_turn``); tips and ways keep the scan layout's bullets;
- a message the read calls an answer to the last reply, or a change to what the conversation is
  about, gets a note beside it saying so (``FOLLOW_NOTES``), whatever its subject: "the language"
  after "Python the language, or the snake?" was asked back on every try without it; and a short
  line the follow-up read ties to an earlier message gets that message, and the part or step it
  names (``follow_up_read``);
- an answer to the practice cards the last reply ended on (the option the read says it gives) is
  graded by the server against each card, with no ```worked layout of its own
  (``quiz_verdict_note``); one answer to several cards that says not which is asked about
  (``QUIZ_WHICH_NOTE``); a question that names an option ("why is 18 wrong?") is answered,
  ungraded, and a reply to the card that answers nothing ("is it 35 or 52?") is talked through,
  never laid out as a calculation; and an answer to a lesson's card or a message the read says goes
  on gets the next lesson's contract (``lesson_next_contract``), unless the server graded its one
  answer wrong: then the same lesson is tried again with a fresh card (``lesson_retry_contract``).
  On such a turn the reply waits for the read. An answer to a question the last reply set as text,
  with maths a solver reads, gets the server's result of it beside the message to grade against
  (``posed_answer``).

Numbers a server path already worked keep their lane and their level (a verified solve, a money
card): the model only presents them. A lesson's step stays quick, a disputed answer keeps its
escalation, a model the user picked keeps its model; a regenerate escalates only when hard, a school
science or claimed by the readers, else runs quick, and with no read those claims alone pace it
(``regenerate_pace``). A turn waits for the read as long as a search would, only when it could move
its lane or a regenerate's pace; with none in time the word rules stand (``note_decision``)."""

from __future__ import annotations

import asyncio
import re
from typing import TYPE_CHECKING, Any

from app.core.aio import settled_result
from app.core.config import Settings
from app.modules.chat.answer_photo_offer import offers_photo_in, without_answer_photo_hints
from app.modules.chat.answered_window import answered_window, last_reply
from app.modules.chat.card_grading import AnsweredCard, answered_cards, asks_which, grading_note
from app.modules.chat.decision.decider_read import (
    NO_ANSWER,
    READ_SUBJECTS,
)
from app.modules.chat.decision.follow_kinds import ANSWERS_IT, TALKED_THROUGH
from app.modules.chat.decision.instant_by_read import set_aside_solve, withhold_hint_results
from app.modules.chat.decision.referent_read import asks_for_a_referent
from app.modules.chat.decision.regenerate_pace import pace_at_stake, pace_the_regenerate
from app.modules.chat.decision.self_answer import answer_a_self_question
from app.modules.chat.decision.turn_decision import TurnDecision, asks_steps, turn_decision_result
from app.modules.chat.decision.turn_lane import fast_by_the_rules, move_the_lane, routed_by
from app.modules.chat.drawing_turn import ask_for_a_drawing
from app.modules.chat.drawn_picture import app_draws, solve_draws
from app.modules.chat.emoji_repeat import drop_on_school_turn
from app.modules.chat.figure_turn import shows_it
from app.modules.chat.follow_up_read import note_the_follow_up
from app.modules.chat.json_output import is_json_request
from app.modules.chat.lesson.lesson_again import lesson_again
from app.modules.chat.lesson.lesson_answers import answer_contract
from app.modules.chat.lesson.lesson_layout import no_lesson_for_a_picture, without_lesson
from app.modules.chat.model_routing.decided import (
    Effort,
    decided_level,
    fast_effort,
    fast_level,
)
from app.modules.chat.model_routing.thinking import resumes_a_cut_off_reply, thinks_through_parts
from app.modules.chat.names_turn import link_the_names
from app.modules.chat.ordinary_prompt import is_ordinary
from app.modules.chat.photo_asked import open_with_the_photo
from app.modules.chat.play_turn import take_the_play_prompt
from app.modules.chat.posed_answer import note_the_posed_key
from app.modules.chat.practice_offer import follow_note, practises
from app.modules.chat.practice_problem import practised_problem_note
from app.modules.chat.practice_shown import work_the_practice
from app.modules.chat.prompt.prompt_format import without_confirmation_hints
from app.modules.chat.prompt.prompt_inject import inject_before_last_user
from app.modules.chat.prompt.prompt_sections import with_problem_pictures
from app.modules.chat.prompt_constants.conversation import (
    SHOW_IT_CARD_NOTE,
    SHOW_IT_DRAW_NOTE,
    SHOW_IT_NOTE,
    SHOWN_IT_NOTE,
    draft_change_note,
)
from app.modules.chat.prompt_constants.lesson_flow import LESSON_ASIDE_NOTE, lesson_next_contract
from app.modules.chat.prompt_constants.list_reference import OPTION_PICK_MARK
from app.modules.chat.prompt_constants.practice import QUIZ_WHICH_NOTE
from app.modules.chat.quiz_cards import PracticeCard, last_reply_cards, option_letter
from app.modules.chat.steps_turn import lay_out_the_steps
from app.modules.chat.their_answer import note_their_answer, note_what_it_points_at
from app.modules.chat.todos_list import load_the_list
from app.modules.chat.turn_prep.reading import plan_of
from app.modules.chat.turn_trace import note_decision, note_prompt_rule
from app.modules.chat.worked.worked_turn import (
    states_a_quantity,
    with_layout_contract,
    without_worked_contract,
    worked_layout,
)
from app.modules.chat.writing_turn import may_be_a_piece, put_the_piece_in_a_card, writes_a_piece
from app.modules.turn_reading.lesson_flow import (
    active_lesson_step,
    lesson_teaches_words,
    outline_awaits_pick,
)
from app.modules.turn_reading.school_question import is_school_exercise
from app.services.stem.picture_copy import DRAWN_PICTURE_NOTE
from app.services.text.draft_fences import draft_langs
from app.services.text.md_fence_scan import line_fences

if TYPE_CHECKING:
    from app.modules.chat.turn_prep.context import StreamContext

# The question an answer answers: the last one the reply asked, read from its end. "To eat"
# after "Here's a random one: **Why do cats purr?** … Take a guess" got restaurants on 2 of
# 3 tries told only that it answered the last reply (2026-11-15).
_QUESTION = re.compile(r"[^\n.!?:]*\?")
_MARKUP = re.compile(r"[*_`]+")
# An emoji or a mark before the question's first word.
_LEAD = re.compile(r"^[^\w\"'(]+")
_QUESTION_TAIL = 800
_QUESTION_CHARS = 200


def _asked_question(reply: str) -> str | None:
    """The last question ``reply`` asked outside its fences (a sources card comes after it)."""
    prose = "\n".join(
        line
        for line, owner in zip(reply.split("\n"), line_fences(reply), strict=False)
        if owner is None
    )
    tail = _MARKUP.sub("", prose.rstrip()[-_QUESTION_TAIL:])
    found = [_LEAD.sub("", m.group(0)).strip() for m in _QUESTION.finditer(tail)]
    found = [q for q in found if len(q.split()) >= 2 and len(q) <= _QUESTION_CHARS]
    return found[-1] if found else None


async def decide_from_the_read(ctx: StreamContext, settings: Settings) -> None:
    """The read's answer, applied to the turn; the word rules' choices when it has none. The
    reply's lane is chosen once it returns, or raises (``StreamContext.lane_chosen``)."""
    try:
        await _decide(ctx, settings)
    finally:
        ctx.lane_chosen.set()


async def _decide(ctx: StreamContext, settings: Settings) -> None:
    # One wait for the read, shared by Auto's lane and a picture's contract.
    deadline = asyncio.get_running_loop().time() + settings.live_read_wait_seconds
    read = await _the_read(ctx, settings)
    # First, before any note or hint is added or taken: the swap needs the rules as built.
    _take_the_ordinary_prompt(ctx, read, spoken=settings.spoken_turn)
    await answer_a_self_question(ctx, settings)
    _settle_the_photo(ctx, read)
    no_lesson_for_a_picture(ctx, read)
    open_with_the_photo(ctx, settings, read)
    await load_the_list(ctx, settings, read)
    await _apply_the_read(ctx, settings, read, deadline)
    if read is not None and read.hint_only:
        # The decision can arrive after a tool has supplied a verified answer.
        if ctx.verified_subject is not None:
            set_aside_solve(ctx, "read.hint_only")
        _without_worked_layout(ctx)
        withhold_hint_results(ctx)
        ctx.prompt_messages = without_lesson(ctx.prompt_messages, ctx.user_message_content or "")
        note_prompt_rule("read.guided_hint")
        return
    note_their_answer(ctx, read)  # the student's own answer beside a calculation laid out
    note_what_it_points_at(ctx)
    # Last, once the worked layout is settled: one procedure done in order gets the ```steps
    # card beside the message, and a calculation laid out never does (``steps_turn``); an
    # answer that recommends named things gets their links asked for there (``names_turn``).
    # Play is answered in kind, with neither, and a piece of writing goes whole in its copy
    # card (``writing_turn``): alone, with neither; beside another request, that one keeps its.
    several = put_the_piece_in_a_card(ctx, read, settings)
    if not ctx.play and (several or not ctx.writes_piece):
        lay_out_the_steps(ctx, read)
        link_the_names(ctx, read)
    # A school question after all takes no emoji: no note naming the last replies' own.
    drop_on_school_turn(ctx, settings)


async def _apply_the_read(
    ctx: StreamContext, settings: Settings, read: TurnDecision | None, deadline: float
) -> None:
    """The read's picture, follow-up, lane, thinking, lesson, card and worked layout."""
    # A maths picture the message asks to see: the reply describes it (``drawing_turn``).
    if read is None or not read.hint_only:
        await ask_for_a_drawing(ctx, settings, read, deadline)
        _leave_the_picture(ctx, settings, read)
    # "explain step 2", "and b?": which message, and which part, the line follows.
    await note_the_follow_up(ctx, settings, deadline)
    if read is None or read.effort is None:
        note_decision("rules")
        pace_the_regenerate(ctx, None, None)
        if fast_by_the_rules(ctx, settings):
            ctx.thinking = "off"
            _follow_the_lane(ctx, settings, "everyday", "none", note="rules.fast.everyday.none")
        return
    note_decision(
        "read",
        subject=read.subject,
        effort=read.effort,
        picture=read.picture,
        follow=read.follow,
        work=None if read.work is None else ("yes" if read.work else "no"),
    )
    subject, effort = routed_by(ctx, settings, read)
    ctx.routed_subject = subject
    effort = fast_effort(subject, effort, fast=settings.spoken_turn)
    level = _level(ctx, read, subject, effort)
    ctx.thinking = fast_level(subject, level, fast=settings.spoken_turn)
    parts = "parts." if subject != read.subject else ""
    _follow_the_lane(ctx, settings, subject, effort, note=f"read.{parts}{subject}.{effort}")
    pace_the_regenerate(ctx, subject, effort)  # an everyday "Try again" quick, thinking off
    if read.hint_only:
        return
    # Each answered card with the server's word on it, keyed to the server's option.
    answered = await answered_cards(_answered(ctx, read), settings, subject=read.subject)
    # One answer the read places on several cards ("B" after three): which is it for?
    unplaced = read.unplaced is True and asks_which(answered)
    _goes_on_with_the_lesson(ctx, read, answered, unplaced=unplaced)
    # A practice problem's working asked for: the first working's layout (``practice_shown``).
    if _grades_the_card(ctx, answered, unplaced=unplaced) or work_the_practice(ctx):
        return
    # An answer to the question the last reply ended on, as text: its server key beside it.
    await note_the_posed_key(ctx, settings, read, answered_window(ctx))
    # A request to see the problem works nothing out: its note asks for no working (review).
    if _replies_to_the_card(ctx, read) or shows_it(read) or practises(read):
        _without_worked_layout(ctx)
    elif read.follow in TALKED_THROUGH:
        _talked_through(ctx)
    else:
        _worked_layout(ctx, settings, read)
    _follow_note(ctx, read)


def _take_the_ordinary_prompt(
    ctx: StreamContext, read: TurnDecision | None, *, spoken: bool = False
) -> None:
    """Ordinary chat's shorter rules when the read calls the message everyday chat
    (``ordinary_prompt``), and play's prompt when it calls it play (``play_turn``). Not on a
    turn a server path worked, a calculation laid out, an instant reply, a photo the model
    reads, a regenerate or dispute, or a change to the draft before ("In Amharic" after an
    ```email: its drafting rules stand). A play read after a draft takes play's prompt; only
    a draft change play's prompt cannot take keeps every rule. Read late or else: full prompt."""
    ordinary = ctx.ordinary_prompt
    # A piece of writing keeps the full rules beside its card's note (``writing_turn``), one
    # read as play too: "write a roast of my buddy lol" is a text to send.
    if ordinary is None or read is None or not is_ordinary(read):
        return
    if writes_a_piece(ctx, read, spoken=spoken):
        return
    # A play move after a draft is no change to it: "I want to bust nuts though" after a text
    # to a cheating girlfriend got that text rewritten, under every rule. Only play's prompt
    # taken lets it through: a change to the draft otherwise keeps every rule (review).
    draft_change = read.follow == "change" and _last_reply_draft(ctx) is not None
    if draft_change and read.play is not True:
        return
    if _worked(ctx) or ctx.worked is not None or ctx.solver_unverified or ctx.instant_reply:
        return
    if ctx.regenerate_backup is not None or ctx.thinking == "escalate" or _shows_a_picture(ctx):
        return
    if take_the_play_prompt(ctx, read) or draft_change:
        return
    compact = ordinary.apply(ctx.prompt_messages)
    if compact is None:
        return
    note_prompt_rule("read.ordinary_prompt")
    ctx.prompt_messages = compact


def _talked_through(ctx: StreamContext) -> None:
    """ "explain it simpler pls", "wait how", "go on": the last answer talked through, never the
    same calculation laid out again. In 100 casual maths turns (2026-11-22) a follow-up asking
    for a simpler explanation got the worked layout of the problem before it, 96% the same
    reply. No ```worked contract; the instant reply went before (``instant_by_read``)."""
    _without_worked_layout(ctx)


def _settle_the_photo(ctx: StreamContext, read: TurnDecision | None) -> None:
    """The word rules offered a photo above the answer; the read says whether the answer is
    about one real thing worth seeing. Unseen ("What is ur name", "is coffee bad for you"):
    the hints go and no photo is looked up. No answer from the read: the rules stand."""
    if read is None or read.seen is not False or not offers_photo_in(ctx.prompt_messages):
        return
    note_prompt_rule("read.no_photo")
    ctx.no_answer_photo = True
    ctx.prompt_messages = without_answer_photo_hints(ctx.prompt_messages, ctx.user_message_content)


def _leave_the_picture(ctx: StreamContext, settings: Settings, read: TurnDecision | None) -> None:
    """A picture the app draws (``drawn_picture.app_draws``): a multi-part message's picture
    part is the problem's, and its contract says so (``with_problem_pictures``); when the
    solve drew it, the reply gives it no section or words and never places it. Otherwise the
    painting or photo asked for stays, and nothing says the app draws it.

    What the prompt was told is what finalize does (``ctx.problem_picture``): a photo or a
    painting the prompt still asked for is never taken away because the read came in later."""
    ctx.problem_picture = app_draws(read, ctx.verified_subject)
    if read is None or not ctx.problem_picture:
        return
    ctx.prompt_messages = with_problem_pictures(
        ctx.prompt_messages, plan_of(ctx.user_message_content or "", settings)
    )
    # A request to see what the conversation is about has its own note (``_follow_note``).
    if not solve_draws(ctx.verified_subject, read.picture) or shows_it(read):
        return
    note_prompt_rule("drawn_picture")
    ctx.prompt_messages = inject_before_last_user(ctx.prompt_messages, DRAWN_PICTURE_NOTE)


async def _the_read(ctx: StreamContext, settings: Settings) -> TurnDecision | None:
    """The read when it is in; waited for only when it could still move Auto's lane, the
    layout, a picture part, or grade a card."""
    task = ctx.live_read
    if task is None:
        return None
    if task.done():
        return settled_result(task)
    if not (
        _lane_may_move(ctx)
        or pace_at_stake(ctx)
        or _layout_at_stake(ctx)
        or _steps_at_stake(ctx)
        or _writing_at_stake(ctx, settings)
        or _reads_the_cards(ctx)
        or ctx.chart is not None
        or _picture_at_stake(ctx, settings)
        or _photo_at_stake(ctx)
    ):
        return None
    return await turn_decision_result(task, settings)


def _picture_at_stake(ctx: StreamContext, settings: Settings) -> bool:
    """A multi-part message with a picture or photo part: the read says whether it is the
    problem's, for the app to draw, and the prompt and finalize take the same answer (PR #2467
    review: unwaited, a verified solve's prompt asked for a photo finalize then dropped)."""
    if ctx.instant_reply is not None:
        return False
    line = ctx.user_message_content or ""
    # "a picture of it": the read says whether it is the problem's, and its note (review).
    if asks_for_a_referent(line):
        return True
    return bool(plan_of(line, settings).of_kind("image", "photo"))


def _photo_at_stake(ctx: StreamContext) -> bool:
    """The word rules offered a photo above the answer: the read decides whether it shows."""
    return ctx.instant_reply is None and offers_photo_in(ctx.prompt_messages)


def _reads_the_cards(ctx: StreamContext) -> bool:
    """The last reply ended on practice cards or a lesson: the read says which option the
    message gives, which the server grades, and whether it goes on, which the lesson follows.
    Not waited for, "b" went ungraded whenever the read came in after the prep (review,
    2026-11-14); late past the reply's wait, the system prompt's lesson steps stand."""
    if ctx.instant_reply is not None:
        return False
    recent = answered_window(ctx)
    return bool(last_reply_cards(recent)) or active_lesson_step(recent) is not None


def _layout_at_stake(ctx: StreamContext) -> bool:
    """The readers gave the turn the ```worked contract for its number and nothing verified it:
    the read's ``work`` may take it away, whatever model or escalation the turn keeps."""
    return ctx.worked is not None and not _worked(ctx) and ctx.instant_reply is None


def _steps_at_stake(ctx: StreamContext) -> bool:
    """The turn's words left its layout open and its read asks whether the answer is one
    procedure, drawn as a ```steps card (``steps_turn``); a read that asks nothing of it
    (after a lesson's cards or step, the Decider's breaker open) is not waited for on its
    account, nor is "Continue" after a cut-off reply, which keeps that reply's layout. A
    turn that offers the reply a search has waited for the read already
    (``reply_calls.search_the_live_read``)."""
    return (
        ctx.steps_open
        and ctx.instant_reply is None
        and not _worked(ctx)
        and asks_steps(ctx.live_read)
        and not resumes_a_cut_off_reply(ctx.user_message_content, ctx.recent_messages)
    )


def _writing_at_stake(ctx: StreamContext, settings: Settings) -> bool:
    """The read asks whether the message wants a text to copy, on a turn that could card it
    (``writing_turn``), one whose length the words set too: "a thesis in 300 words" on a
    picked model came as loose text when the read was still out (review of #3219)."""
    if settings.spoken_turn or ctx.instant_reply is not None or _worked(ctx):
        return False
    if ctx.worked is not None or ctx.solver_unverified or not asks_steps(ctx.live_read):
        return False
    if not may_be_a_piece(ctx):
        return False
    return not resumes_a_cut_off_reply(ctx.user_message_content, ctx.recent_messages)


def _worked(ctx: StreamContext) -> bool:
    """A server path worked the numbers (``StreamContext.server_worked``): a solve or money
    card, the regenerate's pace too (``regenerate_pace``)."""
    return ctx.server_worked


def _lane_may_move(ctx: StreamContext) -> bool:
    """The one test of whether the read may move Auto's lane, and so whether the turn waits
    for it. A lesson keeps its quick lane (``route``'s "lesson"), small talk has nothing to
    move, a photo turn keeps the model that reads it, a JSON ask its model with JSON mode;
    a regenerate or a dispute keeps its escalation, a model the user picked their pick."""
    return (
        ctx.auto_routed
        and ctx.user is not None
        and not _worked(ctx)
        and ctx.instant_reply is None
        and not ctx.terminal_image_content
        and ctx.thinking != "escalate"
        and not ctx.lightweight_turn
        and active_lesson_step(ctx.recent_messages) is None
        and not _shows_a_picture(ctx)
        and not is_json_request(ctx.user_message_content)
    )


def _level(
    ctx: StreamContext, read: TurnDecision, subject: str | None, effort: Effort
) -> bool | str:
    """The thinking level: the effort routing follows, except where the turn's own state decides."""
    if ctx.thinking == "escalate" or _worked(ctx):
        return ctx.thinking
    if active_lesson_step(ctx.recent_messages) is not None:
        # A lesson under way keeps its steps quick (``route``'s "lesson").
        return "off"
    if not thinks_through_parts(ctx.user_message_content) or resumes_a_cut_off_reply(
        ctx.user_message_content, ctx.recent_messages, asked=read.resumes
    ):
        return "off"
    return decided_level(subject, effort)


def _follow_the_lane(
    ctx: StreamContext, settings: Settings, subject: str | None, effort: Effort, *, note: str
) -> None:
    """Auto's lane for the subject and effort routing follows (``routed_by``), where it may
    move (``_lane_may_move``); ``note`` names what decided it, for the trace."""
    if _lane_may_move(ctx) and ctx.user is not None and subject is not None:
        move_the_lane(ctx, settings, subject, effort, note=note)


def _shows_a_picture(ctx: StreamContext) -> bool:
    return any(
        isinstance(message.get("content"), list)
        for message in ctx.prompt_messages
        if isinstance(message, dict)
    )


def _worked_layout(ctx: StreamContext, settings: Settings, read: TurnDecision) -> None:
    """The ```worked contract for a calculation the subject readers missed and the read
    calls maths, physics or chemistry (P16, a resistor problem, 2026-11-10: no reader
    claimed it, so the everyday prompt answered it); a message the read says works nothing
    out gets none, and loses the one the readers gave it for a number in it. A message a
    subject's solver read and declined was not missed: its readers laid it out, and one with
    no answer as written ("a -5 Ω resistor") gets no block (``turn_prep.augment``)."""
    if _worked(ctx) or ctx.instant_reply:
        return
    # The user's own money the read calls money (a savings goal, a card paid off sooner) is
    # answered plainly with its numbers, its card the server's when it has one, never as a
    # school problem: "why does it look like a homework problem" (500-turn chat test,
    # 2026-12-03, daniel#11-12, #159).
    if read.work is False or read.subject == "money":
        _without_worked_layout(ctx)
        return
    # The read's subject, by the registry's name.
    subject = READ_SUBJECTS.get(read.subject or "")
    if subject is None or ctx.worked is not None or ctx.solver_unverified:
        return
    content = ctx.user_message_content
    # A value to work with, not only a digit: "Name this compound: CH3CH2CH2OH" got a Given
    # and a Required for its formula (live, 2026-11-10). The read's work only takes a layout
    # away, never adds one the rules would not: a lesson's pick ("2") stays plain.
    if not (states_a_quantity(content) or is_school_exercise(content)):
        return
    turn = {
        "lightweight": ctx.lightweight_turn,
        "several_requests": plan_of(content, settings).several_requests,
    }
    layout = worked_layout(content, subject, settings, answered=False, **turn)
    ctx.worked = layout
    ctx.prompt_messages = with_layout_contract(
        ctx.prompt_messages, layout, content, subject, **turn
    )


def _goes_on_with_the_lesson(
    ctx: StreamContext,
    read: TurnDecision,
    answered: list[AnsweredCard],
    *,
    unplaced: bool,
) -> None:
    """A message that answers a lesson's card, or that the read says asks to go on ("ok
    next"), gets the next lesson's contract beside it; one answer the server grades wrong gets
    the fix and one fresh card, never the lesson again (daniel#27). A yes to another offer, a
    pick among the choices the reply offered, or a question, one naming an option ("why is 18
    wrong?"), gets a note to do that instead: "the first one", after "Want to try a harder
    one, or move on to ions?", was graded "Correct!" and Lesson 2 followed (review,
    2026-11-14). An answer whose card is asked about first starts nothing."""
    recent = answered_window(ctx)
    number = active_lesson_step(recent)
    # "Let's start with lesson 1", the lesson just above, is pointed to (``lesson_again``).
    if number is None or unplaced:
        return
    if lesson_again(ctx.user_message_content or "", recent):
        return
    named = any(pick != NO_ANSWER for pick in read.card_picks or [])
    words = lesson_teaches_words(recent)
    if answered:
        # Wrong tries the idea again; a value none of the options is, the reply judges.
        # A key the server has no word on is no grade: the card's note grades it (KEY_STANDS).
        keyed = [(item.keyed, item.pick) for item in answered]
        checked = all(
            item.server is not None and item.server.right is not None for item in answered
        )
        cards = last_reply_cards(recent)
        rule, note = answer_contract(number, keyed, cards, words=words, checked=checked)
        note_prompt_rule(rule)
    elif read.goes_on and not named:
        note_prompt_rule("read.lesson_next")
        note = lesson_next_contract(number, words=words)
    elif named or read.goes_on is False:
        note_prompt_rule("read.lesson_aside")
        note = LESSON_ASIDE_NOTE
    else:
        return
    ctx.prompt_messages = inject_before_last_user(ctx.prompt_messages, note)


def _answered(ctx: StreamContext, read: TurnDecision) -> list[tuple[PracticeCard, str]]:
    """Each card of the last reply the message answers, with the option the read says it
    gives ("b", or "other": none of them); none when the read says it gives no answer and
    only names an option ("can you explain why 18 is wrong" was graded and the next lesson
    followed, review 2026-11-14). An option's own words beat its letter (``option_said``)."""
    if read.answers is not True:
        return []
    message = ctx.user_message_content or ""
    cards = last_reply_cards(answered_window(ctx))
    return [
        (card, pick if (said := card.option_said(message)) is None else option_letter(said).lower())
        for card, pick in zip(cards, read.card_picks or [], strict=False)
        if pick != NO_ANSWER
    ]


def _replies_to_the_card(ctx: StreamContext, read: TurnDecision) -> bool:
    """A reply to the last reply's card that the read says gives no answer to it: talked
    through, never laid out as a calculation of its own. "is it 35 or 52?" came back Given to
    Answer on every try once its lesson's note said to do what it asks (review, 2026-11-14);
    a new problem asked after the card stands alone, and keeps its layout."""
    return (
        read.answers is False
        and read.follow in ANSWERS_IT
        and bool(last_reply_cards(answered_window(ctx)))
    )


def _grades_the_card(ctx: StreamContext, answered: list[AnsweredCard], *, unplaced: bool) -> bool:
    """A message that answers the last reply's practice cards, in the read's words: each is
    graded against the server's solve of its card, or against its key as the card's claim
    (``card_grading``), and the reply opens with that verdict, laid out as a calculation only
    to rework a practice problem worked before (``WORK_AS_BEFORE``); one answer that may be any
    card's is asked about first. A new question after a card is worked as any question is."""
    if not answered or _worked(ctx) or ctx.instant_reply:
        return False
    _without_worked_layout(ctx)
    ctx.grading = True
    if unplaced:
        note_prompt_rule("read.quiz_which")
        ctx.prompt_messages = inject_before_last_user(ctx.prompt_messages, QUIZ_WHICH_NOTE)
        return True
    if note := grading_note(answered, ctx.user_message_content or "", answered_window(ctx)):
        note_prompt_rule("read.quiz_answer")
        ctx.prompt_messages = inject_before_last_user(ctx.prompt_messages, note)
    return True


def _without_worked_layout(ctx: StreamContext) -> None:
    """No ```worked contract: the read says the message asks for no result worked out. With
    one, "Translate the algebraic expression 7x in different word phrases" was answered
    under a Given and a Required, "phrases" set as a symbol (phone, 2026-11-13)."""
    # The answer-only note goes too, laid out or not: "$500 at 4% for 2 years, interest? just
    # the answer" read as money (review of #3116).
    had = ctx.worked is not None
    ctx.worked = None
    ctx.prompt_messages = without_worked_contract(ctx.prompt_messages)
    if had:
        note_prompt_rule("read.not_worked")


# The kinds that reply to the last reply's question or offer, which their note names.
_ANSWERS_THE_REPLY = frozenset({"accept", "decline", "pick", "answer"})
# Kinds told their note even beside numbers a server path worked: a practice card asks a new
# problem, whatever the turn solved again.
_TALKED_OR_PRACTISED = TALKED_THROUGH | {"practice"}


def _follow_note(ctx: StreamContext, read: TurnDecision) -> None:
    """The read's word on how the message leans on the conversation, beside it, in every
    subject: "and b?" was read as a change in physics and told nothing (2026-11-18). A
    lesson, an outline awaiting a pick and the turn after a clarify card read the reply their
    own way (``message_notes``); numbers a server path worked are the reply's to present, and
    a calculation the subject readers gave the ```worked contract is laid out by it."""
    # Practice is a maths, physics or chemistry problem's; anything else "another one" asks
    # for is a change (``practice_offer``).
    follow = "change" if read.follow == "practice" and not practises(read) else read.follow
    note = follow_note(ctx, follow)
    if shows_it(read):
        # A request to see the problem: the same note whether or not a solve worked it again
        # for its picture ("can u show me a picture" after a ball thrown up).
        drawn = solve_draws(ctx.verified_subject, read.picture)
        note = SHOWN_IT_NOTE if drawn else SHOW_IT_NOTE
        if not drawn and ctx.drawing is not None:
            note = f"{note} {SHOW_IT_DRAW_NOTE}"
        # A solve worked it again for its picture: its card comes with the reply (review).
        if _worked(ctx):
            note = f"{note} {SHOW_IT_CARD_NOTE}"
    # Numbers a server path worked are the reply's to present, unless the message asks them
    # explained: then the note says how (``TALKED_THROUGH``).
    elif (_worked(ctx) or ctx.worked is not None) and follow not in _TALKED_OR_PRACTISED:
        return
    # Play is answered in kind: "Prove it" read as asking what the last reply meant is a dare,
    # and a play move after a draft is no change to it.
    if note is None or ctx.after_card or (ctx.play and _not_in_play(ctx, follow)):
        return
    # A request to see the problem is told the app draws it in a lesson too (a quiz answer
    # was graded already, ``_grades_the_card``).
    in_a_lesson = active_lesson_step(ctx.recent_messages) or outline_awaits_pick(
        ctx.recent_messages
    )
    # One that goes on to the next lesson gets that lesson's contract alone (review).
    if in_a_lesson and (not shows_it(read) or read.goes_on):
        return
    note_prompt_rule(f"read.follow_{read.follow}")
    # The reply is set as a plain question only where the practice note asks for one: in a
    # lesson or after a clarify card the reply is theirs (review of #2836).
    ctx.practising = follow == "practice"
    messages = ctx.prompt_messages
    if read.follow == "change" and (fence := _last_reply_draft(ctx)):
        # "In Amharic" after a draft: that draft again in Amharic, never a refusal.
        note = draft_change_note(fence)
    # "To eat", a guess at "Why do cats purr?", got Oakland restaurants "since your favorite
    # color is green" on 2 of 3 (2026-11-15), a word rule having read food in it. Named the
    # question it answers, it was the cat guess on 5 of 5, the recommendation hint kept for
    # an answer that does ask for one ("Italian" to "What cuisine?").
    if read.follow in _ANSWERS_THE_REPLY and (question := _answered_question(ctx, messages)):
        note = f'{note} Your question it answers: "{question}"'
    if ctx.practising and (named := practised_problem_note(answered_window(ctx))):
        note = f"{note} {named}"
    if read.follow != "accept":
        # The word rules' yes ("Carry out that offer now") is the read's to say: "pls" after
        # a reply that offered nothing asks for more, and the rule had it redo the last one.
        messages = without_confirmation_hints(messages)
    ctx.prompt_messages = inject_before_last_user(messages, note)


def _not_in_play(ctx: StreamContext, follow: str | None) -> bool:
    """A follow-up kind play leaves unsaid: what the last reply meant, or a change to its draft."""
    return follow == "explain" or (follow == "change" and _last_reply_draft(ctx) is not None)


def _last_reply_draft(ctx: StreamContext) -> str | None:
    """The fence of the last draft in the reply before the message, when it holds one."""
    fences = draft_langs(last_reply(answered_window(ctx)))
    return fences[-1] if fences else None


def _answered_question(ctx: StreamContext, messages: list[dict[str, Any]]) -> str | None:
    """The question the last reply asked, unless a pick note names another: "Is it A or B?"
    after the reply that graded it is about the lettered question before, whose note says so,
    and the last reply's "Want another round?" would point the other way."""
    last = next(
        (
            getattr(m, "content", "")
            for m in reversed(ctx.recent_messages or [])
            if getattr(m, "role", None) == "assistant"
        ),
        "",
    )
    question = _asked_question(last) if isinstance(last, str) else None
    picks = [str(m.get("content")) for m in messages if OPTION_PICK_MARK in str(m.get("content"))]
    return question if question and all(question in pick for pick in picks) else None
