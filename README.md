# PaperLab Backend (`paperlab-backend`)

Backend API and worker system for PaperLab, the AI-native research OS.

Repository: `https://github.com/mysticalseeker24/paperlab-backend`

## What This Backend Provides

- Paper-to-project processing for PDF or raw text research input.
- Async job-tracked pipeline execution with status and output retrieval.
- Durable Image Studio jobs for:
  - Tier A: AtlasCloud image generation/edit workflows.
  - Tier B: editable node-edge technical diagram generation with SVG and draw.io XML.
- Neon-ready relational schema baseline (B0), including `pgvector` extension setup.
- ARQ/Redis background worker execution with inline fallback when Redis is unavailable.
- Isolated Research Playground APIs under `/api/playground/*` for session-scoped discovery, source ingestion, grounded chat, readiness checks, and tool run history.

## Current Runtime Architecture

- API: FastAPI + Pydantic
- Persistence: SQLAlchemy 2.x async + Alembic migrations
- Databases:
  - Local: SQLite (`sqlite+aiosqlite:///./paperlab.db`)
  - Production-ready: Neon Postgres (`DATABASE_URL_POOLED`, `DATABASE_URL_DIRECT`)
- Queue/Workers: ARQ + Redis
- LLM/Reasoning: OpenRouter
- Image Provider: AtlasCloud

## Provider Surface (Active)

### OpenRouter
- `google/gemini-3-flash-preview` (default text/logic)
- `minimax/minimax-m2.5` (visual/diagram planning)

### AtlasCloud
- `bytedance/seedream-v5.0-lite/sequential`
- `bytedance/seedream-v5.0-lite/edit-sequential`

Legacy provider paths (Groq/Gemini-key/Nano-Banana) are removed from active backend runtime code.

## Repository Structure

```text
app/
  api/routers/        # Image and jobs endpoints
  agents/             # Paper analysis and generation agents
  db/                 # SQLAlchemy base, sessions, models
  models/             # Pydantic schemas
  services/           # Business/domain logic
  utils/              # Provider clients and helpers
  workers/            # ARQ jobs, enqueue/runtime logic
  main.py             # FastAPI app + pipeline routes
alembic/
  versions/           # Schema migrations (B0 foundation included)
```

## Quick Start (Windows)

All backend commands should run in a Python virtual environment.

### 1. Create and activate venv

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### 2. Install dependencies

```powershell
pip install -r requirements.txt
```

### 3. Configure environment

```powershell
Copy-Item .env.example .env
```

Populate at least:

- `OPENROUTER_API_KEY` for LLM-backed planning/generation.
- `ATLAS_API_KEY` for Tier A image generation.

### 4. Run API

```powershell
python -m uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload
```

### 5. Run ARQ worker (separate terminal)

```powershell
python -m arq app.workers.worker.WorkerSettings
```

Default local API URL: `http://localhost:8001`

## Start API + Worker + Redis Together (PowerShell)

```powershell
.\.venv\Scripts\Activate.ps1; \
$redis = Start-Process redis-server -PassThru; \
$arq = Start-Process python -ArgumentList "-m","arq","app.workers.worker.WorkerSettings" -PassThru; \
try { python -m uvicorn app.main:app --host 0.0.0.0 --port 8001 --reload } \
finally { Stop-Process -Id $arq.Id,$redis.Id -Force -ErrorAction SilentlyContinue }
```

This keeps Uvicorn in the foreground and automatically stops worker/redis when the API process exits.

## Environment Variables

Copy `.env.example` to `.env` and tune values as needed.

### API/provider keys
- `OPENROUTER_API_KEY`
- `ATLAS_API_KEY`

### Model and endpoint selection
- `OPENROUTER_MODEL` (default `google/gemini-3-flash-preview`)
- `OPENROUTER_VISUAL_MODEL` (default `minimax/minimax-m2.5`)
- `OPENROUTER_BASE_URL` (default `https://openrouter.ai/api/v1`)
- `ATLAS_BASE_URL` (default `https://api.atlascloud.ai/api/v1`)
- `ATLAS_IMAGE_MODEL` (default `bytedance/seedream-v5.0-lite/sequential`)
- `ATLAS_IMAGE_EDIT_MODEL` (default `bytedance/seedream-v5.0-lite/edit-sequential`)
- `ATLAS_IMAGE_SIZE` (default `2048*2048`)
- `ATLAS_MAX_IMAGES` (default `10`)
- `ATLAS_OUTPUT_FORMAT` (default `jpeg`)
- `ATLAS_PROMPT_OPTIMIZE_MODE` (optional)

### Pipeline behavior
- `MAX_DIAGRAMS` (default `15`)
- `LATEX_TEMPLATE` (`ieee` or `acm`)
- `IMAGE_DPI` (default `300`)

### Database configuration
- `DATABASE_URL_POOLED` (recommended for app runtime on Neon)
- `DATABASE_URL_DIRECT` (recommended for migrations)
- `DATABASE_URL` (fallback if pooled/direct are not set)
- `AUTO_CREATE_IMAGE_JOBS_TABLE` (`true`/`false` dev bootstrap)

### Literature discovery providers (playground)
- `OPENALEX_API_KEY`
- `OPENALEX_EMAIL`
- `SEMANTIC_SCHOLAR_API_KEY`
- `CROSSREF_EMAIL`

Note: backend normalizes `postgres://` and `postgresql://` URLs to async SQLAlchemy form and maps/removes libpq-only params (`sslmode`, `channel_binding`) for asyncpg compatibility.

