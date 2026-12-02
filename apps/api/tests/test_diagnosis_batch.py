"""D61: ``Send`` fans alerts out in parallel, ``join`` returns a stable summary.

The batch graph shares one DB *factory*, never a session: every child opens its
own connection, which is what makes real concurrency possible.  Tests therefore
use a file-backed SQLite database (StaticPool's single connection would serialise
or deadlock) and seed the same mock fleet the single-case graph uses.
"""

from __future__ import annotations

import asyncio
from collections.abc import Sequence
from typing import Any

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.llm import LLMResponse, Message
from app.db.base import Base
from app.diagnosis.data.mock import seed_diagnosis_data
from app.diagnosis.data.runbooks import seed_runbooks
from app.diagnosis.data.scripts import seed_fault_scripts
from app.diagnosis.eval.scripted import ScriptedCompleter, plans_for_case
from app.diagnosis.graph import MAX_BATCH, BatchLimitError, run_batch
from app.diagnosis.graph.graph import AlertContext
from app.models.diagnosis import Alert, EvalCase, IncidentNode

KEYS = ["gpu_ecc_uncorrectable", "node_cordoned", "train_oom", "ib_link_down", "job_evicted_drain"]


class SlowCompleter:
    """Wraps a completer with a fixed latency to make concurrency observable."""

    def __init__(self, inner: Any, delay: float) -> None:
        self._inner = inner
        self._delay = delay

    async def complete(
        self,
        messages: Sequence[Message],
        *,
        model: Any = None,
        json_mode: bool = False,
        temperature: float = 0.0,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        await asyncio.sleep(self._delay)
        return await self._inner.complete(
            messages,
            model=model,
            json_mode=json_mode,
            temperature=temperature,
            max_tokens=max_tokens,
        )


class ExplodingCompleter:
    async def complete(self, *_: Any, **__: Any) -> LLMResponse:
        raise RuntimeError("boom")


@pytest_asyncio.fixture
async def batch_factory(tmp_path):
    # A file DB gives each child its own connection; an in-memory StaticPool
    # would funnel every parallel child through one connection.
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'batch.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as db:
        await seed_diagnosis_data(db)
        await seed_fault_scripts(db)
        await seed_runbooks(db)
        await db.commit()
    yield factory
    await engine.dispose()


async def _alerts(factory, keys: Sequence[str]) -> list[AlertContext]:
    async with factory() as db:
        rows = (
            await db.execute(
                select(Alert, IncidentNode.hostname)
                .outerjoin(IncidentNode, Alert.node_id == IncidentNode.id)
                .where(Alert.script_key.in_(keys))
            )
        ).all()
    by_key = {
        alert.script_key: {
            "alert_id": alert.id,
            "script_key": alert.script_key,
            "severity": alert.severity,
            "summary": alert.summary,
            "hostname": hostname,
        }
        for alert, hostname in rows
    }
    # Keep the caller's order; the batch output is sorted by alert_id instead.
    return [by_key[key] for key in keys]


async def _scripted_for(factory):
    async with factory() as db:
        cases = {case.script_key: case for case in (await db.scalars(select(EvalCase))).all()}
    plans = {key: plans_for_case(case) for key, case in cases.items()}
    return lambda alert: ScriptedCompleter(plans[alert["script_key"]])


async def test_batch_runs_each_alert_and_joins_by_alert_id(batch_factory) -> None:
    alerts = await _alerts(batch_factory, KEYS[:3])
    completer_for = await _scripted_for(batch_factory)

    state = await run_batch(batch_factory, alerts, completer_for=completer_for)

    summary = state["summary"]
    assert summary["total"] == 3
    assert summary["succeeded"] == 3
    assert summary["degraded"] == 0
    assert summary["failed"] == 0
    # Send appends in completion order; the returned list must be stable.
    assert [item["alert_id"] for item in state["results"]] == sorted(
        alert["alert_id"] for alert in alerts
    )
    assert all(item["root_cause"] for item in state["results"])
    assert all(item["evidence_count"] >= 1 for item in state["results"])
    assert {item["script_key"] for item in state["results"]} == set(KEYS[:3])


async def test_batch_returns_an_empty_summary_for_no_alerts(batch_factory) -> None:
    state = await run_batch(batch_factory, [], completer_for=await _scripted_for(batch_factory))

    assert state["results"] == []
    assert state["summary"] == {
        "total": 0,
        "succeeded": 0,
        "degraded": 0,
        "failed": 0,
        "wall_ms": 0,
        "serial_latency_ms": 0,
    }


async def test_more_than_ten_alerts_is_rejected_before_any_work(batch_factory) -> None:
    alerts = [{"alert_id": index, "script_key": "k", "summary": "s"} for index in range(11)]

    with pytest.raises(BatchLimitError, match=str(MAX_BATCH)):
        await run_batch(batch_factory, alerts)  # type: ignore[arg-type]


async def test_fan_out_is_parallel_not_serial(batch_factory) -> None:
    alerts = await _alerts(batch_factory, KEYS)
    scripted = await _scripted_for(batch_factory)
    # Each case makes ~5 model calls; 50ms each means ~250ms serial per case.
    slow = lambda alert: SlowCompleter(scripted(alert), 0.05)  # noqa: E731

    state = await run_batch(batch_factory, alerts, completer_for=slow)

    summary = state["summary"]
    assert summary["total"] == 5
    assert summary["succeeded"] == 5
    # Serial execution would cost the sum of every case; real fan-out does not.
    assert summary["wall_ms"] < summary["serial_latency_ms"] * 0.7


async def test_one_broken_case_does_not_sink_the_batch(batch_factory) -> None:
    alerts = await _alerts(batch_factory, KEYS[:3])
    scripted = await _scripted_for(batch_factory)
    completer_for = lambda alert: (  # noqa: E731
        ExplodingCompleter() if alert["script_key"] == "train_oom" else scripted(alert)
    )

    state = await run_batch(batch_factory, alerts, completer_for=completer_for)

    summary = state["summary"]
    assert summary["total"] == 3
    assert summary["succeeded"] == 2
    assert summary["failed"] == 1
    broken = next(item for item in state["results"] if item["script_key"] == "train_oom")
    assert broken["status"] == "failed"
    assert "RuntimeError: boom" in (broken["error"] or "")
    assert broken["root_cause"] is None
