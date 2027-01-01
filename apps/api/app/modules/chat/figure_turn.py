"""A maths question's picture: started beside the reply, added under it.

The turn's read (``chat.decision.turn_decision``) says what the message asks to see. When it is a
maths question asking for a graph or a diagram, and no solve drew the whole picture already
(a graph), maths reads what to draw and draws it from the question's own values
(``SubjectFigure``), while the reply streams. A maths question that asks to see nothing is
read too, told to draw only a figure that helps teach it (a shape it measures, angles,
points, a number line), so a student need not ask (``teaching_figures_enabled``); a
chemistry question likewise gets the structure of the one compound it is about. Finalize waits a little for it once the reply
is done, and adds it when it shows what the reply's own pictures do not, under the empty
heading the reply gave it (``picture_section``) or else under the reply, taking the model's
own sketch of it out. No read, a read that says no picture, or a picture
that does not hold: the reply is saved as it is. Nothing here raises into a turn.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Literal

from app.core.aio import settled_result
from app.core.config import Settings

# The turn's read is kept for the turn under the one key ``core.readings`` owns (the stream
# keeps it, every module asks it there).
from app.core.readings import LIVE_READ
from app.modules.chat.answered_window import answered_window
from app.modules.chat.decision.decider_read import READ_SUBJECTS
from app.modules.chat.decision.follow_kinds import ANSWERS_IT, TALKED_THROUGH
from app.modules.chat.decision.turn_decision import TurnDecision
from app.modules.chat.figure_values import contradicts_the_reply, fence_labels, fence_spec
from app.modules.chat.finalize.finalize_subjects import fallback_text
from app.modules.chat.picture_section import into_its_section
from app.modules.chat.posed_answer import poses_a_question
from app.modules.chat.practice_asked_for import poses_its_own_problem
from app.modules.chat.quiz_cards import QUIZ_LANG
from app.modules.turn_reading.continued_problem import adds_to_problem
from app.services.solving import SubjectName, VerifiedPhysicsBlock, VerifiedSolveBlock
from app.services.stem.question_form import asks_answer_only
from app.services.subjects.registry import SubjectFigure, subject_adapter
from app.services.text.md_fence_scan import iter_fences
from app.services.text.text_normalize import collapse_ws

if TYPE_CHECKING:
    from app.modules.chat.finalize.finalize_passes import FinalizeState
    from app.modules.chat.turn_prep.context import StreamContext

logger = logging.getLogger(__name__)

# The pictures a figure draws, as the read names them (a molecule or a photo is not maths').
_DRAWN = frozenset({"graph", "diagram"})
# A message that asks to see none of them (or the read left the picture unsaid).
_UNASKED = frozenset({"none", None})
# The picture the read names for a chemistry message asking to see a structure.
_MOLECULE = "molecule"
# How many earlier user messages "draw it" may point back to, with no read to name them.
_EARLIER = 3
_DIGIT = re.compile(r"\d")
# The most messages of one problem the figure reads: the problem and its follow-ups.
_TOPIC = 6
# Every subject the read names gets its own figure (``READ_SUBJECTS``). A chemistry question that asks to see a
# molecule gets it from its solve, else (a follow-up: "can u show me a picture" after a mass
# of KClO3) its compound's structure; one that asks for nothing gets that structure too,
# when it helps teach the question.
# A physics question gets the picture it is taught from (the forces on a body, its vectors,
# its setup, a bar's moments), asked for or not, when no solve drew one (owner, 2026-11-25:
# "Diagrams must be drawn"; 66 of 77 textbook questions that needed one drew nothing).

# The read's follow for a line that changes the chat's problem ("what if it were 6 m/s?").
_CHANGES = "change"
# The follows the read gives a new problem posed after a card, taking it for the next
# practice problem or for the card's own, changed. Every other follow after a card is about
# the card (an answer, a pick, a why: review of #2791).
_NEW_PROBLEM_FOLLOWS = frozenset({"practice", "change"})
# The pictures a physics question may ask to see that its figure draws.
_PHYSICS_ASKED = frozenset({"diagram", "graph"})
_Wanted = tuple[SubjectName, Literal["asked", "teach"]]


def subject_figure(subject: SubjectName = "math") -> SubjectFigure | None:
    return subject_adapter(subject).figure


def _shown_already(verified: Any) -> bool:
    """The turn's solve already draws the whole picture (a graph, a structure), asked of
    the solving subject's own figure; a subject with no figure (physics' scene) draws its
    own picture, which no other subject's figure adds to."""
    if verified is None:
        return False
    figure = subject_figure(verified.subject)
    return figure is None or figure.shown(verified)


