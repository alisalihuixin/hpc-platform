"""Evaluation harness for the diagnosis agent (D57).

One graph run per eval case, then the state is reduced to the numbers D57 asks
for: hit rate, average tool calls, average tokens and p95 latency.  The judge is
deliberately simple - normalised containment, else character similarity - and
the plan says the final word is human review (D63), so a fuzzy match here is a
hint, not a verdict.
"""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.diagnosis.graph.graph import AlertContext, Completer, run_diagnosis
from app.models.diagnosis import Alert, EvalCase, IncidentNode
from app.services.telemetry_service import percentile

#: Character similarity accepted as a hit; anything lower is counted as a miss.
HIT_SIMILARITY = 0.6


@dataclass(slots=True)
class CaseResult:
    script_key: str
    trap: bool
    expected_cause: str
    predicted_cause: str | None
    hit: bool
    tool_calls: int
    tokens: int
    latency_ms: int
    status: str
    error: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _normalise(text: str) -> str:
    return "".join(character for character in text.lower() if character.isalnum())


def judge(expected: str, predicted: str | None) -> bool:
    """Exact containment first, then a forgiving string similarity."""
    if not predicted:
        return False
    expected_norm = _normalise(expected)
    predicted_norm = _normalise(predicted)
    if not expected_norm or not predicted_norm:
        return False
    if expected_norm in predicted_norm or predicted_norm in expected_norm:
        return True
    return SequenceMatcher(None, expected_norm, predicted_norm).ratio() >= HIT_SIMILARITY


async def _alert_context(db: AsyncSession, alert: Alert) -> AlertContext:
    hostname = None
    if alert.node_id is not None:
        node = await db.get(IncidentNode, alert.node_id)
        hostname = node.hostname if node is not None else None
    return {
        "alert_id": alert.id,
        "script_key": alert.script_key,
        "severity": alert.severity,
        "summary": alert.summary,
        "hostname": hostname,
    }


async def run_case(db: AsyncSession, case: EvalCase, completer: Completer) -> CaseResult:
    """Run one graph and score it; a crash is a miss, never a skipped case."""
    alert = await db.scalar(select(Alert).where(Alert.script_key == case.script_key))
    if alert is None:
        return CaseResult(
            script_key=case.script_key,
            trap=bool(case.trap),
            expected_cause=case.expected_cause,
            predicted_cause=None,
            hit=False,
            tool_calls=0,
            tokens=0,
            latency_ms=0,
            status="skipped",
            error="no alert seeded for this script_key",
        )

    started = time.perf_counter()
    try:
        state = await run_diagnosis(db, await _alert_context(db, alert), llm=completer)
    except Exception as exc:  # noqa: BLE001 - a broken case must not stop the suite
        return CaseResult(
            script_key=case.script_key,
            trap=bool(case.trap),
            expected_cause=case.expected_cause,
            predicted_cause=None,
            hit=False,
            tool_calls=0,
            tokens=0,
            latency_ms=int((time.perf_counter() - started) * 1000),
            status="error",
            error=f"{type(exc).__name__}: {exc}",
        )

    report = state.get("report") or {}
    predicted = report.get("root_cause")
    return CaseResult(
        script_key=case.script_key,
        trap=bool(case.trap),
        expected_cause=case.expected_cause,
        predicted_cause=predicted,
        hit=judge(case.expected_cause, predicted),
        tool_calls=len(state.get("evidence") or []),
        tokens=int((state.get("budget") or {}).get("used", 0)),
        latency_ms=int((time.perf_counter() - started) * 1000),
        status=state.get("status", "unknown"),
        error=state.get("error"),
    )


def summarise(results: list[CaseResult]) -> dict[str, Any]:
    """Aggregate for the JSON report; skipped cases count as misses."""
    total = len(results)
    hits = sum(1 for result in results if result.hit)
    traps = [result for result in results if result.trap]
    trap_hits = sum(1 for result in traps if result.hit)
    latencies = [float(result.latency_ms) for result in results]

    return {
        "total": total,
        "hits": hits,
        "hit_rate": round(hits / total, 4) if total else 0.0,
        "trap_total": len(traps),
        "trap_hits": trap_hits,
        "trap_hit_rate": round(trap_hits / len(traps), 4) if traps else 0.0,
        "avg_tool_calls": round(sum(r.tool_calls for r in results) / total, 2) if total else 0.0,
        "avg_tokens": round(sum(r.tokens for r in results) / total, 1) if total else 0.0,
        "p95_latency_ms": round(percentile(latencies, 95), 1),
        "errors": sum(1 for result in results if result.status == "error"),
        "skipped": sum(1 for result in results if result.status == "skipped"),
    }


#: Metrics the chat vs reasoner comparison reports as a delta (D58).
DELTA_KEYS = ("hit_rate", "trap_hit_rate", "avg_tool_calls", "avg_tokens", "p95_latency_ms")


def compare_summaries(chat: dict[str, Any], reasoner: dict[str, Any]) -> dict[str, float]:
    """Reasoner minus chat; positive means the reasoner scored higher."""
    return {key: round(float(reasoner[key]) - float(chat[key]), 4) for key in DELTA_KEYS}


async def run_suite(
    db: AsyncSession, cases: list[EvalCase], completer_for: Callable[[EvalCase], Completer]
) -> list[CaseResult]:
    """One result per case, in input order (scripts print them in this order)."""
    return [await run_case(db, case, completer_for(case)) for case in cases]
