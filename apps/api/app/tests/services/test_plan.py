"""Tests for app.modules.billing.plan — plan gates and model pools."""

from typing import Any

import pytest

from app.core.config import Settings
from app.exceptions import UnknownModelOverrideError
from app.models import model_catalog
from app.models.routing_lanes import ROUTING
from app.modules.billing import plan as plan_service
from app.modules.chat.model_routing import choice as model_choice
from app.modules.chat.model_routing.thinking import thinks_on_escalate
from app.tests.fakes import make_user


class FakeUser:
    plan = "free"
    enabled_models: list[str] | None = None


class ProUser(FakeUser):
    plan = "pro"
    enabled_models = ["auto", "free-chat", "smart-chat"]


class ManualUser(FakeUser):
    enabled_models = ["free-chat"]


def test_free_pool_uses_cheapest_models():
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    pool = plan_service.free_pool(settings)
    assert "free-chat" in pool
    assert "smart-chat" not in pool


def test_free_user_auto_routes_within_pool():
    user = FakeUser()
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    resolved = model_choice.resolve_user_model(user, "explain quantum physics", settings)
    assert resolved in plan_service.free_pool(settings)


def test_pro_user_respects_enabled_models():
    user = ProUser()
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    assert model_choice.resolve_user_model(user, "hi", settings) == "free-chat"
    user.enabled_models = ["auto", "smart-chat"]
    assert model_choice.resolve_user_model(user, "hi", settings) == "smart-chat"


def test_pro_user_auto_can_pick_smart():
    user = ProUser()
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    resolved = model_choice.resolve_user_model(user, "debug this crash", settings)
    assert resolved == "smart-chat"


def test_pro_user_auto_keeps_an_active_lesson_on_enabled_fast_lane():
    user = ProUser()
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    resolved = model_choice.resolve_user_model(
        user,
        "Bad bdbd head hdjjd jdjdd",
        settings,
        lesson_active=True,
    )
    # This fixture intentionally enables only free-chat + smart-chat. The
    # preferred Gemini teaching alias is absent, so honor Settings and choose
    # the remaining fast-tier model rather than silently re-enabling Gemini.
    assert resolved == "free-chat"


def test_manual_mode_uses_fixed_model():
    user = ManualUser()
    user.plan = "pro"
    user.enabled_models = ["free-chat"]
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    assert model_choice.resolve_user_model(user, "explain gravity", settings) == "free-chat"


def test_is_auto_enabled_defaults_true():
    user = FakeUser()
    assert plan_service.is_auto_enabled(user, Settings()) is True


def test_free_user_can_customize_enabled_models():
    user = FakeUser()
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    cleaned = plan_service.validate_enabled_models_for_update(
        user,
        ["auto", "free-chat"],
        settings,
    )
    assert cleaned == ["auto", "free-chat"]


def test_validate_enabled_models_rejects_pro_model_on_free_plan():
    user = FakeUser()
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    cleaned = plan_service.validate_enabled_models_for_update(
        user,
        ["auto", "smart-chat", "free-chat"],
        settings,
    )
    assert cleaned == ["auto", "free-chat"]


def test_override_uses_requested_model_when_allowed():
    user = ProUser()
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    resolved = model_choice.resolve_user_model_override(user, "smart-chat", "hi", settings)
    assert resolved == "smart-chat"


def test_override_falls_back_when_alias_is_auto():
    user = ProUser()
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    # "auto" should not be returned as-is; it routes within the pool.
    resolved = model_choice.resolve_user_model_override(user, "auto", "hi", settings)
    assert resolved in plan_service.model_pool(user, settings)


def test_a_pro_model_named_on_the_free_plan_routes_as_auto():
    """After Pro ends, a phone that still names a Pro model gets an answer from the plan's
    models, never ``unknown_model`` on every message (security review, 2026-11-25)."""
    user = FakeUser()  # free plan
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    resolved = model_choice.resolve_user_model_override(user, "smart-chat", "hi", settings)
    assert resolved == model_choice.resolve_user_model(user, "hi", settings)
    assert resolved in plan_service.free_pool(settings)


def test_override_none_falls_back_to_resolve_user_model():
    user = ProUser()
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    resolved = model_choice.resolve_user_model_override(user, None, "hi", settings)
    assert resolved == model_choice.resolve_user_model(user, "hi", settings)


