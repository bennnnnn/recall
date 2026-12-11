"""Per-user model pools, and picks within one by tier and price.

Plan policy itself lives in ``entitlements``. Which model a message needs is chat's
(``modules/chat/model_routing``): billing reads no message.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, TypeGuard

from app.core.config import Settings
from app.gateways.reasoning import thinks
from app.models import model_catalog
from app.models.model_removal import current_choices
from app.models.routing_lanes import ROUTING
from app.modules.billing.entitlements import can_use, has_strong_everyday_model, is_paid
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
    "is_auto_enabled",
    "is_explicit_pick",
    "is_paid",
    "math_lane_for",
    "model_pool",
    "override_pool",
    "pick_cheapest_from_pool",
    "pick_fast_from_pool",
    "pick_for_plan",
    "pick_math_lane",
    "pick_preferred_tier",
    "pick_smart_from_pool",
    "pick_strongest_from_pool",
    "plan_includes",
    "saved_choices",
    "validate_enabled_models_for_update",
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


def saved_choices(
    plan: User | str | None, saved: list[str] | None, settings: Settings
) -> list[str] | None:
    """The model switches a user saved, as their plan stands today.

    A model the catalog dropped, or one the plan no longer includes (Pro ended), is off;
    with no switch left it is Auto with the plan's models (None). The saved row keeps them,
    so a plan that comes back brings them back. With Auto off and only Pro models turned
    on, a lapsed Pro sent a model the plan refused on every message (security review,
    2026-11-25): the one view the app shows and the turn routes by.
    """
    kept = current_choices(saved)
    if kept is None:
        return None
    kept = [
        choice for choice in kept if choice == AUTO_ALIAS or plan_includes(plan, choice, settings)
    ]
    return kept or None


def is_auto_enabled(user: User, settings: Settings) -> bool:
    """Auto is on, or no switch the user saved names a model the plan still offers."""
    saved = saved_choices(user, user.enabled_models, settings)
    return saved is None or AUTO_ALIAS in saved


def pick_for_plan(user: User, model_alias: str | None, settings: Settings) -> str | None:
    """A message's model as the plan stands: a named model the plan no longer includes is
    the one Settings names instead (``saved_choices``): Auto (None), or with Auto off the
    first model still on. A phone that still shows it gets an answer, never a refusal. A
    model the user turned off, or one no catalog knows, stays named (and is refused)."""
    if not is_explicit_pick(model_alias) or plan_includes(user, model_alias, settings):
        return model_alias
    offered = {model.id for model in model_catalog.selectable_models()}
    if model_alias not in offered:
        return model_alias
    # What Settings says messages use (``UserOut.default_model``): Auto, or with Auto off
    # the first model still on. Routed as Auto, a lapsed Pro's turn picked the cheapest of
    # its models while Settings named another (review of #2596).
    saved = saved_choices(user, user.enabled_models, settings)
    if saved is None or AUTO_ALIAS in saved:
        return None
    return saved[0]


def models_choosing(user: User, settings: Settings, model_id: str) -> list[str]:
    """``enabled_models`` after choosing ``model_id``, the one rule for every chooser.

    Auto keeps (or restores) the pool with Auto on. A model moves to the front with
    Auto off and the rest of the pool kept, so the user's other switches survive.
    """
    if model_id == AUTO_ALIAS:
        current = user.enabled_models
        if current and AUTO_ALIAS in current:
            return list(current)
        pool = model_pool(user, settings)
        return validate_enabled_models_for_update(user, [AUTO_ALIAS, *pool], settings) or [
            AUTO_ALIAS
        ]
    if model_id not in allowed_model_ids(user, settings):
        raise ValueError("That model isn't available on your plan.")
    rest = [item for item in model_pool(user, settings) if item != model_id]
    return validate_enabled_models_for_update(user, [model_id, *rest], settings) or [model_id]


def model_pool(user: User, settings: Settings) -> list[str]:
    """Concrete model aliases Recall may use (never includes ``auto``)."""
    allowed = allowed_model_ids(user, settings)
    stored = user.enabled_models
    if stored:
        pool = [model_id for model_id in stored if model_id != AUTO_ALIAS and model_id in allowed]
        if pool:
            return pool
    if can_use(user, "all_models", settings):
        enabled = [model_id for model_id in default_pro_enabled(settings) if model_id in allowed]
        return enabled or [model_catalog.auto_fast_alias()]
    return list(allowed) or [model_catalog.auto_fast_alias()]


def override_pool(user: User, settings: Settings) -> set[str]:
    """Models a per-message override may pick.

    This is ``model_pool`` (plan + the user's ``enabled_models`` preference),
    NOT ``allowed_model_ids`` (plan only): a model the user disabled in
    Settings must not be reachable via a WS/HTTP override even if their plan
    allows it. ``model_pool`` falls back to plan defaults when
    ``enabled_models`` is None, so default users keep the full plan pool.
    """
    return set(model_pool(user, settings))


def is_explicit_pick(model_alias: str | None) -> TypeGuard[str]:
    """The picker named one model for this message (not Auto, not unset)."""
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
    # Pro's everyday model reads photos itself: its turns keep it.
    if (
        routed == ROUTING.everyday_strong
        and has_strong_everyday_model(user, settings)
        and routed not in unhealthy
        and model_catalog.reads_images(routed)
    ):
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


def validate_enabled_models_for_update(
    user: User,
    enabled_models: list[str] | None,
    settings: Settings,
) -> list[str] | None:
    if enabled_models is None:
        return None
    allowed = allowed_model_ids(user, settings)
    cleaned: list[str] = []
    for item in enabled_models:
        if item == AUTO_ALIAS:
            if AUTO_ALIAS not in cleaned:
                cleaned.append(AUTO_ALIAS)
            continue
        if item in allowed and item not in cleaned:
            cleaned.append(item)
    has_auto = AUTO_ALIAS in cleaned
    model_ids = [item for item in cleaned if item != AUTO_ALIAS]
    if not has_auto and not model_ids:
        raise ValueError("Turn on Auto or at least one model.")
    return cleaned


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
