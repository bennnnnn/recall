from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

if TYPE_CHECKING:
    from app.models.orm.chat import Chat
    from app.modules.memory.models import Memory


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint("plan IN ('free', 'pro')", name="ck_users_plan"),
        CheckConstraint(
            "response_tone IN ('funny', 'professional', 'casual', 'soft')",
            name="ck_users_response_tone",
        ),
        CheckConstraint("emoji_use IN ('off', 'some', 'more')", name="ck_users_emoji_use"),
        CheckConstraint(
            "age IS NULL OR (age >= 13 AND age <= 120)",
            name="ck_users_age_range",
        ),
        # Email-code sign-in finds the account whatever the address's case (0154).
        Index("ix_users_email_lower", text("lower(email)")),
        # The nudge cycle's scan reads only users the nudges reach (0140).
        Index(
            "ix_users_engagement_scan",
            "id",
            postgresql_where=text(
                "push_notifications_enabled IS true AND push_engagement_enabled IS true"
            ),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    google_sub: Mapped[str | None] = mapped_column(String, unique=True, nullable=True)
    apple_sub: Mapped[str | None] = mapped_column(String, unique=True, nullable=True)
    email: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    name: Mapped[str | None] = mapped_column(String)
    avatar_url: Mapped[str | None] = mapped_column(String)
    # This and ``enabled_models`` are read by nothing since the Models page went (owner,
    # 2026-12-27); a later release drops both (docs/ROLLBACK.md, expand then contract).
    default_model: Mapped[str] = mapped_column(String, default="auto")
    plan: Mapped[str] = mapped_column(String, default="free", server_default="free")
    # The paid period RevenueCat says the plan is in (``billing/subscription``): when it
    # started (live talk's billing months count from it) and whether it is a free trial.
    plan_period_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    plan_trial: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # Last processed RevenueCat webhook event_timestamp_ms — ignore older events.
    rc_last_event_at_ms: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    enabled_models: Mapped[list[str] | None] = mapped_column(JSONB, nullable=True)
    # A new account's defaults are the owner's (2026-11-11): professional, lots of emoji
    # ("more") and quiet hours (22:00-07:00) on.
    response_tone: Mapped[str] = mapped_column(
        String, default="professional", server_default="professional"
    )
    # How many emoji replies use (Settings → Response preferences): off, some or more.
    emoji_use: Mapped[str] = mapped_column(String, default="more", server_default="more")
    memory_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # Three tappable follow-up questions under a reply (Settings → Response preferences).
    follow_up_suggestions_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true"
    )
    # Health, money, legal and similar facts: saved and used only with this on, or when the
    # user asked Recall to remember one (``memory.facts.is_private_memory``). Off for every
    # account (owner, 2026-11-30; migration 0142).
    memory_include_sensitive: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default="false"
    )
    # Web search (Settings → Data controls). Off: no web search leaves the server.
    web_search_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # Image search: reference-photo lookups and the photo above an answer (Settings → Data
    # controls), its own switch since migration 0146. Off: no photo lookup leaves the server.
    image_search_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # When memory last read the user's recent chats in one pass (history scan).
    memory_history_scanned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # When the user last removed or changed saved memory by hand. The history
    # scan never reads lines written before it, so it cannot bring them back.
    memory_edited_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # When the user last turned memory back on. What was said while it was off is never learned.
    memory_on_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # When the user agreed to the disclosure of what goes to outside AI services
    # (model providers, voice, photo text, search). Null until they agree; the
    # phone shows that screen before the first chat.
    ai_data_consent_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Whether the account takes pushes at all; the phone shows no switch for it.
    push_notifications_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true"
    )
    # Reminder pushes.
    push_reminders_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true"
    )
    # Answer-ready pushes.
    push_answers_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    # The suggestions switch (``push_suggestions_enabled`` to clients): the nudges back.
    push_engagement_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true"
    )
    # The engagement pushes sent (notifications.engagement_rules): when the last one of any
    # kind went out, how many nudges in a row no turn followed (three stop them until the next
    # turn; an answer-ready push never counts), the last two nudges back (one a day, two a
    # week), and the chat and kind of the last.
    engagement_pushed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    engagement_unanswered: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    nudge_pushed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    nudge_prev_pushed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    nudge_chat_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    nudge_kind: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # The voice replies are spoken in (Listen and live talk), from ``models/voice_catalog.py``;
    # None: the app language's first voice.
    reply_voice: Mapped[str | None] = mapped_column(String(16), nullable=True)
    reminder_lead_minutes: Mapped[int] = mapped_column(Integer, default=10, server_default="10")
    quiet_hours_enabled: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    quiet_hours_start_minute: Mapped[int] = mapped_column(
        Integer, default=1320, server_default="1320"
    )
    quiet_hours_end_minute: Mapped[int] = mapped_column(Integer, default=420, server_default="420")
    custom_instructions: Mapped[str | None] = mapped_column(Text, nullable=True)
    locale: Mapped[str] = mapped_column(String(10), default="en", server_default="en")
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", server_default="UTC")
    location: Mapped[str | None] = mapped_column(String(128), nullable=True)
    location_enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    # When the user last set the Location switch (Data controls, or Allow on the phone's
    # sheet). NULL: never chosen, which reads as off here but lets the phone ask.
    location_chosen_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # When the phone last saved ``location`` (a fix it read, the same place or a new one).
    # A turn without a fix of its own reads the saved place only while it is recent.
    location_saved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    age: Mapped[int | None] = mapped_column(Integer, nullable=True)
    country: Mapped[str | None] = mapped_column(String(64), nullable=True)
    job: Mapped[str | None] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    chats: Mapped[list[Chat]] = relationship(back_populates="user")
    memories: Mapped[list[Memory]] = relationship(back_populates="user")
