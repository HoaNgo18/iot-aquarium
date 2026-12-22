"""Per-browser Web Push subscriptions and transactional incident queue."""
from alembic import op
import sqlalchemy as sa

revision = "0011_web_push"
down_revision = "0010_incidents_care_logs"
branch_labels = depends_on = None


def upgrade():
    op.create_table("push_keys",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("public_key", sa.String(100), nullable=False),
        sa.Column("private_key", sa.String(256), nullable=False))
    op.create_table("push_subscriptions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("owner_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("browser_token", sa.String(64), unique=True, nullable=False),
        sa.Column("endpoint", sa.String(2048), unique=True, nullable=False),
        sa.Column("p256dh", sa.String(90), nullable=False),
        sa.Column("auth", sa.String(24), nullable=False),
        sa.Column("last_test_at", sa.DateTime(timezone=True)))
    op.create_table("push_jobs",
        sa.Column("subscription_id", sa.Integer(), sa.ForeignKey("push_subscriptions.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("alert_id", sa.Integer(), sa.ForeignKey("aquarium_alerts.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("tank_id", sa.Integer(), sa.ForeignKey("tanks.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("attempts", sa.Integer(), nullable=False))


def downgrade():
    op.drop_table("push_jobs")
    op.drop_table("push_subscriptions")
    op.drop_table("push_keys")
