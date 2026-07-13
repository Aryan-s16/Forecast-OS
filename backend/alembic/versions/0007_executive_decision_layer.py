"""create phase 8 executive decision records

Revision ID: 0007_executive_decision_layer
Revises: 0006_agent_intelligence
Create Date: 2026-07-14
"""

from alembic import op
import sqlalchemy as sa


revision = "0007_executive_decision_layer"
down_revision = "0006_agent_intelligence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "executive_decision_records",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("intelligence_run_id", sa.String(36), sa.ForeignKey("intelligence_runs.id"), nullable=False),
        sa.Column("forecast_run_id", sa.String(36), sa.ForeignKey("forecast_runs.id"), nullable=False),
        sa.Column("optimization_run_id", sa.String(36), sa.ForeignKey("optimization_runs.id"), nullable=False),
        sa.Column("data_snapshot_id", sa.String(36), sa.ForeignKey("data_snapshots.id"), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("decision_bundle_json", sa.JSON(), nullable=False),
        sa.Column("health_score_json", sa.JSON(), nullable=False),
        sa.Column("opportunities_json", sa.JSON(), nullable=False),
        sa.Column("explainability_json", sa.JSON(), nullable=False),
        sa.Column("assumptions_json", sa.JSON(), nullable=False),
        sa.Column("model_performance_json", sa.JSON(), nullable=False),
        sa.Column("query_history_json", sa.JSON(), nullable=False),
        sa.Column("review_status", sa.String(24), nullable=False),
        sa.Column("review_note", sa.Text()),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_executive_decision_records_workspace_id", "executive_decision_records", ["workspace_id"])
    op.create_index("ix_executive_decision_records_intelligence_run_id", "executive_decision_records", ["intelligence_run_id"])
    op.create_index("ix_executive_decision_records_forecast_run_id", "executive_decision_records", ["forecast_run_id"])
    op.create_index("ix_executive_decision_records_optimization_run_id", "executive_decision_records", ["optimization_run_id"])
    op.create_index("ix_executive_decision_records_data_snapshot_id", "executive_decision_records", ["data_snapshot_id"])
    op.create_table(
        "saved_scenarios",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("executive_decision_record_id", sa.String(36), sa.ForeignKey("executive_decision_records.id"), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("budget_change_pct", sa.Numeric(8, 4), nullable=False),
        sa.Column("outcome_json", sa.JSON(), nullable=False),
        sa.Column("assumptions_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_saved_scenarios_workspace_id", "saved_scenarios", ["workspace_id"])
    op.create_index("ix_saved_scenarios_executive_decision_record_id", "saved_scenarios", ["executive_decision_record_id"])
    op.create_table(
        "board_reports",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("executive_decision_record_id", sa.String(36), sa.ForeignKey("executive_decision_records.id"), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("manifest_json", sa.JSON(), nullable=False),
        sa.Column("content_hash", sa.String(64), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_board_reports_workspace_id", "board_reports", ["workspace_id"])
    op.create_index("ix_board_reports_executive_decision_record_id", "board_reports", ["executive_decision_record_id"])


def downgrade() -> None:
    op.drop_index("ix_board_reports_executive_decision_record_id", table_name="board_reports")
    op.drop_index("ix_board_reports_workspace_id", table_name="board_reports")
    op.drop_table("board_reports")
    op.drop_index("ix_saved_scenarios_executive_decision_record_id", table_name="saved_scenarios")
    op.drop_index("ix_saved_scenarios_workspace_id", table_name="saved_scenarios")
    op.drop_table("saved_scenarios")
    op.drop_index("ix_executive_decision_records_data_snapshot_id", table_name="executive_decision_records")
    op.drop_index("ix_executive_decision_records_optimization_run_id", table_name="executive_decision_records")
    op.drop_index("ix_executive_decision_records_forecast_run_id", table_name="executive_decision_records")
    op.drop_index("ix_executive_decision_records_intelligence_run_id", table_name="executive_decision_records")
    op.drop_index("ix_executive_decision_records_workspace_id", table_name="executive_decision_records")
    op.drop_table("executive_decision_records")
