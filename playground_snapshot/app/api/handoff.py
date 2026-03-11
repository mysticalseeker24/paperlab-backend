"""
Handoff endpoints — context packet creation and retrieval.
"""

from __future__ import annotations

import uuid
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.context_packet import ContextPacket
from app.schemas.readiness import HandoffRequest, HandoffResponse
from app.agents.context_builder import build_context_packet

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/handoff", tags=["handoff"])


@router.post("/{session_id}")
async def create_handoff(
    session_id: uuid.UUID,
    body: HandoffRequest,
    db: AsyncSession = Depends(get_db),
):
    """Build a context packet for handoff to another module."""
    try:
        result = await build_context_packet(
            db=db,
            session_id=session_id,
            target=body.target,
            idempotency_key=body.idempotency_key,
        )
        return result
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.get("/{session_id}")
async def list_packets(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """List all context packets for a session."""
    result = await db.execute(
        select(ContextPacket)
        .where(ContextPacket.session_id == session_id)
        .order_by(ContextPacket.version.desc())
    )
    packets = result.scalars().all()
    return [
        {
            "context_packet_id": str(p.id),
            "session_id": str(p.session_id),
            "target": p.target,
            "version": p.version,
            "readiness_score": p.readiness_score,
            "created_at": p.created_at.isoformat() if p.created_at else None,
        }
        for p in packets
    ]


@router.get("/{session_id}/{packet_id}")
async def get_packet(
    session_id: uuid.UUID,
    packet_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    """Get a specific context packet with full payload."""
    result = await db.execute(
        select(ContextPacket).where(
            ContextPacket.id == packet_id,
            ContextPacket.session_id == session_id,
        )
    )
    packet = result.scalar_one_or_none()
    if not packet:
        raise HTTPException(status_code=404, detail="Context packet not found")
    return {
        "context_packet_id": str(packet.id),
        "session_id": str(packet.session_id),
        "target": packet.target,
        "version": packet.version,
        "readiness_score": packet.readiness_score,
        "payload": packet.payload,
        "models_used": packet.models_used,
        "token_cost_usd": packet.token_cost_usd,
        "idempotency_key": packet.idempotency_key,
        "created_at": packet.created_at.isoformat() if packet.created_at else None,
    }
