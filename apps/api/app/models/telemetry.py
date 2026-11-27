"""Client telemetry: web vitals and front-end errors.

Append-only and written from the browser, so every column is bounded and the
table is never read on a request path - only by the admin summary endpoint.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class TelemetryEvent(Base):
    __tablename__ = "telemetry_events"
    __table_args__ = (
        CheckConstraint("kind IN ('vital', 'error')", name="ck_telemetry_kind"),
        CheckConstraint("value >= 0", name="ck_telemetry_value"),
        Index("ix_telemetry_kind_name_created", "kind", "name", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    # Kept nullable: an error on the login page has no authenticated user yet.
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    name: Mapped[str] = mapped_column(String(32), nullable=False)
    # Milliseconds for FCP/LCP/INP/TTFB, unitless score for CLS, 0 for errors.
    value: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    rating: Mapped[str | None] = mapped_column(String(16), nullable=True)
    path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    detail: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
