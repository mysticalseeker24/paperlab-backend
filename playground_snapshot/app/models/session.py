"""Playground sessions table."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import String, Text, DateTime, func
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class PlaygroundSession(Base):
    __tablename__ = "playground_sessions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[str] = mapped_column(String(255), nullable=False, index=True)
    project_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    title: Mapped[str] = mapped_column(Text, nullable=False, default="Untitled Session")
    idea_raw: Mapped[str | None] = mapped_column(Text, nullable=True)
    idea_refined: Mapped[str | None] = mapped_column(Text, nullable=True)
    stage: Mapped[str] = mapped_column(
        String(50), nullable=False, default="ideate", index=True
    )
    metadata_: Mapped[dict] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    # Relationships
    sources = relationship("PlaygroundSource", back_populates="session", cascade="all, delete-orphan")
    ideas = relationship("PlaygroundIdea", back_populates="session", cascade="all, delete-orphan")
    tool_runs = relationship("PlaygroundToolRun", back_populates="session", cascade="all, delete-orphan")
    messages = relationship("PlaygroundChatMessage", back_populates="session", cascade="all, delete-orphan")
    insights = relationship("PlaygroundInsight", back_populates="session", cascade="all, delete-orphan")
    readiness_checks = relationship("PlaygroundReadinessCheck", back_populates="session", cascade="all, delete-orphan")
    context_packets = relationship("ContextPacket", back_populates="session", cascade="all, delete-orphan")