def test_override_rejects_disabled_in_enabled_models():
    """A pro user who disabled smart-chat in Settings can't override to it."""
    user = ProUser()
    user.enabled_models = ["auto", "free-chat"]  # smart-chat disabled
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    with pytest.raises(UnknownModelOverrideError, match="smart-chat"):
        model_choice.resolve_user_model_override(user, "smart-chat", "hi", settings)


def test_override_unknown_alias_raises():
    user = ProUser()
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    with pytest.raises(UnknownModelOverrideError, match="not-a-model"):
        model_choice.resolve_user_model_override(user, "not-a-model", "hi", settings)


def test_override_allowed_when_enabled_models_is_none():
    """Default user (enabled_models=None) keeps the full plan pool."""
    user = ProUser()
    user.enabled_models = None
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    resolved = model_choice.resolve_user_model_override(user, "smart-chat", "hi", settings)
    assert resolved == "smart-chat"


def test_regenerate_auto_reuses_prior_assistant_model():
    """auto + a prior smart-chat reply → regenerate reuses smart-chat, not re-route."""
    user = ProUser()
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    # "debug this crash" auto-routes to smart-chat; regenerate should reuse it
    # even though the picker sent "auto" (which would otherwise re-run routing).
    resolved = model_choice.resolve_regenerate_model(
        user, "auto", "debug this crash", "smart-chat", settings
    )
    assert resolved == "smart-chat"


def test_regenerate_explicit_override_beats_prior_model():
    """An explicit concrete pick wins over the prior assistant model."""
    user = ProUser()
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    resolved = model_choice.resolve_regenerate_model(
        user, "free-chat", "debug this crash", "smart-chat", settings
    )
    assert resolved == "free-chat"


def test_regenerate_routes_a_model_the_plan_dropped_as_auto():
    user = FakeUser()  # free plan
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    resolved = model_choice.resolve_regenerate_model(
        user, "smart-chat", "hi", "free-chat", settings
    )
    assert resolved in plan_service.free_pool(settings)


def test_regenerate_auto_falls_back_when_prior_model_unavailable():
    """If the prior model is no longer in the pool (e.g. downgrade), re-route."""
    user = FakeUser()  # free plan — smart-chat not allowed
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    resolved = model_choice.resolve_regenerate_model(user, "auto", "hi", "smart-chat", settings)
    assert resolved != "smart-chat"
    assert resolved in plan_service.free_pool(settings)


def test_regenerate_auto_falls_back_when_prior_model_disabled():
    """Pro user disabled smart-chat after the first reply → regenerate re-routes."""
    user = ProUser()
    user.enabled_models = ["auto", "free-chat"]  # smart-chat disabled
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    resolved = model_choice.resolve_regenerate_model(
        user, "auto", "debug this crash", "smart-chat", settings
    )
    assert resolved != "smart-chat"
    assert resolved in plan_service.model_pool(user, settings)


def test_regenerate_auto_none_prior_falls_back_to_routing():
    """No prior assistant model (e.g. first turn failed) → normal routing."""
    user = ProUser()
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    resolved = model_choice.resolve_regenerate_model(
        user, "auto", "debug this crash", None, settings
    )
    assert resolved == model_choice.resolve_user_model(user, "debug this crash", settings)


def test_regenerate_auto_prior_is_auto_falls_back_to_routing():
    """If the stored prior model is itself "auto" (shouldn't happen), re-route."""
    user = ProUser()
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    resolved = model_choice.resolve_regenerate_model(
        user, "auto", "debug this crash", "auto", settings
    )
    assert resolved == model_choice.resolve_user_model(user, "debug this crash", settings)


def test_regenerate_ignores_pro_prior_model_on_free_plan():
    """Free user can't reuse a pro-only prior model — falls back to free pool."""
    user = FakeUser()
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    resolved = model_choice.resolve_regenerate_model(user, "auto", "hi", "smart-chat", settings)
    assert resolved != "smart-chat"
    assert resolved in plan_service.free_pool(settings)


def test_chat_fallback_models_skips_primary_and_respects_pool():
    user = ProUser()
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    fallbacks = plan_service.chat_fallback_models(user, settings, "smart-chat")
    assert "smart-chat" not in fallbacks
    assert fallbacks
    assert fallbacks[0] in plan_service.model_pool(user, settings)


def test_chat_fallback_models_empty_when_only_one_model():
    user = ManualUser()
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    assert plan_service.chat_fallback_models(user, settings, "free-chat") == []


