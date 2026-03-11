# Playground Integration Plan (Lossless + Clean Merge)

Last updated: 2026-03-11

## Objective
Integrate contributor work from `origin/feature/playground` into the current backend without losing important code and without destabilizing existing B0/B1 runtime features.

## Safety Baseline (Completed)
- Created tag: `backup-main-before-playground-2026-03-11`
- Created preserve branch: `preserve/feature-playground` (tracks `origin/feature/playground`)
- Created integration branch: `integration/playground-restructure` (from `origin/main`)
- Imported full contributor branch snapshot into: `playground_snapshot/` (removed after staged migration completion)

## Strategy
Use staged migration from snapshot into current architecture. Do not directly merge unrelated histories into `main`.

## Migration Slices
1. Contracts and schemas (COMPLETED: 2026-03-11)
- Compared `playground_snapshot/app/schemas/*` and staged them into live backend as `app/schemas/*`.
- Added modules: `chat.py`, `session.py`, `source.py`, `tool_run.py`, `readiness.py` + package `__init__.py`.
- Preserved existing pipeline/image contracts (`app/models/schemas.py`, `app/models/image_jobs.py`) to avoid regressions.

2. Services and agent logic (PARTIAL: 2026-03-11)
- Added non-breaking utility services adapted from snapshot:
  - `app/services/playground_chunking.py`
  - `app/services/playground_pdf_parser.py`
  - `app/services/playground_pdf_access.py`
- Added staged playground entrypoint router `app/api/routers/playground.py` with:
  - `GET /api/playground/health`
  - `POST /api/playground/chunk-preview`
- Existing image/pipeline runtime behavior preserved; no replacement of current job/database paths.

3. API routes
- Introduce selected playground routes under current app structure (`app/api/*`) behind clean prefixes.
- Ensure existing routes remain backward-compatible:
  - `POST /api/images/generate`
  - `GET /api/jobs/{job_id}`
  - `PATCH /api/images/diagrams/{job_id}`

### Slice 3 Progress (PARTIAL: 2026-03-11)
- Added staged DB-backed playground models in current stack:
  - `playground_sessions`
  - `playground_sources`
- Added persistence service: `app/services/playground_store.py`.
- Expanded isolated playground router with session/source endpoints:
  - `POST /api/playground/sessions`
  - `GET /api/playground/sessions`
  - `GET /api/playground/sessions/{session_id}`
  - `PATCH /api/playground/sessions/{session_id}`
  - `PATCH /api/playground/sessions/{session_id}/stage`
  - `POST /api/playground/sessions/{session_id}/sources`
  - `GET /api/playground/sessions/{session_id}/sources`
- Existing image and pipeline endpoints remain unchanged.

### Slice 3 Expansion (PARTIAL+: 2026-03-11)
- Added staged persistence tables:
  - `playground_chunks`
  - `playground_chat_messages`
  - `playground_readiness_checks`
- Added staged services:
  - `app/services/playground_chat.py`
  - `app/services/playground_readiness.py`
- Expanded isolated playground router with:
  - `POST /api/playground/sessions/{session_id}/sources/{source_id}/index`
  - `POST /api/playground/sessions/{session_id}/chat`
  - `GET /api/playground/sessions/{session_id}/chat`
  - `POST /api/playground/sessions/{session_id}/readiness/evaluate`
  - `GET /api/playground/sessions/{session_id}/readiness`

4. Providers and integrations
- Evaluate providers in `playground_snapshot/app/providers/*`.
- Keep current OpenRouter + Atlas provider contract unless explicit expansion is approved.

### Slice 4 Progress (PARTIAL+: 2026-03-11)
- Added staged provider-backed discovery service:
  - `app/services/playground_discovery.py`
- Added isolated discovery endpoint:
  - `POST /api/playground/sessions/{session_id}/sources/search`
- Integrated async federated search across:
  - `openalex`
  - `semantic_scholar`
  - `crossref`
  - `arxiv`
- Added dedupe/sort logic (doi/title similarity) and relevance fallback scoring.

