"""create phase 4 forecast-engine tables

Revision ID: 0003_forecast_engine
Revises: 0002_data_engine
Create Date: 2026-07-13
"""

from alembic import op
import sqlalchemy as sa


revision = "0003_forecast_engine"
down_revision = "0002_data_engine"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "data_snapshots",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("source_import_ids_json", sa.JSON(), nullable=False),
        sa.Column("metric_row_count", sa.Integer(), nullable=False),
        sa.Column("daily_observation_count", sa.Integer(), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("reporting_currency", sa.String(3), nullable=False),
        sa.Column("data_fingerprint", sa.String(64), nullable=False),
        sa.Column("quality_summary_json", sa.JSON(), nullable=False),
        sa.Column("canonical_schema_version", sa.String(32), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_data_snapshots_workspace_id", "data_snapshots", ["workspace_id"])
    op.create_index("ix_data_snapshots_data_fingerprint", "data_snapshots", ["data_fingerprint"])

    op.create_table(
        "forecast_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("data_snapshot_id", sa.String(36), sa.ForeignKey("data_snapshots.id")),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id")),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("forecast_horizon_days", sa.Integer(), nullable=False),
        sa.Column("feature_set_version", sa.String(32), nullable=False),
        sa.Column("selected_model", sa.String(80)),
        sa.Column("model_version", sa.String(120)),
        sa.Column("training_config_json", sa.JSON(), nullable=False),
        sa.Column("candidate_metrics_json", sa.JSON(), nullable=False),
        sa.Column("evaluation_metrics_json", sa.JSON(), nullable=False),
        sa.Column("top_drivers_json", sa.JSON(), nullable=False),
        sa.Column("assumptions_json", sa.JSON(), nullable=False),
        sa.Column("model_artifact", sa.LargeBinary()),
        sa.Column("model_format", sa.String(40)),
        sa.Column("error", sa.Text()),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_forecast_runs_workspace_id", "forecast_runs", ["workspace_id"])
    op.create_index("ix_forecast_runs_data_snapshot_id", "forecast_runs", ["data_snapshot_id"])
    op.create_index("ix_forecast_runs_status", "forecast_runs", ["status"])

    op.create_table(
        "forecast_points",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("forecast_run_id", sa.String(36), sa.ForeignKey("forecast_runs.id"), nullable=False),
        sa.Column("forecast_date", sa.Date(), nullable=False),
        sa.Column("projected_revenue", sa.Numeric(18, 4), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("forecast_run_id", "forecast_date", name="uq_forecast_point_date"),
    )
    op.create_index("ix_forecast_points_forecast_run_id", "forecast_points", ["forecast_run_id"])


def downgrade() -> None:
    op.drop_index("ix_forecast_points_forecast_run_id", table_name="forecast_points")
    op.drop_table("forecast_points")
    op.drop_index("ix_forecast_runs_status", table_name="forecast_runs")
    op.drop_index("ix_forecast_runs_data_snapshot_id", table_name="forecast_runs")
    op.drop_index("ix_forecast_runs_workspace_id", table_name="forecast_runs")
    op.drop_table("forecast_runs")
    op.drop_index("ix_data_snapshots_data_fingerprint", table_name="data_snapshots")
    op.drop_index("ix_data_snapshots_workspace_id", table_name="data_snapshots")
    op.drop_table("data_snapshots")
