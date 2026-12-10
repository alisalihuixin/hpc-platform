"""Assistant (project 3) domain models.

Tables mirror the SSE contract declared in ``apps/assistant-web/shared/protocol.ts``
so the backend can drop in without any frontend change.

Flow: knowledge_docs is populated by ``scripts/import_knowledge.py`` (D16).
A user creates an assistant_session, sends messages; each assistant message
may have 0..N citations; a refusal creates an assistant_ticket.
"""

from __future__ import annotations

import enum
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class MessageRole(enum.StrEnum):
    USER = "user"
    ASSISTANT = "assistant"


class TicketStatus(enum.StrEnum):
    OPEN = "open"
    RESOLVED = "resolved"


class KnowledgeDoc(Base):
    """One knowledge-base document (imported from runbooks + project 1 docs).

    ``source_type`` tags where it came from so D16's import script can avoid
    duplicates when re-run.
    """

    __tablename__ = "knowledge_docs"
    __table_args__ = (Index("ix_knowledge_docs_source", "source_type", "source_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    #: "runbook" | "project1_doc" | "manual"
    source_type: Mapped[str] = mapped_column(String(32), index=True)
    #: ID in the originating source (e.g. runbook.id, or a md file path hash).
    source_id: Mapped[str] = mapped_column(String(255), index=True)
    doc_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    title: Mapped[str] = mapped_column(String(255), index=True)
    body: Mapped[str] = mapped_column(Text)
    tags: Mapped[str] = mapped_column(String(255), default="")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AssistantSession(Base):
    """One conversation thread owned by a user."""

    __tablename__ = "assistant_sessions"
    __table_args__ = (Index("ix_assistant_sessions_user_created", "user_id", "created_at"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    title: Mapped[str] = mapped_column(String(255), default="新对话")
    scenario: Mapped[str | None] = mapped_column(String(64), default=None)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class AssistantMessage(Base):
    """One turn inside a session."""

    __tablename__ = "assistant_messages"
    __table_args__ = (
        CheckConstraint(
            "role IN ('user', 'assistant')",
            name="ck_assistant_messages_role",
        ),
        Index("ix_assistant_messages_session", "session_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(
        ForeignKey("assistant_sessions.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(16))
    content: Mapped[str] = mapped_column(Text)
    #: Matches the SSE ``meta.message_id`` so the frontend can correlate.
    message_id: Mapped[str | None] = mapped_column(String(64), default=None, index=True)
    #: Request start -> first SSE frame.  Null for rows written before D21.
    first_frame_ms: Mapped[int | None] = mapped_column(Integer, default=None)
    #: Request start -> done frame; the two fields make TTFT visible in metrics.
    duration_ms: Mapped[int | None] = mapped_column(Integer, default=None)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AssistantCitation(Base):
    """One [n] citation attached to an assistant message."""

    __tablename__ = "assistant_citations"
    __table_args__ = (Index("ix_assistant_citations_message", "message_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(
        ForeignKey("assistant_messages.id", ondelete="CASCADE"), index=True
    )
    doc_id: Mapped[str] = mapped_column(String(64), index=True)
    anchor: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(255))
    snippet: Mapped[str] = mapped_column(Text)
    score: Mapped[float] = mapped_column(Float, default=0.0)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class AssistantTicket(Base):
    """One refusal escalated to human support."""

    __tablename__ = "assistant_tickets"
    __table_args__ = (
        CheckConstraint(
            "status IN ('open', 'resolved')",
            name="ck_assistant_tickets_status",
        ),
        Index("ix_assistant_tickets_user", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[int | None] = mapped_column(
        ForeignKey("assistant_sessions.id", ondelete="SET NULL"), default=None, index=True
    )
    message_id: Mapped[int | None] = mapped_column(
        ForeignKey("assistant_messages.id", ondelete="SET NULL"), default=None, index=True
    )
    reason: Mapped[str] = mapped_column(String(512))
    handoff_queue: Mapped[str] = mapped_column(String(64), default="hpc-assistant")
    eta: Mapped[str] = mapped_column(String(64), default="24h 内")
    ticket_prefix: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    status: Mapped[str] = mapped_column(String(16), default=TicketStatus.OPEN.value)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
