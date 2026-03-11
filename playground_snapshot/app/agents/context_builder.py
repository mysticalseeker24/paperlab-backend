"""
Context Builder Agent — generates immutable context packets for handoff.

Builds a comprehensive context package containing:
- Research idea and hypotheses
- Literature summary
- Key insights
- Methodology notes
- Readiness assessment

Used when transitioning from Playground → Writing or Reviewer modules.
"""

from __future__ import annotations

import uuid
import hashlib
import json
import logging

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.llm import generate_json
from app.models.session import PlaygroundSession
from app.models.source import PlaygroundSource
from app.models.idea import PlaygroundIdea
from app.models.insight import PlaygroundInsight
from app.models.chat import PlaygroundChatMessage
from app.models.readiness import PlaygroundReadinessCheck
from app.models.context_packet import ContextPacket
from app.agents.readiness_agent import auto_evaluate

logger = logging.getLogger(__name__)


async def build_context_packet(
    db: AsyncSession,
    session_id: uuid.UUID,
    target: str,
    idempotency_key: str | None = None,
) -> dict:
    """
    Build an immutable context packet for handoff.

    Args:
        db: Database session
        session_id: Playground session ID
        target: "writing" | "reviewer" | "memory"
        idempotency_key: Optional key for deduplication

    Returns:
        The created context packet as a dict.
    """
    # Check idempotency
    if idempotency_key:
        existing = await db.execute(
            select(ContextPacket).where(
                ContextPacket.idempotency_key == idempotency_key
            )
        )
        existing_packet = existing.scalar_one_or_none()
        if existing_packet:
            return _packet_to_dict(existing_packet)

    # Load all session data
    session_q = await db.execute(
        select(PlaygroundSession).where(PlaygroundSession.id == session_id)
    )
    session = session_q.scalar_one_or_none()
    if not session:
        raise ValueError(f"Session {session_id} not found")

    # Sources
    sources_q = await db.execute(
        select(PlaygroundSource).where(
            PlaygroundSource.session_id == session_id
        ).order_by(PlaygroundSource.created_at)
    )
    sources = sources_q.scalars().all()

    # Ideas
    ideas_q = await db.execute(
        select(PlaygroundIdea).where(
            PlaygroundIdea.session_id == session_id
        )
    )
    ideas = ideas_q.scalars().all()

    # Insights
    insights_q = await db.execute(
        select(PlaygroundInsight).where(
            PlaygroundInsight.session_id == session_id
        )
    )
    insights = insights_q.scalars().all()

    # Chat messages (key excerpts)
    messages_q = await db.execute(
        select(PlaygroundChatMessage).where(
            PlaygroundChatMessage.session_id == session_id
        ).order_by(PlaygroundChatMessage.created_at)
    )
    messages = messages_q.scalars().all()

    # Readiness
    readiness = await auto_evaluate(db, session_id)

    # Get version (increment from last packet for this session+target)
    last_version_q = await db.execute(
        select(func.max(ContextPacket.version)).where(
            ContextPacket.session_id == session_id,
            ContextPacket.target == target,
        )
    )
    last_version = last_version_q.scalar() or 0
    new_version = last_version + 1

    # Build payload
    payload = _build_payload(session, sources, ideas, insights, messages, readiness, target)

    # Generate idempotency key from content if not provided
    if not idempotency_key:
        content_hash = hashlib.sha256(
            json.dumps(payload, sort_keys=True, default=str).encode()
        ).hexdigest()[:16]
        idempotency_key = f"{session_id}:{target}:v{new_version}:{content_hash}"

    # Create packet
    packet = ContextPacket(
        session_id=session_id,
        version=new_version,
        target=target,
        payload=payload,
        readiness_score=readiness["score"],
        models_used=["gemini-2.0-flash"],
        idempotency_key=idempotency_key,
    )
    db.add(packet)
    await db.flush()

    return _packet_to_dict(packet)


