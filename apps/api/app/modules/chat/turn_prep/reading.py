"""Read the turn's message once, in the SymPy pool, before code on the event loop asks.

Routing, the prompt builder, the subject fetch, the tool loop and the finalize passes
all ask the same readings of the message: its plan, its subject, whether physics or
maths claims it, its maths and physics intents. ``ask_turn_readings`` asks each of them
in a pool worker, where a hostile message stops at the timeout, and the turn keeps the
answers (``app/core/readings.py``). Workers import this module, so it stays light:
nothing here may import the prompt, attachment or database stack.
"""

from __future__ import annotations

import importlib
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, cast

from app.core.config import Settings
from app.core.readings import first_read, kept_reading, read_off_loop, readings_declined
from app.modules.turn_reading.plan import TurnPlan, single_plan, solved_parts
from app.modules.turn_reading.teaching import teaching_reason
from app.modules.turn_reading.turn import (
    PlanReason,
    TurnReading,
    current_turn_reading,
    keep_turn_reading,
    request_units,
)

if TYPE_CHECKING:
    from app.services.subjects.dispatch import SubjectName
    from app.services.subjects.order import SubjectReading


def read_turn(
    content: str, settings: Settings, *, has_image_attachment: bool | None = None
) -> TurnReading:
    """The turn's reading of its message, built once from the pooled readings and kept.

    Its fields come from the readings ``ask_turn_readings`` made in the pool, so building
    it reads nothing on the loop: a subject the pool did not read stays unknown here.
    ``has_image_attachment`` None takes the kept reading whatever its flag; a flag the
    kept reading was not made with (turn load reads before it knows the turn's photo)
    builds it again, with the subject the pool read under that flag.
    """
    from app.modules.chat.turn_prep.intents import plan_turn
    from app.services.subjects.order import read_subject_reason

    chemistry = settings.chemistry_enabled
    kept = current_turn_reading()
    if (
        kept is not None
        and kept.reads(content, chemistry_enabled=chemistry)
        and has_image_attachment in (None, kept.has_image_attachment)
    ):
        return kept
    image = bool(has_image_attachment)
    # The pool's plan of the message first, as ``@reading`` answers: a later read that gave
    # up does not undo a plan already read.
    kept_plan = kept_reading(plan_turn, content, chemistry_enabled=chemistry)
    reason: PlanReason
    if kept_plan is None and readings_declined():
        # The pool gave up before planning it: the whole message is one request, as
        # ``plan_turn`` declines, and nothing plans it on the loop.
        plan, reason = single_plan(content), "read_declined"
    else:
        plan = kept_plan or plan_turn(content, chemistry_enabled=chemistry)
        reason = "several_requests" if plan.multi else "one_request"
    subject = _parts_subject(
        kept_reading(read_subject_reason, content, image, chemistry), plan, image, chemistry
    )
    reading = TurnReading(
        content,
        chemistry,
        plan,
        reason,
        teaching_reason(content),
        has_image_attachment=image,
        subject=None if subject is None else subject.subject,
        subject_reason=_subject_reason(subject),
        place_requests=_place_requests(content, plan, image, chemistry),
        solve_subject=_solve_subject(plan, image, chemistry),
    )
    keep_turn_reading(reading)
    return reading


def _parts_subject(
    whole: SubjectReading | None, plan: TurnPlan, image: bool, chemistry: bool
) -> SubjectReading | None:
    """The message's subject: the whole line's, or, when no subject reads it whole and its
    plan is separate problems a subject solves each (``solved_parts``: "A car goes 100 m in
    5 s; find its speed. A train goes 300 m in 10 s; find its speed."), its first part's, as
    the pool read it (step ``parts``)."""
    from app.services.subjects.order import SubjectReading, read_subject_reason

    if whole is None or whole.subject is not None:
        return whole
    for part in solved_parts(plan):
        read = kept_reading(read_subject_reason, part.text, image, chemistry)
        if read is not None and read.subject is not None:
            return SubjectReading(read.subject, "parts")
    return whole


def _solve_subject(plan: TurnPlan, image: bool, chemistry: bool) -> str | None:
    """The subject of the first of several requests the plan reads as a solve, as the pool
    read that part (``ask_turn_readings`` reads each); None on a one-request message, or when
    no solve part has one."""
    from app.services.subjects.order import read_subject_reason

    if not plan.multi:
        return None
    for part in plan.of_kind("solve"):
        read = kept_reading(read_subject_reason, part.text, image, chemistry)
        if read is not None and read.subject is not None:
            return str(read.subject)
    return None


def _place_requests(
    content: str, plan: TurnPlan, image: bool, chemistry: bool
) -> tuple[tuple[str, str | None], ...]:
    """The message's requests that ask about a place or the weather on their own words, each
    with the subject the pool read in it (``_read_place_requests``; None when the read gave
    up). A message of one request has none: it is the subject's, or no homework."""
    from app.modules.web_search import asks_about_a_place
    from app.services.subjects.order import read_subject_reason

    units = request_units(content, plan)
    if len(units) < 2:
        return ()
    found = []
    for unit in units:
        if asks_about_a_place(unit):
            read = kept_reading(read_subject_reason, unit, image, chemistry)
            found.append((unit, None if read is None else read.subject))
    return tuple(found)


