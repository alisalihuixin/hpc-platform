"""Completer wrappers used by the evaluation scripts (D58)."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from app.core.llm import ChatModel, LLMResponse, Message
from app.diagnosis.graph.graph import Completer


class ForcedModelCompleter:
    """Pin every call to one model while reusing the caller's client.

    The graph never chooses a model - it just asks for a completion - so the
    chat vs reasoner comparison is a wrapper here instead of a graph parameter.
    """

    def __init__(self, inner: Completer, model: ChatModel) -> None:
        self._inner = inner
        self.model = model

    async def complete(
        self,
        messages: Sequence[Message],
        *,
        model: ChatModel | None = None,
        json_mode: bool = False,
        temperature: float = 0.0,
        max_tokens: int = 1024,
    ) -> LLMResponse:
        return await self._inner.complete(
            messages,
            model=self.model,
            json_mode=json_mode,
            temperature=temperature,
            max_tokens=max_tokens,
        )

    def __getattr__(self, name: str) -> Any:  # pragma: no cover - passthrough proxy
        return getattr(self._inner, name)
