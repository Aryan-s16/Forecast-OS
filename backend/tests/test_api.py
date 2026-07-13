import os
from datetime import date, timedelta
from math import exp
from pathlib import Path
from uuid import uuid4

os.environ["FORECASTOS_ENVIRONMENT"] = "test"
os.environ["FORECASTOS_DATABASE_URL"] = "sqlite:///./test_forecastos.db"
os.environ["FORECASTOS_TASK_MODE"] = "inline"
os.environ["FORECASTOS_API_KEY"] = "test-api-key"

from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.database import Base, engine
from app.main import app

DB_FILE = Path("test_forecastos.db")


def setup_module() -> None:
    get_settings.cache_clear()
    if DB_FILE.exists():
        DB_FILE.unlink()


def teardown_module() -> None:
    Base.metadata.drop_all(bind=engine)
    if DB_FILE.exists():
        DB_FILE.unlink()


def headers() -> dict[str, str]:
    return {
        "X-API-Key": "test-api-key",
        "X-Workspace-ID": "00000000-0000-0000-0000-000000000002",
    }


def forecast_training_csv() -> bytes:
    rows = ["date,campaign,spend,impressions,clicks,conversions,revenue,currency,timezone"]
    start = date(2026, 1, 1)
    weekly_lift = [0, 45, 90, 130, 75, 190, 230]
    for index in range(70):
        current = start + timedelta(days=index)
        spend = 980 + index * 7 + (index % 5) * 18
        clicks = 120 + index * 2 + (index % 7) * 5
        conversions = 14 + (index % 6)
        revenue = 4_200 + index * 28 + weekly_lift[current.weekday()] + conversions * 95
        rows.append(f"{current.isoformat()},Growth Core,{spend},{9600 + index * 32},{clicks},{conversions},{revenue},USD,UTC")
    return ("\n".join(rows) + "\n").encode()


def multi_channel_training_csv() -> bytes:
    """Seventy daily observations for three separately learnable spend curves."""
    rows = ["date,channel,campaign,campaign group,spend,impressions,clicks,conversions,revenue,currency,timezone"]
    start = date(2026, 4, 1)
    channels = (
        ("google_ads", "Search Core", "paid_search", 920, 4_000, 1_400, 50, 800),
        ("meta_ads", "Social Prospecting", "paid_social", 640, 3_000, 1_000, 32, 600),
        ("google_ads", "Remarketing", "retargeting", 360, 1_800, 650, 18, 300),
    )
    for index in range(70):
        current = start + timedelta(days=index)
        for channel, campaign, group, base_spend, revenue_saturation, revenue_scale, conversion_saturation, conversion_scale in channels:
            spend = base_spend + ((index * 37 + len(group) * 13) % 180)
            revenue = revenue_saturation * (1 - exp(-spend / revenue_scale)) + (index % 7) * 16
            conversions = conversion_saturation * (1 - exp(-spend / conversion_scale)) + (index % 5) * 0.18
            clicks = int(spend * 0.11)
            impressions = clicks * 24
            rows.append(
                f"{current.isoformat()},{channel},{campaign},{group},{spend:.2f},{impressions},{clicks},{conversions:.2f},{revenue:.2f},USD,UTC"
            )
    return ("\n".join(rows) + "\n").encode()


def test_health_and_authentication() -> None:
    with TestClient(app) as client:
        assert client.get("/healthz").json()["status"] == "ok"
        assert client.get("/api/v1/forecast").status_code == 422
        assert client.get("/api/v1/forecast", headers={**headers(), "X-API-Key": "wrong"}).status_code == 401


def test_forecast_simulate_optimize_and_read_models() -> None:
    with TestClient(app) as client:
        forecast = client.get("/api/v1/forecast", headers=headers())
        assert forecast.status_code == 409

        simulation = client.post("/api/v1/simulate", headers=headers(), json={"scenario": "upside", "google_allocation": 50, "meta_allocation": 28})
        assert simulation.status_code == 200
        assert simulation.json()["source"] == "phase_2_baseline"

        optimization = client.post("/api/v1/optimize", headers=headers(), json={"total_budget": 288000, "objective": "revenue"})
        assert optimization.status_code == 410

        assert client.get("/api/v1/risks", headers=headers()).status_code == 200
        assert client.get("/api/v1/insights", headers=headers()).status_code == 200
        assert client.get("/api/v1/reports", headers=headers()).status_code == 200


