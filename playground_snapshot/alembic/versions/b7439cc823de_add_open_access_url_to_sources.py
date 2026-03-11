"""add open_access_url to sources

Revision ID: b7439cc823de
Revises: a6328aa722bc
Create Date: 2026-03-08 01:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = 'b7439cc823de'
down_revision: Union[str, Sequence[str], None] = 'a6328aa722bc'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add open_access_url column to playground_sources."""
    op.add_column(
        'playground_sources',
        sa.Column('open_access_url', sa.String(length=2048), nullable=True),
    )


def downgrade() -> None:
    """Remove open_access_url column from playground_sources."""
    op.drop_column('playground_sources', 'open_access_url')
