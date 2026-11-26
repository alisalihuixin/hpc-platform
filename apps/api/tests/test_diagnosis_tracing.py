"""D56: one Langfuse trace per run, with a no-op fallback when disabled.

The SDK is never contacted here: a fake client stands in for Langfuse, so the
tests pin the contract that matters - deterministic trace id, one root span plus
one span per persisted step, and a swallowed collector failure.
"""

from __future__ import annotations

from typing import Any

from app.core.config import Settings
from app.diagnosis.tracing import LangfuseTracer, NullTracer, build_tracer
from app.models.diagnosis import DiagnosisRun
from app.services.diagnosis_stream import stream_diagnosis
from tests.test_diagnosis_stream import (
    DONE_STEP,
    REFLECT_OK,
    REPORT_STEP,
    TOOL_STEP,
    FakeLLM,
    _make_run,
    _seeded,
)


class FakeSpan:
    def __init__(self, **kwargs: Any) -> None:
        self.name: str = kwargs["name"]
        self.id = f"span-{kwargs['name']}"
        self.kwargs = kwargs
        self.ended = False
        self.updates: list[dict[str, Any]] = []

    def end(self) -> None:
        self.ended = True

    def update(self, **kwargs: Any) -> None:
        self.updates.append(kwargs)


class FakeLangfuse:
    def __init__(self, *, fail_on_span: bool = False) -> None:
        self.spans: list[FakeSpan] = []
        self.flushed = 0
        self.fail_on_span = fail_on_span

    def create_trace_id(self, *, seed: str | None = None) -> str:
        return f"trace-{seed}"

    def start_observation(self, **kwargs: Any) -> FakeSpan:
        if self.fail_on_span:
            raise RuntimeError("collector down")
        span = FakeSpan(**kwargs)
        self.spans.append(span)
        return span

    def flush(self) -> None:
        self.flushed += 1


def test_disabled_tracing_is_a_no_op() -> None:
    settings = Settings(langfuse_public_key="", langfuse_secret_key="")
    tracer = build_tracer(1, {"alert_id": 1}, settings=settings)

    assert isinstance(tracer, NullTracer)
    assert tracer.trace_id is None
    # Every hook stays callable, so the stream runner needs no branching.
    tracer.record_step(node="plan", seq=1, tool_name=None, args=None, result=None, latency_ms=0)
    tracer.finish(status="succeeded", root_cause=None)


def test_build_tracer_constructs_the_sdk_client_from_settings(monkeypatch) -> None:
    settings = Settings(
        langfuse_public_key="pk-test",
        langfuse_secret_key="sk-test",
        langfuse_host="http://langfuse:3000",
    )
    fake = FakeLangfuse()
    calls: list[dict[str, Any]] = []

    def factory(**kwargs: Any) -> FakeLangfuse:
        calls.append(kwargs)
        return fake

    monkeypatch.setattr("langfuse.Langfuse", factory)

    tracer = build_tracer(3, {"alert_id": 1}, settings=settings)

    assert calls == [
        {
            "public_key": "pk-test",
            "secret_key": "sk-test",
            "host": "http://langfuse:3000",
        }
    ]
    assert isinstance(tracer, LangfuseTracer)
    assert tracer.trace_id == "trace-diagnosis-3"


def test_a_client_that_cannot_be_built_degrades_to_no_op(monkeypatch) -> None:
    settings = Settings(langfuse_public_key="pk-test", langfuse_secret_key="sk-test")

    def broken(**_: Any) -> Any:
        raise RuntimeError("unreachable host")

    monkeypatch.setattr("langfuse.Langfuse", broken)

    assert isinstance(build_tracer(4, {}, settings=settings), NullTracer)


def test_a_client_that_fails_to_open_a_trace_degrades_to_no_op() -> None:
    class BrokenTrace(FakeLangfuse):
        def create_trace_id(self, *, seed: str | None = None) -> str:
            raise RuntimeError("tracing backend rejected the id")

    assert isinstance(build_tracer(5, {}, client=BrokenTrace()), NullTracer)


