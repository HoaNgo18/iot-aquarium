"""Persist confirmation/recovery conditions; preserve historical alerts."""
from alembic import op
import sqlalchemy as sa
revision = "0009_alert_policy"
down_revision = "0008_accounts_tanks_reminders"
branch_labels = depends_on = None

def upgrade():
    op.add_column("aquarium_alerts", sa.Column("detected_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table("alert_conditions",
        sa.Column("device_id", sa.String(64), sa.ForeignKey("devices.id"), primary_key=True),
        sa.Column("alert_type", sa.String(32), primary_key=True),
        sa.Column("pending_since", sa.DateTime(timezone=True)),
        sa.Column("clearing_since", sa.DateTime(timezone=True)),
        sa.Column("last_sample_at", sa.DateTime(timezone=True)))

def downgrade():
    op.drop_table("alert_conditions")
    op.drop_column("aquarium_alerts", "detected_at")
