# PaperLab Backend (paperlab-backend)

Backend API for PaperLab's paper-to-project pipeline and Image Studio job workflows.

Repository: https://github.com/mysticalseeker24/paperlab-backend

## What It Does

- Ingests research input (PDF or text) and runs staged paper analysis.
- Produces diagram plans and generated diagram assets.
- Writes LaTeX output suitable for IEEE/ACM style workflows.
- Exposes durable Image Studio jobs for Tier A (Atlas image generation) and Tier B (editable graph output).

## Runtime Stack

- FastAPI + Pydantic
- Async SQLAlchemy (SQLite local, Neon-compatible)
- ARQ worker queue with in-process fallback when Redis is unavailable
- OpenRouter for language/diagram reasoning
- AtlasCloud for Tier A image generation

## Provider Surface (Current)

- OpenRouter models:
  - `google/gemini-3-flash-preview` (text/logic)
  - `minimax/minimax-m2.5` (visual/diagram-oriented generation)
- Atlas models:
  - `bytedance/seedream-v5.0-lite/sequential`
  - `bytedance/seedream-v5.0-lite/edit-sequential`

Legacy Groq/Gemini-key/Nano-Banana provider paths have been removed from backend runtime code.

## Quick Start (Windows)

1. Create and activate venv:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

2. Install dependencies:

```powershell
pip install -r requirements.txt
```

3. Configure env:

```powershell
Copy-Item .env.example .env
```

4. Run API:

```powershell
python -m app.main
```

5. Optional: run ARQ worker in another terminal:

```powershell
arq app.workers.worker.WorkerSettings
```

Default local backend URL: `http://localhost:8001`

## Environment Variables

Copy `.env.example` to `.env`.

### Required for provider-backed generation
- `OPENROUTER_API_KEY`
- `ATLAS_API_KEY`

### Model and endpoint config
- `OPENROUTER_MODEL` (default: `google/gemini-3-flash-preview`)
- `OPENROUTER_VISUAL_MODEL` (default: `minimax/minimax-m2.5`)
- `OPENROUTER_BASE_URL` (default: `https://openrouter.ai/api/v1`)
- `ATLAS_BASE_URL` (default: `https://api.atlascloud.ai/api/v1`)
- `ATLAS_IMAGE_MODEL` (default: `bytedance/seedream-v5.0-lite/sequential`)
- `ATLAS_IMAGE_EDIT_MODEL` (default: `bytedance/seedream-v5.0-lite/edit-sequential`)
- `ATLAS_IMAGE_SIZE` (default: `2048*2048`)
- `ATLAS_MAX_IMAGES` (default: `10`)
- `ATLAS_OUTPUT_FORMAT` (default: `jpeg`)
- `ATLAS_PROMPT_OPTIMIZE_MODE` (optional)

### Pipeline settings
- `MAX_DIAGRAMS` (default: `15`)
- `LATEX_TEMPLATE` (`ieee` or `acm`)
- `IMAGE_DPI` (default: `300`)

### Persistence/worker settings
- `DATABASE_URL`
- `AUTO_CREATE_IMAGE_JOBS_TABLE`
- `ARQ_REDIS_HOST`
- `ARQ_REDIS_PORT`
- `ARQ_REDIS_DATABASE`
- `ARQ_REDIS_PASSWORD`

### API settings
- `API_HOST` (default: `0.0.0.0`)
- `API_PORT` (default: `8001`)
- `CORS_ORIGINS`

## API Endpoints

### Core pipeline
- `GET /` - API info
- `GET /api/health` - health and provider-key presence
- `POST /api/process` - async pipeline start (returns `job_id`)
- `GET /api/status/{job_id}` - pipeline status
- `POST /api/process-sync` - synchronous processing convenience endpoint
- `GET /download/{filename}` - download generated files
- `GET /api/list-outputs` - list available output artifacts
- `WS /ws/{job_id}` - live progress updates

### Image Studio (B1)
- `POST /api/images/generate` - create image generation job
- `GET /api/jobs/{job_id}` - poll durable job status
- `PATCH /api/images/diagrams/{job_id}` - persist Tier B graph edits

## Notes

- If no API keys are configured, pipeline stages still execute with local heuristic fallbacks where implemented.
- Tier A image service includes Atlas polling fallback handling and placeholder output when provider generation fails.
- Keep backend execution inside `.venv` for consistent dependency isolation.