def test_configured_tracer_opens_one_trace_with_a_span_per_step() -> None:
    client = FakeLangfuse()
    tracer = build_tracer(7, {"alert_id": 3, "summary": "ECC"}, client=client)

    assert isinstance(tracer, LangfuseTracer)
    assert tracer.trace_id == "trace-diagnosis-7"

    tracer.record_step(
        node="plan",
        seq=1,
        tool_name="get_node_gpus",
        args={"hostname": "gpu-003"},
        result={"done": False},
        latency_ms=0,
    )
    tracer.record_step(
        node="tool",
        seq=2,
        tool_name="get_node_gpus",
        args={"hostname": "gpu-003"},
        result={"ok": True},
        latency_ms=7,
    )
    tracer.finish(status="succeeded", root_cause="GPU2 ECC")

    assert [span.name for span in client.spans] == [
        "diagnosis.run",
        "diagnosis.plan",
        "diagnosis.tool",
    ]
    root, plan_span, tool_span = client.spans
    assert root.kwargs["as_type"] == "agent"
    assert root.kwargs["input"] == {"alert": {"alert_id": 3, "summary": "ECC"}}
    assert root.kwargs["trace_context"] == {"trace_id": "trace-diagnosis-7"}
    # Tool calls are typed as tools so the Langfuse UI groups them correctly.
    assert tool_span.kwargs["as_type"] == "tool"
    assert plan_span.kwargs["as_type"] == "span"
    for span in (plan_span, tool_span):
        assert span.kwargs["trace_context"]["parent_span_id"] == root.id
        assert span.kwargs["metadata"]["seq"] in {1, 2}
    assert tool_span.kwargs["metadata"]["latency_ms"] == 7
    assert all(span.ended for span in client.spans)
    assert root.updates == [{"output": {"status": "succeeded", "root_cause": "GPU2 ECC"}}]
    assert client.flushed == 1


def test_a_broken_collector_never_breaks_the_run() -> None:
    client = FakeLangfuse(fail_on_span=True)
    tracer = build_tracer(9, {}, client=client)

    # record_step is the hot path: one bad call must not raise into the stream.
    tracer.record_step(node="observe", seq=3, tool_name=None, args=None, result=None, latency_ms=1)
    tracer.finish(status="failed", root_cause=None)


def test_the_installed_sdk_matches_the_tracer_contract() -> None:
    """Guard against SDK drift: `langfuse` is pinned only by a lower bound."""
    from langfuse import Langfuse

    client = Langfuse(
        public_key="pk-test",
        secret_key="sk-test",
        host="http://127.0.0.1:59999",
        tracing_enabled=False,
    )
    try:
        tracer = build_tracer(11, {"alert_id": 2}, client=client)
        assert isinstance(tracer, LangfuseTracer)
        assert tracer.trace_id and len(tracer.trace_id) == 32
        tracer.record_step(
            node="plan", seq=1, tool_name=None, args=None, result={"done": False}, latency_ms=0
        )
        tracer.finish(status="succeeded", root_cause="GPU2 ECC")
    finally:
        client.shutdown()


async def test_stream_persists_the_trace_id_of_the_run(session_factory) -> None:
    await _seeded(session_factory)
    _, run_id = await _make_run(session_factory)
    client = FakeLangfuse()

    async with session_factory() as db:
        run = await db.get(DiagnosisRun, run_id)
        frames = [
            frame
            async for frame in stream_diagnosis(
                db,
                run,
                llm=FakeLLM(TOOL_STEP, DONE_STEP, REFLECT_OK, REPORT_STEP),
                tracer=build_tracer(run_id, {"alert_id": 1}, client=client),
            )
        ]

    async with session_factory() as db:
        stored = await db.get(DiagnosisRun, run_id)

    assert any('"type": "run.finished"' in frame for frame in frames)
    assert stored.status == "succeeded"
    assert stored.trace_id == f"trace-diagnosis-{run_id}"
    assert [span.name for span in client.spans] == [
        "diagnosis.run",
        "diagnosis.plan",
        "diagnosis.tool",
        "diagnosis.observe",
        "diagnosis.plan",
        "diagnosis.reflect",
        "diagnosis.report",
    ]
    assert client.flushed == 1


async def test_disabled_tracing_leaves_trace_id_empty(session_factory) -> None:
    await _seeded(session_factory)
    _, run_id = await _make_run(session_factory)

    async with session_factory() as db:
        run = await db.get(DiagnosisRun, run_id)
        async for _ in stream_diagnosis(
            db,
            run,
            llm=FakeLLM(TOOL_STEP, DONE_STEP, REFLECT_OK, REPORT_STEP),
            tracer=NullTracer(),
        ):
            pass

    async with session_factory() as db:
        stored = await db.get(DiagnosisRun, run_id)

    assert stored.status == "succeeded"
    assert stored.trace_id is None
