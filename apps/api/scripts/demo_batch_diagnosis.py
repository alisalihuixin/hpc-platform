"""Demo (D61): five alerts, serial runs vs LangGraph ``Send`` fan-out.

Run from ``apps/api`` (SQLite + scripted model, no Postgres/Redis/API key):

    .\\.venv\\Scripts\\python.exe scripts\\demo_batch_diagnosis.py
    .\\.venv\\Scripts\\python.exe scripts\\demo_batch_diagnosis.py --delay 0.2

What it proves:

* the batch graph runs every alert through the real D51-D59 investigation;
* wall clock is a fraction of the serial sum, so ``Send`` really overlaps;
* one broken alert cannot sink the rest (the summary counts it as failed).

The scripted completes replay ground-truth evidence, so the hit rate here is a
harness property, not a model score.  ``--delay`` adds latency per model call so
the concurrency win is visible on a laptop; it does not change results.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Configure the database before any ``app`` import (Settings is cached).
DEFAULT_DB = ROOT / "demo_batch.db"
if "DATABASE_URL" not in os.environ:
    DEFAULT_DB.unlink(missing_ok=True)
    os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{DEFAULT_DB.as_posix()}"
os.environ.setdefault("JWT_SECRET_KEY", "demo-only-secret-not-for-production")

from sqlalchemy import select  # noqa: E402

from app.db.base import Base  # noqa: E402
from app.db.session import async_session_factory, engine  # noqa: E402
from app.diagnosis.data.mock import seed_diagnosis_data  # noqa: E402
from app.diagnosis.data.runbooks import seed_runbooks  # noqa: E402
from app.diagnosis.data.scripts import seed_fault_scripts  # noqa: E402
from app.diagnosis.eval.scripted import ScriptedCompleter, plans_for_case  # noqa: E402
from app.diagnosis.graph.batch import run_batch  # noqa: E402
from app.diagnosis.graph.graph import run_diagnosis  # noqa: E402
from app.models.diagnosis import Alert, EvalCase, IncidentNode  # noqa: E402

#: Five one-node cases; D62 will swap in five alerts from the same switch.
KEYS = (
    "gpu_ecc_uncorrectable",
    "node_cordoned",
    "train_oom",
    "ib_link_down",
    "job_evicted_drain",
)


class SlowCompleter:
    """Fixed latency per call so serial vs parallel is measurable."""

    def __init__(self, inner, delay: float) -> None:
        self._inner = inner
        self._delay = delay

    async def complete(self, messages, **kwargs):
        await asyncio.sleep(self._delay)
        return await self._inner.complete(messages, **kwargs)


async def _contexts(db, keys) -> list[dict]:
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
    return [by_key[key] for key in keys]


async def main() -> int:
    parser = argparse.ArgumentParser(description="Batch diagnosis fan-out demo")
    parser.add_argument("--delay", type=float, default=0.05, help="latency per model call")
    args = parser.parse_args()

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with async_session_factory() as db:
        await seed_diagnosis_data(db)
        await seed_fault_scripts(db)
        await seed_runbooks(db)
        await db.commit()
        alerts = await _contexts(db, KEYS)
        cases = {case.script_key: case for case in (await db.scalars(select(EvalCase))).all()}

    if len(alerts) < len(KEYS):
        print("seed incomplete - run `make seed-diagnosis` first")
        return 1

    plans = {key: plans_for_case(case) for key, case in cases.items()}

    def completer_for(alert):
        return SlowCompleter(ScriptedCompleter(plans[alert["script_key"]]), args.delay)

    serial_started = time.perf_counter()
    for alert in alerts:
        async with async_session_factory() as db:
            await run_diagnosis(db, alert, llm=completer_for(alert))
    serial_ms = int((time.perf_counter() - serial_started) * 1000)

    state = await run_batch(async_session_factory, alerts, completer_for=completer_for)
    summary = state["summary"]

    print(f"cases           {summary['succeeded']}/{summary['total']} succeeded")
    print(f"serial          {serial_ms} ms")
    print(f"batch wall      {summary['wall_ms']} ms")
    print(f"sum of cases    {summary['serial_latency_ms']} ms")
    print(f"speed-up        {serial_ms / max(summary['wall_ms'], 1):.1f}x")
    for item in state["results"]:
        print(f"  {item['script_key']:26} {item['status']:9} {item['root_cause']}")

    await engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
