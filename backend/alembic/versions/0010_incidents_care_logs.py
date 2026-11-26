"""Water incident snapshots and owner-scoped care logs."""
from alembic import op
import sqlalchemy as sa
revision="0010_incidents_care_logs"
down_revision="0009_alert_policy"
branch_labels=depends_on=None

def upgrade():
    for name in ("threshold_low","threshold_high","value_at_start","peak_value"):
        op.add_column("aquarium_alerts",sa.Column(name,sa.Float(),nullable=True))
    op.create_table("care_logs",
        sa.Column("id",sa.Integer(),primary_key=True),
        sa.Column("owner_id",sa.Integer(),sa.ForeignKey("users.id",ondelete="CASCADE"),nullable=False),
        sa.Column("tank_id",sa.Integer(),sa.ForeignKey("tanks.id",ondelete="CASCADE"),nullable=False),
        sa.Column("alert_id",sa.Integer(),sa.ForeignKey("aquarium_alerts.id",ondelete="SET NULL")),
        sa.Column("action",sa.String(32),nullable=False),sa.Column("note",sa.String(500)),
        sa.Column("performed_at",sa.DateTime(timezone=True),nullable=False),
        sa.Column("created_at",sa.DateTime(timezone=True),server_default=sa.func.now(),nullable=False),
        sa.CheckConstraint("action IN ('water_change','heater_adjust','clean_probe','recalibrate','feeding_change','filter_clean','other')",name="ck_care_action"))
    for key in ("owner_id","tank_id","alert_id"):op.create_index("ix_care_logs_"+key,"care_logs",[key])
def downgrade():
    op.drop_table("care_logs")
    for name in ("peak_value","value_at_start","threshold_high","threshold_low"):op.drop_column("aquarium_alerts",name)