def earlier_user_lines(recent: Sequence[Any] | None, line: str, most: int = _EARLIER) -> list[str]:
    """The user's earlier messages, newest first, without the turn's own line: ``most``."""
    texts = [
        content
        for message in recent or []
        if getattr(message, "role", None) == "user"
        and isinstance(content := getattr(message, "content", None), str)
        and content.strip()
    ]
    if texts and collapse_ws(texts[-1]) == collapse_ws(line):
        texts.pop()
    return list(reversed(texts))[:most]


async def will_draw(settings: Settings) -> bool:
    """Whether this turn's figure path will draw, as the prep must know before it leaves a
    shape to it: the turn's read, waited on for at most its usual wait, names a subject
    with a figure and wants one. No read, a late one or an empty one: no (a review,
    2026-11-21: "draw it" lost maths' drawing to a read that came back empty)."""
    from app.core.readings import kept_for_turn

    read = kept_for_turn(LIVE_READ)
    if not settings.figure_read_enabled or not isinstance(read, asyncio.Task):
        return False
    await asyncio.wait([read], timeout=settings.live_read_wait_seconds)
    wanted = _figure_wanted(read, teaching=settings.teaching_figures_enabled)
    # Physics' figure leaves no shape of the prep's: its follow-ups stay physics' own.
    return wanted is not None and wanted[0] != "physics"


# What the read calls a request to see what the chat is about, whatever its words.
_SHOWS_IT = "draw"
# A picture the read names that the app does not draw: a photo or a painting.
_NOT_DRAWN = frozenset({"photo", "image"})


def shows_it(decision: TurnDecision | None) -> bool:
    """The read says the message asks to see the maths, physics or chemistry problem the
    conversation is about (follow ``draw``), and no photo or painting of it. An everyday
    "draw it" (a flowchart of a plan, a painting of a story) is no problem's picture, which
    no subject draws (review, 2026-11-22)."""
    return (
        decision is not None
        and decision.follow == _SHOWS_IT
        and decision.subject in READ_SUBJECTS
        and decision.picture not in _NOT_DRAWN
    )


def checking_motion_answer() -> bool:
    """The student's response and a request for a physics picture in the same turn."""
    from app.core.readings import kept_for_turn

    task = kept_for_turn(LIVE_READ)
    decision = settled_result(task) if isinstance(task, asyncio.Task) else None
    return (
        decision is not None
        and decision.follow == "answer"
        and decision.subject == "physics"
        and decision.picture == "diagram"
    )


async def read_shows_it(settings: Settings) -> bool:
    """Whether the turn's read, waited on for at most its own budget, says the message asks
    to see what the conversation is about: the one decider, beside the words, of a request
    to see "it". "can u show me a picture" after a homework answer named nothing the words
    know ("draw it", "show it"), so the earlier problem was never read, solved or drawn: 6
    of 45 such requests drew anything (QA round, 2026-11-22). No read, a late one or an
    empty one: no."""
    from app.core.readings import kept_for_turn

    read = kept_for_turn(LIVE_READ)
    if not isinstance(read, asyncio.Task):
        return False
    # The read's own budget: a draw follow-up the Decider is unsure of waits that long for
    # the text read (``turn_decision._within``). Only a line with no problem of its own
    # after a reply asks (``augment._asks_to_see_by_read``).
    await asyncio.wait([read], timeout=settings.live_read_timeout_seconds)
    decision = settled_result(read)
    # A student can submit an answer or ask for the working and also
    # request a picture. Keep the main purpose for the tutor's response.
    return shows_it(decision) or (
        decision is not None
        and decision.follow in {"answer", "solve", "explain"}
        and decision.subject in READ_SUBJECTS
        and decision.picture in {"diagram", "graph", "molecule"}
    )


