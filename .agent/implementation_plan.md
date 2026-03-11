# PaperLab Backend Implementation Plan (Execution Order)

Last updated: 2026-03-11

## Goal
Restructure backend from monolithic orchestrator endpoints into layered architecture with Neon-native persistence and staged workers (ARQ -> Temporal), aligned with:
- `backend/paperlab-backend/CODING_CONVENTIONS.md`
- `backend/paperlab-backend/.agent/context.md`
- `backend/paperlab-backend/.agent/backend_architecture.md`
- `backend/paperlab-backend/.agent/platform_decisions.md`

## Verified Current Reality
- Image generation vertical slice is productionized with durable DB-backed `image_jobs` and ARQ worker integration.
- B0 schema foundation and pgvector extension are live via Alembic migrations.
- Staged playground APIs are integrated under `/api/playground/*` with sessions, sources/discovery, chat/readiness, and tools/run-history endpoints.
- Current backend still contains legacy monolithic pipeline paths in `app/main.py` + `app/pipeline.py` that are pending full B2 extraction.
- OpenRouter + AtlasCloud are the active provider surface; discovery uses federated literature APIs.

## Verified Current Reality (Post B1 and Provider Consolidation)
- B1 job endpoints and durable `image_jobs` persistence are active.
- Atlas Tier A generation path is implemented with resilient polling and placeholder fallback.
- OpenRouter remains the only language/logic provider surface for backend runtime.
- Legacy Groq/Gemini-key/Nano-Banana code paths have been removed from backend runtime modules.
- Image generation accepts optional `paper_pdf` payloads and enriches generic prompts using extracted paper context.

## Architecture Target
- Routers: `app/api/routers/*`
- Services: `app/services/*`
- Models/DB: `app/db/*` + SQLAlchemy + Alembic
- LLM wrappers: keep/refactor under `app/agents/*` as stateless units
- Workers: `app/workers/*` (ARQ first)
- Durable job state: Neon tables (including image generation jobs)

## Phase B0 - Backend Foundation (COMPLETED: 2026-03-11)
1. ~~Add backend dependencies.~~
   - ~~`sqlalchemy[asyncio]`, `alembic`, `asyncpg`, `arq`, `redis`~~
2. ~~Create DB layer.~~
   - ~~`backend/paperlab-backend/app/db/session.py`~~
   - ~~`backend/paperlab-backend/app/db/base.py`~~
   - ~~`backend/paperlab-backend/app/db/models.py`~~
3. ~~Create initial schema via Alembic.~~
   - ~~users, projects, papers, jobs, image_assets, diagrams, artifacts~~
   - ~~include `pgvector` extension migration for embeddings where needed~~
4. ~~Introduce env settings for Neon pooled/direct connection strings.~~

### B0 Verification Evidence
- New migration `alembic/versions/20260311_02_b0_foundation_schema.py` applies core schema plus pgvector enablement.
- Alembic `upgrade head` completed successfully against Neon Postgres.
- Live DB verification confirmed tables: `users`, `projects`, `papers`, `jobs`, `image_assets`, `diagrams`, `artifacts`, `image_jobs`, `paper_embeddings`.
- Live DB verification confirmed extension: `vector`.

## Phase B1 - Image Generation First (Vertical Slice) (COMPLETED: 2026-03-09)
1. ~~Create image routers.~~
   - ~~`backend/paperlab-backend/app/api/routers/images.py`~~
   - ~~endpoints:~~
     - ~~`POST /api/images/generate`~~
     - ~~`GET /api/jobs/{job_id}`~~
     - ~~`PATCH /api/images/diagrams/{job_id}` (Tier B edits)~~
2. ~~Create image service.~~
   - ~~`backend/paperlab-backend/app/services/image_service.py`~~
   - ~~Tier A pipeline with Atlas-first call and fallback result generation~~
   - ~~Tier B pipeline returning editable graph payload (`nodes`, `edges`)~~
