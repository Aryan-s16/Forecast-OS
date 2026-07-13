"use client";

import { ChangeEvent, useCallback, useEffect, useMemo, useState } from "react";
import { useForecast } from "../../../components/forecast-provider";
import { Card, PageHeading, SectionTitle, StatusBadge } from "../../../components/ui";
import { VirtualImportHistory } from "../../../components/virtual-import-history";

type Source = {
  id: string;
  job_id: string | null;
  provider: string;
  source_name: string;
  status: string;
  byte_size: number;
  raw_sha256: string;
  transformation_version: string;
  canonical_schema_version: string;
  reporting_currency: string;
  data_quality_score: number | null;
  total_rows: number;
  accepted_rows: number;
  rejected_rows: number;
  duplicate_rows: number;
  created_at: string | null;
};

type Connector = {
  key: string;
  display_name: string;
  status: "available" | "credentials_required";
  description: string;
};

type ValidationFinding = { id: string; row_number: number | null; severity: string; field: string | null; message: string; decision: string };
type WarehouseMetric = { id: string; metric_date: string; platform: string; campaign_name: string; spend: number; revenue: number; clicks: number; conversions: number; currency: string };
type SourceReview = { source: Source & { source_profile: { mapped_fields?: Record<string, string> }; validation_summary: Record<string, unknown> }; findings: ValidationFinding[]; metrics: WarehouseMetric[] };

const apiUrl = (process.env.NEXT_PUBLIC_FORECASTOS_API_URL || "http://localhost:8000").replace(/\/$/, "");
const apiKey = process.env.NEXT_PUBLIC_FORECASTOS_API_KEY || "forecastos-dev-key";
const workspaceId = process.env.NEXT_PUBLIC_FORECASTOS_WORKSPACE_ID || "00000000-0000-0000-0000-000000000002";

function sourceTone(source: Source): "positive" | "warning" | "neutral" {
  if (source.status === "completed") return "positive";
  if (source.status === "completed_with_findings" || source.status === "failed") return "warning";
  return "neutral";
}

function sourceLabel(source: Source) {
  if (source.status === "completed_with_findings") return "Review findings";
  return source.status.replaceAll("_", " ");
}

