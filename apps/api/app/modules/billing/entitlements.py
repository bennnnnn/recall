"""Plans, features and per-plan allowances: the one place plan policy lives.

Two plans: ``free`` and ``pro``, the one paid plan. Pro is billed monthly or
yearly, with a free trial; both store products grant the same RevenueCat
entitlement, so the billing period stays in the store and the server never sees
it. The display name ("Pro") lives only in the app's i18n; the server speaks in
plan ids.

Every number is a ``core/config.py`` setting, named ``<base>`` for free and
``<base>_pro`` for Pro (``core/settings/plans.py``). A metered feature is part of a plan when
that plan's allowance is above zero, so moving a feature between plans is a
config change, not a code change. Callers ask ``can_use(user, feature)`` and
``allowance(user, name)`` (and ``follows_messages`` for an allowance a plan
counts as part of its messages, ``live_talk_minutes`` for a trial's, and the two
dollar limits, ``daily_spend_ceiling_usd`` and ``spend_cap_usd``); nothing else
reads ``user.plan``.

Kept free of heavy imports: schemas and quota code import it.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Protocol, get_args

if TYPE_CHECKING:
    from app.core.config import Settings

PlanId = Literal["free", "pro"]
PLANS: tuple[PlanId, ...] = get_args(PlanId)
PAID_PLANS: frozenset[str] = frozenset({"pro"})

Feature = Literal[
    "all_models",
    "image_generation",
    "speech_transcription",
    "speech_tts",
    "live_talk",
]
FEATURES: tuple[Feature, ...] = get_args(Feature)

Allowance = Literal[
    "daily_messages",
    "daily_tokens",
    "daily_image_uploads",
    "daily_document_uploads",
    "daily_scanned_documents",
    "daily_web_searches",
    "daily_image_searches",
    "daily_image_generations",
    "daily_speech_transcriptions",
    "daily_speech_tts",
    "monthly_live_talk_minutes",
    "library_storage_bytes",
]

# Allowance → the free-plan Settings field; ``_pro`` follows it.
_ALLOWANCE_SETTING: dict[Allowance, str] = {
    "daily_messages": "daily_message_limit",
    "daily_tokens": "daily_token_limit",
    "daily_image_uploads": "daily_image_limit",
    "daily_document_uploads": "daily_document_limit",
    "daily_scanned_documents": "daily_scanned_document_limit",
    "daily_web_searches": "daily_tavily_searches",
    "daily_image_searches": "daily_image_searches",
    "daily_image_generations": "daily_image_generations",
    "daily_speech_transcriptions": "daily_speech_transcriptions",
    "daily_speech_tts": "daily_speech_tts",
    "monthly_live_talk_minutes": "monthly_live_talk_minutes",
    "library_storage_bytes": "library_storage_bytes",
}

# Metered features: included when the plan's allowance is above zero.
_FEATURE_ALLOWANCE: dict[Feature, Allowance] = {
    "image_generation": "daily_image_generations",
    "speech_transcription": "daily_speech_transcriptions",
    "speech_tts": "daily_speech_tts",
    "live_talk": "monthly_live_talk_minutes",
}


class _HasPlan(Protocol):
    plan: str


def plan_of(subject: _HasPlan | str | None) -> PlanId:
    """The user's plan id. Anything unknown is ``free`` (never a paid plan)."""
    raw = subject if isinstance(subject, str) or subject is None else subject.plan
    value = (raw or "").strip().lower() if isinstance(raw, str) else ""
    return "pro" if value == "pro" else "free"


def is_paid(subject: _HasPlan | str | None) -> bool:
    return plan_of(subject) in PAID_PLANS


def setting_name(name: Allowance, plan: PlanId) -> str:
    base = _ALLOWANCE_SETTING[name]
    return base if plan == "free" else f"{base}_{plan}"


def _plan_setting(subject: _HasPlan | str | None, base: str, settings: Settings) -> object:
    """A per-plan setting, named like an allowance: ``<base>``, ``<base>_pro``."""
    plan = plan_of(subject)
    return getattr(settings, base if plan == "free" else f"{base}_{plan}")