3. ~~Create ARQ worker.~~
   - ~~`backend/paperlab-backend/app/workers/image_jobs.py`~~
   - ~~Durable progress/status updates in image jobs table~~
4. ~~Add storage persistence for job state.~~
   - ~~Request/result/error persistence in DB-backed `image_jobs` model~~
5. ~~Fix job identity consistency.~~
   - ~~Route-generated `job_id` remains the persisted identity across service/worker lifecycle~~

### Post-B1 Enhancements (COMPLETED: 2026-03-11)
1. ~~Accept paper PDF input in image generation contract (`paper_pdf`).~~
2. ~~Add worker-side prompt enrichment for generic requests (for example: "I need images generated for this paper").~~
3. ~~Wire frontend prompt panel to upload PDF and submit it with generation requests.~~

## Phase B1.5 - Playground Runtime Stabilization (COMPLETED: 2026-03-12)
1. ~~Diagnose live playground runtime failures using end-to-end API flow tests (`create session -> search -> add source -> chat -> readiness`).~~
2. ~~Fix migration drift between staged playground DDL and current ORM/service contract.~~
   - ~~Added `20260312_05_playground_schema_alignment.py`.~~
3. ~~Fix Postgres UUID/string mismatches in playground ORM mappings (`app/db/models.py`).~~
4. ~~Fix source/chunk persistence ordering to satisfy FK constraints (`app/services/playground_store.py`).~~
5. ~~Expand utility playground endpoints (`/sources/search`, `/sources/pdf-resolve`, `/sources/pdf-proxy`, session PDF upload).~~
6. ~~Harden provider config surface with OpenAlex/S2/Crossref env-driven headers and resilient provider fallback behavior.~~

### B1.5 Verification Evidence
- `alembic upgrade head` reached `20260312_05` successfully.
- Live health checks remained healthy after migration + service restarts.
- Live flow test succeeded for term `memory`: source discovery, source add, grounded chat response, readiness evaluation.

## Phase B2 - Main Pipeline Restructure
1. Extract routers from `app/main.py`.
   - `app/api/routers/pipeline.py`
   - `app/api/routers/jobs.py`
   - `app/api/routers/health.py`
2. Move orchestration from `app/pipeline.py` into service + worker flow.
   - `app/services/pipeline_service.py`
   - `app/workers/pipeline_jobs.py`
3. Keep existing agent logic but remove cross-layer responsibilities.
   - agents should not own job store or HTTP concerns
4. Keep backward-compatible API contracts during migration.

## Phase B3 - Temporal Stage Introduction
1. Keep ARQ for short/medium jobs.
2. Add Temporal workflow stubs for long-running pipelines (feature-flagged).
3. Move only fragile multi-step workflows to Temporal initially.

## Phase B4 - Hardening and Cleanup
1. Add structured logging with correlation_id/job_id.
2. Standardize error categories and payload schema.
3. Add tests for:
   - image generation endpoints
   - worker progress transitions
   - pipeline orchestration fallbacks
4. Remove dead code paths after service/worker migration is complete.

## Required Early Fixes
1. Job ID mismatch in `app/main.py` and `app/pipeline.py` must be fixed before broad refactor.
2. CORS wildcard config should be hardened for non-dev environments.
3. In-memory job-only behavior must be removed from production pathways.

## Cleanup/Deletion Sequence (Safe)
1. After router extraction: trim route logic from `app/main.py`.
2. After worker migration: deprecate in-memory job store in `app/pipeline.py`.
3. After endpoint cutover: remove obsolete helper paths not used by service layer.

## Feature Completion Order (Backend)
1. Image generation standalone API + persistence + ARQ worker.
2. Pipeline/job routers and durable job status.
3. Full pipeline service extraction.
4. Temporal stage for long-running workflows.

## Acceptance Gates
- All feature jobs survive process restarts via Neon-backed state.
- Image generation supports both standalone and writing-hub integrated workflows.
- No endpoint performs long-running sync work directly in request thread.
- Migrations are the only schema-change path.
