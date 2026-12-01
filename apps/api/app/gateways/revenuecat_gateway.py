"""RevenueCat REST API — subscriber entitlement lookup."""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

from app.core import sentry
from app.core.log_text import log_safe
from app.gateways.http_client import get_pooled_client

logger = logging.getLogger(__name__)

REVENUECAT_API = "https://api.revenuecat.com/v1/subscribers"
REVENUECAT_TIMEOUT_SECONDS = 15.0

# The two kinds of id a subscriber of ours has: our user id (a UUID: the phone configures
# RevenueCat with the signed-in user's id) and the anonymous id RevenueCat gives a purchase
# made before sign-in, which a TRANSFER names among its sources.
_APP_USER_ID = (
    r"[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}"
    r"|\$RCAnonymousID:[0-9A-Fa-f]{32}"
)


def subscriber_id(app_user_id: str) -> str | None:
    """*app_user_id* when it has the shape of one of our subscribers' ids, else None.

    Only an id that passed is put in the URL, so whatever a webhook names, the request asks
    for one subscriber's record and nothing else: no "/", "?", "." or "%" can reach the path
    (CodeQL py/partial-ssrf, which knows this ``re.fullmatch`` as the check).
    """
    if re.fullmatch(_APP_USER_ID, app_user_id):
        return app_user_id
    return None


async def fetch_subscriber(secret_key: str, app_user_id: str) -> dict[str, Any] | None:
    checked = subscriber_id(app_user_id)
    if not secret_key.strip() or checked is None:
        return None
    # Encoded as RevenueCat asks: the anonymous id's "$" and ":" go as %24 and %3A.
    url = f"{REVENUECAT_API}/{quote(checked, safe='')}"
    try:
        response = await get_pooled_client(REVENUECAT_TIMEOUT_SECONDS).get(
            url,
            headers={
                "Authorization": f"Bearer {secret_key.strip()}",
                "Accept": "application/json",
            },
        )
        if response.status_code == 404:
            return None
        response.raise_for_status()
        payload = response.json()
        return payload if isinstance(payload, dict) else None
    except Exception:
        logger.exception("RevenueCat subscriber fetch failed user=%s", log_safe(app_user_id))
        sentry.report_breadcrumb(
            "billing.revenuecat",
            "subscriber fetch failed",
            level="error",
            data={"app_user_id": app_user_id},
        )
        sentry.report_message("RevenueCat subscriber fetch failed", level="warning")
        return None


def _in_future(raw: object, field: str) -> bool:
    """True when *raw* is an ISO-8601 time after now; a missing or bad one is not."""
    if not isinstance(raw, str) or not raw.strip():
        return False
    try:
        moment = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        logger.warning("Invalid RevenueCat %s: %s", field, raw)
        return False
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment > datetime.now(UTC)


def _bought_in_sandbox(subscriber: dict[str, Any], ent: dict[str, Any]) -> bool:
    """Whether the purchase behind an entitlement was a sandbox or test one.

    The entitlement names its product (``product_identifier``); that product's record under
    ``subscriptions`` (keyed without a Play base plan's ``:plan`` suffix) or
    ``non_subscriptions`` carries RevenueCat's ``is_sandbox``. A promotional grant's record
    says false; a product with no record is not called a test.
    """
    product = ent.get("product_identifier")
    if not isinstance(product, str) or not product:
        return False
    for key in dict.fromkeys((product, product.split(":", 1)[0])):
        record = (subscriber.get("subscriptions") or {}).get(key)
        if isinstance(record, dict):
            return record.get("is_sandbox") is True
        purchases = (subscriber.get("non_subscriptions") or {}).get(key)
        if isinstance(purchases, list) and purchases and isinstance(purchases[-1], dict):
            return purchases[-1].get("is_sandbox") is True
    return False


def entitlement_active(
    payload: dict[str, Any], entitlement_id: str, *, allow_sandbox: bool = True
) -> bool:
    """Whether the subscriber holds *entitlement_id* now.

    No ``expires_date`` is a grant that never ends (lifetime, promotional).
    Otherwise it holds until ``expires_date`` or, while a renewal is failing
    (BILLING_ISSUE), until the store's ``grace_period_expires_date``,
    whichever is later. Without *allow_sandbox*, one a sandbox or test purchase granted
    does not count (``_bought_in_sandbox``).
    """
    subscriber = payload.get("subscriber")
    if not isinstance(subscriber, dict):
        return False
    entitlements = subscriber.get("entitlements")
    if not isinstance(entitlements, dict):
        return False
    ent = entitlements.get(entitlement_id)
    if not isinstance(ent, dict):
        return False
    if not allow_sandbox and _bought_in_sandbox(subscriber, ent):
        return False
    expires_raw = ent.get("expires_date")
    if not isinstance(expires_raw, str) or not expires_raw.strip():
        return True
    return _in_future(expires_raw, "expires_date") or _in_future(
        ent.get("grace_period_expires_date"), "grace_period_expires_date"
    )


def _moment(raw: object) -> datetime | None:
    """An ISO-8601 time RevenueCat wrote, in UTC; None for a missing or bad one."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        moment = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def entitlement_period(
    payload: dict[str, Any], entitlement_id: str
) -> tuple[datetime | None, bool]:
    """When the entitlement's current paid period (or trial) started, and whether it is a
    free trial: the entitlement's ``purchase_date`` (the latest purchase or renewal) and
    its product's ``period_type`` in ``subscriptions`` ("trial"). (None, False) when the
    record says neither (a promotional or lifetime grant names no period)."""
    subscriber = payload.get("subscriber")
    entitlements = subscriber.get("entitlements") if isinstance(subscriber, dict) else None
    ent = entitlements.get(entitlement_id) if isinstance(entitlements, dict) else None
    if not isinstance(ent, dict):
        return None, False
    product = ent.get("product_identifier")
    subscriptions = subscriber.get("subscriptions") if isinstance(subscriber, dict) else None
    sub = subscriptions.get(product) if isinstance(subscriptions, dict) and product else None
    trial = isinstance(sub, dict) and str(sub.get("period_type") or "").lower() == "trial"
    return _moment(ent.get("purchase_date")), trial