def has_strong_everyday_model(subject: _HasPlan | str | None, settings: Settings) -> bool:
    """Auto answers this plan's everyday turns with the stronger model.

    A switch per plan (``strong_everyday_model``, ``_pro``), read like an
    allowance's numbers. Not a ``Feature``: the app shows nothing for it.
    """
    return bool(_plan_setting(subject, "strong_everyday_model", settings))


def follows_messages(subject: _HasPlan | str | None, name: Allowance, settings: Settings) -> bool:
    """True when this plan counts *name* as part of a chat message, with no cap of its own.

    An upload then needs a message left today; a search, a photo lookup or a sent
    PDF's OCR is covered by its turn's message. Each plan lists them
    (``follow_messages``, ``_pro``); the messages themselves never follow.
    """
    listed = _plan_setting(subject, "follow_messages", settings)
    return name != "daily_messages" and isinstance(listed, list) and name in listed


def is_unlimited(subject: _HasPlan | str | None, name: Allowance, settings: Settings) -> bool:
    """True when this plan has no cap on *name* (its setting is None: Pro's messages)."""
    return getattr(settings, setting_name(name, plan_of(subject))) is None


def allowance(subject: _HasPlan | str | None, name: Allowance, settings: Settings) -> int:
    """This plan's *name*: a daily cap, monthly minutes or Library bytes. Never negative.

    An unlimited allowance (``is_unlimited``) has no number: 0 here, so a caller that
    forgot to ask refuses rather than grants. The daily counters ask first.
    """
    value = getattr(settings, setting_name(name, plan_of(subject)))
    return 0 if value is None else max(0, int(value))


def live_talk_minutes(subject: _HasPlan | str | None, settings: Settings, *, trial: bool) -> int:
    """Live talk minutes for one billing month of this plan; a paid plan's free trial gets
    ``live_talk_trial_minutes`` for the whole trial instead (owner, 2026-11-30)."""
    if trial and is_paid(subject):
        return max(0, settings.live_talk_trial_minutes)
    return allowance(subject, "monthly_live_talk_minutes", settings)


# The Pro hard cap when ``daily_global_spend_usd_pro`` is unset: this many times Free's.
PRO_SPEND_CAP_TIMES_FREE = 3


def spend_cap_usd(subject: _HasPlan | str | None, settings: Settings) -> float:
    """The day's global spend (everyone's) at which this plan's paid work stops: Free's is
    ``daily_global_spend_usd``, Pro's its own higher hard cap (unset: three times Free's),
    so a runaway day pauses Free while Pro keeps working. 0 is no cap (dev, tests)."""
    free = max(0.0, settings.daily_global_spend_usd)
    if plan_of(subject) == "free":
        return free
    pro = settings.daily_global_spend_usd_pro
    return max(0.0, pro) if pro is not None else free * PRO_SPEND_CAP_TIMES_FREE


def daily_spend_ceiling_usd(subject: _HasPlan | str | None, settings: Settings) -> float:
    """What one user of this plan may cost in provider dollars a UTC day, every feature
    together but live talk (its only limit is its minutes); past it that user's paid work
    stops until midnight UTC. 0 is no ceiling."""
    value = _plan_setting(subject, "daily_user_spend_usd", settings)
    return max(0.0, float(value)) if isinstance(value, int | float) else 0.0


def can_use(subject: _HasPlan | str | None, feature: Feature, settings: Settings) -> bool:
    """True when the plan includes *feature*. Global ``*_enabled`` flags are separate."""
    if feature == "all_models":
        return is_paid(subject)
    name = _FEATURE_ALLOWANCE[feature]
    return is_unlimited(subject, name, settings) or allowance(subject, name, settings) > 0


def features_for(subject: _HasPlan | str | None, settings: Settings) -> list[Feature]:
    return [feature for feature in FEATURES if can_use(subject, feature, settings)]


def plan_from_entitlements(active: set[str], settings: Settings) -> PlanId:
    """Pro while its RevenueCat entitlement (``revenuecat_entitlement_id``) is active.

    The monthly and the yearly product both grant it, so the period never reaches here.
    """
    return "pro" if settings.revenuecat_entitlement_id in active else "free"
