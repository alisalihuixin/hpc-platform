"""assistant latency - 首字延迟与总耗时

Revision ID: 0012_assistant_latency
Revises: 0011_assistant
Create Date: 2026-12-10
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012_assistant_latency"
down_revision: str | None = "0011_assistant"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Nullable: rows written before D21 have no timing and must not be faked.
    op.add_column("assistant_messages", sa.Column("first_frame_ms", sa.Integer(), nullable=True))
    op.add_column("assistant_messages", sa.Column("duration_ms", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("assistant_messages", "duration_ms")
    op.drop_column("assistant_messages", "first_frame_ms")
