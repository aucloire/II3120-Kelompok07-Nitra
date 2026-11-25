"""Add single-use registration invitations."""
import sqlalchemy as sa
from alembic import op

revision = "b7f42a610d02"
down_revision = "c0d6b3e2bce3"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "registration_invitations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("code_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("app_users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
    )


def downgrade():
    op.drop_table("registration_invitations")
