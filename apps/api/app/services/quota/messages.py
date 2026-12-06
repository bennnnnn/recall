from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.models.orm import User
from app.modules.billing.entitlements import is_paid

# Plan names are the app's to show (i18n); server copy says "upgrade", never a
# plan name, and never a number that config owns.
# Shown when the daily quota is exhausted — avoid internal "token" wording.
# Counters reset at midnight UTC (not the user's local timezone); each message says that
# moment on the user's own clock where their zone is known (``said_on_their_clock``).
QUOTA_EXCEEDED_MESSAGE_FREE = (
    "You've used up today's free limit. Upgrade for more — or try again after midnight UTC."
)
QUOTA_EXCEEDED_MESSAGE_PAID = "You've reached today's limit. Try again after midnight UTC."

IMAGE_LIMIT_EXCEEDED_MESSAGE_FREE = (
    "You've reached today's image upload limit. Upgrade for more — or try again after midnight UTC."
)
IMAGE_LIMIT_EXCEEDED_MESSAGE_PAID = (
    "You've reached today's image upload limit. Try again after midnight UTC."
)
DOCUMENT_LIMIT_EXCEEDED_MESSAGE_FREE = (
    "You've reached today's file upload limit. Upgrade for more — or try again after midnight UTC."
)
DOCUMENT_LIMIT_EXCEEDED_MESSAGE_PAID = (
    "You've reached today's file upload limit. Try again after midnight UTC."
)

SPEECH_LIMIT_EXCEEDED_MESSAGE = (
    "You've reached today's voice transcription limit. Try again after midnight UTC."
)
SPEECH_NOT_IN_PLAN_MESSAGE = "Voice input isn't part of your plan. Upgrade to dictate messages."
SPEECH_RATE_LIMIT_MESSAGE = "Too many voice requests. Please wait a moment and try again."
SPEECH_TTS_RATE_LIMIT_MESSAGE = "Too many Listen requests. Please wait a moment and try again."
# The natural voice's characters for today are used: the phone reads with its own voice.
SPEECH_TTS_LIMIT_EXCEEDED_MESSAGE = (
    "You've used today's natural voice for Listen. Your phone's voice reads until midnight UTC."
)
SPEECH_TTS_NOT_IN_PLAN_MESSAGE = (
    "The natural voice for Listen isn't part of your plan. "
    "Upgrade for it, or use your phone's voice."
)

IMAGE_GENERATION_LIMIT_EXCEEDED_MESSAGE_FREE = (
    "You've reached today's image generation limit. "
    "Upgrade for more — or try again after midnight UTC."
)
IMAGE_GENERATION_LIMIT_EXCEEDED_MESSAGE_PAID = (
    "You've reached today's image generation limit. Try again after midnight UTC."
)
IMAGE_GENERATION_NOT_IN_PLAN_MESSAGE = "Image generation isn't part of your plan. Upgrade for it."
IMAGE_GENERATION_SPEND_CAP_MESSAGE = "Image generation is temporarily unavailable. Try again later."

IMAGE_SEARCH_LIMIT_EXCEEDED_MESSAGE_FREE = (
    "You've reached today's photo lookup limit. Upgrade for more — or try again after midnight UTC."
)
IMAGE_SEARCH_LIMIT_EXCEEDED_MESSAGE_PAID = (
    "You've reached today's photo lookup limit. Try again after midnight UTC."
)
IMAGE_SEARCH_SPEND_CAP_MESSAGE = "Photo lookup is temporarily unavailable. Try again later."

LIVE_TALK_NOT_IN_PLAN_MESSAGE = (
    "Live talk isn't part of your plan. Upgrade to talk with Raylem out loud."
)
LIVE_TALK_MINUTES_USED_MESSAGE = (
    "You've used your live talk minutes. They renew with your plan's next month."
)
LIVE_TALK_RATE_LIMIT_MESSAGE = "Too many live talk requests. Please wait a moment and try again."
LIVE_TALK_SAVES_USED_MESSAGE = (
    "This live talk call can't save more turns. Hang up and start a new call to keep going."
)

VOICE_SPEND_CAP_MESSAGE = "Voice is temporarily unavailable. Try again later."

# The plan's share of today's global spend, not the user's allowance: no upgrade offer,
# and none of the phone's quota phrases ("daily limit", "today's limit"), which it reads
# as the user's own limit. Free stops first; Pro keeps working to its own hard cap.
CHAT_SPEND_CAP_MESSAGE = (
    "Raylem is at capacity for today, so new messages are paused. Try again after midnight UTC."
)

# The user's own daily dollar ceiling (every feature together but live talk): their paid work stops,
# nobody else's. Code ``user_spend_cap`` on every surface, which the phone words itself.
USER_SPEND_CAP_MESSAGE = (
    "You've reached today's usage limit for your account. It resets after midnight UTC."
)


_UTC_RESET = "midnight UTC"


def reset_on_their_clock(zone_name: object, now: datetime | None = None) -> str:
    """When today's limits renew (the next UTC midnight) on the user's clock: "7:00 PM", or
    with its day when that falls on their next day ("Tue 7:00 PM"; New York at 8:30 PM
    would read a time already past). "midnight UTC" with no zone, or UTC itself."""
    if not isinstance(zone_name, str) or zone_name.strip() in {"", "UTC", "Etc/UTC"}:
        return _UTC_RESET
    try:
        zone = ZoneInfo(zone_name.strip())
    except (ZoneInfoNotFoundError, ValueError):
        return _UTC_RESET
    now_utc = (now or datetime.now(UTC)).astimezone(UTC)
    reset = datetime.combine(now_utc.date() + timedelta(days=1), time(), UTC).astimezone(zone)
    clock = f"{reset.hour % 12 or 12}:{reset.minute:02d} {'AM' if reset.hour < 12 else 'PM'}"
    return clock if reset.date() == now_utc.astimezone(zone).date() else f"{reset:%a} {clock}"


def said_on_their_clock(message: str, user: User | None) -> str:
    """*message* with its "midnight UTC" on *user*'s clock (``reset_on_their_clock``)."""
    if _UTC_RESET not in message:
        return message
    try:
        zone = user.timezone if user is not None else None
    except AttributeError:  # a caller's stand-in user with no zone: the server's words
        zone = None
    return message.replace(_UTC_RESET, reset_on_their_clock(zone))


def plan_message(user: User, *, free: str, paid: str) -> str:
    return said_on_their_clock(paid if is_paid(user) else free, user)


def quota_exceeded_message(user: User) -> str:
    return plan_message(user, free=QUOTA_EXCEEDED_MESSAGE_FREE, paid=QUOTA_EXCEEDED_MESSAGE_PAID)
