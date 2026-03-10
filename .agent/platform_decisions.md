# PaperLab Platform Decisions (Canonical)

Last updated: 2026-03-08

## Scope
This file captures binding platform decisions for backend/frontend agents before implementation work.

## 1) Database and Storage Decision
- Primary DB: Neon (serverless PostgreSQL) on Scale plan.
- Vector store: `pgvector` inside Neon (no separate vector DB for MVP).
- Storage model for MVP: Neon-native.
  - Structured artifacts: `JSONB`/`TEXT` (diagram graphs, metadata, audit logs, prompts, status timelines).
  - Binary artifacts: `BYTEA` or PostgreSQL Large Objects (PDF uploads, generated PNG assets, compiled files where needed).
- Cost-control implication: WAL history and restore-window settings directly affect storage cost.

## 2) Async Execution Decision
- Staged model is mandatory:
  - Stage 1: ARQ for queue-backed async jobs in MVP.
  - Stage 2: Temporal for durable, long-running, multi-step workflows (retries, resume, orchestration safety).
- API behavior: heavy jobs return `job_id` immediately and stream progress via WS/SSE.

## 3) Frontend Design Language Decision
- Official design language: neobrutalist.
- Theme strategy: mixed light/dark (both supported), not dark-only.

## 4) Neon Features Used in Architecture
- Compute/storage separation with autoscaling and scale-to-zero controls.
- Branching for isolated dev/test workflows and safe migration testing.
- Connection pooling via PgBouncer (`-pooler` host for app traffic).
- `pgvector` support for hybrid relational + semantic queries.
- Restore window/time-travel capability with explicit cost tradeoffs.

## 5) Neon Operational Guardrails
- Use pooled connection strings for app traffic; use direct connection for migration/admin tasks when required.
- Keep transactions short to avoid pool contention (transaction-mode pooling behavior).
- Set explicit autoscaling ceilings per environment for cost control.
- Keep non-production branches short-lived and auto-cleaned.
- Tune restore window per environment (prod vs dev) to balance recovery depth and cost.

## 6) Research Notes Sources
- Neon pricing and plan features: https://neon.com/pricing
- Neon docs intro: https://neon.com/docs/introduction
- Neon pgvector docs: https://neon.com/docs/extensions/pgvector
- Neon connection pooling docs: https://neon.com/docs/connect/connection-pooling
- Neon restore window docs: https://neon.com/docs/introduction/restore-window
