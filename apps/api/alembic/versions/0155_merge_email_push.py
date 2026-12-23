"""Join the independent email lookup and push session migrations."""

revision = "0155_merge_email_push"
down_revision = ("0154_users_email_lower", "0154_push_token_session")
branch_labels = None
depends_on = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
