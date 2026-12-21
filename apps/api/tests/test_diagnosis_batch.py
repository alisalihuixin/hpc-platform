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
from app.diagnosis.graph.batch import (
    _correlate,
    _hostname_to_location,
)
from app.diagnosis.graph.graph import AlertContext
from app.models.diagnosis import Alert, EvalCase, IncidentNode
from app.schemas.diagnosis import DiagnosisCreate, DiagnosisReviewCreate
from app.services import diagnosis_service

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
        "correlations": [],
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


# ---------------------------------------------------------------------------
# D62 Correlation analysis (pure-stat, no LLM cost)
# ---------------------------------------------------------------------------


def test_hostname_to_location_gpu_001_is_rack_01_sw_01() -> None:
    assert _hostname_to_location("gpu-001") == ("rack-01", "sw-01")
    assert _hostname_to_location("gpu-005") == ("rack-01", "sw-01")
    assert _hostname_to_location("gpu-006") == ("rack-02", "sw-02")
    assert _hostname_to_location("gpu-050") == ("rack-10", "sw-10")


def test_hostname_to_location_unknown() -> None:
    assert _hostname_to_location(None) == (None, None)
    assert _hostname_to_location("switch-foo") == (None, None)


def _fake_result(alert_id, hostname, script_key="x"):
    return {
        "alert_id": alert_id,
        "script_key": script_key,
        "hostname": hostname,
        "rack": None,  # populated by _correlate or join
        "switch": None,
        "status": "succeeded",
        "root_cause": "any",
        "confidence": 0.9,
        "evidence_count": 2,
        "iterations": 3,
        "tokens": 100,
        "latency_ms": 1000,
        "error": None,
    }


def test_correlate_five_alerts_on_sw_02_become_switch_flap() -> None:
    """D62 demo: five sw-02 alerts → one switch_flap correlation."""
    hostnames = [f"gpu-{n:03d}" for n in range(6, 11)]  # rack-02 / sw-02
    results: list = []
    for i, hn in enumerate(hostnames, start=1):
        r = _fake_result(i, hn, f"sw02_case_{i}")
        r["rack"], r["switch"] = _hostname_to_location(hn)
        results.append(r)

    corrs = _correlate(results)

    # All 5 should collapse into one switch_flap; no node_independent remainder.
    flap = [c for c in corrs if c["type"] == "switch_flap"]
    assert len(flap) == 1
    flap = flap[0]
    assert flap["target"] == "sw-02"
    assert flap["rack"] == "rack-02"
    assert len(flap["alert_ids"]) == 5
    assert flap["confidence"] >= 0.85
    assert "switch" in flap["why"].lower()

    indep = [c for c in corrs if c["type"] == "node_independent"]
    assert indep == []


def test_correlate_two_same_switch_is_not_enough() -> None:
    """≥ 3 on one switch is the threshold; 2 → both stay node_independent."""
    hostnames = ["gpu-001", "gpu-002"]  # both sw-01
    results: list = []
    for i, hn in enumerate(hostnames, start=1):
        r = _fake_result(i, hn)
        r["rack"], r["switch"] = _hostname_to_location(hn)
        results.append(r)

    corrs = _correlate(results)

    assert [c["type"] for c in corrs] == ["node_independent", "node_independent"]


def test_correlate_mixed_clusters_and_leftovers() -> None:
    """3 on sw-01 + 2 on sw-02 + 1 isolated (sw-03) → two switch_flap + one indep."""
    results: list = []
    # sw-01 has 3
    for i, hn in enumerate(["gpu-001", "gpu-002", "gpu-003"], start=1):
        r = _fake_result(i, hn)
        r["rack"], r["switch"] = _hostname_to_location(hn)
        results.append(r)
    # sw-02 has 2 (too small for a flap by itself, stay independent)
    for i, hn in enumerate(["gpu-006", "gpu-007"], start=4):
        r = _fake_result(i, hn)
        r["rack"], r["switch"] = _hostname_to_location(hn)
        results.append(r)
    # sw-03 has 1 → isolated
    r = _fake_result(6, "gpu-011")
    r["rack"], r["switch"] = _hostname_to_location("gpu-011")
    results.append(r)

    corrs = _correlate(results)
    flaps = [c for c in corrs if c["type"] == "switch_flap"]
    assert len(flaps) == 1
    assert flaps[0]["target"] == "sw-01"
    indep = [c for c in corrs if c["type"] == "node_independent"]
    assert len(indep) == 3  # 2 on sw-02 + 1 on sw-03


