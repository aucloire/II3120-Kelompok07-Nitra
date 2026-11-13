import sqlalchemy as sa
from alembic import op

revision = "e3a017c5d921"
down_revision = "d2f01c4e9a33"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "predictions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("pond_id", sa.String(32), sa.ForeignKey("ponds.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("parameter_code", sa.String(16), nullable=False),
        sa.Column("predicted_value", sa.Numeric(10, 3), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("target_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("horizon_minutes", sa.Integer(), nullable=False),
        sa.Column("model_version", sa.String(80), nullable=False),
        sa.Column("source_reading_id", sa.String(36), sa.ForeignKey("readings.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("risk_status", sa.String(20), nullable=False),
        sa.Column("min_value_snapshot", sa.Numeric(10, 3)),
        sa.Column("max_value_snapshot", sa.Numeric(10, 3)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "parameter_code IN ('DO', 'PH', 'TEMPERATURE', 'SALINITY')",
            name="ck_predictions_parameter_code",
        ),
        sa.CheckConstraint("horizon_minutes > 0", name="ck_predictions_positive_horizon"),
        sa.CheckConstraint(
            "risk_status IN ('normal', 'warning', 'unavailable')",
            name="ck_predictions_risk_status",
        ),
    )
    op.create_index(
        "ix_predictions_pond_parameter_generated",
        "predictions",
        ["pond_id", "parameter_code", "generated_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_predictions_pond_parameter_generated", table_name="predictions")
    op.drop_table("predictions")
