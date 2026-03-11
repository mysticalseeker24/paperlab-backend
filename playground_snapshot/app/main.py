"""
PaperLabs Playground Backend — FastAPI Application Entry Point.

Run with:
    uvicorn app.main:app --reload --port 8000
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.core.cache import close_redis
from app.api.sessions import router as sessions_router
from app.api.sources import router as sources_router
from app.api.tools import router as tools_router
from app.api.chat import router as chat_router
from app.api.readiness import router as readiness_router
from app.api.handoff import router as handoff_router

settings = get_settings()

# ── Logging ──────────────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.DEBUG if settings.debug else logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)


# ── Lifespan ─────────────────────────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup and shutdown hooks."""
    logger.info("Starting %s (%s)", settings.app_name, settings.app_env)
    yield
    # Graceful shutdown
    await close_redis()
    logger.info("Shutdown complete")


# ── App ──────────────────────────────────────────────────────────────────────
app = FastAPI(
    title="PaperLabs Playground API",
    description="Backend API for the Research Playground — ideation, literature discovery, grounded chat, and handoff.",
    version="0.1.0",
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

# ── CORS ─────────────────────────────────────────────────────────────────────
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.parsed_cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Router mounting ──────────────────────────────────────────────────────────
prefix = settings.api_prefix  # /api/playground

app.include_router(sessions_router, prefix=prefix)
app.include_router(sources_router, prefix=prefix)
app.include_router(tools_router, prefix=prefix)
app.include_router(chat_router, prefix=prefix)
app.include_router(readiness_router, prefix=prefix)
app.include_router(handoff_router, prefix=prefix)


# ── Health ───────────────────────────────────────────────────────────────────
@app.get("/health", tags=["health"])
async def health():
    return {"status": "ok", "service": settings.app_name, "env": settings.app_env}
