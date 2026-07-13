"""create phase 7 intelligence runs

Revision ID: 0006_agent_intelligence
Revises: 0005_budget_optimization
Create Date: 2026-07-13
"""

from alembic import op
import sqlalchemy as sa


revision = "0006_agent_intelligence"
down_revision = "0005_budget_optimization"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "intelligence_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("forecast_run_id", sa.String(36), sa.ForeignKey("forecast_runs.id"), nullable=False),
        sa.Column("optimization_run_id", sa.String(36), sa.ForeignKey("optimization_runs.id"), nullable=False),
        sa.Column("data_snapshot_id", sa.String(36), sa.ForeignKey("data_snapshots.id"), nullable=False),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id")),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("model", sa.String(120), nullable=False),
        sa.Column("prompt_version", sa.String(48), nullable=False),
        sa.Column("evidence_bundle_json", sa.JSON(), nullable=False),
        sa.Column("specialist_outputs_json", sa.JSON(), nullable=False),
        sa.Column("supervisor_output_json", sa.JSON(), nullable=False),
        sa.Column("feedback_json", sa.JSON(), nullable=False),
        sa.Column("error", sa.Text()),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_intelligence_runs_workspace_id", "intelligence_runs", ["workspace_id"])
    op.create_index("ix_intelligence_runs_forecast_run_id", "intelligence_runs", ["forecast_run_id"])
    op.create_index("ix_intelligence_runs_optimization_run_id", "intelligence_runs", ["optimization_run_id"])
    op.create_index("ix_intelligence_runs_data_snapshot_id", "intelligence_runs", ["data_snapshot_id"])
    op.create_index("ix_intelligence_runs_status", "intelligence_runs", ["status"])


def downgrade() -> None:
    op.drop_index("ix_intelligence_runs_status", table_name="intelligence_runs")
    op.drop_index("ix_intelligence_runs_data_snapshot_id", table_name="intelligence_runs")
    op.drop_index("ix_intelligence_runs_optimization_run_id", table_name="intelligence_runs")
    op.drop_index("ix_intelligence_runs_forecast_run_id", table_name="intelligence_runs")
    op.drop_index("ix_intelligence_runs_workspace_id", table_name="intelligence_runs")
    op.drop_table("intelligence_runs")