### ARQ/Redis
- `ARQ_REDIS_HOST`
- `ARQ_REDIS_PORT`
- `ARQ_REDIS_DATABASE`
- `ARQ_REDIS_PASSWORD`

### Server
- `API_HOST` (default `0.0.0.0`)
- `API_PORT` (default `8001`)
- `CORS_ORIGINS` (comma-separated)

## Database and Migrations (B0)

### B0 foundation tables

- `users`
- `projects`
- `papers`
- `jobs`
- `image_assets`
- `diagrams`
- `artifacts`
- `image_jobs`
- `paper_embeddings`

`pgvector` extension enablement is included in B0 migration flow for Neon/Postgres targets.

### Run migrations

```powershell
alembic upgrade head
```

Alembic is configured to prefer `DATABASE_URL_DIRECT`, then fallback to `DATABASE_URL`.

## API Surface

### Core and health
- `GET /` - service metadata
- `GET /api/health` - health + provider/ARQ readiness bits
- `GET /docs` - Swagger UI
- `GET /openapi.json` - OpenAPI schema

### Paper pipeline
- `POST /api/process` - starts async pipeline job from PDF upload or text
- `GET /api/status/{job_id}` - pipeline status/progress
- `POST /api/process-sync` - synchronous helper route (waits until completion)
- `GET /download/{filename}` - download generated artifacts
- `GET /api/list-outputs` - list generated ZIP outputs
- `WS /ws/{job_id}` - progress updates

### Image Studio (durable B1 flow)
- `POST /api/images/generate`
- `GET /api/jobs/{job_id}`
- `PATCH /api/images/diagrams/{job_id}`

### Research Playground
- Utility:
  - `GET /api/playground/health`
  - `POST /api/playground/chunk-preview`
  - `POST /api/playground/sources/search`
  - `GET /api/playground/sources/pdf-resolve`
  - `GET /api/playground/sources/pdf-proxy`
- Session:
  - `POST /api/playground/sessions`
  - `GET /api/playground/sessions`
  - `GET/PATCH /api/playground/sessions/{session_id}`
  - `PATCH /api/playground/sessions/{session_id}/stage`
- Sources:
  - `POST/GET /api/playground/sessions/{session_id}/sources`
  - `POST /api/playground/sessions/{session_id}/sources/search`
  - `POST /api/playground/sessions/{session_id}/sources/{source_id}/index`
  - `POST /api/playground/sessions/{session_id}/sources/upload`
- Chat and readiness:
  - `POST/GET /api/playground/sessions/{session_id}/chat`
  - `POST /api/playground/sessions/{session_id}/readiness/evaluate`
  - `GET /api/playground/sessions/{session_id}/readiness`
- Tools:
  - `GET /api/playground/tools`
  - `POST /api/playground/tools/{tool_id}`
  - `GET /api/playground/tools/runs/{session_id}`
  - `GET /api/playground/tools/runs/{session_id}/{run_id}`

## Playground Migration Notes

- `20260311_03` creates staged playground core tables.
- `20260311_04` adds `playground_tool_runs`.
- `20260312_05` aligns staged playground schema with current ORM/service fields used by live runtime.

If playground writes fail after a pull/deploy, run:

```powershell
alembic upgrade head
```

## Image Studio Contracts

### `POST /api/images/generate` request

```json
{
  "prompt": "Generate a clean architecture diagram for this paper.",
  "tier": "auto",
  "context": "optional free-form context",
  "reference_image": "optional image URL or data URL",
  "paper_pdf": "optional base64/data URL PDF payload",
  "num_images": 3
}
```

Notes:
- `num_images` is bounded to `1..6` by backend.
- `reference_image` routes Tier A through edit-capable model path.
- `paper_pdf` can enrich generic prompts in worker execution.

### `GET /api/jobs/{job_id}` response

```json
{
  "job_id": "...",
  "status": "pending",
  "progress": 0,
  "result": null,
  "error": null
}
```

### Tier A completed result shape

```json
{
  "type": "tier_a",
  "image_url": "https://.../primary.jpg",
  "image_urls": ["https://.../primary.jpg", "https://.../alt-2.jpg"]
}
```

### Tier B completed result shape

```json
{
  "type": "tier_b",
  "job_id": "...",
  "nodes": [],
  "edges": [],
  "svg": "<svg ...>",
  "drawio_xml": "<mxGraphModel ...>"
}
```

### `PATCH /api/images/diagrams/{job_id}`

Allows user-edited Tier B node/edge graph persistence after completion.

## Worker and Execution Lifecycle

- On app startup, lifespan hook initializes shared ARQ pool.
- Enqueue path uses shared pool; if Redis is unavailable, inline async fallback runs the job.
- Image jobs update durable state transitions (`pending -> processing -> completed|failed`) with progress updates.
- On app shutdown, ARQ pool is closed cleanly.

## Reliability and Cost Controls

- Atlas base URL normalization to API host.
- Adaptive polling with bounded attempts and periodic result fallback (`/model/prediction/{id}` + `/model/result/{id}`).
- Placeholder Tier A fallback image generation when provider call fails.
- Multi-image output bounded by app-level request constraints.

## Development Notes

- Keep backend execution inside `.venv` for consistent dependency isolation.
- For frontend integration in this workspace, canonical local backend URL is `http://localhost:8001`.
- `.agent/context.md` is synchronized across frontend/backend repositories by project convention.
- Atlas model reference docs are maintained in `.agent/image.md`.
