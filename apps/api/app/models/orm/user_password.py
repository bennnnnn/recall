from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class UserPassword(Base):
    """An account's password (``modules/account/email_password.py``), only its hash.

    Not a column of ``users``: every request reads that row, and the user cache holds it.
    """

    __tablename__ = "user_passwords"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    password_hash: Mapped[str] = mapped_column(String, nullable=False)
    # When a code emailed to the account's address set the password; null for one typed at
    # sign-up, where nothing shows that the address is the person's.
    email_proven_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
