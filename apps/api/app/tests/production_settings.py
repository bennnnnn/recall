"""One production configuration that passes ``validate_production_settings``.

Tests of a single boot rule start from it and change the one value the rule reads,
so a new required key is added here once instead of in every test.
"""

from __future__ import annotations

from typing import Any

from app.core.config import Settings
from app.tests.fakes import isolated_settings

PRODUCTION_VALUES: dict[str, Any] = dict(
    environment="production",
    database_url="postgresql+asyncpg://app:pw@ep-calm-1.us-east-1.aws.neon.tech/neondb",
    redis_url="rediss://default:pw@relaxed-1.upstash.io:6379",
    dev_auth_enabled=False,
    mock_llm_enabled=False,
    jwt_secret="super-secret-key-that-is-at-least-32-chars!!",
    google_client_id="client-id",
    cors_origins="https://app.recall.app",
    openrouter_api_key="sk-or-xxx",
    openai_api_key="sk-openai-xxx",
    gemini_api_key="gm-xxx",
    revenuecat_webhook_auth="whsec-xxx",
    revenuecat_secret_key="sk_rc_xxx",
    storage_backend="r2",
    r2_account_id="acct",
    r2_access_key_id="key",
    r2_secret_access_key="secret",
    r2_bucket="recall",
    daily_global_spend_usd=100.0,
    process_role="api",
    sentry_dsn="https://key@o1.ingest.sentry.io/1",
    apple_team_id="TEAM123456",
    apple_key_id="KEY1234567",
    apple_private_key="-----BEGIN PRIVATE KEY-----\nx\n-----END PRIVATE KEY-----",
    support_email="support@recall.app",
    trust_x_forwarded_for=True,
)


def production_settings(**overrides: Any) -> Settings:
    """A production ``Settings`` that boots, with ``overrides`` applied."""
    return isolated_settings(**{**PRODUCTION_VALUES, **overrides})
