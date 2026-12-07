import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.models import model_catalog
from app.models.schemas import ChatCreate, UserUpdate
from app.services import model_health


def test_selectable_models_count():
    models = model_catalog.selectable_models()
    ids = {m.id for m in models}
    # Four chat models: three on the free plan, DeepSeek paid.
    assert ids == {"hy4-flash", "qwen-3.7-flash", "free-chat", "smart-chat"}
    assert {m.id for m in models if m.plan_access == "free"} == {
        "hy4-flash",
        "qwen-3.7-flash",
        "free-chat",
    }
    # GPT-6 Luna, GLM 5.3 Flash and Qwen3.8 Flash left the catalog (the owner's call,
    # 2026-12-06), as GLM 5.2 did for Qwen3.8 Flash on 2026-11-11.
    for removed in ("gpt-6-luna", "glm-5.3-flash", "qwen-3.8-flash", "glm-5.2"):
        assert removed not in model_catalog.known_ids()
    assert model_catalog.get("smart-chat").thinking_off == "none"
    assert model_catalog.get("smart-chat").thinking_on == "low"
    assert model_catalog.is_reasoning_alias("smart-chat") is True
    qwen = model_catalog.get("qwen-3.7-flash")
    assert qwen.tier == "fast"
    assert qwen.plan_access == "free"
    assert qwen.model == "openrouter/qwen/qwen3.7-flash"
    assert qwen.thinking_off == "off"
    assert model_catalog.auto_fast_alias() == "hy4-flash"
    # Recall is not a coding assistant: the coding and frontier models are gone.
    for removed in ("gpt-6-sol", "kimi-k3", "qwen-3.8-max", "minimax-m3", "glm-5.3", "llama-70b"):
        assert removed not in ids
    assert "max-chat" not in ids


@pytest.mark.parametrize(
    "alias, slug, input_price, output_price, tier, plan",
    [
        ("qwen-3.7-flash", "qwen/qwen3.7-flash", 0.03, 0.13, "fast", "free"),
        ("hy4-flash", "tencent/hy4-flash", 0.035, 0.1405, "fast", "free"),
        ("smart-chat", "deepseek/deepseek-v4.1-flash-1017", 0.15, 0.60, "smart", "pro"),
        ("free-chat", "anthropic/claude-haiku-5.5", 0.10, 0.50, "fast", "free"),
    ],
)
def test_catalog_models_use_live_openrouter_prices(
    alias: str,
    slug: str,
    input_price: float,
    output_price: float,
    tier: str,
    plan: str,
) -> None:
    model = model_catalog.get(alias)

    assert model.model == f"openrouter/{slug}"
    assert model.input_price_per_m == input_price
    assert model.output_price_per_m == output_price
    assert model.tier == tier
    assert model.plan_access == plan
    assert model.selectable is True
    assert model_catalog.openrouter_slug(alias) == slug


def test_every_catalog_alias_validates():
    """The catalog is the one alias list; request schemas accept each id in it."""
    for alias in model_catalog.known_ids():
        assert ChatCreate(model=alias).model == alias


def test_estimate_cost_usd_for_known_model():
    # free-chat: $0.10 / 1M in, $0.50 / 1M out
    cost = model_catalog.estimate_cost_usd(
        "free-chat",
        input_tokens=1_000_000,
        output_tokens=1_000_000,
    )
    assert cost == pytest.approx(0.10 + 0.50)

    # smart-chat: $0.15 / 1M in, $0.60 / 1M out — 1k/2k tokens
    cost_small = model_catalog.estimate_cost_usd(
        "smart-chat",
        input_tokens=1_000,
        output_tokens=2_000,
    )
    assert cost_small == pytest.approx((1000 / 1_000_000) * 0.15 + (2000 / 1_000_000) * 0.60)


