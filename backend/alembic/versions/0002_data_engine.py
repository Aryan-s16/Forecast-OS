"""create phase 3 data engine tables

Revision ID: 0002_data_engine
Revises: 0001_initial
Create Date: 2026-07-13
"""

from alembic import op
import sqlalchemy as sa


revision = "0002_data_engine"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "data_imports",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id")),
        sa.Column("provider", sa.String(40), nullable=False),
        sa.Column("source_name", sa.String(255), nullable=False),
        sa.Column("content_type", sa.String(120)),
        sa.Column("raw_sha256", sa.String(64), nullable=False),
        sa.Column("raw_storage_key", sa.String(255), nullable=False),
        sa.Column("byte_size", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("transformation_version", sa.String(32), nullable=False),
        sa.Column("canonical_schema_version", sa.String(32), nullable=False),
        sa.Column("reporting_currency", sa.String(3), nullable=False),
        sa.Column("source_profile_json", sa.JSON(), nullable=False),
        sa.Column("column_mapping_json", sa.JSON(), nullable=False),
        sa.Column("validation_summary_json", sa.JSON(), nullable=False),
        sa.Column("data_quality_score", sa.Integer()),
        sa.Column("total_rows", sa.Integer(), nullable=False),
        sa.Column("accepted_rows", sa.Integer(), nullable=False),
        sa.Column("rejected_rows", sa.Integer(), nullable=False),
        sa.Column("duplicate_rows", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("workspace_id", "raw_sha256", name="uq_data_import_content_scope"),
    )
    op.create_index("ix_data_imports_workspace_id", "data_imports", ["workspace_id"])
    op.create_index("ix_data_imports_status", "data_imports", ["status"])

    op.create_table(
        "validation_findings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("data_import_id", sa.String(36), sa.ForeignKey("data_imports.id"), nullable=False),
        sa.Column("row_number", sa.Integer()),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("field", sa.String(80)),
        sa.Column("code", sa.String(80), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("decision", sa.String(48), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_validation_findings_workspace_id", "validation_findings", ["workspace_id"])
    op.create_index("ix_validation_findings_data_import_id", "validation_findings", ["data_import_id"])

    op.create_table(
        "marketing_metrics",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False),
        sa.Column("data_import_id", sa.String(36), sa.ForeignKey("data_imports.id"), nullable=False),
        sa.Column("transformation_version", sa.String(32), nullable=False),
        sa.Column("metric_date", sa.Date(), nullable=False),
        sa.Column("attribution_date", sa.Date(), nullable=False),
        sa.Column("platform", sa.String(40), nullable=False),
        sa.Column("campaign_id", sa.String(128)),
        sa.Column("campaign_name", sa.String(255), nullable=False),
        sa.Column("campaign_key", sa.String(255), nullable=False),
        sa.Column("campaign_group", sa.String(120), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("source_currency", sa.String(3), nullable=False),
        sa.Column("exchange_rate", sa.Numeric(18, 6), nullable=False),
        sa.Column("timezone", sa.String(64), nullable=False),
        sa.Column("spend", sa.Numeric(18, 4), nullable=False),
        sa.Column("impressions", sa.Integer(), nullable=False),
        sa.Column("clicks", sa.Integer(), nullable=False),
        sa.Column("conversions", sa.Numeric(18, 4), nullable=False),
        sa.Column("revenue", sa.Numeric(18, 4), nullable=False),
        sa.Column("record_fingerprint", sa.String(64), nullable=False),
        sa.Column("raw_row_hash", sa.String(64), nullable=False),
        sa.Column("source_row_number", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.UniqueConstraint("workspace_id", "record_fingerprint", name="uq_metric_fingerprint_scope"),
    )
    op.create_index("ix_marketing_metrics_workspace_id", "marketing_metrics", ["workspace_id"])
    op.create_index("ix_marketing_metrics_data_import_id", "marketing_metrics", ["data_import_id"])
    op.create_index("ix_marketing_metrics_metric_date", "marketing_metrics", ["metric_date"])
    op.create_index("ix_marketing_metrics_attribution_date", "marketing_metrics", ["attribution_date"])
    op.create_index("ix_marketing_metrics_platform", "marketing_metrics", ["platform"])
    op.create_index("ix_marketing_metrics_campaign_key", "marketing_metrics", ["campaign_key"])


def downgrade() -> None:
    op.drop_index("ix_marketing_metrics_campaign_key", table_name="marketing_metrics")
    op.drop_index("ix_marketing_metrics_platform", table_name="marketing_metrics")
    op.drop_index("ix_marketing_metrics_attribution_date", table_name="marketing_metrics")
    op.drop_index("ix_marketing_metrics_metric_date", table_name="marketing_metrics")
    op.drop_index("ix_marketing_metrics_data_import_id", table_name="marketing_metrics")
    op.drop_index("ix_marketing_metrics_workspace_id", table_name="marketing_metrics")
    op.drop_table("marketing_metrics")
    op.drop_index("ix_validation_findings_data_import_id", table_name="validation_findings")
    op.drop_index("ix_validation_findings_workspace_id", table_name="validation_findings")
    op.drop_table("validation_findings")
    op.drop_index("ix_data_imports_status", table_name="data_imports")
    op.drop_index("ix_data_imports_workspace_id", table_name="data_imports")
    op.drop_table("data_imports")
