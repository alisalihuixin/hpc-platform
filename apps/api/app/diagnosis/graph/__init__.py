"""LangGraph orchestration (F3/F6).

``DiagnosticState`` plus the plan/observe/reflect/report nodes.  Hard guardrails
live here, not in prompts: max 6 iterations, tool+arg de-duplication and a
decreasing token budget.  :mod:`batch` fans several alerts out in parallel and
joins their verdicts (D61).
"""

from __future__ import annotations

from app.diagnosis.graph.batch import (
    MAX_BATCH,
    BatchLimitError,
    BatchResult,
    BatchState,
    BatchSummary,
    build_batch_graph,
    run_batch,
)
from app.diagnosis.graph.graph import (
    GRAPH_RECURSION_LIMIT,
    MAX_ITERATIONS,
    MAX_REFLECTIONS,
    PROMPT_VERSION,
    REFLECT_PROMPT,
    REPORT_PROMPT,
    SYSTEM_PROMPT,
    TOOL_CATALOGUE,
    DiagnosticState,
    Evidence,
    PlanDecision,
    PlanError,
    ReflectError,
    Reflection,
    build_diagnosis_graph,
    build_initial_state,
    invoke_tool,
    route_after_plan,
    route_after_reflect,
    route_after_report,
    run_diagnosis,
)
from app.diagnosis.graph.report import (
    Report,
    ReportError,
    build_fallback_report,
    validate_report,
)

__all__ = [
    "GRAPH_RECURSION_LIMIT",
    "MAX_BATCH",
    "MAX_ITERATIONS",
    "MAX_REFLECTIONS",
    "PROMPT_VERSION",
    "REFLECT_PROMPT",
    "REPORT_PROMPT",
    "SYSTEM_PROMPT",
    "TOOL_CATALOGUE",
    "BatchLimitError",
    "BatchResult",
    "BatchState",
    "BatchSummary",
    "DiagnosticState",
    "Evidence",
    "PlanDecision",
    "PlanError",
    "ReflectError",
    "Reflection",
    "Report",
    "ReportError",
    "build_batch_graph",
    "build_diagnosis_graph",
    "build_fallback_report",
    "build_initial_state",
    "invoke_tool",
    "route_after_plan",
    "route_after_reflect",
    "route_after_report",
    "run_batch",
    "run_diagnosis",
    "validate_report",
]
