"use client";

import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { useForecast } from "./forecast-provider";
import { Card, SectionTitle, StatusBadge } from "./ui";

type Status = { workspace: { name: string }; current_key: { role: string; name: string; managed: boolean }; roles: string[]; notification_events: string[]; monitoring: { latest_model: { model?: string; confidence_score?: number; risk_level?: string } | null; data_quality: { latest: number | null; change_vs_prior: number | null; status: string }; forecast_drift: { confidence_change_vs_prior: number | null; status: string; note: string }; failed_job_count: number; alerts: Array<{ severity: string; message: string }> } };
type Member = { id: string; email: string; display_name: string | null; role: string; status: string };
type ApiKey = { id: string; name: string; prefix: string; role: string; revoked_at: string | null; expires_at: string | null; last_used_at: string | null };
type Audit = { id: string; action: string; resource_type: string; created_at: string | null };
type Schedule = { id: string; name: string; schedule: string; recipients: string[]; delivery_status: string; enabled: boolean };
type Subscription = { id: string; email: string; event_type: string; enabled: boolean };
type Registry = { id: string; model_name: string; model_version: string; lifecycle_status: string; registered_at: string | null };

const apiUrl = (process.env.NEXT_PUBLIC_FORECASTOS_API_URL || "http://localhost:8000").replace(/\/$/, "");
const apiKey = process.env.NEXT_PUBLIC_FORECASTOS_API_KEY || "forecastos-dev-key";
const workspaceId = process.env.NEXT_PUBLIC_FORECASTOS_WORKSPACE_ID || "00000000-0000-0000-0000-000000000002";