def test_upload_creates_an_idempotent_job() -> None:
    key = str(uuid4())
    request_headers = {**headers(), "Idempotency-Key": key}
    with TestClient(app) as client:
        first = client.post("/api/v1/upload", headers=request_headers, files={"file": ("google.csv", b"date,spend\n2026-01-01,1200\n", "text/csv")})
        second = client.post("/api/v1/upload", headers=request_headers, files={"file": ("google.csv", b"date,spend\n2026-01-01,1200\n", "text/csv")})
        assert first.status_code == 202
        assert first.json() == second.json()
        job_id = first.json()["job"]["id"]
        job = client.get(f"/api/v1/jobs/{job_id}", headers=headers())
        assert job.status_code == 200
        assert job.json()["status"] == "completed"


def test_csv_ingestion_creates_a_traceable_canonical_source() -> None:
    payload = b"""Date,Campaign Name,Campaign ID,Cost,Impressions,Clicks,Conversions,Conversion Value,Currency,Timezone
2026-03-01,Brand Search,brand-01,1200.50,10000,510,23,4900.75,USD,Asia/Kolkata
2026-03-02,Brand Search,brand-01,980,8900,422,19,4100,USD,Asia/Kolkata
"""
    with TestClient(app) as client:
        uploaded = client.post(
            "/api/v1/upload",
            headers={**headers(), "Idempotency-Key": str(uuid4())},
            files={"file": ("google_ads_march.csv", payload, "text/csv")},
        )
        assert uploaded.status_code == 202
        source = uploaded.json()["source"]
        assert source["status"] == "completed"
        assert source["provider"] == "google_ads"
        assert source["data_quality_score"] == 100
        assert source["accepted_rows"] == 2
        assert uploaded.json()["job"]["result"]["transformation_version"] == "phase-3.0.0"

        detail = client.get(f"/api/v1/data-sources/{source['id']}", headers=headers())
        assert detail.status_code == 200
        assert detail.json()["column_mapping"]["spend"] == "Cost"
        assert detail.json()["source_profile"]["available_metrics"] == ["spend", "impressions", "clicks", "conversions", "revenue"]

        metrics = client.get(f"/api/v1/warehouse/metrics?source_id={source['id']}", headers=headers())
        assert metrics.status_code == 200
        assert metrics.json()["total"] == 2
        assert metrics.json()["items"][0]["campaign_group"] == "branded"
        assert metrics.json()["items"][0]["currency"] == "USD"
        assert metrics.json()["items"][0]["source_id"] == source["id"]

        repeat = client.post(
            "/api/v1/upload",
            headers={**headers(), "Idempotency-Key": str(uuid4())},
            files={"file": ("renamed_export.csv", payload, "text/csv")},
        )
        assert repeat.status_code == 202
        assert repeat.json()["source"]["id"] == source["id"]
        assert "no duplicate import" in repeat.json()["message"].lower()


def test_validation_report_explains_rejected_and_duplicate_rows() -> None:
    payload = b"""date,campaign,spend,clicks
bad-date,Prospecting,500,25
2026-04-01,Prospecting,500,25
2026-04-01,Prospecting,500,25
"""
    with TestClient(app) as client:
        uploaded = client.post(
            "/api/v1/upload",
            headers={**headers(), "Idempotency-Key": str(uuid4())},
            files={"file": ("quality_check.csv", payload, "text/csv")},
        )
        assert uploaded.status_code == 202
        source = uploaded.json()["source"]
        assert source["status"] == "completed_with_findings"
        assert source["accepted_rows"] == 1
        assert source["rejected_rows"] == 1
        assert source["duplicate_rows"] == 1

        report = client.get(f"/api/v1/data-sources/{source['id']}/validation", headers=headers())
        assert report.status_code == 200
        findings = report.json()["findings"]
        assert {finding["code"] for finding in findings} >= {"invalid_date", "duplicate_canonical_row"}
        assert all(finding["decision"] for finding in findings)

        connectors = client.get("/api/v1/connectors", headers=headers())
        assert connectors.status_code == 200
        connector_status = {item["key"]: item["status"] for item in connectors.json()["items"]}
        assert connector_status["csv"] == "available"
        assert connector_status["google_ads"] == "credentials_required"


