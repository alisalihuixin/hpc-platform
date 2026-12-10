"""Assistant service — orchestrates SSE streaming + session CRUD + tickets.

D11/D12: this is a rule-based fake client that mirrors the mock SSE plugin in
``apps/assistant-web/mock/sse-plugin.ts``.  It intentionally speaks the same
event shapes (see ``apps/assistant-web/shared/protocol.ts``) so the frontend
can swap endpoint without a single code change.

RAG upgrade in a later milestone will plug a real LLM behind :class:`AssistantService`.
"""

from __future__ import annotations

import json
import re
import time
import uuid
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.assistant import (
    AssistantCitation,
    AssistantMessage,
    AssistantSession,
    AssistantTicket,
    KnowledgeDoc,
    MessageRole,
    TicketStatus,
)

# --- Scenario routing -------------------------------------------------------

_REFUSAL_PATTERNS = [
    re.compile(r"保证|承诺|一定|确保"),
]
_SCHEDULING_PATTERNS = [
    re.compile(r"排队|调度|为什么.*等|wait|queue", re.IGNORECASE),
]
_BILLING_PATTERNS = [
    re.compile(r"计费|账单|费用|how.*bill", re.IGNORECASE),
]
_QUOTA_PATTERNS = [
    re.compile(r"配额|限额|quota", re.IGNORECASE),
]


def classify_prompt(prompt: str) -> str:
    """Return one of 'scheduling' | 'billing' | 'quota' | 'refusal' | 'out-of-scope'."""
    for p in _REFUSAL_PATTERNS:
        if p.search(prompt):
            return "refusal"
    for p in _SCHEDULING_PATTERNS:
        if p.search(prompt):
            return "scheduling"
    for p in _BILLING_PATTERNS:
        if p.search(prompt):
            return "billing"
    for p in _QUOTA_PATTERNS:
        if p.search(prompt):
            return "quota"
    return "out-of-scope"


# --- Scenario answers -------------------------------------------------------

_SCENARIO_CORPUS = {
    "scheduling": {
        "doc_ids": ["scheduling", "job-lifecycle"],
        "citations": [
            {
                "doc_id": "scheduling",
                "anchor": "p-3",
                "title": "调度队列说明",
                "snippet": "集群有独立的 FIFO 队列；优先级作业走 high-priority 队列。",
                "score": 0.93,
            },
            {
                "doc_id": "job-lifecycle",
                "anchor": "p-7",
                "title": "排队原因排查",
                "snippet": "常见排队原因：资源被占满 + 有高优先级作业 + 节点下线。",
                "score": 0.87,
            },
        ],
        "answer": (
            "当前集群排队是正常现象，主要原因是节点资源被占满以及有高优先级作业正在运行。"
            "你可以通过调整作业优先级、缩小资源请求或者等待一段时间后再提交。"
        ),
    },
    "billing": {
        "doc_ids": ["billing", "gpu-rates"],
        "citations": [
            {
                "doc_id": "billing",
                "anchor": "p-1",
                "title": "计费模型",
                "snippet": "按卡时计费，单位为 GPU·小时。",
                "score": 0.95,
            },
            {
                "doc_id": "gpu-rates",
                "anchor": "p-4",
                "title": "卡时单价",
                "snippet": "A100 16元/卡时，V100 12元/卡时。",
                "score": 0.90,
            },
        ],
        "answer": (
            "GPU 卡时按实际使用计费，单位是 GPU·小时。"
            "A100 单价 16 元/卡时，V100 12 元/卡时，系统每小时自动结算一次并生成账单。"
        ),
    },
    "quota": {
        "doc_ids": ["quota", "group-limits"],
        "citations": [
            {
                "doc_id": "quota",
                "anchor": "p-2",
                "title": "配额说明",
                "snippet": "每个用户/组有 GPU 小时月度配额。",
                "score": 0.92,
            },
        ],
        "answer": "配额按月度 GPU·小时统计。如果超出配额，可以申请临时扩容或下个月重置后再使用。",
    },
}

_REFUSAL = {
    "reason": "超出助手能力范围",
    "handoff_queue": "hpc-assistant",
    "eta": "24h 内",
    "prefix": "SCH",
}


# --- Ticket ID generator ----------------------------------------------------


def _gen_ticket_prefix(prefix: str) -> str:
    return f"{prefix}-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"


