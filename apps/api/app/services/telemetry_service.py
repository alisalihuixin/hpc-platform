"""Telemetry intake and aggregation.

Percentiles are computed in Python rather than SQL: SQLite has no
``percentile_cont``, and a 24h window is small enough that the trade-off buys a
single implementation that works on both SQLite and PostgreSQL.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.telemetry import TelemetryEvent
from app.schemas.telemetry import TelemetryEventCreate, TelemetrySummary, VitalSummary


async def record(
    db: AsyncSession, payload: TelemetryEventCreate, *, user_id: int | None
) -> TelemetryEvent:
    event = TelemetryEvent(
        user_id=user_id,
        kind=payload.kind,
        name=payload.name,
        value=payload.value,
        rating=payload.rating,
        path=payload.path,
        detail=payload.detail,
    )
    db.add(event)
    await db.commit()
    await db.refresh(event)
    return event


def percentile(values: list[float], p: float) -> float:
    """Nearest-rank percentile: the smallest value covering ``p`` percent."""
    if not values:
        return 0.0
    ordered = sorted(values)
    index = math.ceil(p / 100 * len(ordered)) - 1
    return ordered[min(max(index, 0), len(ordered) - 1)]


async def summarise(db: AsyncSession, *, hours: int) -> TelemetrySummary:
    since = datetime.now(UTC) - timedelta(hours=hours)
    rows = await db.execute(
        select(TelemetryEvent.kind, TelemetryEvent.name, TelemetryEvent.value).where(
            TelemetryEvent.created_at >= since
        )
    )

    vitals: dict[str, list[float]] = {}
    errors: dict[str, int] = {}
    for kind, name, value in rows.all():
        if kind == "vital":
            vitals.setdefault(name, []).append(float(value))
        else:
            errors[name] = errors.get(name, 0) + 1

    return TelemetrySummary(
        window_hours=hours,
        vitals=[
            VitalSummary(
                name=name,
                count=len(values),
                p75=round(percentile(values, 75), 2),
                p95=round(percentile(values, 95), 2),
            )
            for name, values in sorted(vitals.items())
        ],
        errors=dict(sorted(errors.items())),
    )
