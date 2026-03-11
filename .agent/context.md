# PaperLab Universal Context
**Project**: PaperLab - The AI-Native Research OS
**Role**: Provides the unified UI and API for the Research Playground, Knowledge OS, Collaborative Writing Hub, and Two-Tier Image Generator.
**Target Audience**: Academic researchers, PhDs, and University Students.

## 🚨 CRITICAL SYNC CONVENTION 🚨
**WARNING**: This `context.md` file exists in both the frontend (`frontend/AI-research-agent/.agent/context.md`) and backend (`backend/paperlab-backend/.agent/context.md`) codebases. 
**RULE**: Both of these files MUST have the EXACT SAME content, context, and workings. If any developer or AI agent updates the context or conventions in one repository, they MUST identically update the `context.md` in the other repository. This ensures that context remains permanently synced across the entire stack, preventing AI hallucinations and desynchronization.

**🚨 AGENT STATE TRACKING COMPULSION 🚨**
Every AI Agent operating in this repository MUST maintain the `.agent/agent.md` file. Before making any significant code change, and immediately after completing a phase or change, the agent MUST update `.agent/agent.md` detailing its identity, the underlying model, current timestamp, and a granular explanation of the exact changes being made or just completed. Other agents may work on this simultaneously, so this must be done absolutely at all points.
Additionally, `.agent/agent.md` must follow a prepend-only session log policy: every new agent session is added at the top (newest first), and previous session entries must remain intact for continuity and handoff.

## Current Implementation Status
- **B1 Image Generation Vertical Slice**: Completed on 2026-03-09.
- **B0 Backend Foundation**: Completed on 2026-03-11 (Neon-ready schema baseline + pgvector extension migration).
- **Image Studio UX Controls**: Zoom in, zoom out, reset, and fit-to-diagram controls are implemented for generated Tier A renders and Tier B editable canvas flows.
- **AtlasCloud Runtime Reliability**: Atlas base URL normalization and resilient prediction/result polling are active in backend image generation (`/model/prediction/{id}` with `/model/result/{id}` fallback).
- **Prompt Intelligence Upgrade**: Image generation now accepts optional paper PDF payloads and enriches generic prompts (for example, "I need images generated for this paper") using extracted paper context.
- **ARQ Runtime Lifecycle**: Backend app lifespan now initializes a shared ARQ Redis pool on startup and closes it on shutdown; enqueue path reuses this pool and retains inline fallback only when Redis is unavailable.
- **Tier A Efficiency & Scale**: Atlas generation now supports user-controlled `num_images` with strict 1-6 bounds, adaptive polling to reduce provider requests, and multi-image result payloads.
- **Tier A Inline Edit Workflow**: Generated images now support comment-driven edit requests via Seedream `edit-sequential` by sending hovered image as `reference_image`.
- **Tier B Diagram Reliability**: Tier B now generates AI-planned node/edge graphs, returns deterministic SVG plus draw.io XML payload, and supports persistent manual edits via `PATCH /api/images/diagrams/{job_id}`.
- **Playground Integration Safety Track**: Local integration ran on `integration/playground-restructure` with lossless preservation refs (`backup-main-before-playground-2026-03-11`, `preserve/feature-playground`); `playground_snapshot/` has now been removed after staged migration completion.
- **Playground Slice 1 (Contracts) Integrated**: Added staged playground API schema package under `app/schemas/` (`chat`, `session`, `source`, `tool_run`, `readiness`) without replacing existing pipeline/image contracts.
- **Playground Slice 2 (Utilities + Entry Router) Partial**: Added staged utility services (`playground_chunking`, `playground_pdf_parser`, `playground_pdf_access`) and isolated preview endpoints under `/api/playground/*` without modifying existing image/pipeline route behavior.
- **Playground Slice 3 (Persistence + Session/Source APIs) Partial**: Added staged DB-backed playground models (`playground_sessions`, `playground_sources`) plus isolated CRUD endpoints under `/api/playground/sessions*` while preserving existing backend endpoints.
- **Playground Slice 3 (Chat/Chunk/Readiness) Expanded**: Added staged chunk/chat/readiness persistence (`playground_chunks`, `playground_chat_messages`, `playground_readiness_checks`) and isolated endpoints for source indexing, grounded chat history, and readiness scoring under `/api/playground/*`.
- **Playground Slice 4 (Migration + Discovery Search) Integrated**: Added Alembic migration `20260311_03_playground_staged_tables.py` for staged playground persistence and introduced isolated provider-backed discovery search endpoint at `POST /api/playground/sessions/{session_id}/sources/search` using OpenAlex, Semantic Scholar, Crossref, and arXiv.
- **Playground Slice 5 (Tools + Run History) Integrated**: Added staged tools service with DB-backed run tracking (`playground_tool_runs`) and isolated endpoints: `GET /api/playground/tools`, `POST /api/playground/tools/{tool_id}`, `GET /api/playground/tools/runs/{session_id}`, and `GET /api/playground/tools/runs/{session_id}/{run_id}`.
- **Playground Migration Chain Validated**: Alembic upgrade path now advances cleanly through `20260311_03` and `20260311_04` after correcting revision linkage and revision-id length constraints.
- **Playground Tool Guardrails Hardened**: Added strict validation for allowed tool IDs, search query minimum length, provider allow-list, sort allow-list, year-range sanity checks, and bounded search limits before tool execution.
- **Playground Tool Validation Tests Added**: Introduced backend unit tests for tool request validation in `tests/test_playground_tools_validation.py` and verified pass via `python -m unittest`.
- **Playground Tools API Tests Added**: Added endpoint-level tests for `/api/playground/tools*` with dependency overrides/mocked services in `tests/test_playground_tools_api.py`, covering happy-path responses and 400/404 error flows.
- **Playground Tools DB Integration Test Added**: Added sqlite-backed integration test in `tests/test_playground_tools_db_integration.py` validating real persistence path for `POST /api/playground/tools/source-stats` plus run-history retrieval endpoints.
- **Playground Runtime Stabilization (2026-03-12)**: Added schema alignment migration `20260312_05_playground_schema_alignment.py` to reconcile staged migration-era table shapes with current ORM/service fields used by live playground APIs.
- **Playground UUID Compatibility Fix (2026-03-12)**: Updated playground ORM ID/FK typing to UUID-compatible Postgres mappings and removed runtime UUID/string mismatch errors on session creation.
- **Playground Source->Chat Reliability Fix (2026-03-12)**: Enforced source-row flush ordering before chunk inserts and added metadata-based chat context fallback so `discover -> add source -> chat` works in a single session without manual indexing.
- **Playground Utility API Surface Expanded (2026-03-12)**: Added reference-compatible utility endpoints for global source search and PDF handling (`/api/playground/sources/search`, `/sources/pdf-resolve`, `/sources/pdf-proxy`, and session PDF upload route).
- **Discovery Provider Config Hardening (2026-03-12)**: Added env/config keys for OpenAlex/Semantic Scholar/Crossref credentials and wired provider request headers while retaining resilient fallback across providers on intermittent 429 responses.
- **Local Backend Port Convention**: Use `8001` as the default and canonical local API port.
- **Local Backend Environment**: 🚨 ALWAYS use a Python virtual environment (`.venv` or `venv`) when running the FastAPI backend locally to prevent dependency pollution.
- **Frontend Package Manager**: 🚨 ALWAYS use `npm` (e.g., `npm install`, `npm run dev`) for managing frontend dependencies. Do not use `pnpm` or `yarn`.
- **Frontend-aligned API Contract Active**:
   - `POST /api/images/generate`
   - `GET /api/jobs/{job_id}`
   - `PATCH /api/images/diagrams/{job_id}`