def test_estimate_cost_usd_unknown_or_unpriced():
    assert (
        model_catalog.estimate_cost_usd("no-such-model", input_tokens=10, output_tokens=10) is None
    )
    # Speech is priced per call (services/quota/spend), not from tokens.
    assert (
        model_catalog.estimate_cost_usd("speech-stt-model", input_tokens=10, output_tokens=10)
        is None
    )


@pytest.mark.parametrize(
    "alias, same_model_as",
    [
        ("title-model", "qwen-3.7-flash"),
        ("memory-model", "qwen-3.7-flash"),
        ("vision-chat", "qwen-3.7-flash"),
        ("fallback-memory-model", "free-chat"),
        ("fallback-vision-model", "free-chat"),
    ],
)
def test_internal_aliases_cost_what_their_model_costs(alias: str, same_model_as: str) -> None:
    """The gateway meters background calls on these aliases into the global spend."""
    internal, selectable = model_catalog.get(alias), model_catalog.get(same_model_as)
    assert internal.model == selectable.model
    assert internal.input_price_per_m == selectable.input_price_per_m
    assert internal.output_price_per_m == selectable.output_price_per_m


def test_embedding_alias_is_priced_per_input_token() -> None:
    cost = model_catalog.estimate_cost_usd(
        "embedding-model", input_tokens=1_000_000, output_tokens=0
    )
    assert cost == pytest.approx(0.02)


def test_get_unknown_alias_raises():
    with pytest.raises(KeyError, match="Unknown model alias"):
        model_catalog.get("not-a-real-model")


def _model(tier: str, *, input_price=None, output_price=None, id_="test-model"):
    return model_catalog.ChatModel(
        id=id_,
        label="Test",
        provider="openrouter",
        model="openrouter/test/test",
        api_key_field="openrouter_api_key",
        input_price_per_m=input_price,
        output_price_per_m=output_price,
        tier=tier,
    )


def test_tier_rank_orders_fast_below_standard_below_smart():
    fast = _model("fast", id_="t-fast")
    standard = _model("standard", id_="t-standard")
    smart = _model("smart", id_="t-smart")
    max_tier = _model("max", id_="t-max")
    assert model_catalog.tier_rank(fast) < model_catalog.tier_rank(standard)
    assert model_catalog.tier_rank(standard) < model_catalog.tier_rank(smart)
    assert model_catalog.tier_rank(smart) < model_catalog.tier_rank(max_tier)


def test_price_sort_key_unpriced_fast_tier_beats_priced_smart_tier():
    """BUG FIX: an unpriced fast/standard-tier model used to get the same
    999.0 sentinel as an unpriced max-tier model, so it sorted as if it were
    the single most expensive option in the pool — behind even a real,
    known-expensive smart-tier price. A cheap-tier model with no catalog
    price yet should still rank ahead of an expensive priced one."""
    unpriced_fast = _model("fast", id_="unpriced-fast")
    priced_smart = _model("smart", input_price=50.0, output_price=100.0, id_="priced-smart")

    ranked = sorted([priced_smart, unpriced_fast], key=model_catalog.price_sort_key)

    assert [m.id for m in ranked] == ["unpriced-fast", "priced-smart"]


def test_price_sort_key_unpriced_max_tier_still_sorts_last():
    """Unlike fast/standard, an unpriced "max" tier model keeps the old
    worst-case sentinel — that tier is genuinely the priciest by design, so
    treating it as expensive-until-proven-otherwise is correct, not a bug."""
    unpriced_max = _model("max", id_="unpriced-max")
    priced_fast = _model("fast", input_price=0.1, output_price=0.2, id_="priced-fast")

    ranked = sorted([unpriced_max, priced_fast], key=model_catalog.price_sort_key)

    assert [m.id for m in ranked] == ["priced-fast", "unpriced-max"]


def test_user_update_rejects_unknown_default_model():
    with pytest.raises(ValidationError, match="Unknown model alias"):
        UserUpdate(default_model="fake-model")


def test_user_update_accepts_model_mode():
    update = UserUpdate(default_model="auto")
    assert update.default_model == "auto"


