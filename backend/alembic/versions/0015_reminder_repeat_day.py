"""Day of the month a monthly reminder wants, so a short month does not move it for good."""
from alembic import op
import sqlalchemy as sa

revision = "0015_reminder_repeat_day"
down_revision = "0014_telegram_worse"
branch_labels = depends_on = None


def upgrade():
    # Nullable: existing rows use the day of due_date, and the previous backend ignores the column.
    op.add_column("reminders", sa.Column("repeat_day", sa.Integer()))


def downgrade():
    op.drop_column("reminders", "repeat_day")
