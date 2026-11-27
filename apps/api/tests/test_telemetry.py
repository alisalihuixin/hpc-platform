"""Telemetry intake + the admin p75/p95 summary."""

from __future__ import annotations

from httpx import AsyncClient
from sqlalchemy import select

from app.models.telemetry import TelemetryEvent
from app.services.telemetry_service import percentile
from tests.conftest import (
    ADMIN_EMAIL,
    ADMIN_PASSWORD,
    API,
    USER_EMAIL,
    USER_PASSWORD,
    auth_headers,
)


def _vital(name: str, value: float, **overrides) -> dict:
    body = {"kind": "vital", "name": name, "value": value, "rating": "good", "path": "/jobs"}
    body.update(overrides)
    return body


async def test_records_a_vital_with_the_caller(
    client: AsyncClient, session_factory, seeded
) -> None:
    headers = await auth_headers(client, USER_EMAIL, USER_PASSWORD)
    response = await client.post(
        f"{API}/telemetry/events", json=_vital("LCP", 1234.5), headers=headers
    )

    assert response.status_code == 202, response.text
    body = response.json()
    assert body["kind"] == "vital"
    assert body["name"] == "LCP"
    assert body["value"] == 1234.5
    assert body["rating"] == "good"

    async with session_factory() as db:
        stored = await db.scalar(select(TelemetryEvent).where(TelemetryEvent.id == body["id"]))
    assert stored is not None
    assert stored.user_id is not None


async def test_summary_reports_p75_p95_and_error_counts(client: AsyncClient, seeded) -> None:
    headers = await auth_headers(client, ADMIN_EMAIL, ADMIN_PASSWORD)
    for value in (100, 200, 300, 400):
        await client.post(f"{API}/telemetry/events", json=_vital("FCP", value), headers=headers)
    await client.post(
        f"{API}/telemetry/events",
        json={"kind": "error", "name": "TypeError", "detail": "x is undefined"},
        headers=headers,
    )
    await client.post(
        f"{API}/telemetry/events",
        json={"kind": "error", "name": "TypeError", "detail": "y is undefined"},
        headers=headers,
    )

    response = await client.get(f"{API}/telemetry/summary?hours=24", headers=headers)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["window_hours"] == 24
    row = next(item for item in body["vitals"] if item["name"] == "FCP")
    assert row["count"] == 4
    assert row["p75"] == 300.0
    assert row["p95"] == 400.0
    assert body["errors"] == {"TypeError": 2}


async def test_payload_bounds_are_enforced(client: AsyncClient, seeded) -> None:
    headers = await auth_headers(client, USER_EMAIL, USER_PASSWORD)
    assert (
        await client.post(
            f"{API}/telemetry/events",
            json={"kind": "bogus", "name": "LCP"},
            headers=headers,
        )
    ).status_code == 422
    assert (
        await client.post(f"{API}/telemetry/events", json=_vital("LCP", -1), headers=headers)
    ).status_code == 422
    assert (
        await client.post(f"{API}/telemetry/events", json=_vital("", 1), headers=headers)
    ).status_code == 422


async def test_summary_is_admin_only(client: AsyncClient, seeded) -> None:
    user_headers = await auth_headers(client, USER_EMAIL, USER_PASSWORD)
    assert (await client.get(f"{API}/telemetry/summary", headers=user_headers)).status_code == 403
    assert (await client.get(f"{API}/telemetry/summary")).status_code == 401


def test_percentile_uses_the_nearest_rank() -> None:
    assert percentile([], 75) == 0.0
    assert percentile([42.0], 75) == 42.0
    assert percentile([100.0, 200.0, 300.0, 400.0], 75) == 300.0
    assert percentile([1.0, 2.0, 3.0, 4.0, 5.0], 95) == 5.0