def start_figure(settings: Settings, ctx: StreamContext) -> asyncio.Task[str | None] | None:
    """The picture's task, when the turn has a read to wait for and no picture of its own.

    A reply the server made without a solve (the time in Tokyo, a settings line, a plan's
    limit) answers no maths question, so it never waits at finalize for a read that could
    only say "no picture" (it waited 1.7 s for one, 2026-11-13)."""
    if ctx.live_read is None or not settings.figure_read_enabled:
        return None
    solved_by = getattr(ctx.verified_subject, "subject", None)
    shown = _shown_already(ctx.verified_subject)
    # A physics solve's scene leaves room only for the graphs of its motion it lacks, when
    # they are asked for (``_draw``); one that drew them too covers every picture asked.
    graphs_only = shown and solved_by == "physics"
    if (shown and not graphs_only) or (graphs_only and solve_graphed(ctx.verified_subject)):
        return None
    if ctx.instant_reply and ctx.verified_subject is None:
        return None
    line = ctx.user_message_content or ""
    recent = list(ctx.recent_messages or [])
    own = _own_problem(ctx)
    task = _draw(
        settings,
        ctx.live_read,
        line,
        recent,
        solved_by,
        graphs_only=graphs_only,
        own=own,
        after_card=_after_a_practice_card(ctx),
        reworked=_reworked(ctx),
        asked_back=_asked_back(ctx),
        rewritten=getattr(ctx, "followup_problem", None),
        drawn_from=ctx.figure_lines,
    )
    return asyncio.create_task(task)


# The kind of graph a physics solve draws against time (a v-t or x-t trajectory).
_TIME_GRAPH = "trajectory"
# A graph named in the message: "plot its v-t graph", "velocity against time", "s-t". It only
# gates the read's call beside a solve that drew its scene; the read says what to draw.
_NAMES_A_GRAPH = re.compile(
    r"\b(?:graphs?|plot(?:s|ted)?|charts?)\b|\b(?:against|versus|vs\.?)\s+time\b"
    r"|\b[svad]\s*[-\u2013]\s*t\b",
    re.IGNORECASE,
)


def solve_graphed(verified: VerifiedSolveBlock | None) -> bool:
    """A physics solve's cards already draw a graph against time (a v-t or x-t trajectory)
    beside its scene."""
    if not isinstance(verified, VerifiedPhysicsBlock):
        return False
    blocks = [verified, *verified.question_parts]
    specs = [s for b in blocks for s in (b.canonical_fence, *b.canonical_fences) if s]
    return any(spec.get("type") == _TIME_GRAPH for spec in specs)


