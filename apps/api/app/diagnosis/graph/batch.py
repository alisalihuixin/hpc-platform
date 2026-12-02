"""Batch supervision (D61): fan many alerts out with LangGraph ``Send``.

The single-case graph answers "why did this alert fire"; an incident often
arrives as a group of alerts and an operator wants them worked in parallel.  A
parent graph expresses that as map-reduce: ``supervisor`` emits one ``Send`` per
alert, each ``diagnose`` task runs the D51-D59 graph, and ``join`` reduces the
per-case verdicts into one summary (D62 will hang correlation analysis here).

Two design points worth keeping:

* Each child opens **its own** ``AsyncSession``.  An ``AsyncSession`` is not safe
  to share across concurrent tasks, and the tools do DB reads, so a shared
  session would deadlock or raise under real parallelism.
* Results are sorted by ``alert_id`` before returning.  ``Send`` returns updates
  in completion order, which would make the output non-deterministic and useless
  to compare across runs.

``MAX_BATCH`` is a hard product limit: a batch is one operator action, not a
cluster-wide sweep.  Larger sweeps belong to the worker/queue, not this graph.
"""

from __future__ import annotations

import asyncio
import operator
import time
from collections.abc import Callable
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.llm import get_llm_client
from app.diagnosis.graph.graph import AlertContext, Completer, run_diagnosis

#: One batch is a single operator action; bigger sweeps belong to the worker.
MAX_BATCH = 10

#: Super-step ceiling for the parent graph: one per fan-out branch plus the
#: supervisor/join hops.  Children carry their own ``GRAPH_RECURSION_LIMIT``.
_BATCH_RECURSION_LIMIT = MAX_BATCH + 10


class BatchLimitError(ValueError):
    """The caller asked for more alerts than one batch may contain."""


class BatchResult(TypedDict):
    alert_id: int | None
    script_key: str | None
    status: str
    root_cause: str | None
    confidence: float | None
    evidence_count: int
    iterations: int
    tokens: int
    latency_ms: int
    error: str | None


class BatchSummary(TypedDict):
    total: int
    succeeded: int
    degraded: int
    failed: int
    #: Wall clock of the whole batch, filled by :func:`run_batch`.
    wall_ms: int
    #: Sum of per-case durations - what a serial run would have cost.
    serial_latency_ms: int


class BatchState(TypedDict, total=False):
    alerts: list[AlertContext]
    #: Reducer: parallel children each append one entry.
    results: Annotated[list[BatchResult], operator.add]
    summary: BatchSummary


CompleterFor = Callable[[AlertContext], Completer]


def _fan_out(state: BatchState) -> list[Send]:
    """Supervisor: one investigation per alert, no shared mutable state."""
    alerts = list(state.get("alerts") or [])
    if len(alerts) > MAX_BATCH:
        raise BatchLimitError(f"batch limit is {MAX_BATCH} alerts, got {len(alerts)}")
    return [Send("diagnose", {"alert": alert}) for alert in alerts]


def build_batch_graph(
    *,
    session_factory: async_sessionmaker[AsyncSession],
    completer_for: CompleterFor | None = None,
) -> Any:
    """Compile the fan-out graph; each child owns a session and a completer."""
    resolve = completer_for or (lambda _alert: get_llm_client())

    async def diagnose(payload: dict[str, Any]) -> dict[str, Any]:
        alert: AlertContext = payload["alert"]
        started = time.perf_counter()
        try:
            async with session_factory() as db:
                state = await run_diagnosis(db, alert, llm=resolve(alert))
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - one broken case must not sink the batch
            return {"results": [_failed_result(alert, started, exc)]}
        return {"results": [_result_from_state(alert, state, started)]}

    def join(state: BatchState) -> dict[str, Any]:
        # Only the summary is written here: ``results`` carries an append
        # reducer, so echoing it would duplicate every entry.
        results = list(state.get("results") or [])
        summary: BatchSummary = {
            "total": len(results),
            "succeeded": sum(1 for item in results if item["status"] == "succeeded"),
            "degraded": sum(1 for item in results if item["status"] == "degraded"),
            "failed": sum(1 for item in results if item["status"] == "failed"),
            "wall_ms": 0,
            "serial_latency_ms": sum(item["latency_ms"] for item in results),
        }
        return {"summary": summary}

    graph = StateGraph(BatchState)
    graph.add_node("diagnose", diagnose)
    graph.add_node("join", join)
    graph.add_conditional_edges(START, _fan_out, ["diagnose"])
    graph.add_edge("diagnose", "join")
    graph.add_edge("join", END)
    return graph.compile()


async def run_batch(
    session_factory: async_sessionmaker[AsyncSession],
    alerts: list[AlertContext],
    *,
    completer_for: CompleterFor | None = None,
) -> BatchState:
    """Run every alert concurrently and return results plus the summary."""
    if len(alerts) > MAX_BATCH:
        raise BatchLimitError(f"batch limit is {MAX_BATCH} alerts, got {len(alerts)}")
    if not alerts:
        return {
            "alerts": [],
            "results": [],
            "summary": {
                "total": 0,
                "succeeded": 0,
                "degraded": 0,
                "failed": 0,
                "wall_ms": 0,
                "serial_latency_ms": 0,
            },
        }

    graph = build_batch_graph(session_factory=session_factory, completer_for=completer_for)
    started = time.perf_counter()
    state = await graph.ainvoke(
        {"alerts": list(alerts)},
        config={"recursion_limit": _BATCH_RECURSION_LIMIT},
    )
    # Completion order is non-deterministic; sorted output is comparable.
    state["results"] = sorted(state.get("results") or [], key=lambda item: item["alert_id"] or 0)
    state["summary"]["wall_ms"] = int((time.perf_counter() - started) * 1000)
    return state


def _result_from_state(alert: AlertContext, state: dict[str, Any], started: float) -> BatchResult:
    report = state.get("report") or {}
    return {
        "alert_id": alert.get("alert_id"),
        "script_key": alert.get("script_key"),
        "status": state.get("status", "unknown"),
        "root_cause": report.get("root_cause"),
        "confidence": report.get("confidence"),
        "evidence_count": len(state.get("evidence") or []),
        "iterations": int(state.get("iterations", 0)),
        "tokens": int((state.get("budget") or {}).get("used", 0)),
        "latency_ms": int((time.perf_counter() - started) * 1000),
        "error": state.get("error"),
    }


def _failed_result(alert: AlertContext, started: float, exc: Exception) -> BatchResult:
    return {
        "alert_id": alert.get("alert_id"),
        "script_key": alert.get("script_key"),
        "status": "failed",
        "root_cause": None,
        "confidence": None,
        "evidence_count": 0,
        "iterations": 0,
        "tokens": 0,
        "latency_ms": int((time.perf_counter() - started) * 1000),
        "error": f"{type(exc).__name__}: {exc}",
    }


__all__ = [
    "MAX_BATCH",
    "BatchLimitError",
    "BatchResult",
    "BatchState",
    "BatchSummary",
    "build_batch_graph",
    "run_batch",
]
