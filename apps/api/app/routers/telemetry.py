"""Client telemetry endpoints.

The browser reports vitals and errors here; only admins can read the summary.
Ingesting must stay cheap - it is called from a page being closed - so the
endpoint validates bounds, inserts one row and returns ``202``.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query, status

from app.deps import AdminUser, CurrentUser, SessionDep
from app.schemas.telemetry import (
    TelemetryEventCreate,
    TelemetryEventRead,
    TelemetrySummary,
)
from app.services import telemetry_service

router = APIRouter(prefix="/telemetry", tags=["telemetry"])


@router.post(
    "/events",
    response_model=TelemetryEventRead,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Record one web vital or front-end error",
)
async def record_event(
    payload: TelemetryEventCreate, db: SessionDep, user: CurrentUser
) -> TelemetryEventRead:
    event = await telemetry_service.record(db, payload, user_id=user.id)
    return TelemetryEventRead.model_validate(event)


@router.get("/summary", response_model=TelemetrySummary, summary="p75/p95 vitals + error counts")
async def get_summary(
    db: SessionDep,
    admin: AdminUser,
    hours: Annotated[int, Query(ge=1, le=720, description="Look-back window")] = 24,
) -> TelemetrySummary:
    return await telemetry_service.summarise(db, hours=hours)