5. Database and migrations
- Do not overwrite current Alembic history.
- Create forward migrations from current head for any adopted playground schema pieces.

### Slice 5 Migration Progress (PARTIAL: 2026-03-11)
- Added forward Alembic revision from current head:
  - `alembic/versions/20260311_03_playground_staged_tables.py`
- Migration creates staged playground persistence tables:
  - `playground_sessions`
  - `playground_sources`
  - `playground_chunks`
  - `playground_chat_messages`
  - `playground_readiness_checks`

### Slice 5 Tools Progress (COMPLETED: 2026-03-11)
- Added staged tools service and DB-backed run history:
  - `app/services/playground_tools.py`
  - `app/db/models.py` (`playground_tool_runs`)
- Added isolated tool endpoints under `/api/playground/tools*`:
  - `GET /api/playground/tools`
  - `POST /api/playground/tools/{tool_id}`
  - `GET /api/playground/tools/runs/{session_id}`
  - `GET /api/playground/tools/runs/{session_id}/{run_id}`
- Added migration:
  - `alembic/versions/20260311_04_playground_tool_runs.py`
- Smoke-tested Alembic migration path to head:
  - corrected `20260311_03` parent to `20260311_02`
  - shortened revision IDs to fit existing `alembic_version.version_num` width (`20260311_03`, `20260311_04`)

### Slice 6 Hardening Progress (COMPLETED: 2026-03-11)
- Added strict request guardrails for staged tool execution in `app/services/playground_tools.py`:
  - unknown tool rejection
  - source-search query minimum enforcement
  - provider and sort allow-list validation
  - year range sanity checks (`year_from <= year_to`)
  - bounded source-search limit clamping (1-50)
- Fixed response contract mapping for tool runs so API field `result` maps from persisted `result_payload` in `app/schemas/tool_run.py`.
- Added backend unit tests for tool validation:
  - `tests/test_playground_tools_validation.py`
  - validated via `python -m unittest tests.test_playground_tools_validation -v`.

### Slice 7 API Test Progress (COMPLETED: 2026-03-11)
- Added endpoint-level tests for staged playground tools routes:
  - `tests/test_playground_tools_api.py`
- Test coverage includes:
  - `GET /api/playground/tools`
  - `POST /api/playground/tools/{tool_id}` success + 400 validation failure path
  - `GET /api/playground/tools/runs/{session_id}` missing-session 404 path
  - `GET /api/playground/tools/runs/{session_id}/{run_id}` missing-run 404 path
- Validated combined test suite:
  - `python -m unittest tests.test_playground_tools_validation tests.test_playground_tools_api -v`
  - result: 11 tests passing.

### Slice 8 DB Integration Test Progress (COMPLETED: 2026-03-11)
- Added DB-backed integration test:
  - `tests/test_playground_tools_db_integration.py`
- Test uses temporary sqlite + async SQLAlchemy session override and validates:
  - `POST /api/playground/tools/source-stats` real persistence path
  - run-history retrieval endpoints (`/tools/runs/{session_id}` and `/tools/runs/{session_id}/{run_id}`)
- Validated full tools test bundle:
  - `python -m unittest tests.test_playground_tools_validation tests.test_playground_tools_api tests.test_playground_tools_db_integration -v`
  - result: 12 tests passing.

### Slice 9 Merge Finalization Progress (COMPLETED: 2026-03-11)
- Added merge-readiness artifacts:
  - `.agent/playground_merge_checklist.md`
  - `.agent/playground_pr_summary.md`
  - `.agent/playground_squash_merge_strategy.md`
- Published integration branch to remote:
  - `origin/integration/playground-restructure`
- Prepared PR review and squash-merge execution guidance for final merge into `main`.

6. Config and docs
- Merge only required env keys into `.env.example`.
- Keep `.agent/context.md` synced across frontend/backend at every milestone.

## Validation Gate Per Slice
- Import/compile checks for modified modules.
- Endpoint smoke tests for existing + newly integrated routes.
- Migration dry-run safety checks before applying DB changes.

## Finalization
- Merge `integration/playground-restructure` into local `main` only after all slices pass.
- Push `main` after final verification.