def test_free_user_hard_question_uses_strongest_in_pool():
    """Auto on a hard ask used to keep free-chat because the free pool has
    no smart-tier model and the miss fell through to cheapest. Use the
    strongest remaining alias instead (every Free model is fast: the dearest, Claude Haiku
    5.5)."""
    user = FakeUser()
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    resolved = model_choice.resolve_user_model(user, "prove p = np", settings)
    pool = plan_service.free_pool(settings)
    assert resolved in pool
    assert model_catalog.tier_rank(model_catalog.get(resolved)) == max(
        model_catalog.tier_rank(model_catalog.get(mid)) for mid in pool
    )


def test_chat_fallback_models_prefer_nearby_tier_not_cheapest():
    """A dead smart-chat used to fail over to the cheapest aliases first. Behind a reasoning
    lane a model that thinks comes first (review of #2904: by price alone a hard turn fell to
    two models that do not think), then the nearest tier, then the cheapest."""
    user = ProUser()
    user.enabled_models = None
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    fallbacks = plan_service.chat_fallback_models(user, settings, "smart-chat")
    assert fallbacks
    assert "smart-chat" not in fallbacks
    assert fallbacks[0] == "free-chat"
    assert thinks_on_escalate(fallbacks[0])
    # Behind the everyday lane its own backup comes first, Claude Haiku 5.5 (owner,
    # 2026-12-10), on every plan.
    for plan in ("free", "pro"):
        backups = plan_service.chat_fallback_models(_plan(plan), settings, ROUTING.everyday)
        assert backups[0] == ROUTING.everyday_backup


def _plan(plan: str, enabled_models: list[str] | None = None) -> Any:
    return make_user(plan=plan, enabled_models=enabled_models)


_EVERYDAY = "hi, how is your day?"
# The stronger everyday model's switch on for Pro: off on every plan since 2026-12-10 (owner),
# the mechanism kept behind its setting.
_STRONG = Settings(mock_llm_enabled=True, openrouter_api_key="", strong_everyday_model_pro=True)


@pytest.mark.parametrize(
    ("plan", "everyday"),
    [
        ("free", model_catalog.auto_fast_alias()),
        # Pro's everyday turns run on HY4 Flash too (owner, 2026-12-10: banter eval).
        ("pro", model_catalog.auto_fast_alias()),
    ],
)
def test_auto_everyday_lane_follows_the_plan(plan: str, everyday: str) -> None:
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    assert model_choice.resolve_user_model(_plan(plan), _EVERYDAY, settings) == everyday


def test_the_stronger_everyday_switch_still_routes_pro_to_it() -> None:
    assert model_choice.resolve_user_model(_plan("pro"), _EVERYDAY, _STRONG) == (
        ROUTING.everyday_strong
    )


def test_pro_everyday_lane_holds_for_a_pool_saved_before_the_lane_changed() -> None:
    """Review, 2026-11-20: a Pro user who saved Settings → Models before HY4 Flash existed has
    no hy4-flash in the pool; their everyday turn picked Qwen3.7 Flash and, no longer the
    everyday alias, skipped Pro's stronger model. A lightweight "hi" did the same."""
    settings = _STRONG
    saved = ["qwen-4", "free-chat", "smart-chat"]
    user = _plan("pro", ["auto", *saved])
    for content in (_EVERYDAY, "hi"):
        assert model_choice.resolve_user_model(user, content, settings) == ROUTING.everyday_strong


def test_a_list_saved_before_hy4_gets_the_everyday_lanes_backup_not_the_cheapest() -> None:
    """Review of #2998: with no hy4-flash in a saved list, the everyday lane fell to the cheapest
    fast model (Qwen3.7 Flash); it goes to the lane's own backup."""
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    user = _plan("pro", ["auto", "qwen-4", "free-chat", "smart-chat"])
    for content in (_EVERYDAY, "hi"):
        assert model_choice.resolve_user_model(user, content, settings) == (ROUTING.everyday_backup)


def test_pro_try_again_on_an_earlier_everyday_reply_gets_pro_s_everyday_model() -> None:
    """A Qwen3.7 Flash reply from before 2026-11-20 (or a fallback) is an everyday reply."""
    settings = _STRONG
    resolved = model_choice.resolve_regenerate_model(
        _plan("pro"), None, _EVERYDAY, "qwen-4", settings
    )
    assert resolved == ROUTING.everyday_strong


