"""
FastAPI Main Application
========================
The standalone backend API server for the Paper-to-Project pipeline.

Endpoints:
    POST /api/process          — Start pipeline (upload PDF or paste text)
    GET  /api/status/{job_id}  — Check job progress
    GET  /download/{filename}  — Download generated ZIP
    GET  /                     — API info and quick links
    WS   /ws/{job_id}          — WebSocket for live progress
"""

import uuid
import logging
import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, UploadFile, Form, HTTPException, WebSocket
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware

from app.config import (
    API_HOST, API_PORT, CORS_ORIGINS, OUTPUT_DIR,
    OPENROUTER_API_KEY, ATLAS_API_KEY,
    AUTO_CREATE_IMAGE_JOBS_TABLE,
)
from app.models.schemas import (
    PipelineRequest, PipelineStatus,
    LatexTemplate, ProgressUpdate,
)
from app.api.routers.images import router as images_router
from app.api.routers.jobs import router as jobs_router
from app.api.routers.playground import router as playground_router
from app.db.base import Base
from app.db.models import ImageJob  # noqa: F401 - ensure metadata registration
from app.db.session import engine
from app.pipeline import orchestrator
from app.workers.runtime import close_arq_pool, get_arq_pool, init_arq_pool

# ──────────────────────────────────────────────────────
#  LOGGING
# ──────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)-20s | %(levelname)-7s | %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger(__name__)

# ──────────────────────────────────────────────────────
#  APP INIT
# ──────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(_: FastAPI):
    if AUTO_CREATE_IMAGE_JOBS_TABLE:
        # Dev bootstrap: keeps local testing easy before full Alembic workflow is applied.
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    arq_ready = await init_arq_pool()

    logger.info("=" * 60)
    logger.info("  Paper-to-Project Pipeline v1.0")
    logger.info("=" * 60)
    logger.info(f"  OpenRouter API: {'✓ configured' if OPENROUTER_API_KEY else '✗ not set'}")
    logger.info(f"  Atlas API:      {'✓ configured' if ATLAS_API_KEY else '✗ not set'}")
    logger.info(f"  ARQ Redis:      {'✓ connected' if arq_ready else '✗ unavailable (inline fallback)'}")
    logger.info(f"  Output dir: {OUTPUT_DIR}")
    logger.info(f"  Server:     http://{API_HOST}:{API_PORT}")
    logger.info("=" * 60)

    try:
        yield
    finally:
        await close_arq_pool()


