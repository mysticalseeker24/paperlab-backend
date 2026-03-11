import asyncio
import base64
import json
import logging
from datetime import datetime, timezone
from io import BytesIO
from urllib.parse import urlparse
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import (
    ATLAS_API_KEY,
    ATLAS_BASE_URL,
    ATLAS_IMAGE_EDIT_MODEL,
    ATLAS_IMAGE_MODEL,
    ATLAS_IMAGE_SIZE,
    ATLAS_MAX_IMAGES,
    ATLAS_OUTPUT_FORMAT,
    ATLAS_PROMPT_OPTIMIZE_MODE,
)
from app.db.models import ImageJob
from app.utils.openrouter_client import openrouter_generate

logger = logging.getLogger(__name__)

def _now() -> datetime:
    return datetime.now(timezone.utc)


def _placeholder_tier_a_data_url(prompt: str) -> str:
    safe_prompt = (prompt or "Generated artifact")[:72]
    svg = f"""
<svg xmlns='http://www.w3.org/2000/svg' width='1200' height='700'>
  <rect width='100%' height='100%' fill='#f3f4f6'/>
  <rect x='60' y='60' width='1080' height='580' fill='#ffffff' stroke='#111111' stroke-width='6'/>
  <text x='100' y='170' font-size='46' font-family='Arial, sans-serif' font-weight='700' fill='#111111'>PaperLab Tier A Preview</text>
  <text x='100' y='245' font-size='28' font-family='Arial, sans-serif' fill='#222222'>{safe_prompt}</text>
  <text x='100' y='610' font-size='22' font-family='Arial, sans-serif' fill='#555555'>AtlasCloud fallback preview (configure Atlas credentials for production images).</text>
</svg>
""".strip()
    encoded = base64.b64encode(svg.encode("utf-8")).decode("utf-8")
    return f"data:image/svg+xml;base64,{encoded}"


def _extract_pdf_text_from_data_url(pdf_payload: str, max_pages: int = 10) -> str:
    """Extract lightweight text context from a PDF data URL/base64 payload."""
    if not pdf_payload:
        return ""

    raw = pdf_payload.strip()
    if "," in raw and raw.lower().startswith("data:"):
        raw = raw.split(",", 1)[1]

    try:
        pdf_bytes = base64.b64decode(raw)
        import PyPDF2

        reader = PyPDF2.PdfReader(BytesIO(pdf_bytes))
        pages = []
        for page in reader.pages[:max_pages]:
            pages.append((page.extract_text() or "").strip())
        text = "\n".join(p for p in pages if p)
        return text[:12000]
    except Exception as exc:
        logger.warning("PDF text extraction failed for image prompt enrichment: %s", exc)
        return ""


def _is_generic_prompt(prompt: str) -> bool:
    p = (prompt or "").strip().lower()
    if len(p) <= 30:
        return True
    generic_markers = [
        "images for this paper",
        "generate images",
        "need images",
        "make images",
        "create images",
        "for this paper",
    ]
    return any(m in p for m in generic_markers)


async def build_generation_prompt(prompt: str, paper_pdf: str | None = None) -> str:
    """Build robust image-generation prompt from user text and optional attached paper PDF."""
    user_prompt = (prompt or "").strip()
    if not user_prompt:
        user_prompt = "Generate publication-quality research visuals."

    paper_text = _extract_pdf_text_from_data_url(paper_pdf) if paper_pdf else ""
    generic = _is_generic_prompt(user_prompt)

    base_instruction = (
        "Generate publication-quality research visuals with clean layout, clear labels, "
        "consistent typography, and high information density suitable for academic papers."
    )

    if paper_text and generic:
        return (
            f"{base_instruction} "
            "From the attached paper content, infer key architecture, methodology, and workflow elements. "
            "Produce a high-value technical figure that best represents the paper's core contribution. "
            "If multiple useful visuals are possible, prioritize: system architecture, pipeline flow, and experimental setup. "
            f"\n\nUser request:\n{user_prompt}\n\nPaper excerpt:\n{paper_text}"
        )

    if paper_text:
        return (
            f"{base_instruction} "
            "Use the attached paper excerpt as source grounding while following the user request. "
            f"\n\nUser request:\n{user_prompt}\n\nPaper excerpt:\n{paper_text}"
        )

    if generic:
        return (
            f"{base_instruction} "
            "Interpret the request broadly and generate a strong default research visual "
            "(architecture/pipeline style) with clear components and directional flow. "
            f"\n\nUser request:\n{user_prompt}"
        )

    return f"{base_instruction}\n\nUser request:\n{user_prompt}"