def _figure_wanted(
    read: asyncio.Task[TurnDecision | None],
    *,
    teaching: bool = True,
    own: bool = False,
    reworked: bool = False,
    asked_back: bool = False,
    after_card: bool = False,
) -> _Wanted | None:
    """The subject whose figure the turn gets, and how: "asked", a maths question asking
    to see a graph or a diagram, or a chemistry one asking to see a molecule; "teach", a
    maths or chemistry question asking to see nothing, which gets a figure only if one
    helps teach it, and only with ``teaching`` (``teaching_figures_enabled``): off, a
    maths shape left to the figure was drawn by no one (review). ``own``: the message poses
    a problem of its own (``practice_asked_for.poses_its_own_problem``). ``reworked``: the
    subjects read the line into the problem it points back to (``followup_problem``).
    ``asked_back``: the last reply set a card or a maths question (``poses_a_question``);
    ``after_card``: it set a practice card."""
    decision = settled_result(read)
    subject = READ_SUBJECTS.get(decision.subject or "") if decision is not None else None
    # A practice problem is the student's to picture: the earlier problem's figure, drawn
    # under it, showed the old values (``practice_offer``). A message that poses a problem of
    # its own the read took for practice is that problem, and gets its picture (review of
    # #2791: "A block slides 5.0 m down a 30° slope ... draw it" read as practice). A
    # student's own answer to a practice card is theirs to check, never to draw: "x > -4",
    # answering "x < -4", got a number line of the wrong answer under a reply that marked it
    # wrong (stem-math-a#18, 2026-12-03). A value the last reply asked for ("5 kg") keeps its
    # problem's figure.
    practice = decision is not None and decision.follow == "practice" and not own
    if decision is None or subject is None or practice or decision.answers:
        return None
    # A maths line about the last reply, or the student's answer to it, is no problem to
    # teach with a picture: maths draws the line's own values, here the student's. "wait so
    # is x ≥ 12 right or not?", after a reply that marked x ≥ 12 wrong for 3x + 7 ≥ 19, got a
    # number line of x ≥ 12 (lena#12, STEM round, 2026-12-06). One asked for still comes,
    # and so does the picture of a problem the line poses itself (a check of its own
    # working). Physics and chemistry draw the chat's problem or compound, and keep theirs.
    # A pick only of a card's option: one of the problems the reply listed is its own
    # (``instant_by_read``; review of #2896).
    answered = asked_back if decision.follow == "answer" else after_card
    about = decision.follow in TALKED_THROUGH or (decision.follow in ANSWERS_IT and answered)
    teaching = teaching and (subject != "math" or reworked or own or not about)
    if subject == "physics":
        # Asked: a diagram or a graph, or the chat's problem ("draw it"). Not asked: the
        # problem's own picture, unless the read says the message works nothing out ("why
        # does a feather fall slower?") or asks for a photo or a painting.
        if decision.picture in _PHYSICS_ASKED or shows_it(decision):
            return subject, "asked"
        teach = teaching and decision.picture in _UNASKED and decision.work is not False
        return (subject, "teach") if teach else None
    # A request to see the chemistry problem the chat worked on is asked, whatever picture
    # the read names of it: its picture is its compound. A maths one that names none stays
    # the teaching figure's, which draws nothing for a remainder (review, 2026-11-22: asked,
    # "17 mod 5" got a rectangle).
    # A fresh "draw ethanol" is its solve's when the solve drew it (``start_figure`` asks
    # no figure then); one no solve drew is the figure's, asked: "Draw the structure of
    # 2,3-dimethylbutane" got "I couldn't draw this molecule." (chemistry round, 2026-12-02).
    chemistry = subject == "chemistry" and (
        shows_it(decision) or decision.picture in {_MOLECULE, "diagram"}
    )
    if read_asks_for_a_picture(decision) or chemistry:
        return subject, "asked"
    return (subject, "teach") if teaching and decision.picture in _UNASKED else None


def read_asks_for_a_picture(decision: TurnDecision, *, described: bool = False) -> bool:
    """The read calls the message a maths question asking to see a graph or a diagram, or
    a physics question asking to see a graph (drawn as maths draws one), or, for a picture
    the reply ``described`` (``drawing_turn``), a physics diagram (a field's lines): the one
    check every picture path asks of the read."""
    if decision.subject == "physics":
        return decision.picture == "graph" or (described and decision.picture == "diagram")
    return decision.subject == "maths" and decision.picture in _DRAWN