app = FastAPI(
    title="Paper-to-Project Pipeline",
    description="Transform research papers into professional, diagram-filled LaTeX projects.",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Active WebSocket connections per job
ws_connections: dict[str, list[WebSocket]] = {}

# ──────────────────────────────────────────────────────
#  WEBSOCKET PROGRESS CALLBACK
# ──────────────────────────────────────────────────────
async def broadcast_progress(update: ProgressUpdate):
    """Send progress update to all WebSocket clients for this job."""
    connections = ws_connections.get(update.job_id, [])
    for ws in connections:
        try:
            await ws.send_json(update.model_dump())
        except Exception:
            pass


orchestrator.set_progress_callback(broadcast_progress)

app.include_router(images_router)
app.include_router(jobs_router)
app.include_router(playground_router)


# ──────────────────────────────────────────────────────
#  ROUTES
# ──────────────────────────────────────────────────────
@app.get("/")
async def root_info():
    """Root endpoint for standalone backend usage."""
    return {
        "name": "Paper-to-Project Pipeline API",
        "status": "ok",
        "health": "/api/health",
        "docs": "/docs",
        "openapi": "/openapi.json",
    }


@app.get("/api/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "version": "1.0.0",
        "apis": {
            "openrouter": bool(OPENROUTER_API_KEY),
            "atlas": bool(ATLAS_API_KEY),
            "arq_redis": bool(get_arq_pool()),
        },
    }


@app.post("/api/process")
async def process_paper(
    file: Optional[UploadFile] = File(None),
    paper_text: Optional[str] = Form(None),
    template: str = Form("ieee"),
    generate_visuals: bool = Form(True),
    generate_drawio: bool = Form(True),
    custom_instructions: Optional[str] = Form(None),
):
    """
    Start the Paper-to-Project pipeline.

    Upload a PDF file OR paste paper text. Returns a job_id for tracking.
    """
    job_id = str(uuid.uuid4())

    # Handle PDF upload
    pdf_path = None
    if file and file.filename:
        upload_dir = OUTPUT_DIR / "uploads"
        upload_dir.mkdir(parents=True, exist_ok=True)
        target_path = upload_dir / f"{job_id}_{file.filename}"
        pdf_path = str(target_path)
        content = await file.read()
        await asyncio.to_thread(target_path.write_bytes, content)
        logger.info(f"Uploaded PDF: {pdf_path} ({len(content):,} bytes)")

    if not pdf_path and not paper_text:
        raise HTTPException(400, "Please upload a PDF file or provide paper text.")

    # Build request
    request = PipelineRequest(
        paper_text=paper_text,
        pdf_path=pdf_path,
        template=LatexTemplate(template),
        generate_visuals=generate_visuals,
        generate_drawio=generate_drawio,
        custom_instructions=custom_instructions,
    )

    # Run pipeline in background
    async def run_pipeline():
        await orchestrator.run(request, job_id=job_id)

    asyncio.create_task(run_pipeline())

    return {
        "job_id": job_id,
        "status": "queued",
        "message": "Pipeline started. Connect to WebSocket or poll /api/status for updates.",
        "ws_url": f"/ws/{job_id}",
        "status_url": f"/api/status/{job_id}",
    }


@app.get("/api/status/{job_id}")
async def get_status(job_id: str):
    """Get the current status of a pipeline job."""
    result = orchestrator.get_job(job_id)
    if not result:
        # The job might be running but registered under a different ID
        # Return a generic "processing" status
        return {
            "job_id": job_id,
            "status": "processing",
            "message": "Job is being processed...",
        }

    return {
        "job_id": job_id,
        "status": result.status.value,
        "progress_pct": result.progress_pct,
        "current_stage": result.current_stage,
        "errors": result.errors,
        "zip_path": result.zip_path if result.status == PipelineStatus.COMPLETE else None,
        "overleaf_url": result.overleaf_url if result.status == PipelineStatus.COMPLETE else None,
        "overleaf_files": result.overleaf_files if result.status == PipelineStatus.COMPLETE else [],
    }


@app.get("/download/{filename}")
async def download_file(filename: str):
    """Download a generated file (ZIP, drawio, etc.)."""
    # Search in output directory recursively
    for path in OUTPUT_DIR.rglob(filename):
        if path.is_file():
            media_type = "application/zip" if filename.endswith(".zip") else "application/octet-stream"
            return FileResponse(
                str(path),
                media_type=media_type,
                filename=filename,
            )
    raise HTTPException(404, f"File not found: {filename}")


@app.get("/api/list-outputs")
async def list_outputs():
    """List all generated output files."""
    outputs = []
    for path in OUTPUT_DIR.rglob("*.zip"):
        outputs.append({
            "filename": path.name,
            "size": path.stat().st_size,
            "download_url": f"/download/{path.name}",
        })
    return {"outputs": outputs}


# ──────────────────────────────────────────────────────
#  WEBSOCKET FOR LIVE PROGRESS
# ──────────────────────────────────────────────────────
@app.websocket("/ws/{job_id}")
async def websocket_endpoint(websocket: WebSocket, job_id: str):
    """WebSocket endpoint for receiving live progress updates."""
    await websocket.accept()

    if job_id not in ws_connections:
        ws_connections[job_id] = []
    ws_connections[job_id].append(websocket)

    try:
        while True:
            # Keep connection alive; client can also send messages
            data = await websocket.receive_text()
            # Echo back or handle commands
            if data == "ping":
                await websocket.send_text("pong")
    except Exception:
        pass
    finally:
        if job_id in ws_connections:
            ws_connections[job_id].remove(websocket)


# ──────────────────────────────────────────────────────
#  DIRECT PROCESSING (non-async convenience)
# ──────────────────────────────────────────────────────
@app.post("/api/process-sync")
async def process_sync(
    file: Optional[UploadFile] = File(None),
    paper_text: Optional[str] = Form(None),
    template: str = Form("ieee"),
):
    """
    Synchronous processing — waits for completion and returns the result directly.
    Best for CLI usage or testing.
    """
    pdf_path = None
    if file and file.filename:
        upload_dir = OUTPUT_DIR / "uploads"
        upload_dir.mkdir(parents=True, exist_ok=True)
        target_path = upload_dir / f"sync_{file.filename}"
        pdf_path = str(target_path)
        content = await file.read()
        await asyncio.to_thread(target_path.write_bytes, content)

    if not pdf_path and not paper_text:
        raise HTTPException(400, "Upload a PDF or provide text.")

    request = PipelineRequest(
        paper_text=paper_text,
        pdf_path=pdf_path,
        template=LatexTemplate(template),
    )

    result = await orchestrator.run(request)

    if result.status == PipelineStatus.FAILED:
        raise HTTPException(500, f"Pipeline failed: {'; '.join(result.errors)}")

    zip_name = Path(result.zip_path).name if result.zip_path else None

    return {
        "status": result.status.value,
        "sections": len(result.paper_analysis.sections) if result.paper_analysis else 0,
        "diagrams": len(result.diagrams),
        "zip_download": f"/download/{zip_name}" if zip_name else None,
        "overleaf_url": result.overleaf_url,
        "overleaf_files": result.overleaf_files,
    }


# ──────────────────────────────────────────────────────
#  RUN
# ──────────────────────────────────────────────────────
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("app.main:app", host=API_HOST, port=API_PORT, reload=True)