def test_chat_create_accepts_auto():
    chat = ChatCreate(model="auto")
    assert chat.model == "auto"


def test_is_available_with_openrouter_key():
    settings = Settings(openrouter_api_key="sk-or-test", mock_llm_enabled=False)
    smart = model_catalog.get("smart-chat")
    assert model_health.is_available(smart, settings) is True
    free = model_catalog.get("free-chat")
    assert model_health.is_available(free, settings) is True


def test_is_available_without_keys():
    settings = Settings(
        openrouter_api_key="",
        mock_llm_enabled=False,
    )
    smart = model_catalog.get("smart-chat")
    assert model_health.is_available(smart, settings) is False


def test_speech_stt_alias_uses_whisper_on_openrouter():
    stt = model_catalog.get("speech-stt-model")
    assert stt.api_key_field == "openrouter_api_key"
    assert model_catalog.openrouter_slug("speech-stt-model") == "openai/whisper-large-v3-turbo"
    # Amharic, Hindi and Whisper's failures stay on OpenAI directly, as does live dictation.
    stt_openai = model_catalog.get("speech-stt-openai-model")
    assert stt_openai.api_key_field == "openai_api_key"
    assert stt_openai.model == "openai/gpt-4o-mini-transcribe"
    stt_large = model_catalog.get("speech-stt-openai-large-model")
    assert stt_large.api_key_field == "openai_api_key"
    assert stt_large.model == "openai/gpt-4o-transcribe"
    assert model_catalog.get("speech-dictation-model").api_key_field == "openai_api_key"


# ── Capabilities and routing lanes ────────────────────────────────────────────


def _chat_models() -> list[model_catalog.ChatModel]:
    """Every alias that answers a chat prompt (not embeddings, images or speech)."""
    return [m for m in model_catalog.CATALOG if m.context_tokens > 0]


def test_aliases_on_one_model_claim_the_same_capabilities() -> None:
    """An internal alias can never claim more than the model it runs on."""
    by_model: dict[str, set[tuple[bool, bool, bool, int, bool]]] = {}
    for m in model_catalog.CATALOG:
        caps = (
            m.supports_vision,
            m.supports_tools,
            m.json_mode,
            m.context_tokens,
            m.cache_breakpoints,
        )
        by_model.setdefault(m.model, set()).add(caps)
    assert {model: caps for model, caps in by_model.items() if len(caps) > 1} == {}


def test_only_anthropic_models_get_cache_breakpoints() -> None:
    """Claude caches a prompt only up to a cache_control mark; the other providers in
    the catalog reuse an identical prefix by themselves, or are unconfirmed (unset)."""
    flagged = {m.id for m in model_catalog.CATALOG if m.cache_breakpoints}
    assert flagged == {"free-chat", "fallback-memory-model", "fallback-vision-model"}
    assert {model_catalog.get(alias).provider for alias in flagged} == {"anthropic"}


def test_every_chat_model_fits_the_prompt_budget_and_a_full_reply() -> None:
    settings = Settings()
    need = settings.context_token_budget + settings.max_output_tokens
    for m in _chat_models():
        assert m.context_tokens >= need, m.id
    assert {m.id for m in model_catalog.selectable_models()} <= {m.id for m in _chat_models()}


def test_capability_flags_are_honest_about_what_is_known() -> None:
    # The photo readers the catalog already relies on.
    for alias in ("qwen-3.7-flash", "vision-chat", "free-chat", "fallback-vision-model"):
        assert model_catalog.reads_images(alias), alias
    # Text-only models.
    assert not model_catalog.reads_images("smart-chat")
    # It reads photos, but none was measured: photo turns stay on vision-chat (2026-11-20).
    assert not model_catalog.reads_images("hy4-flash")
    assert not model_catalog.reads_images("no-such-model")
    # The background JSON jobs call these with response_format json_object.
    for alias in ("memory-model", "title-model", "fallback-memory-model", "free-chat"):
        assert model_catalog.get(alias).json_mode, alias
    for m in model_catalog.CATALOG:
        if m.context_tokens == 0:
            assert not (m.supports_vision or m.supports_tools or m.json_mode), m.id


