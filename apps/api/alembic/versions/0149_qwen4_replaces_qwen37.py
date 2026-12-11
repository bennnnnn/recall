"""Point stored choices of Qwen3.7 Flash at Qwen4.

Revision ID: 0149_qwen4_replaces_qwen37
Revises: 0148_message_feedback_reasons

The owner replaced Qwen3.7 Flash with Qwen4 35B A3B (2026-12-10): faster, and as right or
better on the maths, photos and memory it was measured on. A user who switched Qwen3.7 Flash
on in Settings, or picked it for a chat, keeps a model in that place: ``qwen-3.7-flash``
becomes ``qwen-4`` in ``users.enabled_models`` (in its position, once),
``users.default_model`` and ``chats.model``. ``messages.model`` is left alone: it records
which model wrote each reply.
"""

import json
from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa

from alembic import op

revision: str = "0149_qwen4_replaces_qwen37"
down_revision: Union[str, None] = "0148_message_feedback_reasons"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

OLD = "qwen-3.7-flash"
NEW = "qwen-4"


def replaced(models: list[str]) -> list[str]:
    """The switches with Qwen3.7 Flash replaced in its place, each model once."""
    out: list[str] = []
    for model in models:
        model = NEW if model == OLD else model
        if model not in out:
            out.append(model)
    return out


def upgrade() -> None:
    conn = op.get_bind()
    rows = conn.execute(
        sa.text("SELECT id, enabled_models FROM users WHERE enabled_models::text LIKE :old"),
        {"old": f'%"{OLD}"%'},
    ).fetchall()
    for user_id, models in rows:
        if not isinstance(models, list):
            continue
        conn.execute(
            sa.text("UPDATE users SET enabled_models = CAST(:models AS jsonb) WHERE id = :id"),
            {"models": json.dumps(replaced(models)), "id": user_id},
        )
    conn.execute(
        sa.text("UPDATE users SET default_model = :new WHERE default_model = :old"),
        {"new": NEW, "old": OLD},
    )
    conn.execute(
        sa.text("UPDATE chats SET model = :new WHERE model = :old"), {"new": NEW, "old": OLD}
    )


def downgrade() -> None:
    # Qwen3.7 Flash left the catalog: a stored choice of it could not be served.
    pass