def _normalize_atlas_base_url(raw_url: str) -> str:
    """Normalize Atlas base URL to API host and without trailing slash."""
    cleaned = (raw_url or "https://api.atlascloud.ai/api/v1").strip().rstrip("/")
    parsed = urlparse(cleaned)
    if parsed.netloc == "www.atlascloud.ai":
        return "https://api.atlascloud.ai/api/v1"
    return cleaned


def _extract_prediction_id(payload: dict[str, Any]) -> str | None:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    candidates = [
        data.get("id"),
        data.get("request_id"),
        data.get("prediction_id"),
        payload.get("id"),
        payload.get("request_id"),
        payload.get("prediction_id"),
    ]
    for candidate in candidates:
        if candidate:
            return str(candidate)
    return None


def _extract_output_url(payload: dict[str, Any]) -> str | None:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    outputs = data.get("outputs") if isinstance(data.get("outputs"), list) else payload.get("outputs")
    if isinstance(outputs, list) and outputs:
        return str(outputs[0])

    urls = data.get("urls") if isinstance(data.get("urls"), dict) else payload.get("urls")
    if isinstance(urls, dict):
        for key in ("image", "output", "url"):
            if urls.get(key):
                return str(urls[key])

    for key in ("image_url", "output_url", "url"):
        if data.get(key):
            return str(data[key])
        if payload.get(key):
            return str(payload[key])
    return None


def _extract_output_urls(payload: dict[str, Any]) -> list[str]:
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    outputs = data.get("outputs") if isinstance(data.get("outputs"), list) else payload.get("outputs")
    if isinstance(outputs, list) and outputs:
        return [str(url) for url in outputs if isinstance(url, str) and url.strip()]

    single = _extract_output_url(payload)
    return [single] if single else []


async def create_job(session: AsyncSession, *, job_id: str, prompt: str, tier: str, context: str | None) -> ImageJob:
    job = ImageJob(
        id=job_id,
        status="pending",
        progress=0,
        tier=tier,
        prompt=prompt,
        context=context,
    )
    session.add(job)
    await session.commit()
    await session.refresh(job)
    return job


async def get_job(session: AsyncSession, job_id: str) -> ImageJob | None:
    result = await session.execute(select(ImageJob).where(ImageJob.id == job_id))
    return result.scalar_one_or_none()


async def set_job_processing(session: AsyncSession, job_id: str, progress: int = 10) -> ImageJob | None:
    job = await get_job(session, job_id)
    if not job:
        return None
    job.status = "processing"
    job.progress = progress
    job.started_at = job.started_at or _now()
    await session.commit()
    await session.refresh(job)
    return job


async def update_job_progress(session: AsyncSession, job_id: str, progress: int) -> ImageJob | None:
    job = await get_job(session, job_id)
    if not job:
        return None
    job.progress = max(0, min(progress, 100))
    await session.commit()
    await session.refresh(job)
    return job


async def complete_job(session: AsyncSession, job_id: str, result_payload: dict[str, Any]) -> ImageJob | None:
    job = await get_job(session, job_id)
    if not job:
        return None
    job.status = "completed"
    job.progress = 100
    job.result_payload = result_payload
    job.error_message = None
    job.finished_at = _now()
    await session.commit()
    await session.refresh(job)
    return job


async def fail_job(session: AsyncSession, job_id: str, error_message: str) -> ImageJob | None:
    job = await get_job(session, job_id)
    if not job:
        return None
    job.status = "failed"
    job.error_message = error_message[:2000]
    job.finished_at = _now()
    await session.commit()
    await session.refresh(job)
    return job


