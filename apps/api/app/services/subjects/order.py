"""The subject order: which subject a line is, and which step of the order decided it.

``read_subject_reason`` is the one place the order is written (structure ticket ST-05): code
is no problem, a scanned caption is its subject's, a closed chemistry calculation is
chemistry's before physics claims its numbers, physics before maths, chemistry-shaped
questions never go to algebra, a chart of the user's own numbers is no maths, and chemistry
looks a line up last. ``services.subjects.dispatch`` reads a line's subject from it.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from app.core.readings import reading
from app.modules.physics import extract_physics_intent, needs_physics
from app.services.subjects.guard import first_failure
from app.services.subjects.registry import SubjectName

logger = logging.getLogger(__name__)

# Which step of the subject order decided a line (``read_subject_reason``): the order is
# the precedence, written once there.
SubjectReason = Literal[
    "code",
    "scanned",
    "chemistry_closed",
    "physics",
    "curve_to_math",
    "conversion_to_math",
    "physics_givens",
    "chemistry_shaped",
    "math",
    "chart",
    "chemistry_off",
    "chemistry_question",
    "none",
    # Not a step of the order: no step reads the whole line, and the turn's plan is separate
    # problems a subject solves each; the turn takes its first part's subject
    # (``chat.turn_prep.reading``).
    "parts",
]


@dataclass(frozen=True)
class SubjectReading:
    """A line's subject and the step of the subject order that decided it."""

    subject: SubjectName | None
    reason: SubjectReason


class _ReaderFailed(Exception):
    """A step's reader raised: the line is read again with its subject off."""

    def __init__(self, subject: SubjectName) -> None:
        super().__init__(subject)
        self.subject = subject


def _step(
    subject: SubjectName, name: str, claims: Callable[[], bool], off: frozenset[SubjectName]
) -> bool:
    """One step of the order, asking a subject's reader; a subject that is off claims nothing.
    A reader that raises switches its subject off for the line (``_read``). Uncaught, one
    chemistry reader raising failed every turn, "hi there" included (audit REL-01)."""
    if subject in off:
        return False
    try:
        return claims()
    except Exception as exc:
        if first_failure(subject, f"order.{name}"):
            logger.exception("subject %s.order.%s failed; reading without it", subject, name)
        else:
            logger.info("subject %s.order.%s failed again", subject, name)
        raise _ReaderFailed(subject) from exc


@reading(declined=None)
def read_subject_reason(
    text: str, has_image_attachment: bool, chemistry_enabled: bool
) -> SubjectReading | None:
    """A line's subject, and which step of the order decided it: a reading (``core/readings``).

    None only when the turn's pool read gave up (its declined value).
    """
    return _read(text, has_image_attachment, chemistry_enabled, frozenset())


def _read(
    text: str, has_image_attachment: bool, chemistry_enabled: bool, off: frozenset[SubjectName]
) -> SubjectReading:
    """The order, read again without each subject whose reader raises: that subject never
    has the line, and every other still reads it ("Solve 2x + 5 = 17" is maths' with
    chemistry's reader broken, review 2026-11-13). Each pass turns one more subject off."""
    while True:
        try:
            return _ordered(text, has_image_attachment, chemistry_enabled, off)
        except _ReaderFailed as failed:
            off = off | {failed.subject}


def _ordered(
    text: str, has_image_attachment: bool, chemistry_enabled: bool, off: frozenset[SubjectName]
) -> SubjectReading:
    """The order itself, step by step (``read_subject_reason``), with the subjects in ``off``
    claiming nothing."""
    from app.modules.chemistry.subject import (
        chemistry_marked,
        chemistry_shaped,
        closed_calculation,
        is_chemistry_question,
    )
    from app.modules.math.subject import (
        conversion_request,
        curve_request,
        names_chart_not_curve,
        needs_symbolic_math,
    )
    from app.modules.turn_reading.coding import has_code_syntax

    # Pasted code is not a problem to solve: `for (int i = 1; i <= 3; i++)` is a
    # loop, and `n * 2` inside `nums.map` is not algebra.
    if has_code_syntax(text):
        return SubjectReading(None, "code")
    from app.services.subject_scan import confirmed_scan_reading, scanner_camera_subject

    # A subject's camera caption says "solve", which the math work-request
    # parser would claim. It is a photo plus a caption, not a math problem.
    scanned = scanner_camera_subject(text)
    if scanned is not None:
        # The photo's words, when the turn read them, decide its subject as a typed line's
        # do; the tab decides only when they name none.
        words = confirmed_scan_reading(text)
        read = _read(words, False, chemistry_enabled, off) if words else None
        if read is not None and read.subject is not None:
            return SubjectReading(read.subject, "scanned")
    if scanned == "chemistry":
        on = chemistry_enabled and "chemistry" not in off
        return SubjectReading("chemistry" if on else None, "scanned")
    if scanned == "physics":
        return SubjectReading("physics" if "physics" not in off else None, "scanned")
    # A closed chemistry calculation is chemistry's before physics claims its numbers:
    # "the mass percent of 5 g of sugar in 95 g of water" has masses physics would read.
    # The laws both subjects use (gases, Q = mcΔT, half-lives) are physics' alone, so
    # chemistry never closes on one.
    if chemistry_enabled and _step("chemistry", "closed", lambda: closed_calculation(text), off):
        return SubjectReading("chemistry", "chemistry_closed")
    if _step("physics", "needs", lambda: needs_physics(text), off):
        # Compound units can name a physical quantity, but a closed conversion
        # already has its complete dimensional check in the maths converter.
        if _step("math", "conversion", lambda: conversion_request(text), off):
            return SubjectReading("math", "conversion_to_math")
        # "h = 20t - 5t^2, find the maximum height" cues physics, but it states the
        # function and asks its maximum: physics extracts nothing, calculus does.
        if _step("math", "curve", lambda: curve_request(text), off) and not _step(
            "physics", "extract", lambda: extract_physics_intent(text) is not None, off
        ):
            return SubjectReading("math", "curve_to_math")
        return SubjectReading("physics", "physics")
    from app.modules.physics import is_symbol_givens_request

    # Symbol givens with units ("P = 200 W, t = 10 s, find W") are physics even
    # when no catalog law binds; algebra would read W and s as unknowns.
    if _step("physics", "givens", lambda: is_symbol_givens_request(text), off):
        return SubjectReading("physics", "physics_givens")
    # A pH, Ka or molarity question chemistry could not close is still not algebra: maths
    # would read the x of "1.8 x 10^-5" as its unknown and verify nonsense. With chemistry's
    # reader broken, its symbols and amounts still keep the line from maths, with no subject.
    if chemistry_enabled and "chemistry" in off and chemistry_marked(text):
        return SubjectReading(None, "chemistry_shaped")
    if chemistry_enabled and _step("chemistry", "shaped", lambda: chemistry_shaped(text), off):
        return SubjectReading("chemistry", "chemistry_shaped")
    if _step(
        "math",
        "needs",
        lambda: needs_symbolic_math(text, has_image_attachment=has_image_attachment),
        off,
    ):
        # A scatter plot of the user's own numbers is a chart, not an unverified maths
        # turn whose note forbids drawing it ("Here's your scatter plot", and none).
        if _step("math", "chart", lambda: names_chart_not_curve(text), off):
            return SubjectReading(None, "chart")
        return SubjectReading("math", "math")
    if not chemistry_enabled:
        return SubjectReading(None, "chemistry_off")
    if _step("chemistry", "question", lambda: is_chemistry_question(text), off):
        return SubjectReading("chemistry", "chemistry_question")
    return SubjectReading(None, "none")
