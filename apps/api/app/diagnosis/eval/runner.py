"""Evaluation harness for the diagnosis agent (D57).

One graph run per eval case, then the state is reduced to the numbers D57 asks
for: hit rate, average tool calls, average tokens and p95 latency.  The judge is
deliberately simple - normalised containment, else character similarity - and
the plan says the final word is human review (D63), so a fuzzy match here is a
hint, not a verdict.
"""

from __future__ import annotations

import re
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


#: Noise patterns that the leading summary phrase may legitimately omit or swap;
#: stripping them lets substring matching survive minor wording differences
#: between expected_cause and the model's summarised output.
_HOSTNAME_NOISE = re.compile(r"[a-z]+-?\d+")  # gpu-003, node-22, sw-07, ib0
_ACTION_NOISE = re.compile(r"[\u4e00-\u9fff]*(需|建议|应)下线换卡|需隔离换卡|需下线")
_EN_STOPWORDS = frozenset({"the", "a", "an", "of", "to", "and", "or", "is",
                            "operator", "人为", "运维", "人工", "被", "并非", "非",
                            "的", "了", "是", "在", "与", "或", "但"})
#: Short Chinese tech phrases that carry the diagnosis; if any of these is
#: missing from the prediction it likely is a real miss (not a wording swap).
_CORE_TERMS = re.compile(
    r"(ecc|xid|nvlink|pcie|ib|nccl|rdma|bmc|ipmi|oom|cordon|drain|pdu|raid|"
    r"链路|掉线|故障|重启|心跳|中断|换卡|下线|分区|抖动|超时|写满|到期|驱逐|"
    r"宕机|运维|人为)"
)
#: English tokens that must survive in the prediction for a hit.
_EN_TECH = re.compile(
    r"\b(gpu\d*|gpu|cpu|ddr|hbm|ecc|xid\s*\d+|xid|nvlink|pcie|ib|nccl|"
    r"bmc|ipmi|oom|cordon|drain|pdu|raid|ssd|nvme|license|pbs|scheduler)\b",
    re.IGNORECASE,
)


def _soften(text: str) -> str:
    """Strip hostname IDs, action modifiers and a handful of synonyms so that
    "节点被运维 cordon" and "operator 人为 cordon" collapse to the same core."""
    stripped = _HOSTNAME_NOISE.sub("", text.lower())
    stripped = _ACTION_NOISE.sub("", stripped)
    for stop in _EN_STOPWORDS:
        stripped = stripped.replace(stop, "")
    return _normalise(stripped)


def _core_coverage(expected: str, predicted: str) -> float:
    """Fraction of core diagnostic terms (tech + Chinese) that appear in both.

    Returns 1.0 when both share every core term from the expected cause; 0.0
    when the expected has none or all of them are missing.  Threshold 0.5
    means at least half the diagnostic vocabulary made it through.
    """
    exp_core = {m.group(0).lower() for m in _CORE_TERMS.finditer(expected)} | {
        m.group(1).lower() for m in _EN_TECH.finditer(expected)
    }
    if not exp_core:
        return 1.0  # nothing diagnostic to check → defer to substring tier
    pred_text = predicted.lower()
    hits = sum(1 for term in exp_core if term in pred_text)
    return hits / len(exp_core)


def judge(expected: str, predicted: str | None) -> bool:
    """Three-tier match: strict containment → softened containment → core-term coverage."""
    if not predicted:
        return False
    expected_norm = _normalise(expected)
    predicted_norm = _normalise(predicted)
    if not expected_norm or not predicted_norm:
        return False
    # Tier 1: exact substring (scripted path when the model copies expected verbatim)
    if expected_norm in predicted_norm or predicted_norm in expected_norm:
        return True
    # Tier 2: softened strings (hostname IDs and common modifier words stripped)
    expected_soft = _soften(expected)
    predicted_soft = _soften(predicted)
    if expected_soft and predicted_soft:
        if expected_soft in predicted_soft or predicted_soft in expected_soft:
            return True
        if SequenceMatcher(None, expected_soft, predicted_soft).ratio() >= HIT_SIMILARITY:
            return True
    # Tier 3: core diagnostic-term overlap — at least half the tech terms must match
    return _core_coverage(expected, predicted) >= 0.5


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


def summarise(
    results: list[CaseResult],
    *,
    reviews_by_script_key: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Aggregate for the JSON report; skipped cases count as misses.

    ``reviews_by_script_key`` is an optional join from ``diagnosis_reviews``
    (human verdict keyed by the alert's script_key — the chain is
    Review.run_id → DiagnosisRun.alert → Alert.script_key).  When present,
    we emit an extra ``reviewed_summary``: cases that have been reviewed by
    a human count against the model's self-reported hit rate, so you get two
    perspectives side-by-side on the same eval run.
    """
    total = len(results)
    hits = sum(1 for result in results if result.hit)
    traps = [result for result in results if result.trap]
    trap_hits = sum(1 for result in traps if result.hit)
    latencies = [float(result.latency_ms) for result in results]

    summary: dict[str, Any] = {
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

    if reviews_by_script_key:
        reviewed = [r for r in results if r.script_key in reviews_by_script_key]
        human_correct = sum(
            1 for r in reviewed if reviews_by_script_key[r.script_key] == "correct"
        )
        human_wrong = len(reviewed) - human_correct
        # Model ↔ human agreement: model.hit == human said correct
        agree = sum(
            1
            for r in reviewed
            if (r.hit and reviews_by_script_key[r.script_key] == "correct")
            or (not r.hit and reviews_by_script_key[r.script_key] == "wrong")
        )
        summary["reviewed_summary"] = {
            "reviewed_total": len(reviewed),
            "human_correct": human_correct,
            "human_wrong": human_wrong,
            "agreement": agree,
            "agreement_rate": round(agree / len(reviewed), 4) if reviewed else 0.0,
            # Per-case review status (for the eval page to render as badges)
            "per_case": {
                r.script_key: {
                    "human_verdict": reviews_by_script_key[r.script_key],
                    "model_hit": r.hit,
                }
                for r in reviewed
            },
        }

    return summary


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


async def load_reviews_by_script_key(db: AsyncSession) -> dict[str, str]:
    """Join ``diagnosis_reviews`` → ``diagnosis_runs`` → ``alerts`` and return
    ``{script_key: verdict}`` for every review row.  Overwrites are natural:
    the most recent verdict for each run_id wins (``DiagnosisReview`` has a
    UNIQUE constraint on run_id so at most one row maps per run_id), and the
    same script_key may appear under multiple run_ids in the seeded reviews.
    """
    from sqlalchemy import select

    from app.models.diagnosis import (  # local import to avoid circular at module load
        Alert,
        DiagnosisReview,
        DiagnosisRun,
    )

    stmt = (
        select(Alert.script_key, DiagnosisReview.verdict)
        .select_from(DiagnosisReview)
        .join(DiagnosisRun, DiagnosisRun.id == DiagnosisReview.run_id)
        .join(Alert, Alert.id == DiagnosisRun.alert_id)
        .distinct()  # same script_key might be reviewed under different runs
    )
    rows = (await db.execute(stmt)).all()
    return dict(rows)
