"""Client telemetry payloads (web vitals + front-end errors)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class TelemetryEventCreate(BaseModel):
    kind: Literal["vital", "error"]
    #: FCP / LCP / CLS / INP / TTFB for vitals; an error type for errors.
    name: str = Field(min_length=1, max_length=32, examples=["LCP"])
    #: Milliseconds or unitless CLS score; errors report 0.
    value: float = Field(default=0.0, ge=0)
    rating: str | None = Field(default=None, max_length=16, examples=["good"])
    path: str | None = Field(default=None, max_length=255, examples=["/jobs"])
    detail: str | None = Field(default=None, max_length=512)


class TelemetryEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    name: str
    value: float
    rating: str | None
    path: str | None
    created_at: datetime


class VitalSummary(BaseModel):
    name: str
    count: int
    p75: float
    p95: float


class TelemetrySummary(BaseModel):
    window_hours: int
    vitals: list[VitalSummary]
    #: Error name -> occurrences in the window.
    errors: dict[str, int]
