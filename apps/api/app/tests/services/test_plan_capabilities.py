"""Model choice by capability and health: photos, backups, failing providers, JSON asks."""

from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest

from app.core.config import Settings
from app.models import model_catalog
from app.modules.billing import plan as plan_service
from app.modules.chat.model_routing import choice as model_choice
from app.modules.chat.model_routing import route as routing

_SETTINGS = Settings(mock_llm_enabled=True, openrouter_api_key="")
_HARD = "plan a zero-downtime migration of a monolith Postgres schema to sharded tables"


def _User(plan: str = "pro") -> Any:
    """A stand-in for the ORM user: the plan is all routing reads."""
    return SimpleNamespace(plan=plan)


def _only(monkeypatch: pytest.MonkeyPatch, *pool: str) -> None:
    """The plan's other models are gone (no key, or out of the catalog)."""
    for module in (plan_service, model_choice):
        monkeypatch.setattr(module, "model_pool", lambda *_: list(pool))


def _blind(monkeypatch: pytest.MonkeyPatch, *aliases: str) -> None:
    """Stand-ins that read no image, each on a model of its own."""
    for alias in aliases:
        entry = replace(
            model_catalog.get(alias), supports_vision=False, model=f"openrouter/test/{alias}"
        )
        monkeypatch.setitem(model_catalog._BY_ID, alias, entry)


def test_unhealthy_first_choice_is_skipped_for_a_healthy_strong_model() -> None:
    """R4.10: DeepSeek is failing, under both its names (a breaker is its model's); Auto's
    hard lane takes the strongest model left, Claude Haiku 5.5."""
    user = _User()
    failing = frozenset({"smart-chat", "everyday-chat"})
    assert model_choice.resolve_user_model(user, _HARD, _SETTINGS) == "smart-chat"
    resolved = model_choice.resolve_user_model(user, _HARD, _SETTINGS, unhealthy=failing)
    assert resolved == "free-chat"
    everyday = model_choice.resolve_user_model(
        user, "hi there", _SETTINGS, unhealthy=frozenset({"everyday-chat"})
    )
    assert everyday != "everyday-chat"
    assert model_catalog.get(everyday).tier in {"fast", "standard"}


def test_a_degraded_model_beats_none(monkeypatch: pytest.MonkeyPatch) -> None:
    user = _User()
    _only(monkeypatch, "smart-chat")
    assert (
        model_choice.resolve_user_model(user, _HARD, _SETTINGS, unhealthy=frozenset({"smart-chat"}))
        == "smart-chat"
    )


def test_an_explicit_pick_is_kept_even_when_unhealthy() -> None:
    user = _User()
    picked = model_choice.resolve_user_model_override(
        user, "smart-chat", "hi", _SETTINGS, unhealthy=frozenset({"smart-chat"})
    )
    assert picked == "smart-chat"


def test_photo_turn_backups_all_read_images() -> None:
    """R4.13: a photo turn's backups can read the photo; the everyday model is vision-chat's own."""
    fallbacks = plan_service.chat_fallback_models(_User(), _SETTINGS, "vision-chat")
    assert fallbacks
    assert all(model_catalog.reads_images(alias) for alias in fallbacks)
    assert "everyday-chat" not in fallbacks


def test_photo_turn_with_no_image_reader_left_uses_the_photo_backup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The audit's probe: a pool with no other model that reads images."""
    user = _User()
    _only(monkeypatch, "smart-chat", "everyday-chat")
    _blind(monkeypatch, "smart-chat", "everyday-chat")
    assert plan_service.chat_fallback_models(user, _SETTINGS, "vision-chat") == [
        "fallback-vision-model"
    ]
    # A text turn keeps its usual backups.
    assert plan_service.chat_fallback_models(user, _SETTINGS, "smart-chat") == ["everyday-chat"]


def test_an_image_turn_on_an_explicit_reader_backs_up_to_readers() -> None:
    fallbacks = plan_service.chat_fallback_models(
        _User(), _SETTINGS, "free-chat", needs_vision=True
    )
    assert fallbacks
    assert all(model_catalog.reads_images(alias) for alias in fallbacks)


def test_photo_backup_never_repeats_the_primary_model(monkeypatch: pytest.MonkeyPatch) -> None:
    _only(monkeypatch, "smart-chat")
    _blind(monkeypatch, "smart-chat")
    fallbacks = plan_service.chat_fallback_models(
        _User(),
        _SETTINGS,
        "fallback-vision-model",
        needs_vision=True,
    )
    assert fallbacks == []


