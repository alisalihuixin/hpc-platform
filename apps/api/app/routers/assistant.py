"""Assistant API routers — SSE stream + session CRUD + tickets + knowledge_docs."""

from __future__ import annotations

from collections.abc import AsyncGenerator

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.deps import AdminUser, CurrentUser, SessionDep
from app.services.assistant_service import AssistantService, frame_to_sse

router = APIRouter(prefix="/assistant", tags=["assistant"])


# --- schemas ---------------------------------------------------------------


class StreamRequest(BaseModel):
    session_id: int | None = None
    prompt: str = Field(min_length=1, max_length=4000)


class SessionOut(BaseModel):
    id: int
    user_id: int
    title: str
    scenario: str | None
    created_at: str
    updated_at: str


class SessionCreate(BaseModel):
    title: str | None = None


class MessageOut(BaseModel):
    id: int
    session_id: int
    role: str
    content: str
    message_id: str | None
    created_at: str


class TicketOut(BaseModel):
    id: int
    user_id: int
    session_id: int | None
    reason: str
    ticket_prefix: str
    status: str
    created_at: str


class DocOut(BaseModel):
    id: int
    doc_id: str
    title: str
    body: str
    tags: str
    created_at: str


# --- helpers ---------------------------------------------------------------


def _to_session_out(s) -> SessionOut:
    return SessionOut(
        id=s.id,
        user_id=s.user_id,
        title=s.title,
        scenario=s.scenario,
        created_at=s.created_at.isoformat(),
        updated_at=s.updated_at.isoformat(),
    )


def _to_message_out(m) -> MessageOut:
    return MessageOut(
        id=m.id,
        session_id=m.session_id,
        role=m.role,
        content=m.content,
        message_id=m.message_id,
        created_at=m.created_at.isoformat(),
    )


def _to_ticket_out(t) -> TicketOut:
    return TicketOut(
        id=t.id,
        user_id=t.user_id,
        session_id=t.session_id,
        reason=t.reason,
        ticket_prefix=t.ticket_prefix,
        status=t.status,
        created_at=t.created_at.isoformat(),
    )


def _to_doc_out(d) -> DocOut:
    return DocOut(
        id=d.id,
        doc_id=d.doc_id,
        title=d.title,
        body=d.body,
        tags=d.tags,
        created_at=d.created_at.isoformat(),
    )


# --- SSE stream ------------------------------------------------------------


@router.post("/stream", summary="Stream assistant answer (SSE)")
async def stream_answer(
    payload: StreamRequest,
    db: SessionDep,
    user: CurrentUser,
) -> StreamingResponse:
    svc = AssistantService(db)

    if payload.session_id is not None:
        session = await svc.get_session(payload.session_id, user.id)
        if not session:
            raise HTTPException(status_code=404, detail="session not found")
    else:
        title = payload.prompt[:40] + ("…" if len(payload.prompt) > 40 else "")
        session = await svc.create_session(user.id, title=title)

    async def gen() -> AsyncGenerator[bytes, None]:
        buffer: list[bytes] = []

        async def _yield(frame: dict) -> None:
            buffer.append(frame_to_sse(frame))

        await svc.stream_answer(session, payload.prompt, yield_frame=_yield)
        for chunk in buffer:
            yield chunk

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
        },
    )


# --- session CRUD ----------------------------------------------------------


@router.post("/sessions", response_model=SessionOut)
async def create_session(body: SessionCreate, db: SessionDep, user: CurrentUser) -> SessionOut:
    svc = AssistantService(db)
    s = await svc.create_session(user.id, title=body.title)
    return _to_session_out(s)


@router.get("/sessions", response_model=list[SessionOut])
async def list_sessions(db: SessionDep, user: CurrentUser) -> list[SessionOut]:
    svc = AssistantService(db)
    return [_to_session_out(s) for s in await svc.list_sessions(user.id)]


@router.get("/sessions/{session_id}", response_model=SessionOut)
async def get_session(session_id: int, db: SessionDep, user: CurrentUser) -> SessionOut:
    svc = AssistantService(db)
    s = await svc.get_session(session_id, user.id)
    if not s:
        raise HTTPException(status_code=404, detail="session not found")
    return _to_session_out(s)


