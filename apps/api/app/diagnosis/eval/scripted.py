"""Offline scripted model for the eval harness self-check (D57).

This is **not** a baseline for model quality: it replays each case's ground-truth
evidence, so a 20/20 result only proves the harness, graph and judge are wired
correctly.  Real hit rates require ``--mode deepseek`` and an API key.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Any

from app.core.llm import LLMResponse, Message
from app.models.diagnosis import EvalCase


def plans_for_case(case: EvalCase) -> list[dict[str, Any]]:
    """Turn one case's expected evidence into the payload sequence the graph eats."""
    evidence = list(case.expected_evidence or [])
    plans: list[dict[str, Any]] = [
        {
            "tool": item.get("tool"),
            "args": item.get("args") or {},
            "reason": "按真值证据取证（自检模式）",
        }
        for item in evidence
    ]
    plans.append({"done": True, "reason": "真值证据已覆盖"})
    plans.append({"sufficient": True, "reason": "证据链完整（自检模式）"})
    plans.append(
        {
            "root_cause": case.expected_cause,
            "confidence": 0.9,
            "evidence_refs": [f"E{index:02d}" for index in range(1, len(evidence) + 1)],
            "fix_proposal": "按 runbook 处置（自检模式）",
            "reasoning": "脚本化回放：每一步都来自该 case 的 expected_evidence",
        }
    )
    return plans


class ScriptedCompleter:
    """Pops one canned payload per call, mirroring the LLM contract."""

    def __init__(self, payloads: list[dict[str, Any]]) -> None:
        self._payloads = list(payloads)

    @property
    def remaining(self) -> int:
        return len(self._payloads)

    async def complete(
        self,
        messages: Sequence[Message],
        *,
        model: Any = None,
        json_mode: bool = False,
        temperature: float = 0.0,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        if not self._payloads:
            raise RuntimeError("scripted completer ran out of payloads")
        payload = self._payloads.pop(0)
        return LLMResponse(
            content=json.dumps(payload, ensure_ascii=False),
            model="scripted",
            prompt_tokens=10,
            completion_tokens=5,
            total_tokens=15,
            latency_ms=1,
            attempts=1,
        )
