"""create phase 5 calibrated uncertainty records

Revision ID: 0004_uncertainty_engine
Revises: 0003_forecast_engine
Create Date: 2026-07-13
"""

from alembic import op
import sqlalchemy as sa


revision = "0004_uncertainty_engine"
down_revision = "0003_forecast_engine"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("forecast_runs", sa.Column("uncertainty_version", sa.String(32), nullable=True))
    op.add_column("forecast_runs", sa.Column("simulation_count", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("forecast_runs", sa.Column("confidence_score", sa.Integer(), nullable=True))
    op.add_column("forecast_runs", sa.Column("risk_level", sa.String(16), nullable=True))
    op.add_column("forecast_runs", sa.Column("uncertainty_metrics_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))
    op.add_column("forecast_runs", sa.Column("scenario_distribution_json", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))
    op.create_index("ix_forecast_runs_uncertainty_version", "forecast_runs", ["uncertainty_version"])

    op.add_column("forecast_points", sa.Column("p05_revenue", sa.Numeric(18, 4), nullable=True))
    op.add_column("forecast_points", sa.Column("p25_revenue", sa.Numeric(18, 4), nullable=True))
    op.add_column("forecast_points", sa.Column("p50_revenue", sa.Numeric(18, 4), nullable=True))
    op.add_column("forecast_points", sa.Column("p75_revenue", sa.Numeric(18, 4), nullable=True))
    op.add_column("forecast_points", sa.Column("p95_revenue", sa.Numeric(18, 4), nullable=True))


def downgrade() -> None:
    op.drop_column("forecast_points", "p95_revenue")
    op.drop_column("forecast_points", "p75_revenue")
    op.drop_column("forecast_points", "p50_revenue")
    op.drop_column("forecast_points", "p25_revenue")
    op.drop_column("forecast_points", "p05_revenue")

    op.drop_index("ix_forecast_runs_uncertainty_version", table_name="forecast_runs")
    op.drop_column("forecast_runs", "scenario_distribution_json")
    op.drop_column("forecast_runs", "uncertainty_metrics_json")
    op.drop_column("forecast_runs", "risk_level")
    op.drop_column("forecast_runs", "confidence_score")
    op.drop_column("forecast_runs", "simulation_count")
    op.drop_column("forecast_runs", "uncertainty_version")