def test_routing_lanes_point_at_models_that_can_do_their_job() -> None:
    from app.models.routing_lanes import ROUTING as lanes

    selectable = {m.id for m in model_catalog.selectable_models()}
    assert {lanes.everyday, lanes.everyday_strong, lanes.hard, lanes.math} <= selectable
    assert model_catalog.get(lanes.everyday).tier == "fast"
    # Pro's everyday lane answers as fast and keeps photo turns.
    assert model_catalog.get(lanes.everyday_strong).tier == "fast"
    assert model_catalog.reads_images(lanes.everyday_strong)
    assert model_catalog.get(lanes.hard).tier in {"smart", "max"}
    assert model_catalog.get(lanes.math).tier in {"smart", "max"}
    # Free's maths lane is in Free's pool; each maths lane's backup is selectable and runs at
    # another company, so one provider's outage or rate limit never takes both.
    assert lanes.math_free in selectable
    assert set(lanes.math_backups) == {lanes.math, lanes.math_free}
    for maths_lane, maths_backup in lanes.math_backups.items():
        assert maths_backup in selectable
        assert model_catalog.get(maths_lane).provider != model_catalog.get(maths_backup).provider
    vision, backup = model_catalog.get(lanes.vision), model_catalog.get(lanes.vision_backup)
    assert vision.supports_vision and backup.supports_vision
    assert vision.provider != backup.provider
    assert model_catalog.vision_alias() == "vision-chat"
    assert model_catalog.vision_backup_alias() == "fallback-vision-model"
    selectors = model_catalog.tool_selector_aliases()
    assert selectors == lanes.tool_selectors
    assert all(model_catalog.get(alias).supports_tools for alias in selectors)
    # Background structured calls ask in JSON mode, and the fallback is never a pick.
    fallback = model_catalog.get(model_catalog.structured_fallback_alias())
    assert fallback.json_mode
    assert fallback.id not in selectable
    for structured in (
        lanes.background,
        lanes.word_problems,
        lanes.math_extract,
        lanes.chart_read,
        lanes.live_read,
        lanes.live_read_backup,
        lanes.physics_setup,
        lanes.physics_setup_second,
    ):
        assert model_catalog.get(structured).json_mode, structured
    # The physics cross-check's second reader is another company's: one model's misreading
    # is not read again by the same model family.
    first, second = (
        model_catalog.get(lanes.physics_setup),
        model_catalog.get(lanes.physics_setup_second),
    )
    assert first.provider != second.provider
    assert model_catalog.get(lanes.titles).context_tokens > 0


def test_tool_selectors_drop_a_lane_entry_that_cannot_call_tools(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from dataclasses import replace

    from app.models import model_catalog as catalog

    lanes = replace(catalog.ROUTING, tool_selectors=("embedding-model", "free-chat"))
    monkeypatch.setattr(catalog, "ROUTING", lanes)
    assert catalog.tool_selector_aliases() == ("free-chat",)


def test_a_structured_fallback_runs_on_another_model_than_its_primary() -> None:
    """The fast reads run on Claude Haiku 5.5, the structured fallback's own model: their
    second try goes to the background lane's model instead, another provider."""
    assert model_catalog.structured_fallback_for("memory-model") == "fallback-memory-model"
    assert model_catalog.structured_fallback_for("free-chat") == "memory-model"
    assert model_catalog.structured_fallback_for("fallback-memory-model") is None
    for lane in (
        model_catalog.ROUTING.word_problems,
        model_catalog.ROUTING.math_extract,
        model_catalog.ROUTING.money_read,
        model_catalog.ROUTING.background,
    ):
        fallback = model_catalog.structured_fallback_for(lane)
        assert fallback is not None
        assert model_catalog.get(fallback).model != model_catalog.get(lane).model, lane
