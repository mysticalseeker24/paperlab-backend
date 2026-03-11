"""Align playground tables with current ORM fields.

Revision ID: 20260312_05
Revises: 20260311_04
Create Date: 2026-03-12
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "20260312_05"
down_revision = "20260311_04"
branch_labels = None
depends_on = None


def _json_type() -> sa.TypeEngine:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        return postgresql.JSONB(astext_type=sa.Text())
    return sa.JSON()


def _has_column(table: str, column: str) -> bool:
    insp = inspect(op.get_bind())
    return any(col["name"] == column for col in insp.get_columns(table))


def _has_index(table: str, index_name: str) -> bool:
    insp = inspect(op.get_bind())
    return any(idx["name"] == index_name for idx in insp.get_indexes(table))


def _add_column_if_missing(table: str, column: sa.Column) -> None:
    if not _has_column(table, column.name):
        op.add_column(table, column)


def upgrade() -> None:
    json_t = _json_type()

    # playground_sessions
    _add_column_if_missing("playground_sessions", sa.Column("project_id", sa.String(length=64), nullable=True))
    _add_column_if_missing("playground_sessions", sa.Column("idea_raw", sa.Text(), nullable=True))
    _add_column_if_missing("playground_sessions", sa.Column("idea_refined", sa.Text(), nullable=True))
    _add_column_if_missing("playground_sessions", sa.Column("metadata_json", json_t, nullable=True))
    if not _has_index("playground_sessions", "ix_playground_sessions_project_id"):
        op.create_index("ix_playground_sessions_project_id", "playground_sessions", ["project_id"])
    if not _has_index("playground_sessions", "ix_playground_sessions_stage"):
        op.create_index("ix_playground_sessions_stage", "playground_sessions", ["stage"])

    # playground_sources
    _add_column_if_missing("playground_sources", sa.Column("file_path", sa.String(length=1024), nullable=True))
    _add_column_if_missing("playground_sources", sa.Column("metadata_json", json_t, nullable=True))

    # playground_chunks
    _add_column_if_missing("playground_chunks", sa.Column("section", sa.String(length=200), nullable=True))

    # playground_chat_messages
    _add_column_if_missing("playground_chat_messages", sa.Column("model", sa.String(length=100), nullable=True))
    _add_column_if_missing("playground_chat_messages", sa.Column("token_usage", json_t, nullable=True))

    # playground_readiness_checks
    _add_column_if_missing("playground_readiness_checks", sa.Column("check_key", sa.String(length=100), nullable=True))
    _add_column_if_missing("playground_readiness_checks", sa.Column("label", sa.Text(), nullable=True))
    _add_column_if_missing(
        "playground_readiness_checks",
        sa.Column("passed", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    _add_column_if_missing(
        "playground_readiness_checks",
        sa.Column("auto_evaluated", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    _add_column_if_missing("playground_readiness_checks", sa.Column("notes", sa.Text(), nullable=True))
    _add_column_if_missing(
        "playground_readiness_checks",
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
    )
    if not _has_index("playground_readiness_checks", "ix_playground_readiness_checks_check_key"):
        op.create_index("ix_playground_readiness_checks_check_key", "playground_readiness_checks", ["check_key"])


def downgrade() -> None:
    # Non-destructive downgrade by design to protect existing production data.
    pass
