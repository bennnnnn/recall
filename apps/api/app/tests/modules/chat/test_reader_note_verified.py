"""A turn carrying a verified solve sends no scan-layout note: its reply is the worked
layout its subject's policy states (``turn_prep.augment``)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from app.core.config import Settings
from app.modules.chat.message_notes import without_reader_note
from app.modules.chat.prompt_constants.care import DISTRESS_RULE
from app.modules.chat.prompt_constants.format import READER_NOTE
from app.modules.chat.turn_prep.augment import for_the_solve
from app.modules.chat.turn_trace import begin_turn_trace
from app.services.solving import VerifiedPhysicsBlock, VerifiedSolveBlock


def test_the_reader_note_goes_and_the_other_notes_stay() -> None:
    messages = [
        {"role": "system", "content": "rules"},
        {"role": "user", "content": "solve 2x + 5 = 17"},
        {"role": "system", "content": f"clock\n\n{READER_NOTE}\n\n{DISTRESS_RULE}"},
        {"role": "user", "content": "solve 2x + 5 = 17"},
    ]
    out = without_reader_note(messages)
    assert out[2]["content"] == f"clock\n\n{DISTRESS_RULE}"
    assert out[:2] == messages[:2] and out[3] == messages[3]


def test_a_user_line_quoting_the_note_keeps_it() -> None:
    messages = [{"role": "user", "content": READER_NOTE}]
    assert without_reader_note(messages) == messages


def test_a_message_holding_only_the_note_goes() -> None:
    messages = [{"role": "system", "content": READER_NOTE}, {"role": "user", "content": "hi"}]
    assert without_reader_note(messages) == [{"role": "user", "content": "hi"}]


def _turn() -> list[dict[str, str]]:
    return [
        {"role": "system", "content": "rules"},
        {"role": "system", "content": f"clock\n\n{READER_NOTE}"},
        {"role": "user", "content": "solve 2x + 5 = 17"},
    ]


_SOLVED = VerifiedSolveBlock(text="x = 6", subject="math", display_answer="x = 6")
# "Show the forces on a hanging mass": a picture and no result; its reply is prose.
_PICTURE = VerifiedPhysicsBlock(text="forces", subject="physics")


@pytest.mark.parametrize(
    ("verified", "asks_more", "note_kept"),
    [
        (_SOLVED, False, False),
        # "Solve 2x + 5 = 17 and explain what an equation is": the explanation is laid out.
        (_SOLVED, True, True),
        (None, False, True),
        (_PICTURE, False, True),
    ],
)
def test_only_a_verified_result_alone_drops_the_note_and_says_so(
    verified: VerifiedSolveBlock | None, asks_more: bool, note_kept: bool
) -> None:
    trace = begin_turn_trace("test")
    out = for_the_solve(_turn(), verified, asks_more=asks_more)
    assert any(READER_NOTE in message["content"] for message in out) is note_kept
    assert ("subject.no_reader_note" in trace.prompt_rules) is not note_kept


@pytest.mark.asyncio
@pytest.mark.parametrize(("verified", "note_kept"), [(_SOLVED, False), (None, True)])
async def test_the_turns_augmentation_drops_the_note_for_a_verified_solve(
    verified: VerifiedSolveBlock | None, note_kept: bool
) -> None:
    from app.modules.chat.prompt.prompt_builder import SubjectFetch
    from app.modules.chat.turn_prep import augment
    from app.modules.chat.turn_prep.followups import SubjectFollowup

    solve = "solve 2x + 5 = 17"

    async def fetch(*_args: Any, **_kwargs: Any) -> SubjectFetch:
        return SubjectFetch(
            subject_block="MATH NOTE",
            verified=verified,
            solver_unverified=False,
            unverified_subject=None,
            direct_text=None,
        )

    request = SimpleNamespace(
        content=solve, has_image_attachment=False, image_math_extract=None, on_status=None
    )
    identity = SimpleNamespace(
        mode=SimpleNamespace(
            lightweight=False, minimal_personal=False, day_planning=False, rich_context=True
        ),
        geo=SimpleNamespace(ambiguous_nearby=False),
        user=SimpleNamespace(locale="en"),
    )
    with patch.object(augment, "fetch_subject", fetch):
        got = await augment.gather_and_inject(
            request,  # type: ignore[arg-type]
            identity,  # type: ignore[arg-type]
            Settings(),
            AsyncMock(),
            [
                {"role": "system", "content": f"clock\n\n{READER_NOTE}"},
                {"role": "user", "content": solve},
            ],
            SubjectFollowup(),
            instant_reply=None,
        )
    assert any(READER_NOTE in message["content"] for message in got.prompt_messages) is note_kept