@pytest.mark.parametrize(
    "routed, explicit, expected",
    [
        # An explicit pick that reads images keeps the photo turn.
        ("free-chat", True, "free-chat"),
        ("everyday-chat", True, "everyday-chat"),
        ("smart-chat", True, "smart-chat"),
        # One that cannot goes to the photo lane.
        ("tiebreak-model", True, "vision-chat"),
        # Pro's lanes read the photo themselves, on the one model they share.
        ("everyday-chat", False, "everyday-chat"),
        ("smart-chat", False, "smart-chat"),
        # Already on the photo lane: stays.
        ("vision-chat", False, "vision-chat"),
    ],
)
def test_image_turn_model(routed: str, explicit: bool, expected: str) -> None:
    assert plan_service.image_turn_model(_User(), _SETTINGS, routed, explicit=explicit) == expected


@pytest.mark.parametrize(
    "routed, expected",
    [
        # Free's hard lane, and a "Try again" moved to it: Claude Haiku 5.5 reads the photo
        # and thinks (review of #2904: it is fast tier, and a tier gate sent it to the photo
        # lane, which does not think).
        ("free-chat", "free-chat"),
        # Free's everyday and maths lanes read the photo themselves, never moved to Haiku.
        ("everyday-chat", "everyday-chat"),
    ],
)
def test_a_free_photo_turn_on_a_thinking_lane_keeps_a_model_that_thinks(
    routed: str, expected: str
) -> None:
    free = _User(plan="free")
    assert plan_service.image_turn_model(free, _SETTINGS, routed, explicit=False) == expected


def test_image_turn_model_skips_an_unhealthy_reader() -> None:
    assert (
        plan_service.image_turn_model(
            _User(), _SETTINGS, "smart-chat", explicit=False, unhealthy=frozenset({"smart-chat"})
        )
        == "free-chat"
    )


@pytest.mark.parametrize(
    "routed, explicit",
    [("everyday-chat", False), ("vision-chat", False), ("tiebreak-model", True)],
)
def test_a_photo_turn_skips_an_open_photo_lane(routed: str, explicit: bool) -> None:
    """The photo lane shares the everyday lane's model, and its breaker: while it is
    open, a photo goes straight to the backup it would have fallen back to."""
    open_lane = frozenset({"everyday-chat", "smart-chat", "vision-chat"})
    backups = plan_service.chat_fallback_models(
        _User(), _SETTINGS, "vision-chat", unhealthy=open_lane, needs_vision=True
    )
    model = plan_service.image_turn_model(
        _User(), _SETTINGS, routed, explicit=explicit, unhealthy=open_lane
    )
    assert model == backups[0]
    assert model not in open_lane and model_catalog.reads_images(model)


def test_is_explicit_pick() -> None:
    assert plan_service.is_explicit_pick("smart-chat")
    assert not plan_service.is_explicit_pick("auto")
    assert not plan_service.is_explicit_pick(None)
    assert not plan_service.is_explicit_pick("")


def test_a_json_ask_avoids_a_model_without_json_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    """R4.9: the output format is a routing input. A maths lane on a model whose JSON mode
    is unconfirmed (GLM 5.2's, until 2026-11-10) hands a JSON ask to one that has it."""
    lane = model_catalog.ROUTING.math
    real_get = model_catalog.get
    unconfirmed = replace(real_get(lane), json_mode=False)
    monkeypatch.setattr(
        model_catalog,
        "get",
        lambda model_id: unconfirmed if model_id == lane else real_get(model_id),
    )
    ask = "solve x^2 - 4 = 0 and give me the roots as valid JSON"
    pool = [model.id for model in model_catalog.selectable_models()]
    assert routing.resolve_alias_in_pool("auto", "solve x^2 - 4 = 0", pool) == lane
    assert model_catalog.get(lane).json_mode is False
    resolved = routing.resolve_alias_in_pool("auto", ask, pool)
    assert resolved != lane
    assert model_catalog.get(resolved).json_mode is True


def test_a_json_ask_keeps_the_pool_when_no_model_has_json_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    no_json = {m.id: replace(m, json_mode=False) for m in model_catalog.CATALOG}
    monkeypatch.setattr("app.models.model_catalog._BY_ID", no_json)
    pool = ["everyday-chat", "smart-chat"]
    assert routing.resolve_alias_in_pool("auto", "list the planets as JSON", pool) in pool
