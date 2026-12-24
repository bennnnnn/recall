import re
from datetime import datetime
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    AliasChoices,
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    ValidationInfo,
    computed_field,
    field_validator,
)

from app.core.delete_confirmation import DeleteConfirmation
from app.core.validation import (
    LOCALE_NAMES,
    normalize_avatar_url,
    normalize_display_name,
    normalize_locale_code,
    supported_locale_code,
)
from app.models.model_removal import current_choices, requested_choice
from app.models.schemas.common import (
    EmojiUse,
    ModelChoice,
    ReplyVoice,
    ResponseTone,
)
from app.models.schemas.text import UserText
from app.models.voice_catalog import reply_voice_for_app

# The longest custom instructions a user may save; the prompt builders read this too.
CUSTOM_INSTRUCTIONS_MAX_CHARS = 1000


def chosen_model_id(enabled_models: list[str] | None) -> str:
    """The model a message uses: "auto", or with Auto off the first model turned on.

    ``enabled_models`` is the one source: the phone's "Messages use" row and the chat's
    settings card both reorder it. ``users.default_model`` is only a stored copy.
    """
    if enabled_models is None or "auto" in enabled_models:
        return "auto"
    return next((model for model in enabled_models if model != "auto"), "auto")


# The column the suggestions switch (``push_suggestions_enabled``) is stored in: the nudges'
# indexed scan reads it (``ix_users_engagement_scan``). The account response, its update and
# the data export all name the switch, never the column.
PUSH_SUGGESTIONS_COLUMN = "push_engagement_enabled"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    name: str | None
    avatar_url: str | None
    plan: str = "free"
    enabled_models: list[str] | None = None
    response_tone: str = "professional"
    emoji_use: str = "more"
    memory_enabled: bool
    follow_up_suggestions_enabled: bool = True
    memory_include_sensitive: bool = False
    web_search_enabled: bool = True
    image_search_enabled: bool = True
    # When the user agreed to what is sent to outside AI services; null until then.
    ai_data_consent_at: datetime | None = None
    push_notifications_enabled: bool = True
    push_reminders_enabled: bool = True
    # An answer ready after the phone left, and a nudge back after a few quiet days: one
    # switch each. No switch shows ``push_notifications_enabled``, the account's overall state.
    push_answers_enabled: bool = True
    push_suggestions_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("push_suggestions_enabled", PUSH_SUGGESTIONS_COLUMN),
    )
    reminder_lead_minutes: int = 10
    quiet_hours_enabled: bool = True
    quiet_hours_start_minute: int = 1320
    quiet_hours_end_minute: int = 420
    locale: str = "en"
    # The reply voice the user picked; null when they never did (the app language's first
    # voice). The voice a reply really plays in is ``reply_voice_heard`` below.
    reply_voice: str | None = None
    timezone: str = "UTC"
    location: str | None = None
    # When the user last set the Location switch; read before ``location_enabled`` below.
    location_chosen_at: datetime | None = None
    # On, off, or null when never chosen: the phone asks then, through the system sheet,
    # and never turns an off back on.
    location_enabled: bool | None = None
    custom_instructions: str | None = None
    age: int | None = None
    country: str | None = None
    job: str | None = None
    created_at: datetime
    google_sub: str | None = Field(default=None, exclude=True)
    apple_sub: str | None = Field(default=None, exclude=True)

    @field_validator("enabled_models")
    @classmethod
    def drop_removed_models(cls, value: list[str] | None, info: ValidationInfo) -> list[str] | None:
        """A model the catalog dropped since it was saved, or one the plan no longer
        includes, is off; with none left, Auto (``plan.saved_choices``): Settings shows the
        models messages really use."""
        from app.core.config import get_settings
        from app.modules.billing.plan import saved_choices

        return saved_choices(info.data.get("plan"), value, get_settings())

    @field_validator("location_enabled")
    @classmethod
    def location_never_chosen_is_null(cls, value: bool | None, info: ValidationInfo) -> bool | None:
        """The stored switch starts false: off only once the user chose (``location_chosen_at``)."""
        if value:
            return True
        return False if info.data.get("location_chosen_at") is not None else None

    # mypy rejects a decorator over @property; pydantic documents this ignore.
    @computed_field  # type: ignore[prop-decorator]
    @property
    def default_model(self) -> str:
        """Derived from ``enabled_models`` (``chosen_model_id``), never stored apart."""
        return chosen_model_id(self.enabled_models)

    # mypy rejects a decorator over @property; pydantic documents this ignore.
    @computed_field  # type: ignore[prop-decorator]
    @property
    def reply_voice_heard(self) -> str:
        """The voice a reply in the app's language really plays in: the one picked, or the
        list's first voice (``voice_catalog.reply_voice_for_app``)."""
        locale = normalize_locale_code(self.locale)
        return reply_voice_for_app(locale, self.reply_voice)

    # mypy rejects a decorator over @property; pydantic documents this ignore.
    @computed_field  # type: ignore[prop-decorator]
    @property
    def sign_in_provider(self) -> str:
        google = self.google_sub if isinstance(self.google_sub, str) and self.google_sub else None
        apple = self.apple_sub if isinstance(self.apple_sub, str) and self.apple_sub else None
        if google and not google.startswith(("dev:", "review:")):
            return "google"
        if apple:
            return "apple"
        if google and google.startswith("review:"):
            # The store-review account (modules/account/review_login.py).
            return "email"
        return "dev"

    # mypy rejects a decorator over @property; pydantic documents this ignore.
    @computed_field  # type: ignore[prop-decorator]
    @property
    def apple_linked(self) -> bool:
        """Signs in with Apple (alone or beside Google): deleting the account on
        iOS asks Apple once more so the server can revoke the Apple grant."""
        return isinstance(self.apple_sub, str) and bool(self.apple_sub)

    # mypy rejects a decorator over @property; pydantic documents this ignore.
    @computed_field  # type: ignore[prop-decorator]
    @property
    def features(self) -> list[str]:
        """What this plan includes, so the app can show locks. The server still
        checks every request; this is display only."""
        from app.core.config import get_settings
        from app.modules.billing.entitlements import features_for

        return list(features_for(self.plan, get_settings()))


