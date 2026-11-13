import sqlalchemy as sa
from alembic import op

revision = "d2f01c4e9a33"
down_revision = "c2e01f4a8b75"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "pond_contexts",
        sa.Column(
            "pond_id", sa.String(32), sa.ForeignKey("ponds.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("culture_stage", sa.String(60)),
        sa.Column("estimated_biomass_kg", sa.Numeric(10, 2)),
        sa.Column("last_feeding_at", sa.DateTime(timezone=True)),
        sa.Column("aerator_status", sa.String(16), nullable=False, server_default=sa.text("'unknown'")),
        sa.Column(
            "aerator_status_source", sa.String(24), nullable=False,
            server_default=sa.text("'unavailable'"),
        ),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "estimated_biomass_kg IS NULL OR estimated_biomass_kg >= 0",
            name="ck_pond_contexts_biomass_nonnegative",
        ),
        sa.CheckConstraint(
            "aerator_status IN ('unknown', 'on', 'off')",
            name="ck_pond_contexts_aerator_status",
        ),
        sa.CheckConstraint(
            "aerator_status_source IN ('unavailable', 'manual_report')",
            name="ck_pond_contexts_aerator_status_source",
        ),
    )


def downgrade() -> None:
    op.drop_table("pond_contexts")
