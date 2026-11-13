import sqlalchemy as sa
from alembic import op

revision = "b2d01a7c9e32"
down_revision = "89e11e66052f"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "alerts",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("pond_id", sa.String(length=32), sa.ForeignKey("ponds.id", ondelete="RESTRICT"), nullable=False),
        sa.Column("alert_type", sa.String(length=20), nullable=False),
        sa.Column("parameter_code", sa.String(length=16), nullable=False),
        sa.Column("severity", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("triggered_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("target_at", sa.DateTime(timezone=True)),
        sa.Column("reading_id", sa.String(length=36), sa.ForeignKey("readings.id", ondelete="RESTRICT")),
        sa.Column("measurement_id", sa.Integer(), sa.ForeignKey("measurements.id", ondelete="RESTRICT")),
        sa.Column("observed_value", sa.Numeric(10, 3)),
        sa.Column("min_value_snapshot", sa.Numeric(10, 3)),
        sa.Column("max_value_snapshot", sa.Numeric(10, 3)),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        sa.Column("resolved_by_reading_id", sa.String(length=36), sa.ForeignKey("readings.id", ondelete="RESTRICT")),
        sa.CheckConstraint("alert_type IN ('actual', 'predictive')", name="ck_alert_type"),
        sa.CheckConstraint("parameter_code IN ('DO', 'PH', 'TEMPERATURE', 'SALINITY')", name="ck_alert_parameter_code"),
        sa.CheckConstraint("severity IN ('warning')", name="ck_alert_severity"),
        sa.CheckConstraint("status IN ('active', 'resolved')", name="ck_alert_status"),
    )
    op.create_index("ix_alerts_pond_status_triggered", "alerts", ["pond_id", "status", "triggered_at"])
    op.create_index(
        "uq_alerts_active_actual_parameter",
        "alerts",
        ["pond_id", "parameter_code"],
        unique=True,
        postgresql_where=sa.text("status = 'active' AND alert_type = 'actual'"),
        sqlite_where=sa.text("status = 'active' AND alert_type = 'actual'"),
    )


def downgrade() -> None:
    op.drop_index("uq_alerts_active_actual_parameter", table_name="alerts")
    op.drop_index("ix_alerts_pond_status_triggered", table_name="alerts")
    op.drop_table("alerts")