async def _draw(
    settings: Settings,
    read: asyncio.Task[TurnDecision | None],
    line: str,
    recent: Sequence[Any],
    solved_by: SubjectName | None = None,
    *,
    graphs_only: bool = False,
    own: bool = False,
    after_card: bool = False,
    reworked: bool = False,
    asked_back: bool = False,
    rewritten: str | None = None,
    drawn_from: list[str] | None = None,
) -> str | None:
    # Waited on, never awaited: the reply may cancel the read when it stops waiting for it.
    await asyncio.wait([read])
    teaching = settings.teaching_figures_enabled and not asks_answer_only(line)
    wanted = _figure_wanted(
        read,
        teaching=teaching,
        own=own,
        reworked=reworked,
        asked_back=asked_back,
        after_card=after_card,
    )
    figure = subject_figure(wanted[0]) if wanted is not None else None
    # A solved turn gets only its own subject's figure, never another's over its solve; one
    # whose solve drew its picture, only a picture asked for (``attach_figure`` adds the kinds
    # it lacks).
    if wanted is None or figure is None or solved_by not in (None, wanted[0]):
        return None
    if graphs_only and not _asks_for_graphs(read.result(), line):
        return None
    if after_card and _about_the_card(read.result(), own=own):
        return None
    decision = read.result()
    if (
        decision is not None
        and decision.follow == _CHANGES
        and not own
        and not adds_to_problem(line)
    ):
        # The line changes the problem ("double the speed"), poses none of its own and asks
        # no more of its measures ("find the diagonal"): the earlier lines hold the old values, so only the
        # server's rewrite of the changed problem is drawn, or nothing (QA, 2026-12-17: a
        # range doubled to 6 m drew the old 3 m landing).
        if not rewritten:
            return None
        line, recent = rewritten, []
    if solved_by == "physics" and rewritten:
        # Only the verified givens can supply context for a specific view.
        specific = wanted[1] != "teach" and line != rewritten
        line, topic = (line, [rewritten]) if specific else (rewritten, [])
    else:
        topic = await _topic(settings, read, line, recent)
    if drawn_from is not None:
        drawn_from[:] = [line, *topic]
    fence = await figure.draw(line, topic, settings, asked=wanted[1] == "asked")
    if fence and wanted[0] == "chemistry" and decision is not None and not shows_it(decision):
        # "The phase diagram of water" is no picture of its molecule.
        if decision.picture == "diagram" and "```smiles" in fence:
            return None
    # A picture no one asked for teaches only what it names: "What is the formula for the
    # area of a circle?" got a bare circle, nothing on it (live, 2026-11-21). Nor does one of
    # the problem the chat worked on: "can u show me a picture" after 7 notebooks at $2 each
    # got a bare rectangle (QA round, 2026-11-22).
    unasked = wanted[1] != "asked"
    held_to = None if unasked else [line, *topic]
    if fence and (unasked or shows_it(read.result())) and names_nothing(fence, held_to):
        logger.info("figure left out: it names nothing")
        return None
    logger.info(
        "figure %s: %s (%d earlier lines)",
        wanted[1],
        _kind(fence) if fence else "none drawn",
        len(topic),
    )
    return fence


def _own_problem(ctx: StreamContext) -> bool:
    """The message poses a problem of its own, no answer to the last reply's card even when
    the read takes it for practice: its picture is its own (review of #2791). After a card,
    an answer to it that asks for the next one reads as an exercise too ("got 3.28 s and
    62.7 m, next one?"), so there the message is its own problem only when the server
    solved it."""
    if not poses_its_own_problem(ctx, answering=True):
        return False
    return ctx.verified_subject is not None or not _after_a_practice_card(ctx)


def _how_it_answers(ctx: StreamContext) -> dict[str, bool]:
    """What ``_figure_wanted`` reads of the line against the reply before it."""
    return {
        "own": _own_problem(ctx),
        "reworked": _reworked(ctx),
        "asked_back": _asked_back(ctx),
        "after_card": _after_a_practice_card(ctx),
    }


def _reworked(ctx: StreamContext) -> bool:
    """The subjects read the line into the problem it points back to (``followup_problem``)."""
    return getattr(ctx, "followup_problem", None) is not None


def _asked_back(ctx: StreamContext) -> bool:
    """The reply before the message set a card or a maths question (``poses_a_question``)."""
    return poses_a_question(_last_reply(ctx))


def _last_reply(ctx: StreamContext) -> str | None:
    """The reply before the message. A regenerate's window ends on the reply it redoes, which
    is no reply of the chat's: the one before it is read (``answered_window``)."""
    replies = (
        message
        for message in reversed(answered_window(ctx))
        if getattr(message, "role", None) == "assistant"
    )
    content = getattr(next(replies, None), "content", None)
    return content if isinstance(content, str) else None