class UserUpdate(BaseModel):
    name: UserText | None = Field(default=None, min_length=1, max_length=80)
    avatar_url: UserText | None = Field(default=None, max_length=64)
    default_model: ModelChoice | None = None
    enabled_models: list[str] | None = None
    response_tone: ResponseTone | None = None
    emoji_use: EmojiUse | None = None
    memory_enabled: bool | None = None
    follow_up_suggestions_enabled: bool | None = None
    memory_include_sensitive: bool | None = None
    web_search_enabled: bool | None = None
    image_search_enabled: bool | None = None
    # true records agreement to the outside-AI disclosure at the server's clock;
    # false withdraws it. The client never sends the time itself.
    ai_data_consent: bool | None = None
    push_notifications_enabled: bool | None = None
    push_reminders_enabled: bool | None = None
    push_answers_enabled: bool | None = None
    push_suggestions_enabled: bool | None = None
    # A reply's voice (``voice_catalog``); null when never picked: the app language's first voice.
    reply_voice: ReplyVoice | None = None
    reminder_lead_minutes: int | None = Field(default=None, ge=5, le=60)
    quiet_hours_enabled: bool | None = None
    quiet_hours_start_minute: int | None = Field(default=None, ge=0, le=1439)
    quiet_hours_end_minute: int | None = Field(default=None, ge=0, le=1439)
    locale: UserText | None = None
    timezone: UserText | None = Field(default=None, max_length=64)
    location: UserText | None = Field(default=None, max_length=128)
    location_enabled: bool | None = None
    custom_instructions: UserText | None = Field(
        default=None, max_length=CUSTOM_INSTRUCTIONS_MAX_CHARS
    )
    age: int | None = Field(default=None, ge=13, le=120)
    country: UserText | None = Field(default=None, max_length=64)
    job: UserText | None = Field(default=None, max_length=128)

    # Settings every account stores a value for: null is no value for one (written as is,
    # it failed the NOT NULL column with a 500). Leaving a field out leaves it alone.
    @field_validator(
        "default_model",
        "response_tone",
        "emoji_use",
        "memory_enabled",
        "follow_up_suggestions_enabled",
        "memory_include_sensitive",
        "web_search_enabled",
        "image_search_enabled",
        "push_notifications_enabled",
        "push_reminders_enabled",
        "push_answers_enabled",
        "push_suggestions_enabled",
        "reminder_lead_minutes",
        "quiet_hours_enabled",
        "quiet_hours_start_minute",
        "quiet_hours_end_minute",
        "locale",
        "timezone",
        "location_enabled",
        mode="before",
    )
    @classmethod
    def reject_null_setting(cls, value: object) -> object:
        if value is None:
            raise ValueError("This setting needs a value; leave it out to keep it.")
        return value

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        normalized = normalize_display_name(value)
        if not normalized:
            raise ValueError("Name must be 1\u201380 characters.")
        return normalized

    @field_validator("avatar_url")
    @classmethod
    def validate_avatar_url(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return normalize_avatar_url(value)

    @field_validator("enabled_models")
    @classmethod
    def validate_enabled_models(cls, value: list[str] | None) -> list[str] | None:
        """The phone sends back the switches it was given: one the catalog has dropped since
        is left out (``current_choices``), so the rest still save. A name that was never
        an alias is refused (``requested_choice``)."""
        if value is None:
            return None
        for entry in value:
            requested_choice(entry)
        kept = current_choices(value)
        if not kept:
            raise ValueError("Turn on Auto or at least one model.")
        return kept

    @field_validator("reminder_lead_minutes")
    @classmethod
    def validate_reminder_lead_minutes(cls, value: int | None) -> int | None:
        if value is None:
            return None
        if value not in {5, 10, 15, 30, 60}:
            raise ValueError("reminder_lead_minutes must be 5, 10, 15, 30, or 60")
        return value

    @field_validator("custom_instructions", "country", "job")
    @classmethod
    def validate_optional_profile_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        text = value.strip()
        return text or None

    @field_validator("locale")
    @classmethod
    def validate_locale(cls, value: str | None) -> str | None:
        if value is None:
            return None
        # Empty/whitespace locale → no change (treat as unset), matching the
        # custom_instructions blank-clears behavior.
        if not value.strip():
            return None
        code = supported_locale_code(value)
        if code is None:
            supported = ", ".join(sorted(LOCALE_NAMES))
            raise ValueError(f"Unsupported locale code. Supported: {supported}.")
        return code

    @field_validator("timezone")
    @classmethod
    def validate_timezone(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        try:
            return ZoneInfo(cleaned).key
        except ZoneInfoNotFoundError as exc:
            raise ValueError("Invalid IANA timezone name.") from exc


# Our refresh tokens are 43 characters (``secrets.token_urlsafe(32)``); a provider's ID
# token is a JWT of one or two kilobytes. Each is read as a Redis key or verified, so an
# unbounded string was a Redis key of any size.
REFRESH_TOKEN_MAX_CHARS = 256
ID_TOKEN_MAX_CHARS = 8192


class DeviceSessionIn(BaseModel):
    device_label: UserText | None = Field(default=None, max_length=80)
    platform: UserText | None = Field(default=None, max_length=16)


class SignInRequest(DeviceSessionIn):
    # true: the button tapped sits under the outside-AI disclosure (the phone's sign-in
    # page), so the tap is the agreement and the sign-in records ``ai_data_consent_at``.
    # Absent (an older phone, the web): consent is asked after sign-in, as before.
    ai_data_consent: bool = False
    # The language the sign-in page was shown in (the phone's own, when Recall has it).
    # Only a new account takes it; one it cannot use is dropped, never a refused sign-in.
    locale: str | None = None

    @field_validator("locale")
    @classmethod
    def _supported_locale(cls, value: str | None) -> str | None:
        return supported_locale_code(value)


class GoogleAuthRequest(SignInRequest):
    id_token: str = Field(max_length=ID_TOKEN_MAX_CHARS)


class AppleAuthRequest(SignInRequest):
    id_token: str = Field(max_length=ID_TOKEN_MAX_CHARS)
    name: UserText | None = None
    # The raw nonce; the app gave Apple its SHA-256, which the token carries.
    nonce: str | None = Field(default=None, max_length=256)


# One address: something before an @, a dotted domain after it, no spaces. Not a
# deliverability check (dev addresses use .local), only enough to refuse "not-an-email".
_EMAIL_SHAPE = re.compile(r"[^@\s]+@[^@\s.]+(?:\.[^@\s.]+)+")


class DevAuthRequest(SignInRequest):
    email: UserText = Field(default="dev@recall.local", max_length=254)
    name: UserText = "bini"

    @field_validator("email")
    @classmethod
    def _is_an_email(cls, value: str) -> str:
        cleaned = value.strip()
        if not _EMAIL_SHAPE.fullmatch(cleaned):
            raise ValueError("not an email address")
        return cleaned


class EmailAuthRequest(SignInRequest):
    """The store-review sign-in (``modules/account/review_login.py``). Any text is taken as
    the email: one that is no address is simply not the review account's."""

    email: UserText = Field(min_length=1, max_length=254)
    # Secret: never in a repr, a log line or an error's input echo.
    password: SecretStr = Field(min_length=1, max_length=1024)


class EmailCodeStartRequest(BaseModel):
    """Email-code sign-in's first step (``modules/account/email_code.py``)."""

    email: UserText = Field(max_length=254)
    # The language of the no-account email: the phone's, as the sign-in page was shown in.
    locale: str | None = None

    @field_validator("email")
    @classmethod
    def _is_an_email(cls, value: str) -> str:
        cleaned = value.strip()
        if not _EMAIL_SHAPE.fullmatch(cleaned):
            raise ValueError("not an email address")
        return cleaned

    @field_validator("locale")
    @classmethod
    def _supported_locale(cls, value: str | None) -> str | None:
        return supported_locale_code(value)


class EmailCodeStartOut(BaseModel):
    """What the phone asks next: the emailed code, or the store-review password. ``sent``:
    this start sent a code; false, the last code sent still works (a start within the
    address's minute, or past its hour), and the phone says to use it. An address with no
    account keeps a code too, so this tells nothing about accounts."""

    next: Literal["code", "password"]
    sent: bool = False


class EmailCodeAuthRequest(SignInRequest):
    email: UserText = Field(min_length=1, max_length=254)
    code: str = Field(min_length=1, max_length=16)


class AuthResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    user: UserOut
    csrf_token: str | None = None


class RefreshRequest(DeviceSessionIn):
    refresh_token: str | None = Field(default=None, max_length=REFRESH_TOKEN_MAX_CHARS)


class AuthSessionOut(BaseModel):
    id: str
    device_label: str | None = None
    platform: str | None = None
    # Datetimes, so they serialize as every other response's do (UTC as ``Z``); the
    # session record keeps ISO text in Redis, and they went out as that text (``+00:00``).
    created_at: datetime | None = None
    last_seen_at: datetime | None = None
    current: bool = False


class AuthSessionListOut(BaseModel):
    sessions: list[AuthSessionOut]


class LogoutRequest(BaseModel):
    refresh_token: str | None = Field(default=None, max_length=REFRESH_TOKEN_MAX_CHARS)
    # This device's Expo push token: logout forgets it, so the account's reminders stop.
    expo_push_token: str | None = Field(default=None, min_length=8, max_length=512)


class AccountDeleteRequest(DeleteConfirmation):
    # ``confirm`` says it means it (core/delete_confirmation.py): the phone's confirm dialog
    # sends it, so a bearer token alone, replayed or sent by mistake, deletes nothing.
    # A fresh Sign in with Apple code (Apple-linked accounts on iOS); the
    # server trades it for the user's Apple token and revokes that.
    apple_authorization_code: str | None = Field(default=None, max_length=2048)


class SettingsChangeOut(BaseModel):
    field: str
    value: str
    label: str


class SettingsConfirmOut(BaseModel):
    user: UserOut
    appearance: str | None = None
    applied: list[SettingsChangeOut]
