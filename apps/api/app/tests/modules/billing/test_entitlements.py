"""Plan policy: one table of what each plan includes, read from config."""

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import get_args

import pytest

from app.core.config import Settings
from app.models import model_catalog
from app.modules.billing import entitlements, plan
from app.modules.billing.subscription import _plan_from_revenuecat_payload
from app.services import model_health


def _user(plan_id: str) -> SimpleNamespace:
    return SimpleNamespace(plan=plan_id, enabled_models=None)


@pytest.mark.parametrize(
    "plan_id, expected",
    [
        ("free", {"image_generation"}),
        (
            "pro",
            {"all_models", "image_generation", "speech_transcription", "speech_tts", "live_talk"},
        ),
    ],
)
def test_each_plan_includes_exactly_its_features(plan_id, expected):
    assert set(entitlements.features_for(_user(plan_id), Settings())) == expected


def test_live_talk_is_only_on_pro():
    settings = Settings()
    assert [p for p in entitlements.PLANS if entitlements.can_use(p, "live_talk", settings)] == [
        "pro"
    ]


@pytest.mark.parametrize(
    "plan_id, numbers",
    [
        (
            "free",
            {
                "daily_messages": 10,
                "daily_tokens": 400_000,
                "daily_image_generations": 3,
                "daily_speech_transcriptions": 0,
                "daily_speech_tts": 0,
                "monthly_live_talk_minutes": 0,
            },
        ),
        (
            "pro",
            {
                "daily_tokens": 15_000_000,
                "daily_image_generations": 30,
                "daily_image_searches": 30,
                "daily_web_searches": 40,
                "daily_document_uploads": 100,
                "daily_speech_transcriptions": 100,
                "monthly_live_talk_minutes": 60,
            },
        ),
    ],
)
def test_default_numbers_per_plan(plan_id, numbers):
    # The built-in defaults, not a developer's .env overrides.
    settings = Settings(_env_file=None)
    for name, value in numbers.items():
        assert entitlements.allowance(plan_id, name, settings) == value


def test_every_allowance_has_a_setting_for_every_plan():
    fields = Settings.model_fields
    for name in get_args(entitlements.Allowance):
        for plan_id in entitlements.PLANS:
            assert entitlements.setting_name(name, plan_id) in fields


def test_a_feature_moves_between_plans_by_config_alone():
    settings = Settings(daily_speech_tts=20, monthly_live_talk_minutes_pro=0)
    assert entitlements.can_use("free", "speech_tts", settings)
    assert not entitlements.can_use("pro", "live_talk", settings)


# "plus" was a plan until 2026-11-24 (migration 0135 moved its rows to Pro).
@pytest.mark.parametrize("raw", [None, "", "PRO ", "enterprise", "trial", "plus"])
def test_unknown_plans_are_never_paid(raw):
    expected = "pro" if raw == "PRO " else "free"
    assert entitlements.plan_of(raw) == expected


def test_pro_gets_every_model_and_free_gets_the_free_pool():
    settings = Settings(mock_llm_enabled=True, openrouter_api_key="")
    selectable = {
        m.id for m in model_catalog.selectable_models() if model_health.is_available(m, settings)
    }
    assert plan.allowed_model_ids(_user("pro"), settings) == selectable
    assert "smart-chat" not in plan.allowed_model_ids(_user("free"), settings)


def _subscriber(*active: str) -> dict:
    return {
        "subscriber": {
            "entitlements": {
                name: {"expires_date": "2999-01-01T00:00:00Z", "product_identifier": name}
                for name in active
            }
        }
    }


@pytest.mark.parametrize(
    "active, expected",
    [
        ((), "free"),
        # The monthly and the yearly product both grant this one entitlement.
        (("recall_pro",), "pro"),
        # An entitlement the server does not know grants nothing: the old id `pro` neither.
        (("plus",), "free"),
        (("pro",), "free"),
        (("plus", "recall_pro"), "pro"),
    ],
)
def test_revenuecat_entitlements_map_to_a_plan(active, expected):
    assert _plan_from_revenuecat_payload(_subscriber(*active), Settings(), "u").plan == expected


def test_expired_entitlements_do_not_count():
    payload = {
        "subscriber": {
            "entitlements": {
                "recall_pro": {"expires_date": "2001-01-01T00:00:00Z"},
            }
        }
    }
    assert _plan_from_revenuecat_payload(payload, Settings(), "u").plan == "free"