def _after_a_practice_card(ctx: StreamContext) -> bool:
    """The message follows a reply that set a practice card. A regenerate's window ends on
    the reply it redoes, which is no reply of the chat's: the one before it is read
    (``answered_window``; review of #2791)."""
    content = _last_reply(ctx)
    return content is not None and any(
        fence.closed and fence.lang == QUIZ_LANG for fence in iter_fences(content)
    )


def _about_the_card(decision: TurnDecision | None, *, own: bool = False) -> bool:
    """A message after a practice card is about it (an answer to it, a pick of its options, a
    question about it): the problem is the card's, which the figure never reads, so the
    user's own earlier problem was drawn beside it ("i got 3.28 s, 13.16 m and 62.7 m" under
    a 40° kick got the 35° launch of three turns before; STEM round, 2026-12-03). A new
    problem after the card is its own picture: follow none, or one that poses a problem of
    its own (``own``) the read took for the next practice problem or the card's, changed.
    Its numbers make an answer to the card read as an exercise too ("i got 3.28 s, …"), so
    ``own`` gives way to no other follow."""
    if decision is None or decision.follow in (None, "none"):
        return False
    return not (own and decision.follow in _NEW_PROBLEM_FOLLOWS)


def _asks_for_graphs(decision: TurnDecision | None, line: str) -> bool:
    """Beside a solve that drew its scene: the read asks for a graph, or the message names
    one (the read names one picture, and "draw its free-body diagram and plot its v-t graph"
    read as a diagram)."""
    return decision is not None and (
        decision.picture == "graph" or _NAMES_A_GRAPH.search(line) is not None
    )


async def _topic(
    settings: Settings,
    read: asyncio.Task[TurnDecision | None],
    line: str,
    recent: Sequence[Any],
) -> list[str]:
    """The earlier messages the figure reads with the line: the conversation's current
    problem, from the message that set it to the follow-ups since, oldest first.

    A message that stands alone (follow none) gets none: a rectangle's area after a
    question about vectors drew nothing, read beside the vectors (owner, 2026-11-20). One
    that follows on gets the problem it follows, named by the chat's referent read ("draw
    it") or continuation read ("find the diagonal"): "Draw it" after "If a rectangle is 4 by
    5 …" and "Find the diagonal" read the three last messages, vectors among them, and drew
    nothing. With neither read, the last few user messages, as before."""
    from app.modules.chat.decision.referent_read import (
        asks_for_a_referent,
        continuation_for_turn,
        referent_for_turn,
    )

    decision = read.result() if read.done() and not read.cancelled() else None
    if decision is not None and decision.follow == "none":
        return []
    problem: str | None = None
    last: str | None = None
    if shows_it(decision) or asks_for_a_referent(line):
        referent = await referent_for_turn(settings, line, recent, asked=shows_it(decision))
        problem = referent.problem if referent is not None else None
        last = referent.last if referent is not None else None
    elif adds_to_problem(line):
        problem = await continuation_for_turn(settings, line, recent)
    # A named problem is looked for further back than the plain window: "Draw it" after the
    # problem and three follow-ups found no start in the last three and lost the follow-ups
    # (a review, 2026-11-21); ``topic_lines`` keeps the problem and at most ``_TOPIC`` lines.
    users = list(reversed(earlier_user_lines(recent, line, _TOPIC if problem else _EARLIER)))
    return topic_lines(users, problem, last) if problem else users


