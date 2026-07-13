"""create phase 6 optimization runs

Revision ID: 0005_budget_optimization
Revises: 0004_uncertainty_engine
Create Date: 2026-07-13
"""

from alembic import op
import sqlalchemy as sa


revision = "0005_budget_optimization"
down_revision = "0004_uncertainty_engine"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "optimization_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("forecast_run_id", sa.String(36), sa.ForeignKey("forecast_runs.id"), nullable=False),
        sa.Column("data_snapshot_id", sa.String(36), sa.ForeignKey("data_snapshots.id"), nullable=False),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id")),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("objective", sa.String(24), nullable=False),
        sa.Column("total_budget", sa.Numeric(18, 4), nullable=False),
        sa.Column("constraint_config_json", sa.JSON(), nullable=False),
        sa.Column("baseline_json", sa.JSON(), nullable=False),
        sa.Column("response_curves_json", sa.JSON(), nullable=False),
        sa.Column("recommendation_json", sa.JSON(), nullable=False),
        sa.Column("sensitivity_json", sa.JSON(), nullable=False),
        sa.Column("solver_metadata_json", sa.JSON(), nullable=False),
        sa.Column("assumptions_json", sa.JSON(), nullable=False),
        sa.Column("approval_status", sa.String(24), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True)),
        sa.Column("error", sa.Text()),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_optimization_runs_workspace_id", "optimization_runs", ["workspace_id"])
    op.create_index("ix_optimization_runs_forecast_run_id", "optimization_runs", ["forecast_run_id"])
    op.create_index("ix_optimization_runs_data_snapshot_id", "optimization_runs", ["data_snapshot_id"])
    op.create_index("ix_optimization_runs_status", "optimization_runs", ["status"])


def downgrade() -> None:
    op.drop_index("ix_optimization_runs_status", table_name="optimization_runs")
    op.drop_index("ix_optimization_runs_data_snapshot_id", table_name="optimization_runs")
    op.drop_index("ix_optimization_runs_forecast_run_id", table_name="optimization_runs")
    op.drop_index("ix_optimization_runs_workspace_id", table_name="optimization_runs")
    op.drop_table("optimization_runs")
