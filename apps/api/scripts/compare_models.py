"""D58: run the same eval set with deepseek-chat and deepseek-reasoner.

    cd apps/api
    python scripts/compare_models.py --mode scripted      # pipeline check, offline
    python scripts/compare_models.py --mode deepseek      # real comparison (needs API key)

Both sides use the identical case list, graph, prompts and temperature 0, so the
only variable is the model.  The JSON report keeps the two summaries side by side
plus a per-case diff; the console prints a markdown table that can be pasted into
``docs/metrics.md``.

``scripted`` replays ground-truth evidence for both sides, so the expected delta
is exactly zero - it proves the harness runs twice cleanly, not that one model is
better.  Real numbers require ``DEEPSEEK_API_KEY``.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


def _prepare_env(database_url: str | None) -> None:
    if database_url:
        os.environ["DATABASE_URL"] = database_url
    os.environ.setdefault("JWT_SECRET_KEY", "eval-only-secret-not-for-production")


def _markdown_rows(chat: dict[str, Any], reasoner: dict[str, Any], delta: dict[str, float]) -> str:
    labels = [
        ("hit_rate", "命中率"),
        ("trap_hit_rate", "陷阱命中率"),
        ("avg_tool_calls", "平均工具调用"),
        ("avg_tokens", "平均 token"),
        ("p95_latency_ms", "p95 延迟(ms)"),
    ]
    lines = ["| 指标 | chat | reasoner | delta(reasoner-chat) |", "|---|---|---|---|"]
    for key, label in labels:
        sign = "+" if delta[key] > 0 else ""
        lines.append(f"| {label} | {chat[key]} | {reasoner[key]} | {sign}{delta[key]} |")
    return "\n".join(lines)


async def main() -> int:
    parser = argparse.ArgumentParser(description="DeepSeek chat vs reasoner comparison")
    parser.add_argument("--mode", choices=["scripted", "deepseek"], default="scripted")
    parser.add_argument("--database-url", default=None, help="defaults to DATABASE_URL")
    parser.add_argument("--limit", type=int, default=0, help="run the first N cases only")
    parser.add_argument("--out", default="eval_compare.json")
    args = parser.parse_args()

    _prepare_env(args.database_url)

    from sqlalchemy import select

    from app.core.config import settings
    from app.db.session import async_session_factory
    from app.diagnosis.eval.runner import compare_summaries, run_suite, summarise
    from app.diagnosis.eval.scripted import ScriptedCompleter, plans_for_case
    from app.diagnosis.graph import PROMPT_VERSION
    from app.models.diagnosis import EvalCase

    async with async_session_factory() as db:
        cases = list(await db.scalars(select(EvalCase).order_by(EvalCase.id)))
        if args.limit:
            cases = cases[: args.limit]
        if not cases:
            print("no eval_cases found - run `make seed-diagnosis` first")
            return 1

        if args.mode == "deepseek":
            if not settings.deepseek_api_key:
                print("DEEPSEEK_API_KEY is not set; use --mode scripted for the offline check")
                return 2
            from app.core.llm import ChatModel, DeepSeekClient
            from app.diagnosis.eval.clients import ForcedModelCompleter

            # One client per model: a breaker trip on chat must not abort reasoner.
            chat_client, reasoner_client = DeepSeekClient(), DeepSeekClient()
            chat_for = lambda _case: ForcedModelCompleter(chat_client, ChatModel.CHAT)  # noqa: E731
            reasoner_for = lambda _case: ForcedModelCompleter(  # noqa: E731
                reasoner_client, ChatModel.REASONER
            )
        else:
            chat_client = reasoner_client = None
            chat_for = lambda case: ScriptedCompleter(plans_for_case(case))  # noqa: E731
            reasoner_for = chat_for

        try:
            chat_results = await run_suite(db, cases, chat_for)
            reasoner_results = await run_suite(db, cases, reasoner_for)
        finally:
            for client in (chat_client, reasoner_client):
                if client is not None:
                    await client.aclose()

    chat_summary = summarise(chat_results)
    reasoner_summary = summarise(reasoner_results)
    delta = compare_summaries(chat_summary, reasoner_summary)

    per_case = [
        {
            "script_key": chat.script_key,
            "trap": chat.trap,
            "expected_cause": chat.expected_cause,
            "chat_hit": chat.hit,
            "reasoner_hit": reasoner.hit,
            "changed": chat.hit != reasoner.hit,
            "chat_status": chat.status,
            "reasoner_status": reasoner.status,
            "chat_predicted": chat.predicted_cause,
            "reasoner_predicted": reasoner.predicted_cause,
            "chat_latency_ms": chat.latency_ms,
            "reasoner_latency_ms": reasoner.latency_ms,
        }
        for chat, reasoner in zip(chat_results, reasoner_results, strict=True)
    ]

    report = {
        "mode": args.mode,
        "prompt_version": PROMPT_VERSION,
        "generated_at": datetime.now(UTC).isoformat(),
        "cases": len(cases),
        "chat": chat_summary,
        "reasoner": reasoner_summary,
        "delta": delta,
        "per_case": per_case,
    }
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(_markdown_rows(chat_summary, reasoner_summary, delta))
    print(f"\nprompt_version {PROMPT_VERSION}（对比只在同版本内有效）")

    changed = [item for item in per_case if item["changed"]]
    print(f"\n命中共有差异的 case：{len(changed)}")
    for item in changed:
        print(
            f"  {item['script_key']:28} chat={item['chat_hit']} reasoner={item['reasoner_hit']} "
            f"trap={item['trap']} status={item['chat_status']}/{item['reasoner_status']}"
        )

    trap_misses = [
        item
        for item in per_case
        if item["trap"] and not (item["chat_hit"] and item["reasoner_hit"])
    ]
    print(f"陷阱 case 至少一侧未命中：{len(trap_misses)}")
    for item in trap_misses:
        print(f"  {item['script_key']:28} expected={item['expected_cause']}")
        print(f"    chat      -> {item['chat_predicted']}")
        print(f"    reasoner  -> {item['reasoner_predicted']}")

    if args.mode == "scripted":
        print("\nNOTE: scripted mode replays ground-truth evidence on both sides -")
        print("质量指标 delta 应为 0（延迟是真实耗时，有毫秒级抖动）。")
        print("这只是双跑管线自检，不是模型对比。真实数字用 --mode deepseek。")
    print(f"report written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
