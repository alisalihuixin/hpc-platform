"""Langfuse tracing for one diagnosis run (D56).

The graph is provider-agnostic: the stream runner records one span per persisted
step through :class:`Tracer`, so the reporting layer never imports the Langfuse
SDK.  With no keys configured - or when the client cannot be built - the tracer
is a no-op and ``trace_id`` stays ``None``: ``diagnosis_steps`` already is the
local trace, so only the hosted UI is lost.

Tracing must never fail a diagnosis.  Every SDK call is guarded, and a broken
collector costs the trace, not the run.
"""

from __future__ import annotations

import logging
from typing import Any, Protocol

from app.core.config import Settings, get_settings

logger = logging.getLogger(__name__)


class Tracer(Protocol):
    """The slice of tracing the stream runner needs."""

    trace_id: str | None

    def record_step(
        self,
        *,
        node: str,
        seq: int,
        tool_name: str | None,
        args: dict[str, Any] | None,
        result: dict[str, Any] | None,
        latency_ms: int,
    ) -> None: ...

    def finish(self, *, status: str, root_cause: str | None) -> None: ...


class NullTracer:
    """Tracing disabled: the database step chain is the trace."""

    trace_id: str | None = None

    def record_step(
        self,
        *,
        node: str,
        seq: int,
        tool_name: str | None,
        args: dict[str, Any] | None,
        result: dict[str, Any] | None,
        latency_ms: int,
    ) -> None:
        return

    def finish(self, *, status: str, root_cause: str | None) -> None:
        return


class LangfuseTracer:
    """One trace per run: a root ``diagnosis.run`` span plus one span per step."""

    def __init__(self, client: Any, run_id: int, alert: dict[str, Any]) -> None:
        self._client = client
        # Deterministic id so a replay of the same run updates the same trace.
        self.trace_id: str | None = client.create_trace_id(seed=f"diagnosis-{run_id}")
        self._root = client.start_observation(
            trace_context={"trace_id": self.trace_id},
            name="diagnosis.run",
            as_type="agent",
            input={"alert": alert},
            metadata={"run_id": run_id},
        )

    def record_step(
        self,
        *,
        node: str,
        seq: int,
        tool_name: str | None,
        args: dict[str, Any] | None,
        result: dict[str, Any] | None,
        latency_ms: int,
    ) -> None:
        trace_context: dict[str, str] = {"trace_id": self.trace_id or ""}
        parent_id = getattr(self._root, "id", None)
        if parent_id:
            trace_context["parent_span_id"] = parent_id
        try:
            span = self._client.start_observation(
                trace_context=trace_context,
                name=f"diagnosis.{node}",
                as_type="tool" if node == "tool" else "span",
                input={"tool": tool_name, "args": args},
                output=result,
                metadata={"seq": seq, "latency_ms": latency_ms},
            )
            span.end()
        except Exception:  # noqa: BLE001 - a broken collector must not fail the run
            logger.warning("failed to record diagnosis step %s/%s", node, seq, exc_info=True)

    def finish(self, *, status: str, root_cause: str | None) -> None:
        try:
            self._root.update(output={"status": status, "root_cause": root_cause})
            self._root.end()
            self._client.flush()
        except Exception:  # noqa: BLE001 - closing a trace is best-effort
            logger.warning("failed to finish the diagnosis trace", exc_info=True)


def build_tracer(
    run_id: int,
    alert: dict[str, Any],
    *,
    client: Any | None = None,
    settings: Settings | None = None,
) -> Tracer:
    """Return a Langfuse tracer when configured, otherwise a no-op one."""
    if client is None:
        config = settings if settings is not None else get_settings()
        if not (config.langfuse_public_key and config.langfuse_secret_key):
            return NullTracer()
        try:
            from langfuse import Langfuse

            client = Langfuse(
                public_key=config.langfuse_public_key,
                secret_key=config.langfuse_secret_key,
                host=config.langfuse_host,
            )
        except Exception:  # noqa: BLE001 - misconfigured tracing degrades to no-op
            logger.warning("langfuse unavailable; falling back to the DB trace", exc_info=True)
            return NullTracer()

    try:
        return LangfuseTracer(client, run_id, alert)
    except Exception:  # noqa: BLE001 - opening a trace is best-effort
        logger.warning("failed to open a langfuse trace", exc_info=True)
        return NullTracer()


__all__ = ["LangfuseTracer", "NullTracer", "Tracer", "build_tracer"]