@router.delete("/sessions/{session_id}", status_code=204)
async def delete_session(session_id: int, db: SessionDep, user: CurrentUser) -> None:
    svc = AssistantService(db)
    if not await svc.delete_session(session_id, user.id):
        raise HTTPException(status_code=404, detail="session not found")


@router.get("/sessions/{session_id}/messages", response_model=list[MessageOut])
async def list_messages(session_id: int, db: SessionDep, user: CurrentUser) -> list[MessageOut]:
    svc = AssistantService(db)
    if not await svc.get_session(session_id, user.id):
        raise HTTPException(status_code=404, detail="session not found")
    return [_to_message_out(m) for m in await svc.list_messages(session_id, user.id)]


# --- tickets ---------------------------------------------------------------


@router.get("/tickets", response_model=list[TicketOut])
async def list_my_tickets(
    db: SessionDep, user: CurrentUser, resolved: bool | None = None
) -> list[TicketOut]:
    svc = AssistantService(db)
    return [_to_ticket_out(t) for t in await svc.list_tickets(user.id, resolved=resolved)]


@router.post("/tickets/{ticket_id}/resolve", response_model=TicketOut)
async def resolve_ticket(ticket_id: int, db: SessionDep, user: CurrentUser) -> TicketOut:
    svc = AssistantService(db)
    t = await svc.resolve_ticket(ticket_id, user.id)
    if not t:
        raise HTTPException(status_code=404, detail="ticket not found")
    return _to_ticket_out(t)


# --- admin -----------------------------------------------------------------


@router.get("/admin/tickets", response_model=list[TicketOut])
async def list_all_tickets(
    db: SessionDep, user: AdminUser, resolved: bool | None = None
) -> list[TicketOut]:
    svc = AssistantService(db)
    return [_to_ticket_out(t) for t in await svc.list_tickets_admin(resolved=resolved)]


@router.post("/admin/tickets/{ticket_id}/resolve", response_model=TicketOut)
async def admin_resolve_ticket(ticket_id: int, db: SessionDep, user: AdminUser) -> TicketOut:
    svc = AssistantService(db)
    t = await svc.resolve_ticket(ticket_id, user.id, admin=True)
    if not t:
        raise HTTPException(status_code=404, detail="ticket not found")
    return _to_ticket_out(t)


# --- knowledge_docs -------------------------------------------------------


@router.get("/docs", response_model=list[DocOut])
async def list_docs(db: SessionDep, user: CurrentUser) -> list[DocOut]:
    svc = AssistantService(db)
    return [_to_doc_out(d) for d in await svc.list_docs()]


@router.get("/docs/{doc_id}", response_model=DocOut)
async def get_doc(doc_id: str, db: SessionDep, user: CurrentUser) -> DocOut:
    svc = AssistantService(db)
    d = await svc.get_doc(doc_id)
    if not d:
        raise HTTPException(status_code=404, detail="doc not found")
    return _to_doc_out(d)


class DocCreate(BaseModel):
    source_type: str = Field(min_length=1, max_length=64)
    source_id: str = Field(min_length=1, max_length=255)
    doc_id: str = Field(min_length=1, max_length=64)
    title: str = Field(min_length=1, max_length=255)
    body: str = Field(min_length=1)
    tags: str = ""