def _subject_reason(subject: Any) -> str:
    if subject is not None:
        return str(subject.reason)
    return "read_declined" if readings_declined() else "not_read"


def subject_of(
    text: str, *, has_image_attachment: bool = False, chemistry_enabled: bool = True
) -> SubjectName | None:
    """The subject of ``text`` (``detect_subject``): the turn's own reading when it read
    ``text`` with these flags, else ``text`` read as before (a part, another line, other
    flags)."""
    from app.services.subjects.dispatch import detect_subject

    kept = current_turn_reading()
    if kept is not None and kept.knows_subject_of(
        text, has_image_attachment=has_image_attachment, chemistry_enabled=chemistry_enabled
    ):
        return cast("SubjectName | None", kept.subject)
    return detect_subject(
        text, has_image_attachment=has_image_attachment, chemistry_enabled=chemistry_enabled
    )


def plan_of(text: str, settings: Settings | None = None) -> TurnPlan:
    """The plan of ``text``: the turn's own plan when ``text`` is the turn's message.

    A caller holding another text (a line from the prompt the turn rewrote, an earlier
    line) reads that text's plan as before.
    """
    from app.modules.chat.turn_prep.intents import plan_turn

    chemistry = settings is None or settings.chemistry_enabled
    kept = current_turn_reading()
    if kept is not None and kept.reads(text, chemistry_enabled=chemistry):
        return kept.plan
    return plan_turn(text, chemistry_enabled=chemistry)


def ask_turn_readings(
    content: str,
    *,
    prior_user: str | None,
    prior_model: str | None,
    lesson_active: bool,
    has_image_attachment: bool,
    settings: Settings,
    earlier_lines: tuple[str, ...] = (),
    money_lines: tuple[str, ...] = (),
) -> None:
    """Every reading the turn's sync code asks of its message. Runs in a pool worker."""
    from app.modules.chat.model_routing.route import route_chat_model
    from app.modules.chat.turn_prep.intents import plan_turn
    from app.services.subjects.dispatch import detect_subject
    from app.services.subjects.registry import subject_adapter

    chemistry = settings.chemistry_enabled
    maths = subject_adapter("math")
    plan = plan_turn(content, chemistry_enabled=chemistry)
    # The plan's parts too: the tool loop asks each whether it is maths.
    for text in dict.fromkeys((content, *plan.texts())):
        detect_subject(text)
        detect_subject(text, has_image_attachment=has_image_attachment, chemistry_enabled=chemistry)
        if maths.asks(text):
            maths.reads(text)
    maths.reads(content)
    subject_adapter("physics").reads(content)
    _read_money_yield(content, plan, has_image_attachment, chemistry)
    _read_place_requests(content, plan, has_image_attachment, chemistry)
    # The follow-up readers ask the subject of the user's earlier lines: a physics or
    # chemistry problem is not replayed through maths. Routing asks the line before this
    # one whenever the turn may inherit its lane. A money follow-up asks each line's plan,
    # to read it in the parts its own turn did.
    for text in earlier_lines:
        detect_subject(text)
        plan_turn(text, chemistry_enabled=chemistry)
    _read_money_requests(content, plan, money_lines, chemistry)
    if prior_user:
        detect_subject(prior_user, chemistry_enabled=chemistry)
    route_chat_model(
        content,
        prior_user=prior_user,
        prior_model=prior_model,
        lesson_active=lesson_active,
        settings=settings,
    )


def _read_money_yield(
    content: str, plan: TurnPlan, has_image_attachment: bool, chemistry: bool
) -> None:
    """Whether money yields a one-request message to the science it reads as, which the money
    turn asks of it (``money._a_science_problem``)."""
    from app.services.subjects.registry import MONEY

    if plan.multi:
        return
    subject = subject_of(
        content, has_image_attachment=has_image_attachment, chemistry_enabled=chemistry
    )
    MONEY.yields_to(content, subject)


def _read_money_requests(
    content: str, plan: TurnPlan, money_lines: tuple[str, ...], chemistry: bool
) -> None:
    """The money request each request of the message makes after the user's earlier lines,
    each in the parts its own turn read it in, and the chat's standing one: what the money
    turn asks (``turn_prep.money``), read here so it never reads them on the loop."""
    from app.modules.chat.turn_prep.intents import plan_turn
    from app.services.subjects.registry import MONEY

    earlier: list[tuple[str, ...]] = []
    for line in money_lines:
        if not line.strip():
            earlier.append(())  # unplanned, as the money turn reads it: the run ends here
            continue
        line_plan = plan_turn(line, chemistry_enabled=chemistry)
        earlier.append(line_plan.texts() if line_plan.multi else (line,))
    MONEY.read_requests(plan.texts() if plan.multi else (content,), earlier)


