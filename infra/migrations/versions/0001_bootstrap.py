"""Create a local installation record for the repeatable foundation seed."""
from alembic import op
import sqlalchemy as sa

revision = "0001_bootstrap"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "local_installations",
        sa.Column("name", sa.String(50), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True),
                  server_default=sa.func.now(), nullable=False),
    )


def downgrade():
    op.drop_table("local_installations")
