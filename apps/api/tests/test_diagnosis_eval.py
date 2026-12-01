"""D57: the eval harness scores every seeded case and aggregates correctly."""

from __future__ import annotations

from sqlalchemy import select

from app.diagnosis.eval.runner import CaseResult, judge, run_case, summarise
from app.diagnosis.eval.scripted import ScriptedCompleter, plans_for_case
from app.models.diagnosis import EvalCase
from tests.test_diagnosis_stream import _seeded


def result(latency: int, *, hit: bool, status: str = "succeeded") -> CaseResult:
    return CaseResult(
        script_key="k",
        trap=False,
        expected_cause="e",
        predicted_cause="p" if hit else None,
        hit=hit,
        tool_calls=2,
        tokens=100,
        latency_ms=latency,
        status=status,
    )


def test_judge_accepts_exact_and_contained_causes() -> None:
    expected = "GPU2 显存 ECC 不可纠正错误，需下线换卡"
    assert judge(expected, expected)
    assert judge(expected, "根因：GPU2 显存 ECC 不可纠正错误，需下线换卡（置信度 0.86）")
    assert judge("GPU2 ECC 错误", "GPU2 ECC 错误导致作业中断")


def test_judge_rejects_wrong_or_missing_causes() -> None:
    assert judge("GPU2 显存 ECC 不可纠正错误", None) is False
    assert judge("GPU2 显存 ECC 不可纠正错误", "") is False
    assert judge("GPU2 显存 ECC 不可纠正错误", "NCCL 超时导致训练挂起") is False


def test_summarise_aggregates_hit_rate_and_p95() -> None:
    summary = summarise(
        [result(10, hit=True), result(20, hit=False), result(30, hit=True, status="error")]
    )
    assert summary["total"] == 3
    assert summary["hits"] == 2
    assert summary["hit_rate"] == 0.6667
    assert summary["p95_latency_ms"] == 30.0
    assert summary["avg_tool_calls"] == 2
    assert summary["avg_tokens"] == 100
    assert summary["errors"] == 1


async def test_scripted_mode_scores_all_twenty_cases(session_factory) -> None:
    await _seeded(session_factory)

    async with session_factory() as db:
        cases = list(await db.scalars(select(EvalCase).order_by(EvalCase.id)))
        assert len(cases) == 20
        results = [
            await run_case(db, case, ScriptedCompleter(plans_for_case(case))) for case in cases
        ]

    summary = summarise(results)
    assert summary["total"] == 20
    assert summary["hits"] == 20
    assert summary["hit_rate"] == 1.0
    # Five traps must be covered too, otherwise trap accuracy is meaningless.
    assert summary["trap_total"] == 5
    assert summary["trap_hit_rate"] == 1.0
    assert summary["errors"] == 0
    assert summary["skipped"] == 0
    assert all(item.status == "succeeded" for item in results)
    assert all(item.tool_calls >= 1 for item in results)


async def test_missing_alert_is_skipped_not_crashing(session_factory) -> None:
    await _seeded(session_factory)
    case = EvalCase(
        script_key="no_such_script",
        expected_cause="whatever",
        trap=False,
        expected_evidence=[],
    )

    async with session_factory() as db:
        outcome = await run_case(db, case, ScriptedCompleter([]))

    assert outcome.status == "skipped"
    assert outcome.hit is False
    assert outcome.error is not None
