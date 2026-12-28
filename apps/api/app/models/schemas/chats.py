from datetime import date, datetime
from typing import Literal, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.validation import normalize_stored_chat_title
from app.models.schemas.common import (
    MessageFeedback,
    MessageFeedbackReason,
    MessageRole,
    ModelChoice,
)
from app.models.schemas.text import UserText


class ChatCreate(BaseModel):
    model: ModelChoice = "auto"


class ChatRename(BaseModel):
    title: UserText = Field(min_length=1, max_length=80)


class PinUpdate(BaseModel):
    pinned: bool


class ArchiveUpdate(BaseModel):
    archived: bool


# The most chats one bulk request may name; the phone sends a longer selection in parts.
BULK_CHAT_LIMIT = 200

# The longest message a turn takes, in characters. Text pasted as a file is read up to the
# same length (modules/attachments/pasted_text.py), so it reads as the same text typed would.
MESSAGE_MAX_CHARS = 32_000
# The files one message may carry: a send's ids, and the photos a stored message's markers
# name when it is read again (``attachments.markers``).
MESSAGE_MAX_ATTACHMENTS = 10


class ChatBulkAction(BaseModel):
    """Archive, unarchive or delete many chats in one request (the drawer's selection)."""

    action: Literal["archive", "unarchive", "delete"]
    chat_ids: list[UUID] = Field(min_length=1, max_length=BULK_CHAT_LIMIT)


class ChatBulkOut(BaseModel):
    """The chats the action changed: the user's own, still there. Any other id was skipped."""

    changed: list[UUID]


# The longest note the reasons sheet takes, in characters (the phone's field stops there).
FEEDBACK_NOTE_MAX_CHARS = 500


class FeedbackUpdate(BaseModel):
    """A reply's rating, and with a thumbs down why: the codes picked on the phone's reasons
    sheet, one or more, a repeat dropped, and the note written under them, trimmed (a blank
    one is none). Any rating but down clears both; a plain down keeps those already saved
    with a down (``messages_repository.set_feedback``)."""

    feedback: MessageFeedback | None = None
    reasons: list[MessageFeedbackReason] | None = Field(default=None, min_length=1)
    note: UserText | None = None

    @field_validator("reasons")
    @classmethod
    def drop_repeats(
        cls, reasons: list[MessageFeedbackReason] | None
    ) -> list[MessageFeedbackReason] | None:
        return None if reasons is None else list(dict.fromkeys(reasons))

    @field_validator("note")
    @classmethod
    def trim_note(cls, note: str | None) -> str | None:
        trimmed = (note or "").strip()
        if len(trimmed) > FEEDBACK_NOTE_MAX_CHARS:
            raise ValueError(f"A note is at most {FEEDBACK_NOTE_MAX_CHARS} characters")
        return trimmed or None

    @model_validator(mode="after")
    def why_only_with_down(self) -> Self:
        if (self.reasons is not None or self.note is not None) and self.feedback != "down":
            raise ValueError("Reasons and a note go only with a thumbs down")
        return self


class EmailDraftUpdate(BaseModel):
    """Structured EmailCard fields — rewritten into one ```email fence of the message."""

    # Which of the message's email drafts, counted from 0 (a Yes and a No are two).
    place: int = Field(ge=0, le=100)
    to: UserText | None = Field(default=None, max_length=320)
    subject: UserText | None = Field(default=None, max_length=300)
    body: UserText = Field(default="", max_length=20_000)

    @field_validator("to", "subject", mode="before")
    @classmethod
    def blank_header_to_none(cls, value: object) -> object:
        if isinstance(value, str):
            stripped = value.strip()
            return stripped or None
        return value


class ChatOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    title: str | None
    model: str
    pinned: bool = False
    archived: bool = False
    created_at: datetime
    updated_at: datetime

    @model_validator(mode="after")
    def sanitize_title(self) -> Self:
        self.title = normalize_stored_chat_title(self.title)
        return self