def test_quality_score_counts_timezone_and_currency_decisions() -> None:
    payload = b"""date,campaign,spend,currency,timezone
2026-05-01,International launch,100,EUR,Mars/Olympus
"""
    with TestClient(app) as client:
        uploaded = client.post(
            "/api/v1/upload",
            headers={**headers(), "Idempotency-Key": str(uuid4())},
            files={"file": ("currency_quality.csv", payload, "text/csv")},
        )
        assert uploaded.status_code == 202
        source = uploaded.json()["source"]
        assert source["status"] == "completed_with_findings"
        assert source["data_quality_score"] == 80

        report = client.get(f"/api/v1/data-sources/{source['id']}/validation", headers=headers())
        assert {finding["code"] for finding in report.json()["findings"]} >= {
            "invalid_timezone_defaulted",
            "currency_conversion_unavailable",
        }


def test_trained_forecast_is_calibrated_backtested_and_reproducible() -> None:
    with TestClient(app) as client:
        uploaded = client.post(
            "/api/v1/upload",
            headers={**headers(), "Idempotency-Key": str(uuid4())},
            files={"file": ("forecast_training.csv", forecast_training_csv(), "text/csv")},
        )
        assert uploaded.status_code == 202
        source_id = uploaded.json()["source"]["id"]
        assert uploaded.json()["source"]["accepted_rows"] == 70

        training_headers = {**headers(), "Idempotency-Key": str(uuid4())}
        training = client.post(
            "/api/v1/forecast/runs",
            headers=training_headers,
            json={"source_ids": [source_id], "forecast_horizon_days": 14},
        )
        assert training.status_code == 202
        assert training.json()["job"]["status"] == "completed"
        run = training.json()["run"]
        assert run["status"] == "completed"
        assert run["data_snapshot_id"]
        assert run["model_version"].startswith(("elastic_net:", "random_forest:", "hist_gradient_boosting:"))
        assert len(run["candidate_metrics"]) == 3
        assert {"mae", "rmse", "mape", "bias", "folds"} <= run["evaluation_metrics"].keys()
        assert run["top_drivers"]
        assert run["uncertainty_version"] == "uncertainty-bootstrap.v1"
        assert run["simulation_count"] >= 5_000
        assert 0 <= run["confidence_score"] <= 100
        assert run["risk_level"] in {"low", "medium", "high"}
        assert run["uncertainty_metrics"]["observed_central_90_coverage"] >= 0.8

        forecast = client.get(f"/api/v1/forecast?run_id={run['id']}", headers=headers())
        assert forecast.status_code == 200
        response = forecast.json()
        assert response["source"] == "phase_5_calibrated"
        assert response["model_version"] == run["model_version"]
        assert len(response["series"]) == 14
        assert response["data_snapshot_id"] == run["data_snapshot_id"]
        assert response["projected_revenue"] > 0
        assert response["top_drivers"]
        assert response["uncertainty"]["simulation_count"] == 5_000
        assert response["uncertainty"]["confidence_score"] == run["confidence_score"]
        assert response["uncertainty"]["risk_level"] == run["risk_level"]
        assert response["uncertainty"]["scenario_distribution"]["horizon_revenue"]["p05"] <= response["projected_revenue"]
        assert response["uncertainty"]["scenario_distribution"]["horizon_revenue"]["p95"] >= response["projected_revenue"]
        for point in response["series"]:
            assert point["p05_revenue"] <= point["p25_revenue"] <= point["p50_revenue"] <= point["p75_revenue"] <= point["p95_revenue"]
            assert point["projected_revenue"] == point["p50_revenue"]

        run_detail = client.get(f"/api/v1/forecast/runs/{run['id']}", headers=headers())
        assert run_detail.status_code == 200
        assert run_detail.json()["candidate_metrics"] == run["candidate_metrics"]
        assert client.get("/api/v1/forecast/runs", headers=headers()).json()["total"] >= 1

        repeat = client.post(
            "/api/v1/forecast/runs",
            headers=training_headers,
            json={"source_ids": [source_id], "forecast_horizon_days": 14},
        )
        assert repeat.status_code == 202
        assert repeat.json() == training.json()