export function EnterpriseWorkspace() {
  const { announce } = useForecast();
  const [status, setStatus] = useState<Status | null>(null);
  const [members, setMembers] = useState<Member[]>([]);
  const [keys, setKeys] = useState<ApiKey[]>([]);
  const [audit, setAudit] = useState<Audit[]>([]);
  const [schedules, setSchedules] = useState<Schedule[]>([]);
  const [subscriptions, setSubscriptions] = useState<Subscription[]>([]);
  const [registry, setRegistry] = useState<Registry[]>([]);
  const [memberEmail, setMemberEmail] = useState("");
  const [memberRole, setMemberRole] = useState("viewer");
  const [keyName, setKeyName] = useState("");
  const [keyRole, setKeyRole] = useState("viewer");
  const [secret, setSecret] = useState<string | null>(null);
  const [notifyEmail, setNotifyEmail] = useState("");
  const [notifyEvent, setNotifyEvent] = useState("forecast.completed");
  const [scheduleName, setScheduleName] = useState("");
  const [scheduleRecipients, setScheduleRecipients] = useState("");
  const [working, setWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const headers = useMemo(() => ({ "X-API-Key": apiKey, "X-Workspace-ID": workspaceId }), []);

  const load = useCallback(async () => {
    try {
      const paths = ["status", "members", "api-keys", "audit", "scheduled-reports", "notifications", "model-registry"];
      const responses = await Promise.all(paths.map((path) => fetch(`${apiUrl}/api/v1/enterprise/${path}`, { headers })));
      if (responses.some((response) => !response.ok)) throw new Error("Enterprise controls are unavailable. Confirm the local Phase 10 API is running.");
      const [nextStatus, nextMembers, nextKeys, nextAudit, nextSchedules, nextSubscriptions, nextRegistry] = await Promise.all(responses.map((response) => response.json()));
      setStatus(nextStatus); setMembers(nextMembers.items || []); setKeys(nextKeys.items || []); setAudit(nextAudit.items || []); setSchedules(nextSchedules.items || []); setSubscriptions(nextSubscriptions.items || []); setRegistry(nextRegistry.items || []); setError(null);
    } catch (caught) { setError(caught instanceof Error ? caught.message : "Could not load enterprise controls."); }
  }, [headers]);
  useEffect(() => { const timer = window.setTimeout(() => void load(), 0); return () => window.clearTimeout(timer); }, [load]);
  async function post(path: string, payload: Record<string, unknown>) {
    setWorking(true); setError(null);
    try { const response = await fetch(`${apiUrl}/api/v1/enterprise/${path}`, { method: "POST", headers: { ...headers, "Content-Type": "application/json" }, body: JSON.stringify(payload) }); const body = await response.json().catch(() => ({})); if (!response.ok) throw new Error(body.detail || "The enterprise change could not be saved."); await load(); return body; }
    catch (caught) { setError(caught instanceof Error ? caught.message : "The enterprise change could not be saved."); return null; }
    finally { setWorking(false); }
  }
  async function addMember(event: FormEvent) { event.preventDefault(); if (!memberEmail.trim()) return; const result = await post("members", { email: memberEmail.trim(), role: memberRole }); if (result) { setMemberEmail(""); announce("Workspace member role saved and recorded in the audit trail."); } }
  async function createKey(event: FormEvent) { event.preventDefault(); if (!keyName.trim()) return; const result = await post("api-keys", { name: keyName.trim(), role: keyRole }); if (result) { setKeyName(""); setSecret(result.secret || null); announce("A scoped API key was created. Copy it now; only its hash is retained."); } }
  async function createNotification(event: FormEvent) { event.preventDefault(); if (!notifyEmail.trim()) return; const result = await post("notifications", { email: notifyEmail.trim(), event_type: notifyEvent }); if (result) { setNotifyEmail(""); announce("Notification subscription recorded. Delivery remains disabled until a provider is configured."); } }
  async function createSchedule(event: FormEvent) { event.preventDefault(); const recipients = scheduleRecipients.split(",").map((item) => item.trim()).filter(Boolean); if (!scheduleName.trim() || !recipients.length) return; const result = await post("scheduled-reports", { name: scheduleName.trim(), schedule: "0 9 * * 1", recipients }); if (result) { setScheduleName(""); setScheduleRecipients(""); announce("Scheduled report configuration saved with provider-disabled status."); } }
  async function revoke(id: string) { const result = await post(`api-keys/${id}/revoke`, {}); if (result) announce("API key revoked. Future requests using it will be rejected."); }

  return <>
    <section className="route-grid enterprise-overview-grid"><Card className="enterprise-status-card"><SectionTitle eyebrow="WORKSPACE ACCESS" title={status ? `${status.workspace.name} controls` : "Loading workspace controls"} trailing={<StatusBadge tone={status?.current_key.role === "admin" ? "positive" : "warning"}>{status ? `${status.current_key.role} key` : "Loading"}</StatusBadge>} />{status ? <div className="enterprise-status"><span><b>Key policy</b><small>{status.current_key.managed ? "Scoped, revocable key" : "Local development admin key"}</small></span><span><b>Roles</b><small>{status.roles.join(" · ")}</small></span><span><b>Outbound delivery</b><small>Disabled until a production provider is configured</small></span></div> : <p className="surface-copy">Loading access policy…</p>}</Card><Card><SectionTitle eyebrow="OPERATIONAL MONITORING" title="Evidence and reliability" />{status ? <div className="enterprise-monitoring"><span><b>Latest model</b><small>{status.monitoring.latest_model?.model || "No registered run"}</small></span><span><b>Confidence</b><small>{status.monitoring.latest_model?.confidence_score ?? "—"}/100</small></span><span><b>Data quality</b><small>{status.monitoring.data_quality.latest ?? "—"}/100</small></span><span><b>Failed jobs</b><small>{status.monitoring.failed_job_count}</small></span></div> : <p className="surface-copy">Loading monitoring…</p>}</Card></section>
    {status?.monitoring.alerts.length ? <Card><SectionTitle eyebrow="MONITORING ALERTS" title="Review before operational use" />{status.monitoring.alerts.map((alert) => <p className="enterprise-alert" key={alert.message}>{alert.message}</p>)}</Card> : null}
    <section className="route-grid enterprise-management-grid"><Card><SectionTitle eyebrow="TEAM & RBAC" title="Workspace members" /><form className="enterprise-form" onSubmit={addMember}><label><span>Member email</span><input type="email" value={memberEmail} onChange={(event) => setMemberEmail(event.target.value)} placeholder="owner@company.com" /></label><label><span>Role</span><select value={memberRole} onChange={(event) => setMemberRole(event.target.value)}>{(status?.roles || ["viewer", "editor", "reviewer", "admin"]).map((role) => <option key={role} value={role}>{role}</option>)}</select></label><button className="model-button" disabled={working}>Save member</button></form><div className="enterprise-list">{members.map((member) => <span key={member.id}><b>{member.display_name || member.email}</b><small>{member.email} · {member.role} · {member.status}</small></span>)}{!members.length && <p className="surface-copy">Add accountable workspace members. Roles are enforced on write and review APIs.</p>}</div></Card><Card><SectionTitle eyebrow="API KEY LIFECYCLE" title="Scoped and revocable keys" /><form className="enterprise-form" onSubmit={createKey}><label><span>Key name</span><input value={keyName} onChange={(event) => setKeyName(event.target.value)} placeholder="CI deployment" /></label><label><span>Role</span><select value={keyRole} onChange={(event) => setKeyRole(event.target.value)}>{(status?.roles || ["viewer", "editor", "reviewer", "admin"]).map((role) => <option key={role} value={role}>{role}</option>)}</select></label><button className="model-button" disabled={working}>Create key</button></form>{secret && <div className="enterprise-secret" role="status"><b>Copy this once</b><code>{secret}</code><small>Only the hash is retained after this view closes.</small></div>}<div className="enterprise-list">{keys.map((key) => <span key={key.id}><b>{key.name}</b><small>{key.prefix}… · {key.role} · {key.revoked_at ? "revoked" : "active"}</small>{!key.revoked_at && <button className="text-button" type="button" disabled={working} onClick={() => void revoke(key.id)}>Revoke</button>}</span>)}</div></Card></section>
    <section className="route-grid enterprise-management-grid"><Card><SectionTitle eyebrow="SCHEDULED REPORTS" title="Auditable delivery intent" /><form className="enterprise-form schedule-form" onSubmit={createSchedule}><label><span>Report name</span><input value={scheduleName} onChange={(event) => setScheduleName(event.target.value)} placeholder="Monday board brief" /></label><label><span>Recipients</span><input value={scheduleRecipients} onChange={(event) => setScheduleRecipients(event.target.value)} placeholder="board@company.com" /></label><button className="model-button" disabled={working}>Save schedule</button></form><div className="enterprise-list">{schedules.map((schedule) => <span key={schedule.id}><b>{schedule.name}</b><small>{schedule.schedule} · {schedule.recipients.join(", ")} · {schedule.delivery_status}</small></span>)}</div></Card><Card><SectionTitle eyebrow="NOTIFICATIONS" title="Retained subscriptions" /><form className="enterprise-form schedule-form" onSubmit={createNotification}><label><span>Email</span><input type="email" value={notifyEmail} onChange={(event) => setNotifyEmail(event.target.value)} placeholder="alerts@company.com" /></label><label><span>Event</span><select value={notifyEvent} onChange={(event) => setNotifyEvent(event.target.value)}>{(status?.notification_events || ["forecast.completed"]).map((eventName) => <option key={eventName} value={eventName}>{eventName}</option>)}</select></label><button className="model-button" disabled={working}>Subscribe</button></form><div className="enterprise-list">{subscriptions.map((subscription) => <span key={subscription.id}><b>{subscription.event_type}</b><small>{subscription.email} · {subscription.enabled ? "enabled" : "disabled"}</small></span>)}</div></Card></section>
    <section className="route-grid enterprise-management-grid"><Card><SectionTitle eyebrow="MODEL REGISTRY" title="Promoted run metadata" /><div className="enterprise-list">{registry.map((entry) => <span key={entry.id}><b>{entry.model_name}</b><small>{entry.model_version} · {entry.lifecycle_status} · {entry.registered_at ? new Date(entry.registered_at).toLocaleString() : ""}</small></span>)}{!registry.length && <p className="surface-copy">Completed new forecast runs register their version, features, metrics, and calibration metadata here.</p>}</div></Card><Card><SectionTitle eyebrow="AUDIT TRAIL" title="Recent governed actions" trailing={<button className="text-button" onClick={() => void load()} disabled={working}>Refresh</button>} /><div className="enterprise-list">{audit.slice(0, 8).map((event) => <span key={event.id}><b>{event.action.replaceAll("_", " ")}</b><small>{event.resource_type} · {event.created_at ? new Date(event.created_at).toLocaleString() : "Recorded"}</small></span>)}</div>{error && <p className="import-error" role="alert">{error}</p>}</Card></section>
  </>;
}
