"""The HTTP edge: CORS, client IPs behind the proxy, rate limits, body caps, chat sockets."""

from pydantic import BaseModel, field_validator

from app.core.app_release import is_plain_release


class EdgeSettings(BaseModel):
    cors_origins: str = ""
    # Only trust X-Forwarded-For when deployed behind a known reverse proxy (Fly, etc.).
    trust_x_forwarded_for: bool = False
    # Peer CIDRs allowed to append X-Forwarded-For (private/LB ranges by default).
    # Include Fly 6PN (fdaa::/16) so IPv6 mesh peers are trusted when XFF is on.
    trusted_proxy_cidrs: str = "10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,127.0.0.1/32,fdaa::/16"

    # Per-user/IP REST requests per minute (health + webhooks excluded).
    rest_rate_limit_per_minute: int = 240
    # Google/Apple sign-in and token refresh per IP a minute, a flood backstop checked
    # before any token is verified (modules/account/signin_limit.py, refresh_limit.py);
    # the real budgets are per identity and per account. Sized for carrier NAT: one
    # address fronts hundreds of phones, each refreshing about once an hour.
    signin_per_ip_per_minute: int = 500
    refresh_per_ip_per_minute: int = 500
    # Chat WebSockets (modules/chat/transport/ws_limits.py): open sockets per user across all
    # machines (counted in Redis), and seconds idle between turns before a close.
    # 0 disables either.
    ws_max_sockets_per_user: int = 5
    ws_idle_timeout_seconds: float = 300.0
    # Seconds a new chat socket has to send its auth frame before it is dropped.
    ws_auth_timeout_seconds: float = 10.0
    # Request body caps (core/body_limit.py). A declared Content-Length over
    # the cap is refused before any byte is read; a chunked body is counted as
    # it streams. JSON routes stay far below 1 MiB (chat text is 32k chars).
    # Photo/audio routes (transcribe ~6.7 MB, local attachment upload 10 MiB)
    # get the upload cap. 0 disables a cap.
    max_request_body_bytes: int = 1_048_576
    max_upload_request_body_bytes: int = 12 * 1024 * 1024
    support_email: str = ""  # contact on the /legal pages; production boot refuses it empty

    # The oldest app version the API serves ("1.4.0"): a build naming an older one gets 426
    # ``update_required`` on every call and shows only "Update Raylem"
    # (core/app_version_gate.py). Empty serves every version. A build already on phones
    # cannot learn a store address later, so the refusal carries both listings (the
    # sharing section's SHARE_APP_STORE_URL and SHARE_PLAY_STORE_URL); production boot
    # refuses MIN_APP_VERSION without them.
    min_app_version: str = ""

    @field_validator("min_app_version")
    @classmethod
    def _min_app_version_is_a_release(cls, value: str) -> str:
        # A typo must stop the boot, never serve every version while looking switched on.
        value = value.strip()
        # Held whole: release_numbers reads a version's front, so "1,4,0" would be 1.0.0.
        if value and not is_plain_release(value):
            raise ValueError(f"MIN_APP_VERSION must be a release such as 1.4.0, got {value!r}")
        return value
