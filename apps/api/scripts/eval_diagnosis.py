"""D57 evaluation CLI: run the 20-case set and emit a JSON report.

    cd apps/api
    python scripts/eval_diagnosis.py --mode scripted      # harness self-check, offline
    python scripts/eval_diagnosis.py --mode deepseek      # real hit rate (needs API key)
    python scripts/eval_diagnosis.py --mode deepseek --model reasoner

``scripted`` replays each case's ground-truth evidence, so a high hit rate only
proves the harness works - it is not a model score.  Real numbers require
``DEEPSEEK_API_KEY``; the report says which mode produced it.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
from datetime import UTC, datetime
from pathlib import Path


def _prepare_env(database_url: str | None) -> None:
    if database_url:
        os.environ["DATABASE_URL"] = database_url
    # Settings has a default; set explicitly so an empty .env cannot break a demo.
    os.environ.setdefault("JWT_SECRET_KEY", "eval-only-secret-not-for-production")


async def main() -> int:
    parser = argparse.ArgumentParser(description="Diagnosis evaluation harness")
    parser.add_argument("--mode", choices=["scripted", "deepseek"], default="scripted")
    parser.add_argument(
        "--model",
        choices=["chat", "reasoner"],
        default="chat",
        help="model to pin for --mode deepseek (scripted ignores it)",
    )
    parser.add_argument("--database-url", default=None, help="defaults to DATABASE_URL")
    parser.add_argument("--limit", type=int, default=0, help="run the first N cases only")
    parser.add_argument("--out", default="eval_report.json")
    args = parser.parse_args()

    _prepare_env(args.database_url)

    from sqlalchemy import select

    from app.core.config import settings
    from app.db.session import async_session_factory
    from app.diagnosis.eval.runner import CaseResult, run_case, summarise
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
            from app.core.llm import ChatModel, get_llm_client
            from app.diagnosis.eval.clients import ForcedModelCompleter

            model = ChatModel.REASONER if args.model == "reasoner" else ChatModel.CHAT
            client = get_llm_client()
            # Pin the model here so D58 can A/B without a graph-level switch.
            completer_for = lambda _case: ForcedModelCompleter(client, model)  # noqa: E731
        else:
            completer_for = lambda case: ScriptedCompleter(plans_for_case(case))  # noqa: E731

        results: list[CaseResult] = []
        for case in cases:
            result = await run_case(db, case, completer_for(case))
            results.append(result)
            print(
                f"{result.script_key:28} hit={str(result.hit):5} "
                f"status={result.status:9} steps={result.tool_calls} "
                f"tokens={result.tokens:5} {result.latency_ms}ms"
            )

    summary = summarise(results)
    report = {
        "mode": args.mode,
        "model": args.model if args.mode == "deepseek" else "scripted",
        "prompt_version": PROMPT_VERSION,
        "generated_at": datetime.now(UTC).isoformat(),
        "summary": summary,
        "cases": [result.as_dict() for result in results],
    }
    Path(args.out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n--- summary ---")
    for key, value in summary.items():
        print(f"{key:16} {value}")
    print(f"prompt_version   {PROMPT_VERSION}")
    if args.mode == "scripted":
        print("\nNOTE: scripted mode replays ground-truth evidence - this is a harness")
        print("self-check, not a model hit rate. Use --mode deepseek for real numbers.")
    print(f"report written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
