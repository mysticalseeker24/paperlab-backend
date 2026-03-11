"""
Chat endpoints — send messages and SSE streaming.
"""

from __future__ import annotations

import uuid
import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.chat import PlaygroundChatMessage
from app.models.session import PlaygroundSession
from app.schemas.chat import ChatSendRequest, ChatMessageResponse
from app.agents.chat_agent import chat_respond, chat_stream

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/chat", tags=["chat"])


@router.post("/{session_id}", response_model=ChatMessageResponse)
async def send_message(
    session_id: uuid.UUID,
    body: ChatSendRequest,
    db: AsyncSession = Depends(get_db),
):
    """Send a message and get a grounded response."""
    # Verify session
    session_q = await db.execute(
        select(PlaygroundSession).where(PlaygroundSession.id == session_id)
    )
    if session_q.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Session not found")

    response_text, citations, usage = await chat_respond(
        db, session_id, body.message,
        source_ids=body.source_ids,
    )

    # Get the last assistant message
    result = await db.execute(
        select(PlaygroundChatMessage)
        .where(
            PlaygroundChatMessage.session_id == session_id,
            PlaygroundChatMessage.role == "assistant",
        )
        .order_by(PlaygroundChatMessage.created_at.desc())
        .limit(1)
    )
    msg = result.scalar_one_or_none()
    if msg is None:
        raise HTTPException(status_code=500, detail="Failed to save assistant response")

    return msg


@router.get("/{session_id}/stream")
async def stream_chat(
    session_id: uuid.UUID,
    message: str,
    db: AsyncSession = Depends(get_db),
):
    """Stream a response via Server-Sent Events."""
    # Verify session
    session_q = await db.execute(
        select(PlaygroundSession).where(PlaygroundSession.id == session_id)
    )
    if session_q.scalar_one_or_none() is None:
        raise HTTPException(status_code=404, detail="Session not found")

    async def event_generator():
        async for event in chat_stream(db, session_id, message):
            event_type = event.get("event", "token")
            data = event.get("data", "")
            if isinstance(data, dict):
                data = json.dumps(data)
            yield f"event: {event_type}\ndata: {data}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{session_id}/history", response_model=list[ChatMessageResponse])
async def get_chat_history(
    session_id: uuid.UUID,
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
):
    """Get chat message history for a session."""
    result = await db.execute(
        select(PlaygroundChatMessage)
        .where(PlaygroundChatMessage.session_id == session_id)
        .order_by(PlaygroundChatMessage.created_at.asc())
        .limit(limit)
    )
    return result.scalars().all()
