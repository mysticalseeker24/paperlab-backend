# Playground Integration PR Summary

Date: 2026-03-11
Branch: `integration/playground-restructure`
Target: `main`

## What This PR Delivers
- Introduces a staged Playground backend under `/api/playground/*`.
- Adds staged persistence models and forward Alembic migrations for playground data.
- Adds provider-backed source discovery (`openalex`, `semantic_scholar`, `crossref`, `arxiv`).
- Adds staged tool execution and run-history tracking (`playground_tool_runs`).
- Preserves the imported contributor snapshot under `playground_snapshot/**` as non-runtime reference.

## Core Runtime Areas Changed
- Router: `app/api/routers/playground.py`
- Models: `app/db/models.py`
- Boot wiring: `app/main.py`
- Schemas: `app/schemas/*`
- Services: `app/services/playground_*`
- Migrations:
  - `alembic/versions/20260311_03_playground_staged_tables.py`
  - `alembic/versions/20260311_04_playground_tool_runs.py`

## Validation Performed
- Alembic chain validated to head for staged playground revisions.
- Tools tests passed end-to-end:
  - `tests/test_playground_tools_validation.py`
  - `tests/test_playground_tools_api.py`
  - `tests/test_playground_tools_db_integration.py`
  - Total: 12 passing tests

## Main Risks To Review
- Ensure no production runtime path imports from `playground_snapshot/**`.
- Verify migration application in deployment environment (Neon/Postgres) beyond local run.
- Confirm existing B0/B1 endpoints are behaviorally unchanged:
  - `POST /api/images/generate`
  - `GET /api/jobs/{job_id}`
  - `PATCH /api/images/diagrams/{job_id}`

## Suggested Reviewer Focus
- Migration safety and rollback path.
- Session/source/chat/readiness flows under `/api/playground/*`.
- Tool validation guardrails and run persistence semantics.
