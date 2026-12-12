"""A model's delete with no confidence is still a delete (QA chat, 2026-12-11)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.modules.memory.schemas import MemoryFactOp, MemoryFactUpdateResult

_SOCCER = "User has soccer practice on Wednesdays from 5 PM to 7 PM"


@pytest.mark.parametrize("op", ["delete", "mute"])
def test_a_delete_with_no_confidence_is_kept(op: str) -> None:
    kept = MemoryFactOp.model_validate({"op": op, "match_text": _SOCCER, "topic": "schedule"})
    assert kept.op == "delete" and kept.confidence == 1.0 and kept.match_text == _SOCCER


def test_the_forget_reply_keeps_its_delete() -> None:
    """ "forget the soccer thing actually": the memory model's whole reply."""
    result = MemoryFactUpdateResult.salvage_partial(
        {"ops": [{"op": "delete", "match_text": _SOCCER}], "reply": "Done."}
    )
    assert result is not None and result.dropped == 0
    assert [op.match_text for op in result.ops] == [_SOCCER]


def test_an_add_still_needs_its_confidence() -> None:
    with pytest.raises(ValidationError):
        MemoryFactOp.model_validate({"op": "add", "text": "User plays soccer"})
