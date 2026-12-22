"""Profile picture of an account, stored as a small JPEG data URL."""
from alembic import op
import sqlalchemy as sa

revision = "0013_user_avatar"
down_revision = "0012_telegram"
branch_labels = depends_on = None


def upgrade():
    op.add_column("users", sa.Column("avatar", sa.Text()))


def downgrade():
    op.drop_column("users", "avatar")