def _build_payload(
    session: PlaygroundSession,
    sources: list[PlaygroundSource],
    ideas: list[PlaygroundIdea],
    insights: list[PlaygroundInsight],
    messages: list[PlaygroundChatMessage],
    readiness: dict,
    target: str,
) -> dict:
    """Build the structured payload for the context packet."""
    payload = {
        "meta": {
            "session_id": str(session.id),
            "title": session.title,
            "stage": session.stage,
            "target": target,
        },
        "research_idea": {
            "raw": session.idea_raw or "",
            "refined": session.idea_refined or "",
        },
        "hypotheses": [],
        "literature": {
            "total_sources": len(sources),
            "sources": [
                {
                    "id": str(s.id),
                    "title": s.title,
                    "authors": s.authors,
                    "year": s.year,
                    "venue": s.venue,
                    "doi": s.doi,
                    "citations_count": s.citations_count,
                    "abstract": (s.abstract or "")[:500],
                    "tags": s.tags,
                }
                for s in sources[:50]  # Cap at 50 sources
            ],
        },
        "insights": {
            "methods": [
                {"content": i.content, "confidence": i.confidence, "evidence": i.evidence}
                for i in insights if i.insight_type == "method"
            ],
            "findings": [
                {"content": i.content, "confidence": i.confidence, "evidence": i.evidence}
                for i in insights if i.insight_type == "finding"
            ],
            "gaps": [
                {"content": i.content, "confidence": i.confidence, "evidence": i.evidence}
                for i in insights if i.insight_type == "gap"
            ],
            "limitations": [
                {"content": i.content, "confidence": i.confidence, "evidence": i.evidence}
                for i in insights if i.insight_type == "limitation"
            ],
            "datasets": [
                {"content": i.content, "confidence": i.confidence, "evidence": i.evidence}
                for i in insights if i.insight_type == "dataset"
            ],
        },
        "readiness": {
            "score": readiness["score"],
            "passed": readiness["passed"],
            "total": readiness["total"],
            "blocking_issues": readiness["blocking_issues"],
        },
    }

    # Add ideas/hypotheses
    for idea in ideas:
        payload["hypotheses"].append({
            "title": idea.title,
            "description": idea.description,
            "novelty_score": idea.novelty_score,
            "impact_level": idea.impact_level,
            "tags": idea.tags,
            "hypotheses": idea.hypotheses,
        })

    # Add key chat exchanges (assistant messages with citations)
    key_messages = [
        m for m in messages
        if m.role == "assistant" and m.citations
    ][:10]  # Cap at 10

    payload["key_discussions"] = [
        {
            "content": m.content[:1000],
            "citations": m.citations[:5],
        }
        for m in key_messages
    ]

    # Target-specific additions
    if target == "writing":
        payload["writing_guidance"] = {
            "suggested_structure": [
                "Abstract",
                "Introduction",
                "Related Work",
                "Methodology",
                "Experiments",
                "Results",
                "Discussion",
                "Conclusion",
            ],
            "key_claims_to_support": [
                i.content for i in insights
                if i.insight_type in ("finding", "gap") and i.confidence > 0.7
            ][:5],
        }
    elif target == "reviewer":
        payload["review_focus"] = {
            "potential_weaknesses": [
                i.content for i in insights if i.insight_type == "limitation"
            ],
            "novelty_evidence": [
                i.content for i in insights if i.insight_type == "gap"
            ],
        }

    return payload


def _packet_to_dict(packet: ContextPacket) -> dict:
    """Convert a ContextPacket model to a response dict."""
    return {
        "context_packet_id": str(packet.id),
        "session_id": str(packet.session_id),
        "target": packet.target,
        "version": packet.version,
        "readiness_score": packet.readiness_score,
        "payload": packet.payload,
        "created_at": packet.created_at.isoformat() if packet.created_at else None,
        "idempotency_key": packet.idempotency_key,
    }
