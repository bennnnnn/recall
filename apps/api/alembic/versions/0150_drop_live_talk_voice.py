"""Drop the live talk voice; clear reply voices of tts-1.

Revision ID: 0150_drop_live_talk_voice
Revises: 0149_qwen4_replaces_qwen37

Live talk no longer runs on OpenAI's realtime model (owner, 2026-12-15): it transcribes the
user, answers with the chat's own turn and speaks the reply through the read-aloud engines,
in the reply voice (``users.reply_voice``). Its own voice, a realtime voice
(``users.tts_voice``), has nothing left to choose. Listen no longer uses tts-1 either (Gemini
TTS reads Russian, Turkish and Amharic): a reply voice of tts-1's is cleared, and the app
language's first voice plays until another is picked.
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "0150_drop_live_talk_voice"
down_revision: Union[str, None] = "0149_qwen4_replaces_qwen37"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TTS1_VOICES = ("coral", "alloy", "nova", "sage", "shimmer", "ash", "echo", "fable", "onyx")


def upgrade() -> None:
    # expand-contract: this release stops reading users.tts_voice (live talk speaks in the
    # reply voice); nothing has been deployed, so no running or rollback image reads it.
    op.drop_column("users", "tts_voice")
    op.execute(
        sa.text("UPDATE users SET reply_voice = NULL WHERE reply_voice IN :voices").bindparams(
            sa.bindparam("voices", value=_TTS1_VOICES, expanding=True)
        )
    )


def downgrade() -> None:
    op.add_column("users", sa.Column("tts_voice", sa.String(length=16), nullable=True))