- **Backend Delivery Shape**:
   - Routerized image/job endpoints under `app/api/routers/`
   - DB-backed durable image job state (`image_jobs`) with async SQLAlchemy
   - Service-layer job lifecycle in `app/services/image_service.py`
   - Worker execution path via ARQ with local async fallback
   - Alembic scaffolding with foundation migrations for users/projects/papers/jobs/image_assets/diagrams/artifacts + `image_jobs`
   - pgvector extension enablement and embedding table baseline (`paper_embeddings`)
   - Active provider surface now standardized to OpenRouter + AtlasCloud (legacy Groq/Gemini-key/Nano-Banana paths removed)
   - Tier A Atlas generation uses normalized API host handling and async polling safeguards for unstable provider responses
   - Image request contract supports optional `paper_pdf` attachment to ground generation intent

---

## 1. Frontend Context & Architecture
- **Framework**: Next.js (React)
- **Styling**: Tailwind CSS
- **Code Editor**: Monaco Editor (optimized for LaTeX syntax).
- **Communication**: REST APIs for stateless calls; WebSockets/SSE for real-time collaboration and AI text streaming.

### Frontend Coding Conventions
1. **Component Modularity**: Keep components highly cohesive and small. Use `components/ui` for presentation and `components/features` for domain logic.
2. **TypeScript Enforcement**: Strict typing is absolute. All React components, props, hooks, and APIs must have defined interfaces.
3. **Styling Aesthetics**: Utilize vanilla Tailwind utility classes. The design language is **neobrutalist** with a **mixed light/dark** theme system.
4. **State Management**: Rely on React hooks. Use Zustand if global state is necessary.
5. **Dependency Discipline**: Do not add bulky npm packages without confirming if the feature can be built natively.
6. **SVG Operations**: Tier B Interactive SVGs must bind `onClick` and `onDrag` DOM events to mutate the underlying React JSON state, syncing back to the backend.

---

## 2. Backend Context & Architecture
- **Framework**: FastAPI (Async-first)
- **Database**: Neon DB (Serverless PostgreSQL)
- **Vector Engine**: `pgvector` inside Neon DB (Unified Relational & Semantic memory)
- **ORM**: SQLAlchemy 2.0 (configured with `NullPool` to utilize Neon's PgBouncer)
- **Task Queue**: ARQ + Temporal (staged execution model)
- **Asset Storage**: Neon DB Native storage for MVP (`BYTEA`/Large Objects for binaries, `TEXT`/`JSONB` for structured artifacts)
- **LLM Orchestration**: OpenRouter (`google/gemini-3-flash-preview` + `minimax/minimax-m2.5`) and AtlasCloud (`bytedance/seedream-v5.0-lite/{sequential|edit-sequential}`).

### Backend Coding Conventions
1. **Strict Async Execution**: All database queries, external API requests, and file I/O operations MUST be asynchronous. Do not block the FastAPI event loop. Ensure SQLAlchemy is using `AsyncSession`.
2. **Type Safety & Validation**: Pydantic models are mandatory.
3. **Layered MVC Routing**: 
   - `/api/routers/`: HTTP routes only. No DB logic.
   - `/services/`: Business logic and CRUD operations.
   - `/agents/`: LLM prompt generation and API routing.
   - `/models/`: SQLAlchemy tables.
   - `/workers/`: Background worker functions (ARQ workers now, Temporal workflows in staged rollout).
4. **Neon Serverless Best Practices**: Connections must be returned quickly. Always ensure DB URL uses `-pooler` for connection pooling.
5. **Database Modification**: All schema modifications MUST occur through Alembic migration scripts. Never mutate the database manually.
6. **Background Tasks**: Offload heavy AI tasks to the Async Task Queue and return a `job_id` to the frontend instantly.
