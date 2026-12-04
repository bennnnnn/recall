"""RevenueCat entitlements, its webhook and the hourly reconcile."""

from pydantic import BaseModel


class BillingSettings(BaseModel):
    revenuecat_secret_key: str = ""
    revenuecat_webhook_auth: str = ""
    # Pro's entitlement: the monthly and the yearly product both grant it.
    revenuecat_entitlement_id: str = "recall_pro"
    # Who a sandbox or test purchase (TestFlight, a sandbox Apple ID, a Play license tester,
    # App Review) grants Pro to outside development: these account ids (JSON list), or
    # ["*"] for every account, kept only while a build is in App Review (its reviewer's
    # account is not known ahead). Empty: nobody, so a tester's free purchase never makes a
    # production account Pro. docs/PRODUCTION.md §4b "Test purchases and App Review".
    revenuecat_sandbox_allowed_user_ids: list[str] = []
    billing_reconcile_enabled: bool = True
    billing_reconcile_interval_seconds: int = 3600
    billing_reconcile_batch_size: int = 25
    # Pause between the cycle's RevenueCat REST calls, to stay inside its rate limit.
    billing_reconcile_rest_gap_seconds: float = 0.2
    # RevenueCat webhooks require a shared secret. In dev with no secret
    # configured, the webhook is 503 by default; set this true ONLY when
    # testing locally so a missing secret never silently accepts webhooks on
    # a non-production host (environment alone must not skip auth).
    dev_allow_unauthed_webhooks: bool = False