def test_a_fast_model_that_thinks_is_not_the_everyday_tier(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Review, 2026-11-20: a fast model that thinks is never the everyday lane, so a turn
    that fell to it or a reply it wrote keeps it. A stand-in entry: the only fast model in
    the catalog that thinks is Pro's everyday model itself."""
    from dataclasses import replace

    from app.modules.chat.model_routing.choice import _is_everyday_tier

    thinker = replace(model_catalog.get("free-chat"), id="fast-thinker")
    monkeypatch.setitem(model_catalog._BY_ID, thinker.id, thinker)
    assert not _is_everyday_tier(thinker.id)
    assert _is_everyday_tier(model_catalog.auto_fast_alias())


def test_pro_hard_and_maths_turns_keep_their_lanes() -> None:
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    user = _plan("pro")
    assert model_choice.resolve_user_model(user, "debug this crash", settings) == (
        model_catalog.auto_smart_alias()
    )
    assert model_choice.resolve_user_model(user, "solve x^2 - 5x + 6 = 0", settings) == (
        model_catalog.auto_math_alias()
    )


@pytest.mark.parametrize(
    "content",
    [
        "solve x^2 - 5x + 6 = 0",
        "A 2 kg block slides down a 30 degree incline with friction coefficient 0.2 and "
        "then up a spring; explain each energy change",
    ],
)
def test_free_stem_turns_go_to_free_maths_lane(content: str) -> None:
    """With no read, the word rules send Free's maths and unsolved physics to Qwen3.7 Flash
    (the owner's call, 2026-11-11)."""
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    assert model_choice.resolve_user_model(_plan("free"), content, settings) == ROUTING.math_free


def test_paid_maths_turns_skip_frees_lane_when_deepseek_is_off() -> None:
    """A Pro user who switched DeepSeek off gets its backup, Claude Haiku 5.5, never Free's
    Qwen3.7."""
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    user = _plan("pro", ["auto", "qwen-4", "free-chat"])
    assert model_choice.resolve_user_model(user, "solve x^2 - 5x + 6 = 0", settings) == "free-chat"


def test_pro_everyday_falls_back_when_the_strong_model_is_off_or_failing() -> None:
    settings = _STRONG
    strong = ROUTING.everyday_strong
    switched_off = _plan("pro", ["auto", model_catalog.auto_fast_alias(), "smart-chat"])
    assert model_choice.resolve_user_model(switched_off, _EVERYDAY, settings) == (
        model_catalog.auto_fast_alias()
    )
    failing = model_choice.resolve_user_model(
        _plan("pro"), _EVERYDAY, settings, unhealthy=frozenset({strong})
    )
    assert failing != strong


def test_pro_everyday_keeps_a_photo_turn() -> None:
    settings = _STRONG
    strong = ROUTING.everyday_strong
    user = _plan("pro")
    assert plan_service.image_turn_model(user, settings, strong, explicit=False) == strong
    assert (
        plan_service.image_turn_model(
            user, settings, strong, explicit=False, unhealthy=frozenset({strong})
        )
        != strong
    )
    # Free routes to it for a hard turn or a regenerate: it reads the photo and thinks, so
    # it keeps the turn there too (review of #2904).
    assert plan_service.image_turn_model(_plan("free"), settings, strong, explicit=False) == strong


@pytest.mark.parametrize(
    ("plan", "expected"),
    [
        # Pro's everyday model never thinks either: "try again" moves to its maths lane.
        ("pro", ROUTING.math),
        # Free's maths lane is the everyday model, which never thinks: its backup does.
        ("free", ROUTING.math_backups[ROUTING.math_free]),
    ],
)
def test_regenerating_a_cheap_everyday_reply_follows_the_plan(plan: str, expected: str) -> None:
    """Review: "try again" on Pro reused the Qwen reply's model; on Free it repeated the same
    call with no thinking (MODEL-02, 2026-11-13)."""
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    resolved = model_choice.resolve_regenerate_model(
        _plan(plan), None, _EVERYDAY, model_catalog.auto_fast_alias(), settings
    )
    assert resolved == expected
    assert thinks_on_escalate(resolved)


def test_pro_try_again_without_its_stronger_everyday_model_moves_to_deepseek() -> None:
    """Pro switched its stronger everyday model off: the everyday reply came from the model
    that never thinks, so "try again" moves to the plan's maths lane, which does."""
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    everyday = model_catalog.auto_fast_alias()
    user = _plan("pro", ["auto", everyday, ROUTING.math])
    resolved = model_choice.resolve_regenerate_model(user, None, _EVERYDAY, everyday, settings)
    assert resolved == ROUTING.math
    assert thinks_on_escalate(resolved)


@pytest.mark.parametrize("plan", ["free", "pro"])
def test_a_regenerate_with_no_prior_model_also_thinks(plan: str) -> None:
    """The prior reply's model is gone (a failed first turn): routing picks again, then the
    regenerate moves to a model that thinks."""
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    resolved = model_choice.resolve_regenerate_model(_plan(plan), None, _EVERYDAY, None, settings)
    assert thinks_on_escalate(resolved)


@pytest.mark.parametrize("plan", ["free", "pro"])
def test_a_first_reply_keeps_its_everyday_lane(plan: str) -> None:
    """Only a regenerate moves: the first reply to an everyday line is unchanged."""
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    assert model_choice.resolve_user_model(_plan(plan), _EVERYDAY, settings) == (
        model_catalog.auto_fast_alias()
    )


def test_a_regenerate_passes_over_a_failing_thinking_model() -> None:
    """Pro's maths lane is cooling: the next of its lane that thinks answers, its backup."""
    from app.modules.chat.model_routing.thinking import escalation_model

    everyday = model_catalog.auto_fast_alias()
    lane = (ROUTING.math, ROUTING.math_backups[ROUTING.math])
    pool = [everyday, *lane]
    assert escalation_model(everyday, lane, pool) == ROUTING.math
    cooling = frozenset({ROUTING.math})
    resolved = escalation_model(everyday, lane, pool, cooling)
    assert resolved == ROUTING.math_backups[ROUTING.math]
    assert thinks_on_escalate(resolved)


def test_a_regenerate_keeps_a_model_the_user_chose() -> None:
    """With Auto off, the user's own model answers the regenerate, thinking or not."""
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    everyday = model_catalog.auto_fast_alias()
    user = _plan("pro", [everyday])
    resolved = model_choice.resolve_regenerate_model(user, None, _EVERYDAY, everyday, settings)
    assert resolved == everyday


def test_a_regenerate_with_only_non_thinking_models_keeps_its_model() -> None:
    """Auto on, but nothing in the pool thinks: the turn keeps its model."""
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    everyday = model_catalog.auto_fast_alias()
    user = _plan("free", ["auto", everyday])
    resolved = model_choice.resolve_regenerate_model(user, None, _EVERYDAY, everyday, settings)
    assert resolved == everyday


def test_the_strong_everyday_switch_is_read_per_plan() -> None:
    off = Settings(mock_llm_enabled=True, openrouter_api_key="", strong_everyday_model_pro=False)
    assert model_choice.resolve_user_model(_plan("pro"), _EVERYDAY, off) == (
        model_catalog.auto_fast_alias()
    )


_SETTINGS = Settings(mock_llm_enabled=True, openrouter_api_key="")
_AMHARIC = "ሰላም፣ ዛሬ ምን ልበላ? ቀላል ምግብ ንገረኝ።"


def test_an_amharic_everyday_lane_moves_to_haiku() -> None:
    """HY4 Flash wrote Amharic with Burmese and Chinese letters in it (judged 4.9 of 10):
    Amharic everyday turns go to Claude Haiku 5.5 (the owner's pick, 2026-12-14)."""
    haiku = ROUTING.everyday_by_language["am"]
    fast = model_catalog.auto_fast_alias()
    assert model_catalog.get(haiku).label == "Claude Haiku 5.5"
    assert model_choice.everyday_for_language(fast, _AMHARIC, [fast, haiku]) == haiku
    # Any other language stays on the everyday model.
    assert model_choice.everyday_for_language(fast, _EVERYDAY, [fast, haiku]) == fast


def test_the_word_rules_never_move_a_turn_for_its_language() -> None:
    """Only the read's lane moves (review 2 of #3044): the rules' pick also feeds the photo
    lane, which an Amharic caption must keep."""
    fast = model_catalog.auto_fast_alias()
    for plan in ("free", "pro"):
        assert model_choice.resolve_user_model(_plan(plan), _AMHARIC, _SETTINGS) == fast


def test_amharic_stays_put_when_haiku_is_off_or_failing() -> None:
    haiku = ROUTING.everyday_by_language["am"]
    fast = model_catalog.auto_fast_alias()
    off = model_choice.everyday_for_language(fast, _AMHARIC, [fast, "smart-chat"])
    assert off == fast
    failing = model_choice.everyday_for_language(fast, _AMHARIC, [fast, haiku], frozenset({haiku}))
    assert failing == fast
    # A hard or maths lane is never moved, Free's thinking-free maths lane included.
    for lane in ("smart-chat", ROUTING.math_free):
        assert model_choice.everyday_for_language(lane, _AMHARIC, [haiku, lane]) == lane
