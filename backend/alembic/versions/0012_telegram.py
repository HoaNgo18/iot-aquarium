"""Telegram account links and the incident message outbox."""
from alembic import op
import sqlalchemy as sa

revision = "0012_telegram"
down_revision = "0011_web_push"
branch_labels = depends_on = None


def upgrade():
    op.create_table("telegram_links",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("chat_id", sa.BigInteger(), index=True),
        sa.Column("link_code", sa.String(64), unique=True),
        sa.Column("link_code_expires_at", sa.DateTime(timezone=True)),
        sa.Column("notify_forecast", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("notify_recovery", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("blocked", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("last_test_at", sa.DateTime(timezone=True)))
    op.create_table("telegram_messages",
        sa.Column("alert_id", sa.Integer(), sa.ForeignKey("aquarium_alerts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("kind", sa.String(8), primary_key=True),
        sa.Column("status", sa.String(8), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("kind IN ('opened', 'closed')", name="ck_telegram_kind"),
        sa.CheckConstraint("status IN ('pending', 'sent', 'skipped', 'failed')", name="ck_telegram_status"))
    op.create_index("ix_telegram_messages_status_due", "telegram_messages", ["status", "due_at"])


def downgrade():
    op.drop_table("telegram_messages")
    op.drop_table("telegram_links")