def test_correlate_empty_results() -> None:
    assert _correlate([]) == []


async def test_batch_correlations_appear_in_summary(batch_factory) -> None:
    """End-to-end: batch.run() → summary.correlations populated."""
    alerts = await _alerts(batch_factory, KEYS[:2])
    completer_for = await _scripted_for(batch_factory)

    state = await run_batch(batch_factory, alerts, completer_for=completer_for)

    corrs = state["summary"].get("correlations", [])
    assert corrs, "join node did not populate correlations"
    # With only 2 alerts they fall below the switch-cluster threshold
    # and become node_independent.
    assert all(c["type"] == "node_independent" for c in corrs)
    assert len(corrs) == 2


# ---------------------------------------------------------------------------
# D63 Review upsert (service layer)
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def run_factory(tmp_path):
    """File DB with mock fleet + one finished diagnosis run."""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'review.db'}")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    async with factory() as db:
        await seed_diagnosis_data(db)
        await seed_fault_scripts(db)
        await db.commit()
    yield factory
    await engine.dispose()


async def _make_run(db: AsyncSession) -> int:
    """Open one diagnosis run and return its id."""
    alert = (await db.execute(select(Alert).limit(1))).scalar_one()
    run = await diagnosis_service.start_diagnosis(db, DiagnosisCreate(alert_id=alert.id))
    # Mark it terminal so it looks like a real run an operator would review.
    run.status = "succeeded"
    run.root_cause = "switch flap on sw-02"
    run.confidence = 0.9
    await db.commit()
    return run.id


async def test_upsert_review_correct_stores_no_corrected_cause(run_factory) -> None:
    async with run_factory() as db:
        run_id = await _make_run(db)
        review = await diagnosis_service.upsert_review(
            db, run_id, DiagnosisReviewCreate(verdict="correct"), reviewer_id=1
        )
        assert review.verdict == "correct"
        assert review.corrected_cause is None
        assert review.run_id == run_id


async def test_upsert_review_wrong_requires_corrected_cause(run_factory) -> None:
    async with run_factory() as db:
        run_id = await _make_run(db)
        with pytest.raises(ValueError, match="corrected_cause is required"):
            await diagnosis_service.upsert_review(
                db, run_id, DiagnosisReviewCreate(verdict="wrong")
            )
        with pytest.raises(ValueError, match="corrected_cause is required"):
            await diagnosis_service.upsert_review(
                db, run_id, DiagnosisReviewCreate(verdict="wrong", corrected_cause="  ")
            )


async def test_upsert_review_second_call_overwrites(run_factory) -> None:
    async with run_factory() as db:
        run_id = await _make_run(db)
        first = await diagnosis_service.upsert_review(
            db, run_id, DiagnosisReviewCreate(verdict="correct")
        )
        second = await diagnosis_service.upsert_review(
            db,
            run_id,
            DiagnosisReviewCreate(verdict="wrong", corrected_cause="ib link flapping"),
        )
        # Same row updated, not a duplicate insert.
        assert second.id == first.id
        assert second.verdict == "wrong"
        assert second.corrected_cause == "ib link flapping"
        assert await diagnosis_service.get_review(db, run_id) == second


async def test_get_review_returns_none_when_absent(run_factory) -> None:
    async with run_factory() as db:
        run_id = await _make_run(db)
        assert await diagnosis_service.get_review(db, run_id) is None