def _read_place_requests(
    content: str, plan: TurnPlan, has_image_attachment: bool, chemistry: bool
) -> None:
    """The subject of each request that asks about a place on its own words, so the turn
    knows whether it is part of the homework beside it (``web_search.homework``)."""
    from app.modules.web_search import asks_about_a_place
    from app.services.subjects.order import read_subject_reason

    units = request_units(content, plan)
    if len(units) < 2:
        return
    for unit in units:
        if asks_about_a_place(unit):
            read_subject_reason(unit, has_image_attachment, chemistry)


async def read_turn_message(
    content: str,
    recent: Sequence[Any],
    settings: Settings,
    *,
    has_image_attachment: bool = False,
) -> None:
    """Read the message (and the line before it, for routing) off the loop, for this turn,
    and keep the turn's reading of it (``read_turn``).

    Turn load reads it; turn prep asks again (a regenerate, the behavior harness) and
    pays only for what changed.
    """
    from app.modules.chat.model_routing.route import last_user_turn
    from app.modules.turn_reading.lesson_flow import active_lesson_step
    from app.services.stem.problem_followup import follow_up_lines, message_role_content

    earlier = list(recent)
    # The message's own row may already be in the window: it is not the line before it.
    if earlier and message_role_content(earlier[-1]) == ("user", content):
        earlier.pop()
    prior_user, prior_model = last_user_turn(earlier)
    if first_read(("turn_message", content, prior_user, has_image_attachment)):
        await read_off_loop(
            ask_turn_readings,
            content,
            prior_user=prior_user,
            prior_model=prior_model,
            lesson_active=active_lesson_step(list(recent)) is not None,
            has_image_attachment=has_image_attachment,
            settings=settings,
            earlier_lines=follow_up_lines(_before_own_line(recent, content)),
            money_lines=earlier_user_lines(recent, content),
            timeout=settings.subject_read_timeout_seconds,
        )
    read_turn(content, settings, has_image_attachment=has_image_attachment)


# The messages before a turn its money request reads back over (``money_turn``).
_MONEY_WINDOW = 8


def _before_own_line(recent: Sequence[Any], content: str) -> list[Any]:
    """The window before the turn's own line, wherever the window ends: a regenerate's ends
    on the reply it redoes, after that line, and the follow-up readers' lines are the ones
    before it, as the reply's follow-up questions take them (review of #2968)."""
    from app.services.stem.problem_followup import message_role_content
    from app.services.text.text_normalize import collapse_ws

    rows, own = list(recent), collapse_ws(content)
    for index in range(len(rows) - 1, max(len(rows) - 3, -1), -1):
        role, text = message_role_content(rows[index])
        if role == "user" and isinstance(text, str) and collapse_ws(text) == own:
            return rows[:index]
    return rows


def earlier_user_lines(recent: Sequence[Any], content: str) -> tuple[str, ...]:
    """The user's lines before this turn's, oldest first, among the last eight messages: the
    turn's own line left out wherever the window ends (a regenerate's ends on the reply it
    replaces). A line with no text (a photo alone) is kept, unplanned: it ends a money run.
    The money turn and the pool's read of its requests take this one list, so the reading
    the pool made is the one the turn asks."""
    from app.services.stem.problem_followup import message_role_content
    from app.services.text.text_normalize import collapse_ws

    rows = list(recent)
    own = collapse_ws(content)

    def is_own(message: Any) -> bool:
        role, text = message_role_content(message)
        return role == "user" and isinstance(text, str) and collapse_ws(text) == own

    # The turn's own row, when the window ends on it (prep's holds the pending message, turn
    # load's does not), goes before the window is taken: both read the same eight messages
    # (review, #2591).
    if rows and is_own(rows[-1]):
        rows.pop()
    lines = [
        text
        for message in rows[-_MONEY_WINDOW:]
        if (said := message_role_content(message))[0] == "user" and isinstance(text := said[1], str)
    ]
    # A regenerate's window ends on the reply it replaces, after the turn's own line.
    if lines and collapse_ws(lines[-1]) == own:
        lines.pop()
    return tuple(lines)


def warm_pool_worker() -> None:
    """The pool warm-up: each subject's (maths' solve) and a message read, so a turn pays
    neither's imports.

    A worker starts cold at boot and again after a timeout kills it; the executor runs
    this first, outside any timeout.
    """
    from app.services.subjects.registry import SUBJECTS

    # ``sympy.simplify`` imports SymPy's units module the first time it runs (a system's
    # substitution steps, any solve that simplifies), and no warm solve simplifies: the first
    # such solve on a new worker paid 35-100 ms for it (PERF-03, 2026-11-13).
    importlib.import_module("sympy.physics.units")
    for subject in SUBJECTS:
        subject.warm()
    ask_turn_readings(
        "A car goes from 0 to 100 km/h in 8 s. Find a, and also solve 2x + 3 = 7",
        prior_user=None,
        prior_model=None,
        lesson_active=False,
        has_image_attachment=False,
        settings=Settings.model_validate({}),
    )
