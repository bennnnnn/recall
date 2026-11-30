"""No email provider in production means no email, said plainly.

The gateway's mock path returned True in every environment, so with
RESEND_API_KEY unset in production welcome and receipt emails were dropped
silently while reported sent.
"""

from __future__ import annotations

import logging
from typing import Any

import pytest

from app.core.config import Settings
from app.gateways import email_gateway


async def _sent(settings: Settings, **message: Any) -> bool:
    """Whether the gateway sent ``message`` (``deliver_email``'s outcome)."""
    return (await email_gateway.deliver_email(settings, **message)).sent


@pytest.mark.parametrize(
    "environment, key, enabled, can_send",
    [
        ("production", "", True, False),
        ("staging", "", True, False),
        ("production", "re_live", True, True),
        ("development", "", True, True),  # logged as a mock
        ("test", "", True, True),
        ("production", "re_live", False, False),
    ],
)
def test_can_send(environment: str, key: str, enabled: bool, can_send: bool) -> None:
    settings = Settings(environment=environment, resend_api_key=key, email_enabled=enabled)
    assert email_gateway.can_send(settings) is can_send


async def test_production_without_a_key_reports_not_sent(caplog: pytest.LogCaptureFixture) -> None:
    settings = Settings(environment="production", resend_api_key="")
    with caplog.at_level(logging.WARNING, logger="app.gateways.email_gateway"):
        sent = await _sent(
            settings, to="user@example.com", subject="Reminder", html="<p>x</p>", text="x"
        )
    assert sent is False
    assert "RESEND_API_KEY is not set" in caplog.text
    assert "user@example.com" not in caplog.text


async def test_development_without_a_key_still_mocks_a_send() -> None:
    settings = Settings(environment="development", resend_api_key="")
    assert await _sent(settings, to="user@example.com", subject="Hi", html="<p>x</p>", text="x")


@pytest.mark.parametrize(
    "environment, key, enabled, warns",
    [
        ("production", "", True, True),
        ("production", "re_live", True, False),
        ("production", "", False, False),  # turned off on purpose
        ("development", "", True, False),
    ],
)
def test_boot_warning_when_email_is_on_but_cannot_send(
    caplog: pytest.LogCaptureFixture, environment: str, key: str, enabled: bool, warns: bool
) -> None:
    settings = Settings(environment=environment, resend_api_key=key, email_enabled=enabled)
    with caplog.at_level(logging.WARNING, logger="app.gateways.email_gateway"):
        email_gateway.warn_if_unavailable(settings)
    assert ("RESEND_API_KEY is not set" in caplog.text) is warns
