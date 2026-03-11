# PaperLab Backend Architecture

To build a clean, production-ready backend for PaperLab that handles deep AI processing, real-time collaboration, and stateful workspaces, this API relies heavily on asynchronous processing and unified serverless databases.

## 1. Core API Framework
**Tech Stack**: `FastAPI` + `Pydantic` + `Uvicorn`
*   **Why**: FastAPI is async-first, extremely fast, and automatically handles schema validation and OpenAPI doc generation via Pydantic. It is the industry standard for modern Python AI backends.
*   **Architecture Pattern**: We utilize a strict layered structure resolving into `/api`, `/services`, `/agents`, `/tasks`, and `/models`.

## 2. Unified Database (Relational & Vector Engine)
**Tech Stack**: `Neon DB (Serverless PostgreSQL)` + `pgvector` + `SQLAlchemy 2.0`
*   **The Neon Advantage**: Neon decouples compute from storage, allowing instant scale-to-zero autoscaling. It features **Database Branching** for isolated testing (like Git) and built-in **PgBouncer** connection pooling to save FastAPI from exhausting connection limits.
*   **Unified Engine**: We use the `pgvector` extension natively inside PostgreSQL to hold 1536-dimensional embeddings alongside standard user metadata. This eliminates data-syncing race conditions between standard databases and detached vector databases (like Pinecone) by allowing seamless hybrid SQL filtering.
*   **SQLAlchemy Config**: Set `poolclass=NullPool`, relying exclusively on Neon's PgBouncer rather than hoarding local connections.

## 3. Asynchronous Execution (Staged)
**Tech Stack**: `ARQ` (Stage 1, lightweight async) + `Temporal` (Stage 2, durable orchestration)
*   **Why**: Passing a 30-page PDF to an LLM or waiting 15 seconds for AtlasCloud to render an image will block the single-threaded asynchronous FastAPI event loop if executed inline. 
*   **Implementation**: All heavy AI orchestration goes to background workers, returning a task ID to the UI for WebSocket polling.
	*   **Stage 1**: ARQ handles queue-backed async jobs quickly for MVP.
	*   **Stage 2**: Temporal is introduced for long-running, multi-step, failure-prone workflows requiring durable retries and state recovery.
*   **Lifecycle Rule**: FastAPI lifespan initializes one shared ARQ Redis pool at startup and closes it on shutdown. Enqueue operations reuse this pool and only fall back to inline execution when Redis is unreachable.

## 4. File & Asset Storage (Neon Native)
**Tech Stack**: `Neon DB` (`BYTEA`/Large Objects and `TEXT`/`JSONB` columns)
*   For MVP, we consolidate infrastructure in Neon DB. Structured artifacts (diagram JSON, metadata, prompts, audit logs) live in `JSONB`/`TEXT`, while binary assets (PDFs, generated PNGs) use `BYTEA` or PostgreSQL Large Objects.
*   Operational note: enforce size limits and lifecycle cleanup to control storage and WAL history costs.

## 5. Real-Time Communication
**Tech Stack**: `FastAPI WebSockets` or `Server-Sent Events (SSE)`
*   Used locally to stream generative text models to the UI character-by-character, and to manage operational transformations for live Overleaf-style `.tex` collaboration.

## 6. LLM Orchestration & External APIs
*   **Tooling**: `OpenRouter` (for standardizing API calls) + `Instructor` (for formatting model outputs directly into Pydantic models).
*   **Tier A Image APIs**: `AtlasCloud` (using `bytedance/seedream-v5.0-lite/sequential` and `.../edit-sequential`).
*   **Language & Logic Engines**: Routed exclusively via OpenRouter to `google/gemini-3-flash-preview` and `minimax/minimax-m2.5`.
*   **Discovery APIs**: `ArXiv API` and `Perplexity API`.
*   **Prompt Grounding**: Image jobs can ingest optional PDF payloads and enrich broad user prompts with extracted paper context before generation.
*   **Tier A Efficiency Controls**: Atlas generation uses bounded 1-6 image output, adaptive polling with fewer status calls, and result normalization into `image_url` + `image_urls`.
*   **Tier B Diagram Path**: Tier B uses OpenRouter to plan node-edge graph JSON, then synthesizes deterministic SVG and draw.io XML payloads so users can both comment-edit and manually edit in tools like diagrams.net.

## 7. Research Playground Service Architecture (Integrated)
**API Namespace**: `/api/playground/*`

The playground stack is now a first-class isolated vertical that coexists with image and pipeline APIs.

- **Session Layer**
	- `POST /api/playground/sessions`
	- `GET /api/playground/sessions`
	- `GET/PATCH /api/playground/sessions/{session_id}`
	- `PATCH /api/playground/sessions/{session_id}/stage`
- **Source & Discovery Layer**
	- Session scoped: `POST/GET /api/playground/sessions/{session_id}/sources`
	- Search: `POST /api/playground/sessions/{session_id}/sources/search`
	- Reference-compatible utility: `POST /api/playground/sources/search`
	- PDF helpers: `GET /api/playground/sources/pdf-resolve`, `GET /api/playground/sources/pdf-proxy`, `POST /api/playground/sessions/{session_id}/sources/upload`
- **Chat & Readiness Layer**
	- Chat: `POST/GET /api/playground/sessions/{session_id}/chat`
	- Readiness: `POST /api/playground/sessions/{session_id}/readiness/evaluate`, `GET /api/playground/sessions/{session_id}/readiness`
- **Tools Layer**
	- `GET /api/playground/tools`
	- `POST /api/playground/tools/{tool_id}`
	- `GET /api/playground/tools/runs/{session_id}`
	- `GET /api/playground/tools/runs/{session_id}/{run_id}`

**Persistence and Migration Notes**
- Staged tables were introduced in `20260311_03` and tool run persistence in `20260311_04`.
- `20260312_05_playground_schema_alignment.py` reconciles staged migration-era shapes with current ORM fields to prevent runtime drift.

**Postgres/Neon Reliability Notes**
- Playground IDs/FKs now use UUID-compatible mappings in ORM for Postgres and string fallback for SQLite.
- Source insertion path now flushes source rows before chunk writes to satisfy FK ordering constraints under async transaction flush.
- Discovery providers are federated (OpenAlex, Semantic Scholar, Crossref, arXiv) with resilient fallback behavior if one provider is rate limited.