class ChatListOut(BaseModel):
    pinned: list[ChatOut] = Field(default_factory=list)
    today: list[ChatOut] = Field(default_factory=list)
    yesterday: list[ChatOut] = Field(default_factory=list)
    last_7_days: list[ChatOut] = Field(default_factory=list)
    this_month: list[ChatOut] = Field(default_factory=list)
    older: list[ChatOut] = Field(default_factory=list)
    archived: list[ChatOut] = Field(default_factory=list)
    # The dated groups page by keyset: pass it back as ``cursor`` for older chats.
    next_cursor: str | None = None
    # More archived chats than ``archived`` holds: GET /chats/archived?cursor= reads on.
    archived_next_cursor: str | None = None


class ChatCalendarOut(BaseModel):
    """A month's days with chats the user wrote in, or that the drawer files under it, each
    with its chats, newest first."""

    days: dict[date, list[ChatOut]] = Field(default_factory=dict)


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    client_message_id: UUID | None = None
    role: MessageRole
    content: str
    model: str | None
    feedback: MessageFeedback | None = None
    # A reply that did not finish: stopped by the user, or cut off.
    completion: Literal["interrupted", "user_stop"] | None = None
    related_prompts: list[str] | None = None
    created_at: datetime


class TurnStatusOut(BaseModel):
    state: Literal["processing", "completed", "failed", "cancelled", "unknown"]
    messages: list[MessageOut] = Field(max_length=2)


class MessagePageOut(BaseModel):
    messages: list[MessageOut]
    # Older messages precede the page.
    has_more: bool
    # Newer messages follow it: a page read ``around`` or ``after`` a message.
    has_more_after: bool = False


class _StreamClientContext(BaseModel):
    """Shared model + geo fields for message / regenerate / edit bodies."""

    model: ModelChoice | None = None
    client_timezone: UserText | None = Field(default=None, max_length=64)
    client_location: UserText | None = Field(default=None, max_length=200)
    client_latitude: float | None = Field(default=None, ge=-90, le=90)
    client_longitude: float | None = Field(default=None, ge=-180, le=180)


# A reply is far shorter; a larger count of what a client drew is not one it drew.
SHOWN_CHARS_MAX = 1_000_000


class StreamStopRequest(BaseModel):
    """The user's Stop for a reply streaming over SSE (``POST /chats/{id}/stream/stop``).

    ``shown_chars``: how much of the reply the client drew, as the socket's cancel frame
    says it (a UTF-16 length); the saved reply is cut to it, never what the turn costs."""

    # The stream's name, as the client sent it when it opened the stream: a Stop said for
    # one stream never stops another turn.
    stream_id: UUID
    shown_chars: int | None = Field(default=None, ge=0, le=SHOWN_CHARS_MAX)


class ChatMessageRequest(_StreamClientContext):
    # Cap the body — without it a client can push a multi-MB prompt that
    # bloats the DB row and memory-extraction job. 32k chars is well beyond
    # any realistic chat turn. UserText: a NUL used to fail the background
    # user-row insert only after the reply streamed, so the turn went unbilled.
    content: UserText = Field(default="", max_length=MESSAGE_MAX_CHARS)
    # Cap per turn — unbounded lists let a client force huge DB/RAG work.
    attachment_ids: list[UUID] = Field(default_factory=list, max_length=MESSAGE_MAX_ATTACHMENTS)
    # The phone's name for this message, the same on every send of it (a resend
    # after a dead socket, the SSE fallback, Retry): the server runs one turn per
    # name (``modules/chat/client_message.py``). Regenerate ignores it.
    client_message_id: UUID | None = None
    # The client's name for an SSE stream it opens, which its Stop names (``POST
    # /chats/{id}/stream/stop``, ``modules/chat/transport/sse_stop``). The socket ignores it.
    stream_id: UUID | None = None
