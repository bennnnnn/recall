"""What the sharing routes answer."""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class ShareOut(BaseModel):
    """One of the user's links: where it points and which chat it copied."""

    id: str
    url: str
    chat_id: UUID
    title: str | None
    created_at: datetime


class ShareListOut(BaseModel):
    shares: list[ShareOut]


class SharedMessageOut(BaseModel):
    role: Literal["user", "assistant"]
    content: str


class PublicShareOut(BaseModel):
    """A link's copy of the chat, for anyone holding it (the phone draws it read-only)."""

    id: str
    title: str | None
    locale: str
    created_at: datetime
    messages: list[SharedMessageOut]