async def patch_tier_b_graph(session: AsyncSession, job_id: str, nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> ImageJob | None:
    job = await get_job(session, job_id)
    if not job:
        return None

    current = job.result_payload or {}
    merged = {
        **current,
        "type": "tier_b",
        "job_id": job_id,
        "nodes": nodes,
        "edges": edges,
    }
    job.result_payload = merged
    await session.commit()
    await session.refresh(job)
    return job


async def _atlas_generate_image_urls(
    prompt: str,
    reference_image: str | None = None,
    num_images: int = 1,
) -> list[str]:
    if not ATLAS_API_KEY:
        return []

    base_url = _normalize_atlas_base_url(ATLAS_BASE_URL)
    model_id = ATLAS_IMAGE_EDIT_MODEL if reference_image else ATLAS_IMAGE_MODEL

    # Atlas model APIs are async. Generate request then poll prediction/result until complete.
    request_count = max(1, min(6, num_images, ATLAS_MAX_IMAGES))
    payload = {
        "model": model_id,
        "prompt": prompt,
        "size": ATLAS_IMAGE_SIZE,
        "max_images": request_count,
        "output_format": ATLAS_OUTPUT_FORMAT,
        "enable_base64_output": False,
    }

    if ATLAS_PROMPT_OPTIMIZE_MODE:
        payload["optimize_prompt_options"] = {"mode": ATLAS_PROMPT_OPTIMIZE_MODE}

    if reference_image:
        payload["images"] = [reference_image]

    headers = {
        "Authorization": f"Bearer {ATLAS_API_KEY}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }

    async with httpx.AsyncClient(timeout=45) as client:
        # 1. Start Image Generation
        resp = await client.post(f"{base_url}/model/generateImage", headers=headers, json=payload)
        if resp.status_code != 200:
            logger.error("Atlas API Error starting job: %s %s", resp.status_code, resp.text)
        resp.raise_for_status()

        body = resp.json()
        immediate_urls = _extract_output_urls(body)
        if immediate_urls:
            return immediate_urls[:request_count]

        prediction_id = _extract_prediction_id(body)

        if not prediction_id:
            logger.error("No prediction ID returned from Atlas API: %s", body)
            return []

        # Poll with bounded retries and adaptive intervals to reduce request count and cost.
        prediction_url = f"{base_url}/model/prediction/{prediction_id}"
        result_url = f"{base_url}/model/result/{prediction_id}"

        poll_delay = 2.0
        max_attempts = 24

        for attempt in range(max_attempts):
            await asyncio.sleep(poll_delay)
            poll_delay = min(poll_delay + 0.75, 8.0)

            poll_result: dict[str, Any] | None = None
            poll_candidates = [prediction_url]
            if attempt % 4 == 0:
                poll_candidates.append(result_url)

            for poll_url in poll_candidates:
                poll_resp = await client.get(poll_url, headers={"Authorization": f"Bearer {ATLAS_API_KEY}"})
                if poll_resp.status_code == 404:
                    continue
                if poll_resp.status_code >= 400:
                    logger.warning("Atlas polling non-2xx from %s: %s", poll_url, poll_resp.status_code)
                    continue
                poll_result = poll_resp.json()
                break

            if not poll_result:
                continue

            data = poll_result.get("data") if isinstance(poll_result.get("data"), dict) else {}
            raw_status = data.get("status") or poll_result.get("status") or ""
            status = str(raw_status).lower()

            if status in ["completed", "succeeded", "success", "done"]:
                output_urls = _extract_output_urls(poll_result)
                if output_urls:
                    return output_urls[:request_count]
                logger.error("Atlas job succeeded but no output URL: %s", poll_result)
                return []

            if status in ["failed", "error"]:
                error_msg = data.get("error") or poll_result.get("error") or "Atlas generation failed"
                logger.error(f"Atlas API failed generation: {error_msg}")
                return []
            # else: queued/created/processing/pending; continue polling

    return []


async def generate_tier_a_result(
    prompt: str,
    reference_image: str | None = None,
    num_images: int = 1,
) -> dict[str, Any]:
    bounded_count = max(1, min(6, num_images))
    try:
        atlas_urls = await _atlas_generate_image_urls(
            prompt,
            reference_image=reference_image,
            num_images=bounded_count,
        )
        if atlas_urls:
            return {
                "type": "tier_a",
                "image_url": atlas_urls[0],
                "image_urls": atlas_urls,
            }
    except Exception as exc:
        logger.warning("Atlas image generation failed, falling back to placeholder: %s", exc)

    fallback_url = _placeholder_tier_a_data_url(prompt)
    return {
        "type": "tier_a",
        "image_url": fallback_url,
        "image_urls": [fallback_url for _ in range(bounded_count)],
    }


async def generate_tier_b_result(prompt: str, job_id: str) -> dict[str, Any]:
    nodes = [
        {"id": "n1", "type": "input", "x": 120, "y": 120, "width": 220, "height": 90, "text": "Input Data", "color": "#ffffff"},
        {"id": "n2", "type": "process", "x": 430, "y": 120, "width": 260, "height": 90, "text": "Model / Process", "color": "#d9f99d"},
        {"id": "n3", "type": "output", "x": 760, "y": 120, "width": 220, "height": 90, "text": "Output", "color": "#bfdbfe"},
    ]
    edges = [
        {"id": "e1", "from": "n1", "to": "n2", "label": "flow"},
        {"id": "e2", "from": "n2", "to": "n3", "label": "result"},
    ]

    try:
        schema_prompt = (
            "Return ONLY JSON with keys nodes and edges. "
            "nodes: array of {id,type,x,y,width,height,text,color}. "
            "edges: array of {id,from,to,label}. "
            "Constraints: 4-12 nodes, non-overlapping layout, x/y within 40..1100/700, "
            "width 140..320, height 70..130, ids unique."
        )
        llm_raw = await openrouter_generate(
            prompt=f"{schema_prompt}\n\nUser request:\n{prompt}",
            system_prompt="You are a technical diagram planner. Output strict JSON only.",
            temperature=0.15,
            max_tokens=2200,
        )
        cleaned = llm_raw.strip()
        if "```" in cleaned:
            cleaned = cleaned.replace("```json", "").replace("```", "").strip()

        parsed = json.loads(cleaned)
        parsed_nodes = parsed.get("nodes") if isinstance(parsed, dict) else None
        parsed_edges = parsed.get("edges") if isinstance(parsed, dict) else None
        if isinstance(parsed_nodes, list) and 4 <= len(parsed_nodes) <= 12 and isinstance(parsed_edges, list):
            nodes = []
            for idx, n in enumerate(parsed_nodes):
                if not isinstance(n, dict):
                    continue
                node_id = str(n.get("id") or f"n{idx + 1}")
                nodes.append(
                    {
                        "id": node_id,
                        "type": str(n.get("type") or "process"),
                        "x": int(max(40, min(1100, n.get("x", 120 + idx * 150)))),
                        "y": int(max(40, min(700, n.get("y", 120)))),
                        "width": int(max(140, min(320, n.get("width", 220)))),
                        "height": int(max(70, min(130, n.get("height", 90)))),
                        "text": str(n.get("text") or f"Node {idx + 1}")[:120],
                        "color": str(n.get("color") or "#ffffff"),
                    }
                )

            node_ids = {n["id"] for n in nodes}
            edges = []
            for idx, e in enumerate(parsed_edges):
                if not isinstance(e, dict):
                    continue
                src = str(e.get("from") or "")
                dst = str(e.get("to") or "")
                if src in node_ids and dst in node_ids and src != dst:
                    edges.append(
                        {
                            "id": str(e.get("id") or f"e{idx + 1}"),
                            "from": src,
                            "to": dst,
                            "label": str(e.get("label") or ""),
                        }
                    )
            if not edges and len(nodes) > 1:
                edges = [
                    {"id": f"e{i}", "from": nodes[i - 1]["id"], "to": nodes[i]["id"], "label": "flow"}
                    for i in range(1, len(nodes))
                ]
    except Exception as exc:
        logger.warning("Tier B graph generation fell back to default graph: %s", exc)

    svg = _graph_to_svg(nodes, edges)
    drawio_xml = _graph_to_drawio_xml(nodes, edges)

    return {
        "type": "tier_b",
        "job_id": job_id,
        "nodes": nodes,
        "edges": edges,
        "svg": svg,
        "drawio_xml": drawio_xml,
    }


def _graph_to_svg(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> str:
    width = 1300
    height = 820
    by_id = {n["id"]: n for n in nodes if isinstance(n, dict) and n.get("id")}
    parts: list[str] = [
        f"<svg xmlns='http://www.w3.org/2000/svg' width='{width}' height='{height}'>",
        f"<rect x='0' y='0' width='{width}' height='{height}' fill='#ffffff'/>",
        "<rect x='20' y='20' width='1260' height='780' fill='#f8fafc' stroke='#1f2937' stroke-width='2' rx='12' ry='12'/>",
    ]

    for e in edges:
        src = by_id.get(e.get("from"))
        dst = by_id.get(e.get("to"))
        if not src or not dst:
            continue

        x1 = src["x"] + src["width"]
        y1 = src["y"] + src["height"] / 2
        x2 = dst["x"]
        y2 = dst["y"] + dst["height"] / 2
        parts.append(f"<line x1='{x1}' y1='{y1}' x2='{x2}' y2='{y2}' stroke='#334155' stroke-width='2'/>")
        parts.append(
            f"<polygon points='{x2},{y2} {x2 - 10},{y2 - 6} {x2 - 10},{y2 + 6}' fill='#334155' stroke='#334155'/>"
        )
        label = str(e.get("label") or "")
        if label:
            lx = (x1 + x2) / 2
            ly = (y1 + y2) / 2 - 6
            parts.append(
                f"<text x='{lx}' y='{ly}' fill='#1e293b' font-size='11' font-family='Helvetica, Arial, sans-serif' text-anchor='middle'>{label}</text>"
            )

    for n in nodes:
        x = int(n.get("x", 0))
        y = int(n.get("y", 0))
        w = int(n.get("width", 220))
        h = int(n.get("height", 90))
        fill = str(n.get("color") or "#ffffff")
        text = str(n.get("text") or "")
        parts.append(f"<rect x='{x + 4}' y='{y + 4}' width='{w}' height='{h}' fill='#000000' opacity='0.08' rx='10' ry='10'/>")
        parts.append(f"<rect x='{x}' y='{y}' width='{w}' height='{h}' fill='{fill}' stroke='#0f172a' stroke-width='2' rx='10' ry='10'/>")
        parts.append(
            f"<text x='{x + (w / 2)}' y='{y + (h / 2)}' fill='#0f172a' font-size='13' font-family='Helvetica, Arial, sans-serif' text-anchor='middle' font-weight='bold'>{text}</text>"
        )

    parts.append("</svg>")
    return "".join(parts)


def _graph_to_drawio_xml(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> str:
    cells: list[str] = [
        '<mxGraphModel dx="1200" dy="800" grid="1" gridSize="10" guides="1" tooltips="1" connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="1600" pageHeight="1000" math="0" shadow="0">',
        "<root>",
        '<mxCell id="0"/>',
        '<mxCell id="1" parent="0"/>',
    ]

    for n in nodes:
        node_id = str(n.get("id"))
        label = str(n.get("text") or "")
        x = int(n.get("x", 0))
        y = int(n.get("y", 0))
        w = int(n.get("width", 220))
        h = int(n.get("height", 90))
        fill = str(n.get("color") or "#ffffff").lstrip("#")
        style = f"rounded=1;whiteSpace=wrap;html=1;fillColor=%23{fill};strokeColor=%230f172a;strokeWidth=2;"
        cells.append(
            f'<mxCell id="{node_id}" value="{label}" style="{style}" vertex="1" parent="1"><mxGeometry x="{x}" y="{y}" width="{w}" height="{h}" as="geometry"/></mxCell>'
        )

    for idx, e in enumerate(edges):
        edge_id = str(e.get("id") or f"e{idx + 1}")
        src = str(e.get("from") or "")
        dst = str(e.get("to") or "")
        if not src or not dst:
            continue
        label = str(e.get("label") or "")
        cells.append(
            f'<mxCell id="{edge_id}" value="{label}" style="endArrow=block;html=1;rounded=0;" edge="1" parent="1" source="{src}" target="{dst}"><mxGeometry relative="1" as="geometry"/></mxCell>'
        )

    cells.append("</root></mxGraphModel>")
    return "".join(cells)


def job_to_response(job: ImageJob) -> dict[str, Any]:
    return {
        "job_id": job.id,
        "status": job.status,
        "progress": job.progress,
        "result": job.result_payload,
        "error": job.error_message,
    }