# --- Public API -------------------------------------------------------------


class AssistantService:
    """Orchestrates sessions + messages + SSE stream + tickets."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    # ------------------------------------------------------------------ session

    async def create_session(self, user_id: int, title: str | None = None) -> AssistantSession:
        session = AssistantSession(user_id=user_id, title=title or "新对话")
        self.db.add(session)
        await self.db.commit()
        await self.db.refresh(session)
        return session

    async def list_sessions(self, user_id: int) -> list[AssistantSession]:
        stmt = (
            select(AssistantSession)
            .where(AssistantSession.user_id == user_id)
            .order_by(AssistantSession.updated_at.desc())
        )
        result = await self.db.execute(stmt)
        return list(result.scalars())

    async def get_session(self, session_id: int, user_id: int) -> AssistantSession | None:
        stmt = select(AssistantSession).where(
            AssistantSession.id == session_id,
            AssistantSession.user_id == user_id,
        )
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def delete_session(self, session_id: int, user_id: int) -> bool:
        s = await self.get_session(session_id, user_id)
        if not s:
            return False
        await self.db.delete(s)
        await self.db.commit()
        return True

    # ----------------------------------------------------------------- messages

    async def list_messages(self, session_id: int, user_id: int) -> list[AssistantMessage]:
        if not await self.get_session(session_id, user_id):
            return []
        stmt = (
            select(AssistantMessage)
            .where(AssistantMessage.session_id == session_id)
            .order_by(AssistantMessage.created_at)
        )
        result = await self.db.execute(stmt)
        return list(result.scalars())

    # ------------------------------------------------------------------ stream

    async def stream_answer(
        self,
        session: AssistantSession,
        prompt: str,
        *,
        yield_frame,  # async callable(frame_dict) -> None
    ) -> None:
        """Core SSE logic — call ``yield_frame(event_dict)`` for each frame.

        Not a real async generator so callers (router) can choose the exact
        transport.  The caller is responsible for writing ``data: {json}\\n\\n``.
        """
        scenario = classify_prompt(prompt)
        message_id = uuid.uuid4().hex[:16]
        #: D21: time the request from entry so TTFT is measured, not guessed.
        started = time.perf_counter()

        # Persist user message up-front so a mid-stream disconnect still records it.
        user_msg = AssistantMessage(
            session_id=session.id,
            role=MessageRole.USER.value,
            content=prompt,
        )
        self.db.add(user_msg)
        session.scenario = scenario
        await self.db.flush()

        # 1) meta frame
        await yield_frame(
            {
                "type": "meta",
                "messageId": message_id,
                "scenario": scenario,
            }
        )
        #: D21: the meta frame is on the wire; this is the TTFT sample.
        first_frame_ms = int((time.perf_counter() - started) * 1000)

        if scenario in {"refusal", "out-of-scope"}:
            ticket_prefix = _gen_ticket_prefix(_REFUSAL["prefix"])
            await yield_frame(
                {
                    "type": "refusal",
                    "reason": _REFUSAL["reason"],
                    "handoff": {
                        "queue": _REFUSAL["handoff_queue"],
                        "eta": _REFUSAL["eta"],
                        "ticketPrefix": ticket_prefix,
                    },
                }
            )
            assistant_msg = AssistantMessage(
                session_id=session.id,
                role=MessageRole.ASSISTANT.value,
                content=f"[拒答] {_REFUSAL['reason']}，转人工工单 {ticket_prefix}",
                message_id=message_id,
                first_frame_ms=first_frame_ms,
            )
            self.db.add(assistant_msg)
            await self.db.flush()
            ticket = AssistantTicket(
                user_id=session.user_id,
                session_id=session.id,
                message_id=assistant_msg.id,
                reason=_REFUSAL["reason"],
                handoff_queue=_REFUSAL["handoff_queue"],
                eta=_REFUSAL["eta"],
                ticket_prefix=ticket_prefix,
                status=TicketStatus.OPEN.value,
            )
            self.db.add(ticket)
            duration_ms = int((time.perf_counter() - started) * 1000)
            assistant_msg.duration_ms = duration_ms
            await self.db.commit()
            await yield_frame(
                {
                    "type": "done",
                    "stats": {"elapsedMs": duration_ms, "chars": 0},
                }
            )
            return

        corpus = _SCENARIO_CORPUS[scenario]

        for c in corpus["citations"]:
            await yield_frame({"type": "citation", "citation": c})

        answer = corpus["answer"]
        await yield_frame({"type": "delta", "text": answer})

        assistant_msg = AssistantMessage(
            session_id=session.id,
            role=MessageRole.ASSISTANT.value,
            content=answer,
            message_id=message_id,
            first_frame_ms=first_frame_ms,
        )
        self.db.add(assistant_msg)
        await self.db.flush()
        for c in corpus["citations"]:
            self.db.add(
                AssistantCitation(
                    message_id=assistant_msg.id,
                    doc_id=c["doc_id"],
                    anchor=c["anchor"],
                    title=c["title"],
                    snippet=c["snippet"],
                    score=c["score"],
                )
            )
        duration_ms = int((time.perf_counter() - started) * 1000)
        assistant_msg.duration_ms = duration_ms
        await self.db.commit()

        await yield_frame(
            {
                "type": "done",
                "stats": {"elapsedMs": duration_ms, "chars": len(answer)},
            }
        )

    # ------------------------------------------------------------------ tickets

    async def list_tickets(
        self, user_id: int, *, resolved: bool | None = None
    ) -> list[AssistantTicket]:
        stmt = select(AssistantTicket).where(AssistantTicket.user_id == user_id)
        if resolved is not None:
            status = TicketStatus.RESOLVED.value if resolved else TicketStatus.OPEN.value
            stmt = stmt.where(AssistantTicket.status == status)
        stmt = stmt.order_by(AssistantTicket.created_at.desc())
        result = await self.db.execute(stmt)
        return list(result.scalars())

    async def list_tickets_admin(self, *, resolved: bool | None = None) -> list[AssistantTicket]:
        stmt = select(AssistantTicket)
        if resolved is not None:
            status = TicketStatus.RESOLVED.value if resolved else TicketStatus.OPEN.value
            stmt = stmt.where(AssistantTicket.status == status)
        stmt = stmt.order_by(AssistantTicket.created_at.desc())
        result = await self.db.execute(stmt)
        return list(result.scalars())

    async def resolve_ticket(
        self,
        ticket_id: int,
        user_id: int,
        *,
        admin: bool = False,
    ) -> AssistantTicket | None:
        stmt = select(AssistantTicket)
        if not admin:
            stmt = stmt.where(AssistantTicket.user_id == user_id)
        result = await self.db.execute(stmt.where(AssistantTicket.id == ticket_id))
        ticket = result.scalar_one_or_none()
        if not ticket:
            return None
        ticket.status = TicketStatus.RESOLVED.value
        ticket.resolved_at = datetime.utcnow()
        await self.db.commit()
        await self.db.refresh(ticket)
        return ticket

    # ---------------------------------------------------------- knowledge_docs

    async def list_docs(self) -> list[KnowledgeDoc]:
        stmt = select(KnowledgeDoc).order_by(KnowledgeDoc.title)
        result = await self.db.execute(stmt)
        return list(result.scalars())

    async def get_doc(self, doc_id: str) -> KnowledgeDoc | None:
        stmt = select(KnowledgeDoc).where(KnowledgeDoc.doc_id == doc_id)
        result = await self.db.execute(stmt)
        return result.scalar_one_or_none()

    async def upsert_doc(
        self,
        *,
        source_type: str,
        source_id: str,
        doc_id: str,
        title: str,
        body: str,
        tags: str = "",
    ) -> KnowledgeDoc:
        stmt = select(KnowledgeDoc).where(
            KnowledgeDoc.source_type == source_type,
            KnowledgeDoc.source_id == source_id,
        )
        result = await self.db.execute(stmt)
        existing = result.scalar_one_or_none()
        if existing:
            existing.title = title
            existing.body = body
            existing.tags = tags
            await self.db.commit()
            await self.db.refresh(existing)
            return existing
        doc = KnowledgeDoc(
            source_type=source_type,
            source_id=source_id,
            doc_id=doc_id,
            title=title,
            body=body,
            tags=tags,
        )
        self.db.add(doc)
        await self.db.commit()
        await self.db.refresh(doc)
        return doc


# --- Helpers shared with router --------------------------------------------


def frame_to_sse(data: dict) -> bytes:
    """Serialize one frame to SSE bytes.  Matches the frontend parser contract."""
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n".encode()
