"""Add Phase 10 enterprise controls.

Revision ID: 0008_enterprise_readiness
Revises: 0007_executive_decision_layer
"""

from alembic import op
import sqlalchemy as sa


revision = "0008_enterprise_readiness"
down_revision = "0007_executive_decision_layer"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table("workspace_members", sa.Column("id", sa.String(36), primary_key=True), sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False), sa.Column("email", sa.String(255), nullable=False), sa.Column("display_name", sa.String(160)), sa.Column("role", sa.String(24), nullable=False), sa.Column("status", sa.String(24), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")), sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")), sa.UniqueConstraint("workspace_id", "email", name="uq_workspace_member_email"))
    op.create_index("ix_workspace_members_workspace_id", "workspace_members", ["workspace_id"])
    op.create_table("workspace_api_keys", sa.Column("id", sa.String(36), primary_key=True), sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False), sa.Column("name", sa.String(120), nullable=False), sa.Column("key_prefix", sa.String(20), nullable=False), sa.Column("key_hash", sa.String(64), nullable=False), sa.Column("role", sa.String(24), nullable=False), sa.Column("expires_at", sa.DateTime(timezone=True)), sa.Column("revoked_at", sa.DateTime(timezone=True)), sa.Column("last_used_at", sa.DateTime(timezone=True)), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")), sa.UniqueConstraint("key_hash", name="uq_workspace_api_key_hash"))
    op.create_index("ix_workspace_api_keys_workspace_id", "workspace_api_keys", ["workspace_id"])
    op.create_table("scheduled_reports", sa.Column("id", sa.String(36), primary_key=True), sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False), sa.Column("executive_decision_record_id", sa.String(36), sa.ForeignKey("executive_decision_records.id")), sa.Column("name", sa.String(160), nullable=False), sa.Column("schedule", sa.String(120), nullable=False), sa.Column("recipients_json", sa.JSON(), nullable=False), sa.Column("enabled", sa.Boolean(), nullable=False), sa.Column("delivery_status", sa.String(32), nullable=False), sa.Column("last_delivery_at", sa.DateTime(timezone=True)), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")))
    op.create_index("ix_scheduled_reports_workspace_id", "scheduled_reports", ["workspace_id"])
    op.create_table("notification_subscriptions", sa.Column("id", sa.String(36), primary_key=True), sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False), sa.Column("email", sa.String(255), nullable=False), sa.Column("event_type", sa.String(80), nullable=False), sa.Column("enabled", sa.Boolean(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")), sa.UniqueConstraint("workspace_id", "email", "event_type", name="uq_notification_subscription"))
    op.create_index("ix_notification_subscriptions_workspace_id", "notification_subscriptions", ["workspace_id"])
    op.create_table("model_registry_entries", sa.Column("id", sa.String(36), primary_key=True), sa.Column("workspace_id", sa.String(36), sa.ForeignKey("workspaces.id"), nullable=False), sa.Column("forecast_run_id", sa.String(36), sa.ForeignKey("forecast_runs.id"), nullable=False), sa.Column("model_name", sa.String(120), nullable=False), sa.Column("model_version", sa.String(160), nullable=False), sa.Column("feature_set_version", sa.String(80), nullable=False), sa.Column("evaluation_metrics_json", sa.JSON(), nullable=False), sa.Column("calibration_json", sa.JSON(), nullable=False), sa.Column("lifecycle_status", sa.String(32), nullable=False), sa.Column("registered_at", sa.DateTime(timezone=True), server_default=sa.text("CURRENT_TIMESTAMP")), sa.UniqueConstraint("forecast_run_id", name="uq_model_registry_forecast_run"))
    op.create_index("ix_model_registry_entries_workspace_id", "model_registry_entries", ["workspace_id"])
    op.create_index("ix_model_registry_entries_forecast_run_id", "model_registry_entries", ["forecast_run_id"])


def downgrade() -> None:
    for table in ("model_registry_entries", "notification_subscriptions", "scheduled_reports", "workspace_api_keys", "workspace_members"):
        op.drop_table(table)