def topic_lines(users: Sequence[str], problem: str, last: str | None = None) -> list[str]:
    """The user's messages from the one that set ``problem`` to the latest, oldest first:
    the problem and every follow-up since ("Find the diagonal", then "Draw it"), up to
    ``last``, the latest message the referent read keeps in it, when it names one: a new
    problem after it is none of its lines. A problem that names no message of these is
    given whole."""
    whole = collapse_ws(problem)
    # The problem's text begins with the message that set it (later pieces are added after):
    # the latest message it begins with, so a short "5" inside it is never taken for its start.
    for index in range(len(users) - 1, -1, -1):
        text = collapse_ws(users[index])
        if text and whole.startswith(text):
            lines = list(users[index:])
            ends = [
                at
                for at, line in enumerate(lines)
                if last and collapse_ws(line) == collapse_ws(last)
            ]
            # The first after the start: the same words said again after a new problem are
            # that problem's line (review of #3120, round 2).
            return (lines[: ends[0] + 1] if ends else lines)[-_TOPIC:]
    return [problem]


# The figure read's graphs a described plot never draws: its lettered points (A, B) and
# its number lines stay beside a plot ("Plot A(1, 2) and B(4, 8) and the line through them").
_GRAPHS_OF_THEIR_OWN = (
    '"type":"points"',
    '"type": "points"',
    '"type":"number_line"',
    '"type": "number_line"',
)


def _kind(fence: str) -> str:
    lang = fence.split("\n", 1)[0].removeprefix("```")
    if lang == "graph" and any(mark in fence for mark in _GRAPHS_OF_THEIR_OWN):
        return "graph:own"
    return lang


def _shows_a_value(fence: str) -> bool:
    """Whether a picture labels any number: a side's "8 cm", an angle's "35°"."""
    return any(_DIGIT.search(label) for label in fence_labels(fence_spec(fence)))


def names_nothing(fence: str, texts: Sequence[str] | None = None) -> bool:
    """A figure that labels and letters nothing (a bare circle, a bare rectangle); given
    the problem's ``texts``, only when they state a number it could have shown: a bare
    circle is the picture of "the area of a circle", never of 7 notebooks at $2 each."""
    if _kind(fence) != "geometry" or _names_anything(fence):
        return False
    return texts is None or any(_DIGIT.search(text) for text in texts)


def _names_anything(fence: str) -> bool:
    """Whether a picture labels or letters anything: a value, a letter ("x", "r"), a
    point's name drawn beside it ("O", "A": ``show``); a vertex kept unlettered is none."""
    spec = fence_spec(fence)
    if any(label.strip() for label in fence_labels(spec)):
        return True
    points = spec.get("points", []) if isinstance(spec, dict) else []
    return any(isinstance(point, dict) and point.get("show") is True for point in points)


def _kinds(fences: Sequence[str]) -> set[str]:
    return {_kind(fence) for fence in fences}


def _without(text: str, fences: Sequence[str]) -> str:
    for fence in fences:
        text = text.replace(fence, "")
    return text


def _pictures(result: str) -> list[str]:
    """Each fenced picture of a figure's result, in order; the result whole when it is one
    picture (a maths figure is one fence)."""
    pieces = [result[f.start : f.end].strip() for f in iter_fences(result) if f.closed]
    return pieces if len(pieces) > 1 else [result]


def _held_against(reply: str, drawn: list[str], fence: str) -> tuple[str, list[str]] | None:
    """The reply and its own drawn pictures once ``fence`` takes its place, or None when the
    reply's own picture of that kind stands.

    The reply's own described picture of that kind, checked and drawn, stands
    (``drawing_turn``); one of the other kind leaves room for this one. One that shows none
    of the question's values gives way to the figure that does: "Draw it" after a rectangle's
    8 cm, 6 cm and diagonal got the reply's bare 3-by-2 rectangle, and this figure, the 8 by
    6 with its diagonals, was dropped (live, 2026-11-21)."""
    same = [drawn_fence for drawn_fence in drawn if _kind(drawn_fence) == _kind(fence)]
    if not same:
        return reply, drawn
    bare = [drawn_fence for drawn_fence in same if not _shows_a_value(drawn_fence)]
    if len(bare) < len(same) or not _shows_a_value(fence):
        return None
    return _without(reply, bare), [f for f in drawn if f not in bare]


