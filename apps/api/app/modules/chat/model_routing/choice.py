"""The model a turn runs on: billing's pool for the user, chat's routing for the message."""

from __future__ import annotations

from typing import TYPE_CHECKING

from app.core.config import Settings
from app.exceptions import UnknownModelOverrideError
from app.models import model_catalog
from app.models.routing_lanes import ROUTING
from app.modules.billing.entitlements import has_strong_everyday_model
from app.modules.billing.plan import (
    AUTO_ALIAS,
    is_auto_enabled,
    is_explicit_pick,
    math_lane_for,
    model_pool,
    override_pool,
    pick_cheapest_from_pool,
    pick_for_plan,
)
from app.modules.chat.model_routing.route import resolve_alias_in_pool
from app.modules.chat.model_routing.thinking import escalation_model, thinks_on_escalate
from app.modules.chat.turn_trace import note_route

if TYPE_CHECKING:
    from app.models.orm import User


def resolve_user_model(
    user: User,
    content: str,
    settings: Settings,
    *,
    prior_user: str | None = None,
    prior_model: str | None = None,
    lesson_active: bool = False,
    unhealthy: frozenset[str] = frozenset(),
) -> str:
    """Pick a concrete model from the user's Settings preferences.

    Auto skips models whose provider is failing (``unhealthy``) while a healthy
    one is left in the pool.
    """
    pool = model_pool(user, settings)
    if is_auto_enabled(user, settings):
        routed = resolve_alias_in_pool(
            AUTO_ALIAS,
            content,
            pool,
            settings,
            prior_user=prior_user,
            prior_model=prior_model,
            lesson_active=lesson_active,
            unhealthy=unhealthy,
            math_lane=math_lane_for(user, settings),
        )
        return _everyday_for_plan(user, settings, routed, pool, unhealthy)
    note_route("single_model" if len(pool) == 1 else "cheapest")
    if len(pool) == 1:
        return pool[0]
    return pick_cheapest_from_pool(pool, settings)


def _is_everyday_tier(alias: str) -> bool:
    """Auto's everyday lane, by what it is: a fast model that sends no reasoning, as the
    everyday alias is. Claude Haiku 5.5 is fast too but thinks: a turn that fell to it (a
    hard one with the smart models off) or a reply it wrote keeps it (review, 2026-11-20)."""
    if alias not in model_catalog.known_ids():
        return False
    everyday = model_catalog.get(model_catalog.auto_fast_alias())
    return model_catalog.get(alias).tier == everyday.tier and not thinks_on_escalate(alias)


def everyday_for_language(
    alias: str, content: str, pool: list[str], unhealthy: frozenset[str] = frozenset()
) -> str:
    """Auto's everyday pick for a message plainly written in a language the everyday model
    writes badly (``ROUTING.everyday_by_language``: Amharic goes to Claude Haiku 5.5, the
    owner's pick, 2026-12-14; Russian and Turkish since 2026-12-18). Only the everyday lane itself moves, and only to a model in
    the user's pool and healthy; hard and maths turns keep their lanes, Free's maths lane
    (Qwen4, fast and thinking-free like the everyday model) included (review of #3044). Only
    the read's lane moves (``decided_turn._follow_the_lane``), which never moves a photo turn
    off the photo lane nor a regenerate (review 2 of #3044); the caller notes the move."""
    from app.modules.speech.text_language import text_language

    if alias != ROUTING.everyday:
        return alias
    better = ROUTING.everyday_by_language.get(text_language(content) or "")
    if better is None or better not in pool or better in unhealthy:
        return alias
    return better


def _everyday_for_plan(
    user: User, settings: Settings, routed: str, pool: list[str], unhealthy: frozenset[str]
) -> str:
    """Auto's everyday pick on a plan with the stronger everyday model (Pro).

    Only the everyday lane changes: hard and maths turns keep their lanes. The
    stronger model must be in the user's pool (they can switch it off) and healthy;
    otherwise the everyday model answers.

    The everyday lane is told by its tier, not by the alias: a pool saved before the
    lane's model changed picks another fast model for it, and a reply from the lane's
    earlier model (Qwen3.7 Flash, before 2026-11-20) is still an everyday reply.
    """
    if not has_strong_everyday_model(user, settings) or not _is_everyday_tier(routed):
        return routed
    strong = ROUTING.everyday_strong
    return strong if strong in pool and strong not in unhealthy else routed


