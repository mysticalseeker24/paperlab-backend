"""Create staged playground persistence tables.

Revision ID: 20260311_03_playground_staged_tables
Revises: 20260311_02_b0_foundation_schema
Create Date: 2026-03-11
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "20260311_03_playground_staged_tables"
down_revision = "20260311_02_b0_foundation_schema"
branch_labels = None
depends_on = None


def _uuid_type() -> sa.TypeEngine:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        return postgresql.UUID(as_uuid=False)
    return sa.String(length=36)


def _json_type() -> sa.TypeEngine:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        return postgresql.JSONB(astext_type=sa.Text())
    return sa.JSON()


def upgrade() -> None:
    uuid_t = _uuid_type()
    json_t = _json_type()

    op.create_table(
        "playground_sessions",
        sa.Column("id", uuid_t, primary_key=True),
        sa.Column("user_id", sa.String(length=255), nullable=False, server_default="default-user"),
        sa.Column("title", sa.String(length=300), nullable=False),
        sa.Column("stage", sa.String(length=80), nullable=False, server_default="sources"),
        sa.Column("meta", json_t, nullable=False, server_default=sa.text("'{}'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_playground_sessions_user_id", "playground_sessions", ["user_id"])
    op.create_index("ix_playground_sessions_created_at", "playground_sessions", ["created_at"])

    op.create_table(
        "playground_sources",
        sa.Column("id", uuid_t, primary_key=True),
        sa.Column("session_id", uuid_t, sa.ForeignKey("playground_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("external_id", sa.String(length=512), nullable=False),
        sa.Column("provider", sa.String(length=120), nullable=False),
        sa.Column("doi", sa.String(length=255), nullable=True),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("authors", json_t, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("venue", sa.String(length=255), nullable=True),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("abstract", sa.Text(), nullable=True),
        sa.Column("citations_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("relevance_score", sa.Float(), nullable=True),
        sa.Column("tags", json_t, nullable=False, server_default=sa.text("'[]'")),
        sa.Column("is_uploaded", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("open_access_url", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_playground_sources_session_id", "playground_sources", ["session_id"])
    op.create_index("ix_playground_sources_provider", "playground_sources", ["provider"])
    op.create_index("ix_playground_sources_doi", "playground_sources", ["doi"])

    op.create_table(
        "playground_chunks",
        sa.Column("id", uuid_t, primary_key=True),
        sa.Column("source_id", uuid_t, sa.ForeignKey("playground_sources.id", ondelete="CASCADE"), nullable=False),
        sa.Column("session_id", uuid_t, sa.ForeignKey("playground_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("embedding", _json_type(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_playground_chunks_source_id", "playground_chunks", ["source_id"])
    op.create_index("ix_playground_chunks_session_id", "playground_chunks", ["session_id"])

    op.create_table(
        "playground_chat_messages",
        sa.Column("id", uuid_t, primary_key=True),
        sa.Column("session_id", uuid_t, sa.ForeignKey("playground_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(length=32), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("citations", _json_type(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_playground_chat_messages_session_id", "playground_chat_messages", ["session_id"])
    op.create_index("ix_playground_chat_messages_created_at", "playground_chat_messages", ["created_at"])

    op.create_table(
        "playground_readiness_checks",
        sa.Column("id", uuid_t, primary_key=True),
        sa.Column("session_id", uuid_t, sa.ForeignKey("playground_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("overall_score", sa.Float(), nullable=False, server_default="0"),
        sa.Column("dimensions", _json_type(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("blocking_issues", _json_type(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("suggestions", _json_type(), nullable=False, server_default=sa.text("'[]'")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    op.create_index("ix_playground_readiness_checks_session_id", "playground_readiness_checks", ["session_id"])


def downgrade() -> None:
    op.drop_index("ix_playground_readiness_checks_session_id", table_name="playground_readiness_checks")
    op.drop_table("playground_readiness_checks")

    op.drop_index("ix_playground_chat_messages_created_at", table_name="playground_chat_messages")
    op.drop_index("ix_playground_chat_messages_session_id", table_name="playground_chat_messages")
    op.drop_table("playground_chat_messages")

    op.drop_index("ix_playground_chunks_session_id", table_name="playground_chunks")
    op.drop_index("ix_playground_chunks_source_id", table_name="playground_chunks")
    op.drop_table("playground_chunks")

    op.drop_index("ix_playground_sources_doi", table_name="playground_sources")
    op.drop_index("ix_playground_sources_provider", table_name="playground_sources")
    op.drop_index("ix_playground_sources_session_id", table_name="playground_sources")
    op.drop_table("playground_sources")

    op.drop_index("ix_playground_sessions_created_at", table_name="playground_sessions")
    op.drop_index("ix_playground_sessions_user_id", table_name="playground_sessions")
    op.drop_table("playground_sessions")