class DocUpdate(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    body: str | None = None
    tags: str | None = None


@router.post("/admin/docs", response_model=DocOut)
async def admin_create_doc(body: DocCreate, db: SessionDep, user: AdminUser) -> DocOut:
    svc = AssistantService(db)
    d = await svc.upsert_doc(
        source_type=body.source_type,
        source_id=body.source_id,
        doc_id=body.doc_id,
        title=body.title,
        body=body.body,
        tags=body.tags,
    )
    return _to_doc_out(d)


@router.put("/admin/docs/{doc_id}", response_model=DocOut)
async def admin_update_doc(doc_id: str, body: DocUpdate, db: SessionDep, user: AdminUser) -> DocOut:
    svc = AssistantService(db)
    d = await svc.get_doc(doc_id)
    if not d:
        raise HTTPException(status_code=404, detail="doc not found")
    if body.title is not None:
        d.title = body.title
    if body.body is not None:
        d.body = body.body
    if body.tags is not None:
        d.tags = body.tags
    await db.commit()
    await db.refresh(d)
    return _to_doc_out(d)


@router.delete("/admin/docs/{doc_id}", status_code=204)
async def admin_delete_doc(doc_id: str, db: SessionDep, user: AdminUser) -> None:
    from sqlalchemy import delete as sq_delete

    from app.models.assistant import AssistantCitation, KnowledgeDoc

    # also wipe any AssistantCitation rows that point here
    await db.execute(sq_delete(AssistantCitation).where(AssistantCitation.doc_id == doc_id))
    result = await db.execute(sq_delete(KnowledgeDoc).where(KnowledgeDoc.doc_id == doc_id))
    if result.rowcount == 0:
        raise HTTPException(status_code=404, detail="doc not found")
    await db.commit()


# --- metrics --------------------------------------------------------------


class DocTop(BaseModel):
    doc_id: str
    title: str
    citations: int


class AssistantMetrics(BaseModel):
    sessions_total: int
    messages_total: int
    assistant_messages_total: int
    citations_total: int
    tickets_total: int
    tickets_open: int
    refusal_rate: float
    citation_coverage: float
    #: TTFT over answers that recorded it; 0.0 until traffic exists.
    first_frame_p50_ms: float
    first_frame_p95_ms: float
    top_docs: list[DocTop]


@router.get("/admin/metrics", response_model=AssistantMetrics)
async def admin_metrics(db: SessionDep, user: AdminUser) -> AssistantMetrics:
    from sqlalchemy import distinct, func, select

    from app.models.assistant import (
        AssistantCitation,
        AssistantMessage,
        AssistantSession,
        AssistantTicket,
        KnowledgeDoc,
    )
    from app.services.telemetry_service import percentile

    async def count(stmt) -> int:
        row = (await db.execute(stmt)).scalar()
        return int(row or 0)

    sessions = await count(select(func.count(AssistantSession.id)))
    messages = await count(select(func.count(AssistantMessage.id)))
    assistant_msgs = await count(
        select(func.count(AssistantMessage.id)).where(AssistantMessage.role == "assistant")
    )
    citations = await count(select(func.count(AssistantCitation.id)))
    #: Coverage means "share of answers with at least one citation", not the
    #: average citation count - plan D21 defines it as the product promise.
    cited_messages = await count(select(func.count(distinct(AssistantCitation.message_id))))
    tickets_all = await count(select(func.count(AssistantTicket.id)))
    tickets_open = await count(
        select(func.count(AssistantTicket.id)).where(AssistantTicket.status == "open")
    )

    refusal_rate = (tickets_all / assistant_msgs) if assistant_msgs else 0.0
    citation_coverage = (cited_messages / assistant_msgs) if assistant_msgs else 0.0

    #: Only rows that actually recorded TTFT count; pre-D21 rows stay null.
    ttft = [
        float(value)
        for value in (
            await db.scalars(
                select(AssistantMessage.first_frame_ms).where(
                    AssistantMessage.role == "assistant",
                    AssistantMessage.first_frame_ms.is_not(None),
                )
            )
        ).all()
    ]

    top_stmt = (
        select(
            AssistantCitation.doc_id,
            KnowledgeDoc.title,
            func.count(AssistantCitation.id).label("n"),
        )
        .outerjoin(KnowledgeDoc, AssistantCitation.doc_id == KnowledgeDoc.doc_id)
        .group_by(AssistantCitation.doc_id, KnowledgeDoc.title)
        .order_by(func.count(AssistantCitation.id).desc())
        .limit(10)
    )
    top_rows = (await db.execute(top_stmt)).all()
    top_docs = [
        DocTop(doc_id=row.doc_id, title=row.title or row.doc_id, citations=int(row.n))
        for row in top_rows
    ]

    return AssistantMetrics(
        sessions_total=sessions,
        messages_total=messages,
        assistant_messages_total=assistant_msgs,
        citations_total=citations,
        tickets_total=tickets_all,
        tickets_open=tickets_open,
        refusal_rate=round(refusal_rate, 4),
        citation_coverage=round(citation_coverage, 4),
        first_frame_p50_ms=round(percentile(ttft, 50), 1),
        first_frame_p95_ms=round(percentile(ttft, 95), 1),
        top_docs=top_docs,
    )