export default function DataSourcesPage() {
  const { announce } = useForecast();
  const [sources, setSources] = useState<Source[]>([]);
  const [connectors, setConnectors] = useState<Connector[]>([]);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [review, setReview] = useState<SourceReview | null>(null);

  const headers = useMemo(() => ({ "X-API-Key": apiKey, "X-Workspace-ID": workspaceId }), []);

  const loadData = useCallback(async () => {
    try {
      const [sourceResponse, connectorResponse] = await Promise.all([
        fetch(`${apiUrl}/api/v1/data-sources?page_size=1000`, { headers }),
        fetch(`${apiUrl}/api/v1/connectors`, { headers }),
      ]);
      if (!sourceResponse.ok || !connectorResponse.ok) throw new Error("ForecastOS API is unavailable.");
      const sourceBody = await sourceResponse.json();
      const connectorBody = await connectorResponse.json();
      setSources(sourceBody.items || []);
      setConnectors(connectorBody.items || []);
      setError(null);
    } catch {
      setError("Start the local ForecastOS platform to upload and review real source data.");
    } finally {
      setLoading(false);
    }
  }, [headers]);

  useEffect(() => {
    const initialLoad = window.setTimeout(() => void loadData(), 0);
    return () => window.clearTimeout(initialLoad);
  }, [loadData]);

  async function pollJob(jobId: string) {
    for (let attempt = 0; attempt < 30; attempt += 1) {
      await new Promise((resolve) => window.setTimeout(resolve, 700));
      const response = await fetch(`${apiUrl}/api/v1/jobs/${jobId}`, { headers });
      if (!response.ok) throw new Error("Could not read the import job status.");
      const job = await response.json();
      if (job.status === "completed") return job;
      if (job.status === "failed") throw new Error(job.error || "The import could not be completed.");
    }
    throw new Error("The import is still processing. Refresh this page in a moment.");
  }

  async function openReview(sourceId: string) {
    setError(null);
    try {
      const [validationResponse, metricsResponse] = await Promise.all([
        fetch(`${apiUrl}/api/v1/data-sources/${sourceId}/validation?page_size=8`, { headers }),
        fetch(`${apiUrl}/api/v1/warehouse/metrics?source_id=${sourceId}&page_size=8`, { headers }),
      ]);
      if (!validationResponse.ok || !metricsResponse.ok) throw new Error("Could not load the source review.");
      const validation = await validationResponse.json();
      const metrics = await metricsResponse.json();
      setReview({ source: validation.source, findings: validation.findings || [], metrics: metrics.items || [] });
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not load the source review.");
    }
  }

  async function handleFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    if (!file.name.toLowerCase().endsWith(".csv")) {
      setError("Choose a CSV file to import.");
      return;
    }
    if (file.size > 10_000_000) {
      setError("Choose a CSV smaller than 10 MB for this local environment.");
      return;
    }
    setUploading(true);
    setError(null);
    try {
      const formData = new FormData();
      formData.append("file", file);
      const idempotencyKey = typeof crypto.randomUUID === "function" ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`;
      const response = await fetch(`${apiUrl}/api/v1/upload`, {
        method: "POST",
        headers: { ...headers, "Idempotency-Key": idempotencyKey },
        body: formData,
      });
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(body.detail || "The CSV could not be accepted.");
      await pollJob(body.job.id);
      await loadData();
      await openReview(body.source.id);
      announce(`${file.name} has been validated and added to the marketing warehouse.`);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "The CSV could not be imported.");
    } finally {
      setUploading(false);
    }
  }

  const latest = sources[0];
  return <>
    <PageHeading eyebrow="DATA SOURCES" title="Build a trusted data foundation" description="Import a CSV into the canonical marketing warehouse. Every accepted row remains traceable to its source file, validation report, and transformation version." action={<label className="upload-label">{uploading ? "Importing…" : "+ Import CSV"}<input type="file" accept=".csv,text/csv" disabled={uploading} onChange={handleFile} /></label>} />
    <section className="route-grid sources-grid">
      <Card>
        <SectionTitle eyebrow="CSV INGESTION" title={uploading ? "Validating your file" : "Ready for a source export"} trailing={<StatusBadge tone={error ? "warning" : "positive"}>{error ? "Needs attention" : "Protected import"}</StatusBadge>} />
        <p className="surface-copy">Required: a date column and at least one marketing metric. ForecastOS detects common Google Ads, Meta Ads, Microsoft Ads, GA4, Shopify, and generic CSV labels, then preserves the original file by checksum.</p>
        <div className="pipeline"><span>Detect</span><i>→</i><span>Validate</span><i>→</i><span>Normalize</span><i>→</i><span>Warehouse</span></div>
        {error && <p className="import-error" role="alert">{error}</p>}
      </Card>
      <Card>
        <SectionTitle eyebrow="LATEST IMPORT" title={latest ? latest.source_name : "No source imported"} trailing={<StatusBadge tone={latest ? sourceTone(latest) : "neutral"}>{latest ? sourceLabel(latest) : "Awaiting CSV"}</StatusBadge>} />
        {latest ? <div className="source-data-grid"><div><span>Quality score</span><strong>{latest.data_quality_score ?? "—"}<small>/100</small></strong></div><div><span>Accepted rows</span><strong>{latest.accepted_rows.toLocaleString()}</strong></div><div><span>Findings</span><strong>{(latest.rejected_rows + latest.duplicate_rows).toLocaleString()}</strong></div><div><span>Schema</span><strong className="schema-value">{latest.canonical_schema_version}</strong></div></div> : <p className="surface-copy">Your first import will receive a source profile, a validation report, and a versioned canonical dataset.</p>}
      </Card>
    </section>
    <Card>
      <SectionTitle eyebrow="IMPORT HISTORY" title="Traceable source files" trailing={<button className="text-button" onClick={() => void loadData()} disabled={loading || uploading}>{loading ? "Loading…" : "Refresh"}</button>} />
      {sources.length ? <VirtualImportHistory sources={sources} onReview={(sourceId) => void openReview(sourceId)} /> : <p className="surface-copy" role="status">{loading ? "Loading your data sources…" : "No files yet. Import a platform export to begin."}</p>}
    </Card>
    {review && <Card>
      <SectionTitle eyebrow="SOURCE REVIEW" title={review.source.source_name} trailing={<button className="text-button" onClick={() => setReview(null)}>Close</button>} />
      <div className="review-grid"><div><p className="review-label">Column mapping</p><div className="mapping-list">{Object.entries(review.source.source_profile.mapped_fields || {}).map(([field, column]) => <span key={field}><b>{field.replaceAll("_", " ")}</b><small>{column}</small></span>)}</div></div><div><p className="review-label">Validation findings</p>{review.findings.length ? <div className="finding-list">{review.findings.map((finding) => <span key={finding.id} className={finding.severity}><b>{finding.row_number ? `Row ${finding.row_number}` : "Import"}</b><small>{finding.message}</small></span>)}</div> : <p className="surface-copy">No validation findings. This source met the configured quality rules.</p>}</div></div>
      <p className="review-label normalized-label">Normalized warehouse preview</p>{review.metrics.length ? <div className="metric-preview">{review.metrics.map((metric) => <div key={metric.id}><span>{metric.metric_date} · {metric.platform.replaceAll("_", " ")}</span><b>{metric.campaign_name}</b><small>{metric.clicks.toLocaleString()} clicks · {metric.conversions} conversions · {metric.currency} {metric.revenue.toLocaleString()} revenue</small></div>)}</div> : <p className="surface-copy">No rows were accepted into the warehouse for this source.</p>}
    </Card>}
    <Card>
      <SectionTitle eyebrow="CONNECTORS" title="Available source contracts" />
      <div className="source-grid">{connectors.map((connector) => <div key={connector.key}><span className="source-logo">◈</span><div><b>{connector.display_name}</b><small>{connector.description}</small></div><StatusBadge tone={connector.status === "available" ? "positive" : "warning"}>{connector.status === "available" ? "Available" : "Credentials required"}</StatusBadge></div>)}</div>
      {!connectors.length && !loading && <p className="surface-copy">Connector status becomes available when the local API is running.</p>}
    </Card>
  </>;
}
