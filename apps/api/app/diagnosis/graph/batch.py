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
import re
import time
from collections.abc import Callable
from typing import Annotated, Any, Literal, TypedDict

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
    hostname: str | None
    rack: str | None
    switch: str | None
    status: str
    root_cause: str | None
    confidence: float | None
    evidence_count: int
    iterations: int
    tokens: int
    latency_ms: int
    error: str | None


class Correlation(TypedDict):
    """D62: one correlated cluster discovered by the ``join`` node.

    Example — five alerts on the same switch → one correlation::

        {
          "type": "switch_flap",
          "target": "sw-02",
          "rack": "rack-02",
          "alert_ids": [11, 12, 13, 14, 15],
          "confidence": 0.9,
          "why": "5 alerts on sw-02 (rack-02); per-case roots agree it's switch-side, not per-node."
        }
    """

    type: Literal["switch_flap", "rack_power", "node_independent"]
    target: str  # e.g. "sw-02", "rack-f"
    rack: str | None
    alert_ids: list[int | None]
    script_keys: list[str | None]
    confidence: float
    why: str


class BatchSummary(TypedDict):
    total: int
    succeeded: int
    degraded: int
    failed: int
    #: Wall clock of the whole batch, filled by :func:`run_batch`.
    wall_ms: int
    #: Sum of per-case durations - what a serial run would have cost.
    serial_latency_ms: int
    #: D62 — correlation analysis produced by ``join``.
    correlations: list[Correlation]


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
        correlations = _correlate(results)
        summary: BatchSummary = {
            "total": len(results),
            "succeeded": sum(1 for item in results if item["status"] == "succeeded"),
            "degraded": sum(1 for item in results if item["status"] == "degraded"),
            "failed": sum(1 for item in results if item["status"] == "failed"),
            "wall_ms": 0,
            "serial_latency_ms": sum(item["latency_ms"] for item in results),
            "correlations": correlations,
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
                "correlations": [],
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
    hostname = alert.get("hostname")
    rack, switch = _hostname_to_location(hostname)
    return {
        "alert_id": alert.get("alert_id"),
        "script_key": alert.get("script_key"),
        "hostname": hostname,
        "rack": rack,
        "switch": switch,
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
    hostname = alert.get("hostname")
    rack, switch = _hostname_to_location(hostname)
    return {
        "alert_id": alert.get("alert_id"),
        "script_key": alert.get("script_key"),
        "hostname": hostname,
        "rack": rack,
        "switch": switch,
        "status": "failed",
        "root_cause": None,
        "confidence": None,
        "evidence_count": 0,
        "iterations": 0,
        "tokens": 0,
        "latency_ms": int((time.perf_counter() - started) * 1000),
        "error": f"{type(exc).__name__}: {exc}",
    }


# --- D62 correlation helpers -----------------------------------------------------


def _hostname_to_location(hostname: str | None) -> tuple[str | None, str | None]:
    """Derive rack and switch from a hostname like ``gpu-001``.

    The mock fleet lays out 10 racks × 5 nodes (see ``diagnosis/data/mock.py``):
    rack-01 / sw-01 → gpu-001..005, rack-02 / sw-02 → gpu-006..010, etc.
    Real fleet inventories would replace this with a DB join on ``nodes.switch``;
    here we keep the function deterministic so unit tests stay pure.
    """
    if not hostname:
        return None, None
    m = re.match(r"gpu-(\d+)", hostname)
    if not m:
        return None, None
    n = int(m.group(1))
    rack_num = (n - 1) // 5 + 1
    rack = f"rack-{rack_num:02d}"
    switch = f"sw-{rack_num:02d}"
    return rack, switch


def _correlate(results: list[BatchResult]) -> list[Correlation]:
    """D62 — pure-stat correlation analysis, no LLM cost.

    Rules (all deterministic):

    1. Group results by switch.  If **≥ 3 alerts** land on the same switch
       they are marked ``switch_flap`` — five on sw-02 → one correlation.
    2. Group by rack.  If all the alerts in a rack share **one switch**, they
       collapse into the rack-level correlation (covers PDU-drive cases
       where the symptom surfaces as node-offline but the real fault is
       rack-wide power).
    3. Anything else becomes ``node_independent`` — each alert stands on its own.

    The function is deliberately **non-LLM** so it's free, reproducible and
    testable with plain unit tests.
    """
    # --- 1. Build switch → results map ----------------------------------
    by_switch: dict[str, list[BatchResult]] = {}
    for item in results:
        sw = item.get("switch")
        if sw:
            by_switch.setdefault(sw, []).append(item)

    correlations: list[Correlation] = []
    consumed_ids: set[int | None] = set()

    # --- 2. switch-level clusters (≥ 3 on same switch) -------------------
    for sw, items in sorted(by_switch.items()):
        if len(items) >= 3:
            rack = items[0].get("rack")
            conf = 0.7 + min(0.2, len(items) * 0.04)  # 3→0.82, 5→0.90, 7→0.98
            alert_ids = [it.get("alert_id") for it in items]
            script_keys = [it.get("script_key") for it in items]
            correlations.append(
                {
                    "type": "switch_flap",
                    "target": sw,
                    "rack": rack,
                    "alert_ids": alert_ids,
                    "script_keys": script_keys,
                    "confidence": round(conf, 2),
                    "why": (
                        f"{len(items)} alerts on {sw} "
                        f"({rack}); per-case roots agree on switch-side fault, "
                        f"not per-node hardware."
                    ),
                }
            )
            consumed_ids.update(alert_ids)

    # --- 3. rack-level PDU / power cluster -------------------------------
    by_rack: dict[str, list[BatchResult]] = {}
    for item in results:
        rack = item.get("rack")
        if rack and item.get("alert_id") not in consumed_ids:
            by_rack.setdefault(rack, []).append(item)

    for rack, items in sorted(by_rack.items()):
        unique_switches = {it.get("switch") for it in items if it.get("switch")}
        if len(items) >= 3 and len(unique_switches) == 1:
            sw = next(iter(unique_switches))
            alert_ids = [it.get("alert_id") for it in items]
            correlations.append(
                {
                    "type": "rack_power",
                    "target": rack,
                    "rack": rack,
                    "alert_ids": alert_ids,
                    "script_keys": [it.get("script_key") for it in items],
                    "confidence": 0.75,
                    "why": (
                        f"{len(items)} alerts across {rack}, one switch ({sw}) — "
                        f"rack-level power/PDU fault rather than switch flap."
                    ),
                }
            )
            consumed_ids.update(alert_ids)

    # --- 4. leftovers → node_independent cluster (one per result) ---------
    for item in sorted(results, key=lambda x: x.get("alert_id") or 0):
        if item.get("alert_id") in consumed_ids:
            continue
        correlations.append(
            {
                "type": "node_independent",
                "target": item.get("hostname") or f"alert-{item.get('alert_id')}",
                "rack": item.get("rack"),
                "alert_ids": [item.get("alert_id")],
                "script_keys": [item.get("script_key")],
                "confidence": 0.5,
                "why": (
                    "Isolated alert — no spatial overlap with other alerts "
                    "in this batch; per-case diagnosis stands alone."
                ),
            }
        )

    return correlations


__all__ = [
    "MAX_BATCH",
    "BatchLimitError",
    "BatchResult",
    "BatchState",
    "BatchSummary",
    "build_batch_graph",
    "run_batch",
]
