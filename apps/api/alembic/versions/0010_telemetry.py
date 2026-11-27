"""telemetry - client web vitals and front-end errors

Revision ID: 0010_telemetry
Revises: 0009_diagnosis
Create Date: 2026-11-27
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010_telemetry"
down_revision: str | None = "0009_diagnosis"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "telemetry_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("kind", sa.String(length=16), nullable=False),
        sa.Column("name", sa.String(length=32), nullable=False),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("rating", sa.String(length=16), nullable=True),
        sa.Column("path", sa.String(length=255), nullable=True),
        sa.Column("detail", sa.String(length=512), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint("kind IN ('vital', 'error')", name="ck_telemetry_kind"),
        sa.CheckConstraint("value >= 0", name="ck_telemetry_value"),
    )
    op.create_index(
        "ix_telemetry_kind_name_created",
        "telemetry_events",
        ["kind", "name", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_telemetry_kind_name_created", table_name="telemetry_events")
    op.drop_table("telemetry_events")
