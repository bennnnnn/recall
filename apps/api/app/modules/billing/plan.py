"""Per-user model pools, and picks within one by tier and price.

Plan policy itself lives in ``entitlements``. Which model a message needs is chat's
(``modules/chat/model_routing``): billing reads no message.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeGuard

from app.core.config import Settings
from app.gateways.reasoning import thinks
from app.models import model_catalog
from app.models.routing_lanes import ROUTING
from app.modules.billing.entitlements import can_use, is_paid
from app.services import model_health

if TYPE_CHECKING:
    from app.models.orm import User

__all__ = [
    "AUTO_ALIAS",
    "allowed_model_ids",
    "can_use",
    "chat_fallback_models",
    "default_pro_enabled",
    "free_pool",
    "image_turn_model",
    "is_explicit_pick",
    "is_paid",
    "math_lane_for",
    "model_pool",
    "pick_cheapest_from_pool",
    "pick_fast_from_pool",
    "pick_for_plan",
    "pick_math_lane",
    "pick_preferred_tier",
    "pick_smart_from_pool",
    "pick_strongest_from_pool",
    "plan_includes",
]

AUTO_ALIAS = "auto"


def free_pool(settings: Settings) -> list[str]:
    """Cheapest models available on the free plan."""
    candidates = [
        m
        for m in model_catalog.selectable_models()
        if m.plan_access == "free" and model_health.is_available(m, settings)
    ]
    if not candidates:
        fallback = model_catalog.get(model_catalog.auto_fast_alias())
        if model_health.is_available(fallback, settings):
            return [fallback.id]
        return [model_catalog.auto_fast_alias()]
    candidates.sort(key=model_catalog.price_sort_key)
    return [m.id for m in candidates]


def default_pro_enabled(settings: Settings) -> list[str]:
    return [
        m.id for m in model_catalog.selectable_models() if model_health.is_available(m, settings)
    ]


def allowed_model_ids(user: User, settings: Settings) -> set[str]:
    if can_use(user, "all_models", settings):
        return {
            m.id
            for m in model_catalog.selectable_models()
            if model_health.is_available(m, settings)
        }
    return set(free_pool(settings))


def plan_includes(plan: User | str | None, model_id: str, settings: Settings) -> bool:
    """Whether the plan offers ``model_id`` at all: with ``all_models`` (entitlements, the
    rule ``allowed_model_ids`` asks too) every selectable model, else those marked free.
    Whether this server can run it now is ``allowed_model_ids``."""
    offered = {model.id: model for model in model_catalog.selectable_models()}
    model = offered.get(model_id)
    if model is None:
        return False
    return model.plan_access == "free" or can_use(plan, "all_models", settings)


def pick_for_plan(user: User, model_alias: str | None, settings: Settings) -> str | None:
    """The model a request names, as the plan stands: one the plan no longer includes (Pro
    ended) is Auto (None), so a phone that still names it gets an answer, never a refusal.
    One no catalog knows stays named, and is refused."""
    if not is_explicit_pick(model_alias) or plan_includes(user, model_alias, settings):
        return model_alias
    offered = {model.id for model in model_catalog.selectable_models()}
    return None if model_alias in offered else model_alias


def model_pool(user: User, settings: Settings) -> list[str]:
    """The models Raylem may use for this user: every one their plan includes (never
    ``auto``). Nobody chooses models (owner, 2026-12-27), so the plan alone decides."""
    if can_use(user, "all_models", settings):
        return default_pro_enabled(settings) or [model_catalog.auto_fast_alias()]
    return free_pool(settings)


def is_explicit_pick(model_alias: str | None) -> TypeGuard[str]:
    """The request names one model (not Auto, not unset)."""
    return bool(model_alias) and model_alias != AUTO_ALIAS


def _thinks_when_hard(model_id: str) -> bool:
    """The model reasons on a hard question (``reasoning.thinks`` at the hard level)."""
    return thinks(model_catalog.get(model_id), True)


def image_turn_model(
    user: User,
    settings: Settings,
    routed: str,
    *,
    explicit: bool,
    unhealthy: frozenset[str] = frozenset(),
) -> str:
    """The model for a turn that shows the model an image: one that can read it.

    An explicit pick that reads images keeps the turn. Auto's hard lanes take the
    strongest healthy image reader in the user's pool that thinks on a hard question
    (Claude Haiku 5.5), so a hard question about a photo still gets a model that thinks.
    Everything else goes to the photo lane (``model_catalog.vision_alias``), or, while its
    breaker is open, straight to the backup it would fall back to.
    """
    vision = model_catalog.vision_alias()
    lane = vision
    if vision in unhealthy:
        backups = chat_fallback_models(
            user, settings, vision, max_fallbacks=1, unhealthy=unhealthy, needs_vision=True
        )
        lane = backups[0] if backups else vision
    if explicit:
        return routed if model_catalog.reads_images(routed) else lane
    if routed == vision or routed not in model_catalog.known_ids():
        return lane
    # A lane whose model reads photos itself keeps its turns.
    if routed not in unhealthy and model_catalog.reads_images(routed):
        return routed
    # A lane that does not think (the everyday one, Free's maths lane) takes the photo lane.
    if not _thinks_when_hard(routed):
        return lane
    readers = [
        model_id
        for model_id in model_pool(user, settings)
        if model_id not in unhealthy
        and model_catalog.reads_images(model_id)
        and _thinks_when_hard(model_id)
    ]
    return pick_strongest_from_pool(readers) if readers else lane


def chat_fallback_models(
    user: User,
    settings: Settings,
    primary: str,
    *,
    max_fallbacks: int = 2,
    unhealthy: set[str] | frozenset[str] | None = None,
    needs_vision: bool = False,
) -> list[str]:
    """Other models in the user's pool to try when the primary provider is down.

    ``unhealthy`` is a set of model aliases with poor health (high error rate
    or latency). When provided, unhealthy models are skipped so the fallback
    doesn't repeatedly hit a degraded provider. A model running the primary's
    own provider model is no backup. A turn that shows the model an image
    (``needs_vision``, or the photo lane as primary) falls back only to image
    readers, then to the photo lane's own backup.
    """
    if max_fallbacks <= 0:
        return []

    skip = unhealthy or set()
    known = model_catalog.known_ids()
    primary_model = model_catalog.get(primary) if primary in known else None
    needs_vision = needs_vision or primary == model_catalog.vision_alias()
    allowed = allowed_model_ids(user, settings)
    candidates: list[str] = []

    # The chat fallback pool is the user's other healthy selectable models, ordered
    # by tier proximity to the primary (cheapest-first failed a dead R1 over to the
    # weakest fast model); behind a reasoning lane, models that think come first.
    # Background jobs' fallback is a lane of its own
    # (``structured_fallback``), never selectable and never in ``allowed``.
    for model_id in model_pool(user, settings):
        if model_id == primary or model_id in candidates:
            continue
        if model_id not in allowed or model_id in skip:
            continue
        model = model_catalog.get(model_id)
        if primary_model is not None and model.model == primary_model.model:
            continue
        if needs_vision and not model.supports_vision:
            continue
        if model_health.is_available(model, settings):
            candidates.append(model_id)

    primary_rank = model_catalog.tier_rank(primary_model) if primary_model is not None else 0
    reasoning = primary_model is not None and model_catalog.is_reasoning_alias(primary)

    def _fallback_sort_key(model_id: str) -> tuple[bool, int, tuple[float, float, str]]:
        model = model_catalog.get(model_id)
        return (
            reasoning and not thinks(model, True),
            abs(model_catalog.tier_rank(model) - primary_rank),
            model_catalog.price_sort_key(model),
        )

    candidates.sort(key=_fallback_sort_key)
    # The everyday lane's own backup goes first (``ROUTING.everyday_backup``).
    if primary == ROUTING.everyday and ROUTING.everyday_backup in candidates:
        candidates.remove(ROUTING.everyday_backup)
        candidates.insert(0, ROUTING.everyday_backup)
    if primary_model is not None:
        # One provider model has two names: failing on one, the other is no backup.
        candidates = model_catalog.backups_after(primary, candidates)
    if needs_vision:
        backup = model_catalog.get(model_catalog.vision_backup_alias())
        used = {model_catalog.get(model_id).model for model_id in candidates}
        if primary_model is not None:
            used.add(primary_model.model)
        if (
            backup.id not in skip
            and backup.model not in used
            and model_health.is_available(backup, settings)
        ):
            candidates.append(backup.id)
    return candidates[:max_fallbacks]


def _models_in_pool(pool: list[str]) -> list[model_catalog.ChatModel]:
    known = model_catalog.known_ids()
    return [model_catalog.get(model_id) for model_id in pool if model_id in known]


def pick_cheapest_from_pool(pool: list[str], settings: Settings | None = None) -> str:
    del settings
    models = _models_in_pool(pool)
    if not models:
        return pool[0]
    models.sort(key=model_catalog.price_sort_key)
    return models[0].id


def pick_fast_from_pool(pool: list[str]) -> str:
    models = _models_in_pool(pool)
    fast = [m for m in models if m.tier in {"fast", "standard"}]
    if fast:
        fast.sort(key=model_catalog.price_sort_key)
        return fast[0].id
    return pick_cheapest_from_pool(pool)


def pick_strongest_from_pool(pool: list[str]) -> str:
    """Best remaining model when the preferred smart/max alias is not in pool."""
    models = _models_in_pool(pool)
    if not models:
        return pool[0]
    models.sort(
        key=lambda m: (
            -model_catalog.tier_rank(m),
            -m.quota_multiplier,
            -model_catalog.price_sort_key(m)[0],
            -model_catalog.price_sort_key(m)[1],
            m.id,
        )
    )
    return models[0].id


def pick_smart_from_pool(pool: list[str]) -> str:
    models = _models_in_pool(pool)
    smart = [m.id for m in models if m.tier in {"smart", "max"}]
    if smart:
        return pick_strongest_from_pool(smart)
    return pick_strongest_from_pool(pool)


def pick_preferred_tier(preferred: str, pool: list[str]) -> str:
    """``preferred`` when the pool has it, else the everyday lane's own backup for the everyday
    lane, else the pool's best model of its tier. A list saved before HY4 Flash existed fell to
    the cheapest fast model, Qwen3.7 Flash, the backup the lane avoids (review of #2998)."""
    if preferred in pool:
        return preferred
    if preferred == ROUTING.everyday and ROUTING.everyday_backup in pool:
        return ROUTING.everyday_backup
    preferred_model = model_catalog.get(preferred)
    # Free has the strong lane's model under its everyday name.
    same = [model.id for model in _models_in_pool(pool) if model.model == preferred_model.model]
    if same:
        return same[0]
    if preferred_model.tier in {"smart", "max"}:
        return pick_smart_from_pool(pool)
    return pick_fast_from_pool(pool)


def math_lane_for(user: User, settings: Settings) -> tuple[str, str]:
    """The plan's maths lane and its backup (``ROUTING.math_backups``), by what the plan
    includes, not by what the user left switched on: DeepSeek then Claude Haiku 5.5 on a plan
    with DeepSeek, Qwen4 then Claude Haiku 5.5 on Free."""
    lane = ROUTING.math if ROUTING.math in allowed_model_ids(user, settings) else ROUTING.math_free
    return lane, ROUTING.math_backups[lane]


def pick_math_lane(chain: tuple[str, ...] | None, usable: list[str]) -> str:
    """The first of the plan's maths lane and its backup (``math_lane_for``; None: the paid
    lane alone) in ``usable``; with neither (switched off or failing), the best of the maths
    lane's tier."""
    math = model_catalog.auto_math_alias()
    lanes = chain or (math,)
    chosen = next((alias for alias in lanes if alias in usable), None)
    if chosen is not None:
        return chosen
    # A paid plan's maths never falls to Free's lane: ranked by price, Qwen4 (2026-12-10) came
    # before HY4 Flash once DeepSeek and Claude Haiku were switched off.
    if lanes[0] != ROUTING.math_free:
        usable = [alias for alias in usable if alias != ROUTING.math_free] or usable
    return pick_preferred_tier(math, usable)
