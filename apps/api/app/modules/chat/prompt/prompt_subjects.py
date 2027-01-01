"""Each subject's prompt hints. The subject owns them; chat states them.

A subject's adapter (``services/subjects/registry``) carries its hints (``SubjectHints``).
Statistics has no module yet: chat's ``continuation_subject`` names it, so its one hint
stays in ``prompt_constants/format.py`` until a module owns it.
"""

from __future__ import annotations

from app.core.config import Settings
from app.core.readings import read_off_loop
from app.modules.chat.prompt_constants import (
    MATH_FENCE_SAFETY_HINT,
    STATISTICS_PRESENTATION_HINT,
    VERIFIED_SOLVE_SAFETY_HINT,
)
from app.services.subject_hints import SubjectHints
from app.services.subjects.registry import SUBJECTS

# Every registered subject's, in the registry's order, then chat's own: the leak pass joins
# the rules as listed (``prompt_rule_text``).
SUBJECT_HINTS: dict[str, SubjectHints] = {
    **{adapter.name: adapter.hints for adapter in SUBJECTS},
    "statistics": SubjectHints(lambda _short: (STATISTICS_PRESENTATION_HINT,)),
}


def subject_presentation_hints(subject: str | None, *, short: bool) -> list[str]:
    """A subject's hints after the shared verified-solve rule; no subject gets maths ink."""
    hints = SUBJECT_HINTS.get(subject or "")
    if hints is None:
        return [MATH_FENCE_SAFETY_HINT]
    ink = [MATH_FENCE_SAFETY_HINT] if hints.shared_math_ink else []
    return [VERIFIED_SOLVE_SAFETY_HINT, *hints.presentation(short), *ink]


def subject_closing_hints(subject: str | None) -> tuple[str, ...]:
    """A subject's reply policy. It comes late, so the detail it allows wins."""
    hints = SUBJECT_HINTS.get(subject or "")
    return hints.closing if hints else ()


async def measurement_hint(
    settings: Settings, line: str, previous: str | None = None
) -> str | None:
    """Data on this line take precedence. A replacement set must never borrow an older fit."""
    measure = SUBJECT_HINTS["physics"].measurement_note
    if not measure:
        return None
    for source in (line, previous):
        if source and len(source) <= 4000 and source.count(",") + source.count(";") >= 4:
            return await read_off_loop(
                measure, source, timeout=settings.subject_read_timeout_seconds
            )
    return None
