"""Diagnosis endpoints (D49/D54): alert intake, run records and the live stream.

Opening a diagnosis only records intent; the graph runs when a viewer subscribes
to ``/diagnosis/{id}/stream``, and every graph node is persisted as one
``diagnosis_steps`` row before its SSE frame is sent.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from fastapi.responses import StreamingResponse

from app.deps import CurrentUser, DiagnosisLLMDep, SessionDep
from app.models.diagnosis import RunStatus
from app.schemas.diagnosis import (
    AlertCreate,
    AlertRead,
    DiagnosisCreate,
    DiagnosisList,
    DiagnosisListItem,
    DiagnosisRead,
    DiagnosisReviewCreate,
    DiagnosisReviewRead,
    DiagnosisStepRead,
)
from app.services import diagnosis_service, diagnosis_stream

router = APIRouter(tags=["diagnosis"])


@router.post(
    "/alerts",
    response_model=AlertRead,
    status_code=status.HTTP_201_CREATED,
    summary="Record an incoming alert",
)
async def create_alert(payload: AlertCreate, db: SessionDep, user: CurrentUser) -> AlertRead:
    alert = await diagnosis_service.create_alert(db, payload)
    return AlertRead.model_validate(alert)


@router.post(
    "/diagnosis",
    response_model=DiagnosisRead,
    status_code=status.HTTP_201_CREATED,
    summary="Open a diagnosis run for an alert",
)
async def start_diagnosis(
    payload: DiagnosisCreate, db: SessionDep, user: CurrentUser
) -> DiagnosisRead:
    run = await diagnosis_service.start_diagnosis(db, payload)
    return DiagnosisRead.model_validate(run)


@router.get("/diagnosis", response_model=DiagnosisList, summary="List diagnosis runs")
async def list_diagnosis(
    db: SessionDep,
    user: CurrentUser,
    status_filter: Annotated[
        RunStatus | None, Query(alias="status", description="Filter by run status")
    ] = None,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> DiagnosisList:
    """Newest runs first, each flattened with its alert so the list needs one call."""
    rows, total = await diagnosis_service.list_runs(
        db, status=status_filter, skip=skip, limit=limit
    )
    return DiagnosisList(
        items=[
            DiagnosisListItem(
                id=run.id,
                alert_id=run.alert_id,
                status=run.status,
                alert_summary=alert.summary,
                alert_severity=alert.severity,
                root_cause=run.root_cause,
                confidence=run.confidence,
                iterations=run.iterations,
                tokens=run.tokens,
                duration_ms=run.duration_ms,
                created_at=run.created_at,
            )
            for run, alert in rows
        ],
        total=total,
    )


# ---------------------------------------------------------------------------
# D64: eval endpoint — runs the 20-case harness and optionally merges reviews.
# Must sit BEFORE /diagnosis/{run_id} or FastAPI will try to parse "eval" as int.


@router.get(
    "/diagnosis/eval",
    summary="Run the 20-case harness and return merged self-assessment + review",
)
async def run_eval(
    db: SessionDep,
    user: CurrentUser,
    mode: Annotated[str, Query(pattern="^(scripted|deepseek)$")] = "scripted",
    model: Annotated[str, Query(pattern="^(chat|reasoner)$")] = "chat",
    merge_reviews: Annotated[bool, Query()] = True,
) -> dict:
    """Run the eval harness and JSON-report the result.

    ``mode=scripted`` replays ground-truth evidence so every case hits — this
    is a harness self-check, ~20 ms total.  ``mode=deepseek`` actually calls
    the LLM (needs ``DEEPSEEK_API_KEY`` in env), takes ~10 s per case, and is
    what the /eval dashboard shows as the "live model" column.

    When ``merge_reviews=true`` the result additionally includes a
    ``reviewed_summary`` block derived from ``diagnosis_reviews`` (join:
    review → run → alert.script_key).  Human-verdicts tell you whether the
    model's own hit-rate lines up with a human labeler's judgement, which is
    the real D64 deliverable.
    """
    from datetime import UTC, datetime

    from sqlalchemy import select

    from app.core.config import settings
    from app.diagnosis.eval.runner import (
        CaseResult,
        load_reviews_by_script_key,
        run_suite,
        summarise,
    )
    from app.models.diagnosis import EvalCase

    # Resolve completer — the same code path as scripts/eval_diagnosis.py
    if mode == "deepseek":
        if not settings.deepseek_api_key:
            raise HTTPException(
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
                detail="DEEPSEEK_API_KEY is not set; use mode=scripted for the offline check",
            )
        from app.core.llm import ChatModel, get_llm_client
        from app.diagnosis.eval.clients import ForcedModelCompleter

        chat_model = ChatModel.REASONER if model == "reasoner" else ChatModel.CHAT
        client = get_llm_client()
        def completer_factory(_case):
            return ForcedModelCompleter(client, chat_model)
    else:
        from app.diagnosis.eval.scripted import ScriptedCompleter, plans_for_case

        def completer_factory(case):
            return ScriptedCompleter(plans_for_case(case))

    cases = list((await db.scalars(select(EvalCase).order_by(EvalCase.id))).all())
    results: list[CaseResult] = await run_suite(db, cases, completer_factory)

    reviews = await load_reviews_by_script_key(db) if merge_reviews else None
    summary = summarise(results, reviews_by_script_key=reviews)

    return {
        "mode": mode,
        "model": model if mode == "deepseek" else "scripted",
        "prompt_version": "d62-v4",
        "generated_at": datetime.now(UTC).isoformat(),
        "summary": summary,
        "cases": [r.as_dict() for r in results],
    }


@router.get("/diagnosis/{run_id}", response_model=DiagnosisRead, summary="Get a run + evidence")
async def get_diagnosis(run_id: int, db: SessionDep, user: CurrentUser) -> DiagnosisRead:
    run = await diagnosis_service.get_run(db, run_id)
    steps = await diagnosis_service.list_steps(db, run_id)
    return DiagnosisRead.model_validate(run).model_copy(
        update={"steps": [DiagnosisStepRead.model_validate(step) for step in steps]}
    )


@router.get("/diagnosis/{run_id}/stream", summary="Diagnosis progress stream (SSE)")
async def stream_diagnosis_run(
    run_id: int, db: SessionDep, user: CurrentUser, llm: DiagnosisLLMDep
) -> StreamingResponse:
    """Execute a pending run and stream every step as it is persisted.

    A terminal run is replayed from ``diagnosis_steps`` instead of spending
    another model call, so a page refresh cannot restart the investigation.
    """
    run = await diagnosis_service.get_run(db, run_id)
    return StreamingResponse(
        diagnosis_stream.stream_diagnosis(db, run, llm=llm),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.put(
    "/diagnosis/{run_id}/review",
    response_model=DiagnosisReviewRead,
    summary="Submit or update a human verdict on a run",
)
async def upsert_diagnosis_review(
    run_id: int,
    payload: DiagnosisReviewCreate,
    db: SessionDep,
    user: CurrentUser,
) -> DiagnosisReviewRead:
    try:
        review = await diagnosis_service.upsert_review(
            db, run_id, payload, reviewer_id=user.id
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    return DiagnosisReviewRead.model_validate(review)


@router.get(
    "/diagnosis/{run_id}/review",
    response_model=DiagnosisReviewRead | None,
    summary="Get the current human verdict on a run",
)
async def get_diagnosis_review(
    run_id: int, db: SessionDep, user: CurrentUser
) -> DiagnosisReviewRead | None:
    review = await diagnosis_service.get_review(db, run_id)
    return DiagnosisReviewRead.model_validate(review) if review is not None else None