def _scene_first(text: str, pieces: list[str]) -> str | None:
    """``text`` with ``pieces`` added under it, a setup's scene placed above the graphs the
    reply ends on (its own motion graphs, drawn before the figure came in): the picture of
    the situation, then the graphs of its motion, as a textbook sets them out. None when
    the reply ends on no graph or the pieces hold no scene: they simply go under it."""
    scenes = [piece for piece in pieces if _kind(piece) != "graph"]
    graphs = [fence for fence in iter_fences(text) if fence.closed and fence.lang == "graph"]
    if not scenes or not graphs:
        return None
    start = graphs[0].start
    tail = text[start:]
    if _without(tail, [tail[f.start : f.end] for f in iter_fences(tail) if f.closed]).strip():
        return None  # words after the graphs: they are not the pictures the reply ends on
    head = text[:start].rstrip()
    rest = [piece for piece in pieces if piece not in scenes]
    return "\n\n".join(part for part in (head, *scenes, tail.strip(), *rest) if part) + "\n"


def stop_figure(ctx: StreamContext) -> None:
    if ctx.figure is not None and not ctx.figure.done():
        ctx.figure.cancel()


async def attach_figure(state: FinalizeState) -> str:
    """The picture under the empty heading the reply gave its kind (its sketch there taken
    out, ``picture_section``), else under the reply; the reply's own sketch of it taken out."""
    ctx = state.ctx
    task = ctx.figure
    if task is None:
        return state.text
    read, teaching = ctx.live_read, state.settings.teaching_figures_enabled
    wanted = (
        _figure_wanted(read, teaching=teaching, **_how_it_answers(ctx))
        if read is not None
        else None
    )
    # No read, or one that has not said the message is a maths or chemistry question (or
    # said it is not): an everyday reply waits for nothing (it waited 1.75 s).
    figure = subject_figure(wanted[0]) if wanted is not None else None
    # The reply's own described pictures, checked and drawn (``drawing_turn``), are no reply
    # picture this one is judged against: only what they stand for is (below).
    drawn = ctx.drawing.fences if ctx.drawing is not None else []
    if state.was_cancelled or figure is None or figure.whole(_without(state.text, drawn)):
        stop_figure(ctx)
        return state.text
    await state.wait_beside(task, state.settings.figure_wait_seconds)
    if not task.done():
        logger.info("figure late: not drawn within %.1f s", state.settings.figure_wait_seconds)
        stop_figure(ctx)
        return state.text
    if task.cancelled() or task.exception() is not None:
        logger.info("figure task failed: %r", None if task.cancelled() else task.exception())
        return state.text
    result = task.result()
    if not result:
        return state.text
    reply, kept = state.text, []
    # A figure of several pictures (a slope's free-body diagram and its motion's graphs) is
    # held picture by picture: each one the reply does not show already is added.
    for fence in _pictures(result):
        held = _held_against(reply, drawn, fence)
        if held is None:
            continue
        reply, drawn = held
        if not figure.adds_to(_without(reply, drawn), fence):
            logger.info("figure left out: the reply already shows it")
            continue
        # Judged against the lines it was drawn from with the reply: "Find the diagonal"
        # after "A rectangle is 4 cm by 5 cm" draws the rectangle's own 4 and 5 cm.
        question = "\n".join(ctx.figure_lines) or ctx.user_message_content or ""
        if contradicts_the_reply(fence, reply, question):
            logger.info("figure left out: its values are not the reply's")
            continue
        kept.append(fence)
    if not kept:
        return state.text
    fence = "\n\n".join(kept)
    body = figure.without_substitutes(reply, fence, ctx.user_message_content or "").rstrip()
    # Under the empty heading the reply gave its picture, when its sketch there went; else a
    # physics setup's scene goes above the graphs of its motion the reply drew itself.
    placed = into_its_section(body, kept)
    if placed is None and wanted is not None and wanted[0] == "physics":
        placed = _scene_first(body, kept)
    text = placed or (f"{body}\n\n{fence}\n" if body else f"{fence}\n")
    # Committed, so a later pass that falls back keeps the picture.
    state.committed = fallback_text(text, server_text=state.server_text)
    return text