def test_constrained_optimization_is_traceable_approved_and_exportable() -> None:
    with TestClient(app) as client:
        uploaded = client.post(
            "/api/v1/upload",
            headers={**headers(), "Idempotency-Key": str(uuid4())},
            files={"file": ("multi_channel_training.csv", multi_channel_training_csv(), "text/csv")},
        )
        assert uploaded.status_code == 202
        source_id = uploaded.json()["source"]["id"]
        assert uploaded.json()["source"]["accepted_rows"] == 210

        training = client.post(
            "/api/v1/forecast/runs",
            headers={**headers(), "Idempotency-Key": str(uuid4())},
            json={"source_ids": [source_id], "forecast_horizon_days": 14},
        )
        assert training.status_code == 202
        assert training.json()["run"]["status"] == "completed"
        forecast_run_id = training.json()["run"]["id"]

        preflight = client.get(f"/api/v1/optimization/preflight?forecast_run_id={forecast_run_id}", headers=headers())
        assert preflight.status_code == 200
        preflight_json = preflight.json()
        channels = {item["channel"] for item in preflight_json["channels"]}
        assert channels == {"paid_search", "paid_social", "retargeting"}
        assert all(item["observation_days"] >= 21 for item in preflight_json["channels"])
        assert all(item["curve_fit_r2"] > 0.5 for item in preflight_json["channels"])

        optimization_key = str(uuid4())
        request_body = {
            "forecast_run_id": forecast_run_id,
            "total_budget": 32_000,
            "objective": "profit",
            "pacing_limit_pct": 0.75,
            "channel_constraints": [
                {"channel": "paid_search", "min_budget": 7_000, "max_budget": 20_000},
                {"channel": "retargeting", "locked_budget": 4_500},
            ],
        }
        created = client.post(
            "/api/v1/optimization/runs",
            headers={**headers(), "Idempotency-Key": optimization_key},
            json=request_body,
        )
        assert created.status_code == 202
        assert created.json()["job"]["status"] == "completed"
        run = created.json()["run"]
        assert run["status"] == "completed"
        assert run["forecast_run_id"] == forecast_run_id
        assert run["data_snapshot_id"] == preflight_json["data_snapshot_id"]
        assert run["solver_metadata"]["selected_solver"] == "separable_concave_waterfill"
        assert len(run["response_curves"]) == 3
        allocation = {item["channel"]: item for item in run["recommendation"]["allocation"]}
        assert round(sum(item["recommended_budget"] for item in allocation.values()), 2) == 32_000
        assert allocation["retargeting"]["recommended_budget"] == 4_500
        assert allocation["paid_search"]["recommended_budget"] >= 7_000
        assert run["recommendation"]["projected_revenue_range"]["p05"] <= run["recommendation"]["projected_revenue_range"]["p50"]
        assert run["recommendation"]["projected_revenue_range"]["p50"] <= run["recommendation"]["projected_revenue_range"]["p95"]
        assert len(run["sensitivity"]) == 4

        repeated = client.post(
            "/api/v1/optimization/runs",
            headers={**headers(), "Idempotency-Key": optimization_key},
            json=request_body,
        )
        assert repeated.status_code == 202
        assert repeated.json() == created.json()

        detail = client.get(f"/api/v1/optimization/runs/{run['id']}", headers=headers())
        assert detail.status_code == 200
        assert detail.json()["recommendation"] == run["recommendation"]
        assert client.get("/api/v1/optimization/runs", headers=headers()).json()["total"] >= 1

        pending_export = client.get(f"/api/v1/optimization/runs/{run['id']}/export", headers=headers())
        assert pending_export.status_code == 409
        approved = client.post(
            f"/api/v1/optimization/runs/{run['id']}/approve",
            headers={**headers(), "Idempotency-Key": str(uuid4())},
        )
        assert approved.status_code == 200
        assert approved.json()["approval_status"] == "approved"
        export = client.get(f"/api/v1/optimization/runs/{run['id']}/export", headers=headers())
        assert export.status_code == 200
        assert export.headers["content-type"].startswith("text/csv")
        assert "recommended_budget" in export.text

        intelligence_preflight = client.get(
            f"/api/v1/intelligence/preflight?forecast_run_id={forecast_run_id}&optimization_run_id={run['id']}",
            headers=headers(),
        )
        assert intelligence_preflight.status_code == 200
        intelligence_preflight_json = intelligence_preflight.json()
        assert intelligence_preflight_json["provider"] == "deterministic"
        assert {item["kind"] for item in intelligence_preflight_json["evidence"]} >= {
            "calibrated_forecast",
            "constrained_optimization",
            "immutable_data_snapshot",
            "data_quality",
        }

        intelligence_key = str(uuid4())
        intelligence = client.post(
            "/api/v1/intelligence/runs",
            headers={**headers(), "Idempotency-Key": intelligence_key},
            json={"forecast_run_id": forecast_run_id, "optimization_run_id": run["id"]},
        )
        assert intelligence.status_code == 202
        assert intelligence.json()["job"]["status"] == "completed"
        intelligence_run = intelligence.json()["run"]
        assert intelligence_run["status"] == "completed"
        assert intelligence_run["provider"] == "deterministic"
        assert intelligence_run["prompt_version"] == "grounded-brief.v1"
        assert {output["agent"] for output in intelligence_run["specialist_outputs"]} == {
            "finance",
            "growth",
            "risk",
            "marketing",
        }
        evidence_ids = {item["id"] for item in intelligence_run["evidence_bundle"]["items"]}
        for output in intelligence_run["specialist_outputs"]:
            assert output["citations"]
            assert set(output["citations"]) <= evidence_ids
            assert output["recommendations"]
            assert set(output["recommendations"][0]["citations"]) <= evidence_ids
        assert intelligence_run["supervisor_output"]["prioritized_plan"]
        assert set(intelligence_run["supervisor_output"]["citations"]) <= evidence_ids

        repeated_intelligence = client.post(
            "/api/v1/intelligence/runs",
            headers={**headers(), "Idempotency-Key": intelligence_key},
            json={"forecast_run_id": forecast_run_id, "optimization_run_id": run["id"]},
        )
        assert repeated_intelligence.status_code == 202
        assert repeated_intelligence.json() == intelligence.json()

        feedback = client.post(
            f"/api/v1/intelligence/runs/{intelligence_run['id']}/feedback",
            headers={**headers(), "Idempotency-Key": str(uuid4())},
            json={"rating": 4, "comment": "Grounded, reviewable local brief."},
        )
        assert feedback.status_code == 200
        assert feedback.json()["feedback"][-1]["rating"] == 4
        assert client.get(f"/api/v1/intelligence/runs/{intelligence_run['id']}", headers=headers()).status_code == 200
        assert client.get("/api/v1/intelligence/runs", headers=headers()).json()["total"] >= 1

        decision_key = str(uuid4())
        decision = client.post(
            "/api/v1/executive/records",
            headers={**headers(), "Idempotency-Key": decision_key},
            json={"intelligence_run_id": intelligence_run["id"], "title": "Q2 reviewed growth decision"},
        )
        assert decision.status_code == 201
        record = decision.json()
        assert record["health_score"]["score"] >= 0
        assert len(record["health_score"]["components"]) == 5
        assert record["decision_bundle"]["lineage"]["forecast_run_id"] == forecast_run_id
        assert record["opportunities"]
        assert record["review_status"] == "draft"

        repeated_decision = client.post(
            "/api/v1/executive/records",
            headers={**headers(), "Idempotency-Key": decision_key},
            json={"intelligence_run_id": intelligence_run["id"], "title": "Q2 reviewed growth decision"},
        )
        assert repeated_decision.status_code == 201
        assert repeated_decision.json() == record

        replay = client.get(f"/api/v1/executive/records/{record['id']}/replay", headers=headers())
        assert replay.status_code == 200
        assert replay.json()["frozen_decision_bundle"]["lineage"]["data_snapshot_id"] == run["data_snapshot_id"]

        scenario = client.post(
            f"/api/v1/executive/records/{record['id']}/scenarios",
            headers={**headers(), "Idempotency-Key": str(uuid4())},
            json={"name": "10 percent expansion", "budget_change_pct": 0.10},
        )
        assert scenario.status_code == 200
        assert scenario.json()["scenarios"][0]["outcome"]["budget_change_pct"] == 0.1
        assert scenario.json()["scenarios"][0]["assumptions"]["source"] == "Phase 6 frozen sensitivity case"

        question = client.post(
            f"/api/v1/executive/records/{record['id']}/ask",
            headers={**headers(), "Idempotency-Key": str(uuid4())},
            json={"question": "What is the decision readiness health score?"},
        )
        assert question.status_code == 200
        assert "decision-readiness score" in question.json()["answer"]
        assert question.json()["citations"]

        blocked_report = client.post(
            f"/api/v1/executive/records/{record['id']}/reports",
            headers={**headers(), "Idempotency-Key": str(uuid4())},
        )
        assert blocked_report.status_code == 409
        reviewed = client.post(
            f"/api/v1/executive/records/{record['id']}/review",
            headers={**headers(), "Idempotency-Key": str(uuid4())},
            json={"note": "Reviewed assumptions, confidence range, and prioritised actions."},
        )
        assert reviewed.status_code == 200
        assert reviewed.json()["review_status"] == "reviewed"

        report = client.post(
            f"/api/v1/executive/records/{record['id']}/reports",
            headers={**headers(), "Idempotency-Key": str(uuid4())},
        )
        assert report.status_code == 200
        board_report = report.json()["reports"][0]
        assert board_report["manifest"]["data_date"]
        assert board_report["manifest"]["model_version"]
        assert board_report["manifest"]["citations"]

        pdf = client.get(f"/api/v1/executive/reports/{board_report['id']}/download?format=pdf", headers=headers())
        assert pdf.status_code == 200
        assert pdf.headers["content-type"].startswith("application/pdf")
        assert pdf.content.startswith(b"%PDF")
        pptx = client.get(f"/api/v1/executive/reports/{board_report['id']}/download?format=pptx", headers=headers())
        assert pptx.status_code == 200
        assert pptx.headers["content-type"].startswith("application/vnd.openxmlformats-officedocument")
        assert pptx.content.startswith(b"PK")

        enterprise = client.get("/api/v1/enterprise/status", headers=headers())
        assert enterprise.status_code == 200
        assert enterprise.json()["current_key"]["role"] == "admin"
        assert "forecast_drift" in enterprise.json()["monitoring"]

        member = client.post("/api/v1/enterprise/members", headers=headers(), json={"email": "reviewer@example.com", "display_name": "Review Owner", "role": "reviewer"})
        assert member.status_code == 200
        assert member.json()["role"] == "reviewer"

        scoped = client.post("/api/v1/enterprise/api-keys", headers=headers(), json={"name": "read-only integration", "role": "viewer"})
        assert scoped.status_code == 200
        scoped_body = scoped.json()
        assert scoped_body["secret"].startswith("fos_")
        assert scoped_body["prefix"] in scoped_body["secret"]
        scoped_headers = {"X-API-Key": scoped_body["secret"], "X-Workspace-ID": headers()["X-Workspace-ID"]}
        assert client.get("/api/v1/enterprise/status", headers=scoped_headers).status_code == 200
        assert client.post("/api/v1/enterprise/members", headers=scoped_headers, json={"email": "blocked@example.com", "role": "viewer"}).status_code == 403
        revoked = client.post(f"/api/v1/enterprise/api-keys/{scoped_body['id']}/revoke", headers=headers())
        assert revoked.status_code == 200
        assert revoked.json()["revoked_at"]
        assert client.get("/api/v1/enterprise/status", headers=scoped_headers).status_code == 401

        schedule = client.post("/api/v1/enterprise/scheduled-reports", headers=headers(), json={"name": "Monday board", "schedule": "0 9 * * 1", "recipients": ["board@example.com"], "decision_record_id": record["id"]})
        assert schedule.status_code == 200
        assert schedule.json()["delivery_status"] == "provider_not_configured"
        subscription = client.post("/api/v1/enterprise/notifications", headers=headers(), json={"email": "alerts@example.com", "event_type": "model.monitoring.alert"})
        assert subscription.status_code == 200
        assert client.get("/api/v1/enterprise/model-registry", headers=headers()).json()["items"]
        assert client.get("/api/v1/enterprise/audit", headers=headers()).json()["items"]
