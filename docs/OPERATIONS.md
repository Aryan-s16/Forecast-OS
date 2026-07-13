# ForecastOS operational runbook

## Production security gate

Set `FORECASTOS_ENVIRONMENT=production` only with a unique `FORECASTOS_API_KEY` of at least 32 characters and explicit HTTPS `FORECASTOS_CORS_ORIGINS`. The API refuses to start if either condition is unsafe. Keep all secrets in the deployment secret manager; do not commit `.env` files or expose API keys through browser variables.

Create a workspace-scoped API key in **Settings** for every automation. Each key is shown once, stored only as a SHA-256 hash, role-scoped (`viewer`, `editor`, `reviewer`, `admin`), and revocable. Viewer keys can read; editor keys can create operational records; reviewer/admin keys can approve, review, generate artifacts, and manage enterprise controls. The local development key remains an admin convenience only outside production.

External identity is intentionally not enabled in this local stack. Before public or multi-organization deployment, integrate a verified identity provider or platform workspace identity and map verified users to `workspace_members`; do not treat an email entered in Settings as proof of identity.

## Monitoring and model governance

`GET /healthz` checks liveness and `GET /readyz` verifies database readiness. The Settings monitoring panel retains latest model/version, evaluation and calibration metadata, source-quality change, failed-job count, and only observed drift signals. It explicitly reports insufficient history rather than fabricating outcome drift.

Every successful new forecast is added to the model registry with its source snapshot-linked run, version, feature set, evaluation metrics, and calibration metadata. Review alerts and registry state before a material operational decision.

## Reports and notifications

Scheduled reports and notification subscriptions are durable, audited delivery intents. They remain `provider_not_configured` / retained-only until `FORECASTOS_NOTIFICATION_PROVIDER=smtp` and all SMTP settings are supplied through the deployment secret manager. Configure an authenticated sender domain, recipient policy, retry/dead-letter handling, and monitoring before enabling automated delivery.

## Backup, recovery, and retention

Back up PostgreSQL and the raw-upload object/volume together. Retain encrypted daily backups for at least `FORECASTOS_BACKUP_RETENTION_DAYS` (default 30), run a restore rehearsal at least quarterly, and document the recovery-point and recovery-time objective for each deployment.

To restore: provision an isolated database, restore the matching database dump and raw-upload backup, run `alembic upgrade head`, validate `/readyz`, then inspect a frozen executive decision replay and generated board artifact before redirecting traffic. Do not overwrite a live database without an approved change record.

Retain audit records for at least `FORECASTOS_AUDIT_RETENTION_DAYS` (default 365), restrict access to admins, and establish a documented deletion/legal-hold process before production use.

## Incident procedure

1. Contain: revoke affected workspace API keys in Settings and disable outbound delivery.
2. Assess: preserve request IDs, audit records, service logs, and backup identifiers.
3. Recover: rotate secrets, patch the affected service, restore only from a verified backup if needed, and validate readiness plus frozen-record replay.
4. Communicate: record the timeline, affected workspaces, decision owner, corrective action, and follow-up control in the incident log.

The CI workflow runs frontend lint/build/route checks and backend tests on pull requests and main-branch changes. Add deployment-specific image scanning, infrastructure policy, and secret scanning in the organization CI environment.
