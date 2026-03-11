# Playground Merge Readiness Checklist

Last updated: 2026-03-11
Source branch: `integration/playground-restructure`
Target branch: `main`

## Scope Summary
- Staged playground API and persistence layers are integrated under `/api/playground/*`.
- Source discovery providers are integrated through staged discovery service.
- Tool execution and run history are integrated with guardrails and tests.
- `playground_snapshot/` is preserved as a lossless import reference and should remain isolated from runtime paths.

## Commit Inventory (`origin/main..integration/playground-restructure`)
- `5c1fee1` test: add playground tools API endpoint coverage
- `61d4603` feat: harden playground tool request validation
- `b460851` feat: add staged playground tools with run tracking
- `fa82359` docs: update playground integration plan slice status
- `583b8f6` feat: add playground source discovery and staged migration
- `eaa2fbe` feat: expand staged playground chat, chunk indexing, and readiness APIs
- `faefd76` feat: add staged playground session/source persistence and APIs
- `07f6214` feat: add staged playground utilities and non-breaking preview router
- `76c8636` feat: integrate playground slice1 schemas into staged backend package
- `389a34e` docs: record playground integration bootstrap checkpoint
- `6d853ef` chore: bootstrap lossless playground integration workspace

## Validation Status
- Alembic upgrades validated through:
  - `20260311_03`
  - `20260311_04`
- Tools test bundle validated:
  - `tests/test_playground_tools_validation.py`
  - `tests/test_playground_tools_api.py`
  - `tests/test_playground_tools_db_integration.py`
  - Result: 12 passing tests

## Pre-Merge Checks
- [ ] Re-run `alembic upgrade head` in target deployment environment.
- [ ] Re-run tools test bundle in CI environment.
- [ ] Smoke-test key endpoints:
  - `GET /api/playground/health`
  - `POST /api/playground/sessions`
  - `POST /api/playground/sessions/{session_id}/sources/search`
  - `POST /api/playground/tools/source-stats`
  - `GET /api/playground/tools/runs/{session_id}`
- [ ] Confirm no runtime imports from `playground_snapshot/` paths.
- [ ] Confirm existing B0/B1 routes remain unchanged:
  - `POST /api/images/generate`
  - `GET /api/jobs/{job_id}`
  - `PATCH /api/images/diagrams/{job_id}`

## File Delta Categories
- Runtime additions/changes:
  - `app/api/routers/playground.py`
  - `app/db/models.py`
  - `app/main.py`
  - `app/schemas/*`
  - `app/services/playground_*`
  - `alembic/versions/20260311_03_playground_staged_tables.py`
  - `alembic/versions/20260311_04_playground_tool_runs.py`
- Test additions:
  - `tests/test_playground_tools_validation.py`
  - `tests/test_playground_tools_api.py`
  - `tests/test_playground_tools_db_integration.py`
- Documentation and handoff:
  - `.agent/agent.md`
  - `.agent/context.md`
  - `.agent/playground_integration_plan.md`
  - `.agent/playground_merge_checklist.md`
- Preserved snapshot reference:
  - `playground_snapshot/**`
