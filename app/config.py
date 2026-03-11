"""
Configuration — API keys, model settings, paths.
Uses environment variables with sensible defaults.
"""

import os
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
from dotenv import load_dotenv

load_dotenv()


def _normalize_async_db_url(url: str) -> str:
    """Accept postgres/postgresql URLs and normalize to asyncpg for SQLAlchemy async engines."""
    raw = (url or "").strip()
    if raw.startswith("postgres://"):
        raw = raw.replace("postgres://", "postgresql+asyncpg://", 1)
    elif raw.startswith("postgresql://"):
        raw = raw.replace("postgresql://", "postgresql+asyncpg://", 1)

    if not raw.startswith("postgresql+asyncpg://"):
        return raw

    parsed = urlparse(raw)
    params = dict(parse_qsl(parsed.query, keep_blank_values=True))

    # asyncpg does not accept libpq-style sslmode/channel_binding kwargs.
    sslmode = params.pop("sslmode", "")
    params.pop("channel_binding", None)
    if sslmode and "ssl" not in params:
        params["ssl"] = "require" if sslmode.lower() == "require" else sslmode

    rebuilt = parsed._replace(query=urlencode(params, doseq=True))
    return urlunparse(rebuilt)

# ──────────────────────────────────────────────────────
#  PATHS
# ──────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent
OUTPUT_DIR = BASE_DIR / "output"
TEMPLATE_DIR = Path(__file__).resolve().parent / "templates"
OUTPUT_DIR.mkdir(exist_ok=True)

# ──────────────────────────────────────────────────────
#  AI API KEYS
# ──────────────────────────────────────────────────────
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")  # OpenRouter API
ATLAS_API_KEY = os.getenv("ATLAS_API_KEY", "")

# ──────────────────────────────────────────────────────
#  MODEL CONFIGURATION
# ──────────────────────────────────────────────────────
OPENROUTER_MODEL = os.getenv("OPENROUTER_MODEL", "google/gemini-3-flash-preview")
OPENROUTER_VISUAL_MODEL = os.getenv("OPENROUTER_VISUAL_MODEL", "minimax/minimax-m2.5")
OPENROUTER_BASE_URL = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
ATLAS_BASE_URL = os.getenv("ATLAS_BASE_URL", "https://api.atlascloud.ai/api/v1")
ATLAS_IMAGE_MODEL = os.getenv("ATLAS_IMAGE_MODEL", "bytedance/seedream-v5.0-lite/sequential")
ATLAS_IMAGE_EDIT_MODEL = os.getenv("ATLAS_IMAGE_EDIT_MODEL", "bytedance/seedream-v5.0-lite/edit-sequential")
ATLAS_IMAGE_SIZE = os.getenv("ATLAS_IMAGE_SIZE", "2048*2048")
ATLAS_MAX_IMAGES = int(os.getenv("ATLAS_MAX_IMAGES", "1"))
ATLAS_OUTPUT_FORMAT = os.getenv("ATLAS_OUTPUT_FORMAT", "jpeg")
ATLAS_PROMPT_OPTIMIZE_MODE = os.getenv("ATLAS_PROMPT_OPTIMIZE_MODE", "").strip()

# ──────────────────────────────────────────────────────
#  PIPELINE SETTINGS
# ──────────────────────────────────────────────────────
MAX_DIAGRAMS = int(os.getenv("MAX_DIAGRAMS", "15"))
LATEX_TEMPLATE = os.getenv("LATEX_TEMPLATE", "ieee")   # "ieee" or "acm"
IMAGE_DPI = int(os.getenv("IMAGE_DPI", "300"))

# ──────────────────────────────────────────────────────
#  OVERLEAF
# ──────────────────────────────────────────────────────
OVERLEAF_ENDPOINT = "https://www.overleaf.com/docs"

# ──────────────────────────────────────────────────────
#  DIAGRAM STYLING
# ──────────────────────────────────────────────────────
DIAGRAM_STYLE = {
    "font": "Helvetica",
    "header_color": "#f5f5f5",
    "stroke_width": 2,
    "arrow_style": "endArrow=classic;html=1;rounded=1;",
    "default_box_width": 140,
    "default_box_height": 60,
    "h_spacing": 200,
    "v_spacing": 120,
    "palette": {
        "blue":    ("#dae8fc", "#6c8ebf"),
        "green":   ("#d5e8d4", "#82b366"),
        "orange":  ("#fff2cc", "#d6b656"),
        "red":     ("#f8cecc", "#b85450"),
        "purple":  ("#e1d5e7", "#9673a6"),
        "teal":    ("#b1ddf0", "#10739e"),
        "gray":    ("#f5f5f5", "#666666"),
    },
}

# ──────────────────────────────────────────────────────
#  FASTAPI
# ──────────────────────────────────────────────────────
API_HOST = os.getenv("API_HOST", "0.0.0.0")
API_PORT = int(os.getenv("API_PORT", "8001"))
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")

# ──────────────────────────────────────────────────────
#  DATABASE / WORKER
# ──────────────────────────────────────────────────────
DATABASE_URL_POOLED = _normalize_async_db_url(os.getenv("DATABASE_URL_POOLED", ""))
DATABASE_URL_DIRECT = _normalize_async_db_url(os.getenv("DATABASE_URL_DIRECT", ""))
DATABASE_URL = _normalize_async_db_url(
    os.getenv("DATABASE_URL", DATABASE_URL_POOLED or "sqlite+aiosqlite:///./paperlab.db")
)
AUTO_CREATE_IMAGE_JOBS_TABLE = os.getenv("AUTO_CREATE_IMAGE_JOBS_TABLE", "true").lower() == "true"

ARQ_REDIS_HOST = os.getenv("ARQ_REDIS_HOST", "127.0.0.1")
ARQ_REDIS_PORT = int(os.getenv("ARQ_REDIS_PORT", "6379"))
ARQ_REDIS_DATABASE = int(os.getenv("ARQ_REDIS_DATABASE", "0"))
ARQ_REDIS_PASSWORD = os.getenv("ARQ_REDIS_PASSWORD", "")

# ──────────────────────────────────────────────────────
#  LITERATURE PROVIDER SETTINGS (PLAYGROUND)
# ──────────────────────────────────────────────────────
OPENALEX_API_KEY = os.getenv("OPENALEX_API_KEY", "")
OPENALEX_EMAIL = os.getenv("OPENALEX_EMAIL", "")
SEMANTIC_SCHOLAR_API_KEY = os.getenv("SEMANTIC_SCHOLAR_API_KEY", "")
CROSSREF_EMAIL = os.getenv("CROSSREF_EMAIL", "")