@pytest.mark.parametrize(
    ("period_type", "purchased", "started", "trial"),
    [
        # The entitlement's latest purchase or renewal starts the billing month.
        ("normal", "2026-11-14T09:30:00Z", datetime(2026, 11, 14, 9, 30, tzinfo=UTC), False),
        # A free trial: its own short live talk allowance.
        ("trial", "2026-11-28T08:00:00Z", datetime(2026, 11, 28, 8, 0, tzinfo=UTC), True),
        # A grant that names no purchase (promotional): the UTC month stands in.
        ("normal", None, None, False),
    ],
)
def test_revenuecat_record_gives_the_paid_period(period_type, purchased, started, trial):
    entitlement = {"expires_date": "2999-01-01T00:00:00Z", "product_identifier": "pro_monthly"}
    if purchased:
        entitlement["purchase_date"] = purchased
    payload = {
        "subscriber": {
            "entitlements": {"recall_pro": entitlement},
            "subscriptions": {"pro_monthly": {"period_type": period_type}},
        }
    }
    resolved = _plan_from_revenuecat_payload(payload, Settings(), "u")
    assert resolved.plan == "pro"
    assert (resolved.period.started_at, resolved.period.trial) == (started, trial)


_EXTRAS = {
    "daily_image_uploads",
    "daily_document_uploads",
    "daily_web_searches",
    "daily_image_searches",
    "daily_scanned_documents",
}


def test_free_counts_only_messages_and_pro_only_its_photos_follow_them():
    """Owner's limits, 2026-11-24. Free's uploads, searches and lookups have no number of
    their own: they follow its messages. Pro's photos follow its (unlimited) messages;
    its documents (100), searches (40) and lookups (30) count on their own."""
    settings = Settings(_env_file=None)
    for name in _EXTRAS:
        assert entitlements.follows_messages("free", name, settings)
        assert entitlements.follows_messages("pro", name, settings) is (
            name == "daily_image_uploads"
        )
    # Picture making is no part of a message: Free keeps its three a day.
    assert not entitlements.follows_messages("free", "daily_image_generations", settings)
    # The messages themselves never follow, whatever a plan lists.
    listed = Settings(_env_file=None, follow_messages=["daily_messages"])
    assert not entitlements.follows_messages("free", "daily_messages", listed)
    # A plan setting, not a code path: an empty list counts Free's caps again.
    off = Settings(_env_file=None, follow_messages=[])
    assert not any(entitlements.follows_messages("free", name, off) for name in _EXTRAS)


def test_every_listed_allowance_is_one():
    settings = Settings(_env_file=None)
    for listed in (settings.follow_messages, settings.follow_messages_pro):
        assert set(listed) <= set(get_args(entitlements.Allowance))


def test_pro_messages_are_unlimited_and_free_counts_ten():
    settings = Settings(_env_file=None)
    assert entitlements.is_unlimited("pro", "daily_messages", settings)
    assert not entitlements.is_unlimited("free", "daily_messages", settings)
    assert entitlements.allowance("free", "daily_messages", settings) == 10
    # The cost guard behind Pro's unlimited chat stays.
    assert not entitlements.is_unlimited("pro", "daily_tokens", settings)


@pytest.mark.parametrize(
    ("plan_id", "characters", "in_plan"),
    # Owner, 2026-11-30: Pro reads 100,000 characters a day in the natural voice; Free's
    # phone reads with its own voice (no natural voice in the plan).
    [("pro", 100_000, True), ("free", 0, False)],
)
def test_read_aloud_counts_characters_a_day(plan_id, characters, in_plan):
    settings = Settings(_env_file=None)
    assert not entitlements.is_unlimited(plan_id, "daily_speech_tts", settings)
    assert entitlements.allowance(plan_id, "daily_speech_tts", settings) == characters
    assert entitlements.can_use(plan_id, "speech_tts", settings) is in_plan


@pytest.mark.parametrize(
    ("plan_id", "free_cap", "pro_cap", "cap", "ceiling"),
    [
        # Free stops at the global cap; Pro at its own, three times it unless set.
        ("free", 100.0, None, 100.0, 0.50),
        ("pro", 100.0, None, 300.0, 5.0),
        ("pro", 100.0, 250.0, 250.0, 5.0),
        # No global cap (dev, tests): none for either plan.
        ("pro", 0.0, None, 0.0, 5.0),
    ],
)
def test_spend_caps_and_ceilings_per_plan(plan_id, free_cap, pro_cap, cap, ceiling):
    settings = Settings(
        _env_file=None, daily_global_spend_usd=free_cap, daily_global_spend_usd_pro=pro_cap
    )
    assert entitlements.spend_cap_usd(plan_id, settings) == cap
    assert entitlements.daily_spend_ceiling_usd(plan_id, settings) == ceiling


@pytest.mark.parametrize(
    ("plan_id", "trial", "minutes"),
    [("pro", False, 60), ("pro", True, 10), ("free", True, 0), ("free", False, 0)],
)
def test_live_talk_minutes_per_billing_month_and_trial(plan_id, trial, minutes):
    assert entitlements.live_talk_minutes(plan_id, Settings(_env_file=None), trial=trial) == minutes
