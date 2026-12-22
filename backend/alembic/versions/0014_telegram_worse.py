"""Second Telegram message for an open incident that keeps getting worse."""
from alembic import op
import sqlalchemy as sa

revision = "0014_telegram_worse"
down_revision = "0013_user_avatar"
branch_labels = depends_on = None


def upgrade():
    with op.batch_alter_table("telegram_messages") as table:
        table.add_column(sa.Column("value", sa.Float()))
        table.drop_constraint("ck_telegram_kind", type_="check")
        table.create_check_constraint("ck_telegram_kind", "kind IN ('opened', 'worse', 'closed')")


def downgrade():
    op.execute("DELETE FROM telegram_messages WHERE kind = 'worse'")
    with op.batch_alter_table("telegram_messages") as table:
        table.drop_constraint("ck_telegram_kind", type_="check")
        table.create_check_constraint("ck_telegram_kind", "kind IN ('opened', 'closed')")
        table.drop_column("value")
