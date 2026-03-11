"""Create staged playground tool run table.

Revision ID: 20260311_04
Revises: 20260311_03
Create Date: 2026-03-11
"""

from __future__ import annotations

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "20260311_04"
down_revision = "20260311_03"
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
    op.create_table(
        "playground_tool_runs",
        sa.Column("id", _uuid_type(), primary_key=True),
        sa.Column("session_id", _uuid_type(), sa.ForeignKey("playground_sessions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("tool_id", sa.String(length=100), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="completed"),
        sa.Column("result_payload", _json_type(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("model_used", sa.String(length=120), nullable=True),
        sa.Column("tokens_used", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("cost_usd", sa.Float(), nullable=False, server_default="0"),
        sa.Column("duration_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("CURRENT_TIMESTAMP")),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_playground_tool_runs_session_id", "playground_tool_runs", ["session_id"])
    op.create_index("ix_playground_tool_runs_tool_id", "playground_tool_runs", ["tool_id"])
    op.create_index("ix_playground_tool_runs_status", "playground_tool_runs", ["status"])


def downgrade() -> None:
    op.drop_index("ix_playground_tool_runs_status", table_name="playground_tool_runs")
    op.drop_index("ix_playground_tool_runs_tool_id", table_name="playground_tool_runs")
    op.drop_index("ix_playground_tool_runs_session_id", table_name="playground_tool_runs")
    op.drop_table("playground_tool_runs")
