"""A fact op the model types loosely is kept, typed by its topic; a dropped op is counted."""

from __future__ import annotations

from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.modules.memory import instruct as instruct_service
from app.modules.memory.schemas import MemoryFactOp, MemoryFactUpdateResult, MemoryUpdate
from app.tests.modules.memory.test_instruct import _patches


@pytest.mark.parametrize(
    ("op", "kind"),
    [
        ({"topic": "goals"}, "focus"),  # no type: the topic's
        ({"type": "goal"}, "focus"),  # a word for a type
        ({"type": "goal", "topic": "preferences"}, "preference"),  # the topic wins
        # An area is no topic (2026-11-28): the op keeps its own type.
        ({"type": "hobby", "topic": "area:recall"}, "fact"),
        ({"type": "project", "topic": "area:recall"}, "project"),
        ({"type": "Preference"}, "preference"),
        ({"type": "hobby"}, "fact"),
        ({}, "fact"),
    ],
)
def test_a_loosely_typed_op_is_kept(op: dict[str, str], kind: str) -> None:
    parsed = MemoryFactOp.model_validate(
        {"op": "add", "text": "User is training for a marathon", "confidence": 0.9, **op}
    )
    assert parsed.type == kind


@pytest.mark.parametrize(
    ("raw", "topic"),
    [("area:lake-tana", None), ("Area:Lunch", None), (" Goals ", "goals"), ("hobbies", None)],
)
def test_an_op_names_only_a_fixed_topic(raw: str, topic: str | None) -> None:
    """A page per subject ("Lake Tana", "Lunch") is gone (owner, 2026-11-28)."""
    parsed = MemoryFactOp.model_validate(
        {"op": "add", "text": "User plans a fishing company", "confidence": 0.9, "topic": raw}
    )
    assert parsed.topic == topic


def test_salvage_counts_every_op_it_could_not_keep() -> None:
    result = MemoryFactUpdateResult.salvage_partial(
        {
            "ops": [
                {"op": "add", "text": "User likes tea", "confidence": 0.9},
                {"op": "add", "text": "no confidence"},
                "not an op",
            ],
            "reply": "Saved three things.",
        }
    )
    assert result is not None and len(result.ops) == 1 and result.dropped == 2
    assert "dropped" not in MemoryFactUpdateResult.model_json_schema()["properties"]


def test_salvage_drops_an_op_whose_date_runs_past_the_calendar() -> None:
    # "Monday, December 31, 9999" pushes a weekday past year 9999: OverflowError in a validator.
    late = {"op": "add", "text": "Back on Monday, December 31, 9999", "quote": "back monday"}
    result = MemoryFactUpdateResult.salvage_partial(
        {
            "ops": [
                {"op": "add", "text": "User likes tea", "confidence": 0.9},
                late | {"confidence": 0.9},
            ]
        }
    )
    assert result is not None and len(result.ops) == 1 and result.dropped == 1


@pytest.mark.asyncio
async def test_an_edit_whose_ops_were_all_dropped_says_nothing_changed() -> None:
    # The model said it added the goal, but its op did not validate.
    result = MemoryFactUpdateResult.salvage_partial(
        {"ops": [{"op": "add", "text": "Run a marathon"}], "reply": "Added your goal."}
    )
    assert result is not None
    with _patches(result=result) as (apply, _instruct, _release):
        outcome = await instruct_service.apply_memory_instruction(
            Settings(), user_id=uuid4(), instruction="Remember my goal is a marathon"
        )
    assert outcome.applied == 0 and outcome.dropped == 1
    assert outcome.reply == instruct_service.NOTHING_CHANGED_REPLY
    apply.assert_not_awaited()


@pytest.mark.parametrize("status", ["superseded", "muted", "active"])
def test_a_fact_status_cannot_be_set_by_hand(status: str) -> None:
    """The Memory page neither mutes nor unmutes (owner, 2026-12-05): an edit is words only."""
    with pytest.raises(ValidationError):
        MemoryUpdate.model_validate({"status": status})
    with pytest.raises(ValidationError):
        MemoryUpdate.model_validate({"text": "User likes tea", "status": status})
    assert MemoryUpdate.model_validate({"text": "User likes tea"}).text == "User likes tea"
