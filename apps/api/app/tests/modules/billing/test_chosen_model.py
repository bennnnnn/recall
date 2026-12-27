"""The plan alone decides a user's models: nobody chooses them (owner, 2026-12-27)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from app.core.config import Settings
from app.models.schemas.auth import UserOut, UserUpdate
from app.modules.account.export import _PROFILE_FIELDS
from app.modules.billing import plan
from app.modules.chat.model_routing.choice import resolve_user_model_override

_SETTINGS = Settings(mock_llm_enabled=True, openrouter_api_key="")
_HARD = "prove that the square root of 2 is irrational"


@pytest.mark.parametrize("plan_id", ["free", "pro"])
@pytest.mark.parametrize("saved", [["free-chat"], ["smart-chat"], ["auto", "free-chat"], []])
def test_models_an_account_once_switched_on_or_off_change_nothing(
    plan_id: str, saved: list[str]
) -> None:
    """The page is gone, so a saved Auto off would have left the account on one model for good."""
    fresh: Any = SimpleNamespace(plan=plan_id, enabled_models=None)
    once: Any = SimpleNamespace(plan=plan_id, enabled_models=saved)
    assert plan.model_pool(once, _SETTINGS) == plan.model_pool(fresh, _SETTINGS)
    for ask in ("hi", _HARD):
        assert resolve_user_model_override(
            once, None, ask, _SETTINGS
        ) == resolve_user_model_override(fresh, None, ask, _SETTINGS)


def test_the_profile_and_its_update_name_no_model() -> None:
    for name in ("enabled_models", "default_model"):
        assert name not in UserOut.model_fields | UserOut.model_computed_fields
        assert name not in UserUpdate.model_fields
        assert name not in _PROFILE_FIELDS


@pytest.mark.parametrize(
    ("plan_id", "named", "kept"),
    [
        ("free", "smart-chat", None),  # Pro's: the turn routes as Auto
        ("free", "free-chat", "free-chat"),
        ("pro", "smart-chat", "smart-chat"),
        ("free", "title-model", "title-model"),  # no chat model: still refused downstream
        ("free", "auto", "auto"),
        ("free", None, None),
    ],
)
def test_a_named_model_the_plan_dropped_is_auto(
    plan_id: str, named: str | None, kept: str | None
) -> None:
    user: Any = SimpleNamespace(plan=plan_id)
    assert plan.pick_for_plan(user, named, Settings()) == kept