def resolve_user_model_override(
    user: User,
    model_alias: str | None,
    content: str,
    settings: Settings,
    *,
    prior_user: str | None = None,
    prior_model: str | None = None,
    lesson_active: bool = False,
    unhealthy: frozenset[str] = frozenset(),
) -> str:
    """Pick a concrete model, honoring a per-message override when allowed.

    A per-chat/per-message picker passes ``model_alias`` over the WS. Use it
    only if it's a concrete alias the user has enabled (and their plan allows).
    ``auto`` and ``None`` route within the Settings pool. A concrete alias
    that is not in that pool raises rather than silently switching models, unless the plan
    no longer includes it (``pick_for_plan``): then the turn routes as Auto.
    """
    model_alias = pick_for_plan(user, model_alias, settings)
    if is_explicit_pick(model_alias):
        if model_alias not in override_pool(user, settings):
            raise UnknownModelOverrideError(model_alias)
        note_route("explicit_pick")
        return model_alias
    return resolve_user_model(
        user,
        content,
        settings,
        prior_user=prior_user,
        prior_model=prior_model,
        lesson_active=lesson_active,
        unhealthy=unhealthy,
    )


def resolve_regenerate_model(
    user: User,
    model_alias: str | None,
    content: str,
    prior_assistant_model: str | None,
    settings: Settings,
    *,
    unhealthy: frozenset[str] = frozenset(),
) -> str:
    """Pick a model for a regenerate turn.

    Honors an explicit concrete override (a per-message picker pick) just like
    ``resolve_user_model_override``, and a model the user chose with Auto off. With Auto,
    start from the model that produced the prior reply, so a borderline question that
    auto-routed to a strong model the first time does not re-route to a weaker one
    (routing again only when that model is unknown or no longer in the pool). A
    regenerate thinks one level more, so Auto then moves a model that sends no reasoning
    to the plan's model that does (``thinking.escalation_model``): Claude Haiku 5.5 on Free,
    DeepSeek on Pro when the everyday model answered there (its stronger one switched off
    or failing). Pro's stronger everyday model thinks there itself and keeps the turn.

    That escalation (MODEL-02, owner, 2026-11-13) holds for a hard or a maths, physics or
    chemistry question only since the owner's 2026-12-14 call: an everyday one, the turn's
    read says, runs on ``resolve_regenerate_quick``'s model with thinking off instead
    (``decision.regenerate_pace``). This model is the one it escalates to.
    """
    pool = override_pool(user, settings)
    model_alias = pick_for_plan(user, model_alias, settings)
    if is_explicit_pick(model_alias):
        if model_alias not in pool:
            raise UnknownModelOverrideError(model_alias)
        note_route("explicit_pick")
        return model_alias
    if (
        prior_assistant_model
        and prior_assistant_model != AUTO_ALIAS
        and prior_assistant_model in pool
    ):
        note_route("regenerate_same")
        # "Try again" on Pro after a cheap everyday reply (an older chat, or a fallback)
        # gets Pro's everyday model.
        if not is_auto_enabled(user, settings):
            return prior_assistant_model
        model = _everyday_for_plan(user, settings, prior_assistant_model, list(pool), unhealthy)
    else:
        model = resolve_user_model(user, content, settings, unhealthy=unhealthy)
        if not is_auto_enabled(user, settings):
            return model
    thinking = escalation_model(
        model, math_lane_for(user, settings), model_pool(user, settings), unhealthy
    )
    if thinking != model:
        note_route("regenerate_thinks")
    return thinking


def resolve_regenerate_quick(
    user: User,
    model_alias: str | None,
    prior_assistant_model: str | None,
    settings: Settings,
    *,
    unhealthy: frozenset[str] = frozenset(),
) -> str | None:
    """The model an everyday "Try again" runs on with thinking off (``ROUTING.
    regenerate_everyday``, Claude Haiku 5.5; owner, 2026-12-14), or None: on Auto only, never
    over a model the user picked, and only while that model is switched on in the user's pool
    and its breaker is not cooling. With None the regenerate escalates as before
    (``resolve_regenerate_model``); the turn's read picks between the two
    (``decision.regenerate_pace``).

    None too when that model wrote the reply being redone (the everyday lane's backup when
    its model failed): quick, the regenerate would be the very call the reply came from, the
    repeat MODEL-02 ended, so it thinks instead (review of #3063)."""
    if not is_auto_enabled(user, settings):
        return None
    if is_explicit_pick(pick_for_plan(user, model_alias, settings)):
        return None
    quick = ROUTING.regenerate_everyday
    if quick == prior_assistant_model:
        return None
    if quick not in model_pool(user, settings) or quick in unhealthy:
        return None
    return quick
