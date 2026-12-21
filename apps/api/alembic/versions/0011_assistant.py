"""assistant - 智能助手会话/消息/引用/工单/知识库

Revision ID: 0011_assistant
Revises: 0010_telemetry
Create Date: 2026-12-01
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011_assistant"
down_revision: str | None = "0010_telemetry"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1) knowledge_docs — 原文库（D16 导入脚本会灌入）
    op.create_table(
        "knowledge_docs",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("source_type", sa.String(length=32), nullable=False),
        sa.Column("source_id", sa.String(length=255), nullable=False),
        sa.Column("doc_id", sa.String(length=64), unique=True, nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("tags", sa.String(length=255), server_default="", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_knowledge_docs_source",
        "knowledge_docs",
        ["source_type", "source_id"],
    )
    op.create_index(
        "ix_knowledge_docs_title",
        "knowledge_docs",
        ["title"],
    )

    # 2) assistant_sessions
    op.create_table(
        "assistant_sessions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(length=255), server_default="新对话", nullable=False),
        sa.Column("scenario", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_assistant_sessions_user_created",
        "assistant_sessions",
        ["user_id", "created_at"],
    )
    # Auto-update updated_at on any change.  PostgreSQL only: plpgsql does not
    # exist on SQLite, where the ORM ``onupdate`` covers the same behaviour.
    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            sa.text(
                """
                CREATE OR REPLACE FUNCTION set_updated_at_assistant_sessions()
                RETURNS trigger AS $$
                BEGIN
                    NEW.updated_at = NOW();
                    RETURN NEW;
                END;
                $$ LANGUAGE plpgsql;
                """
            ).execution_options(is_prepared=False)
        )
        op.execute(
            sa.text(
                """
                CREATE TRIGGER trg_assistant_sessions_updated_at
                BEFORE UPDATE ON assistant_sessions
                FOR EACH ROW
                EXECUTE FUNCTION set_updated_at_assistant_sessions();
                """
            ).execution_options(is_prepared=False)
        )

    # 3) assistant_messages
    op.create_table(
        "assistant_messages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "session_id",
            sa.Integer(),
            sa.ForeignKey("assistant_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("message_id", sa.String(length=64), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.CheckConstraint(
            "role IN ('user', 'assistant')",
            name="ck_assistant_messages_role",
        ),
    )
    op.create_index(
        "ix_assistant_messages_session",
        "assistant_messages",
        ["session_id", "created_at"],
    )
    op.create_index(
        "ix_assistant_messages_message_id",
        "assistant_messages",
        ["message_id"],
    )

    # 4) assistant_citations
    op.create_table(
        "assistant_citations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "message_id",
            sa.Integer(),
            sa.ForeignKey("assistant_messages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("doc_id", sa.String(length=64), nullable=False),
        sa.Column("anchor", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=255), nullable=False),
        sa.Column("snippet", sa.Text(), nullable=False),
        sa.Column("score", sa.Float(), server_default="0", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
    )
    op.create_index(
        "ix_assistant_citations_message",
        "assistant_citations",
        ["message_id"],
    )
    op.create_index(
        "ix_assistant_citations_doc_id",
        "assistant_citations",
        ["doc_id"],
    )

    # 5) assistant_tickets
    op.create_table(
        "assistant_tickets",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "user_id",
            sa.Integer(),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "session_id",
            sa.Integer(),
            sa.ForeignKey("assistant_sessions.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "message_id",
            sa.Integer(),
            sa.ForeignKey("assistant_messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("reason", sa.String(length=512), nullable=False),
        sa.Column("handoff_queue", sa.String(length=64),
                  server_default="hpc-assistant", nullable=False),
        sa.Column("eta", sa.String(length=64), server_default="24h 内", nullable=False),
        sa.Column("ticket_prefix", sa.String(length=64), unique=True, nullable=False),
        sa.Column("status", sa.String(length=16), server_default="open", nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.now(),
            nullable=False,
        ),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('open', 'resolved')",
            name="ck_assistant_tickets_status",
        ),
    )
    op.create_index(
        "ix_assistant_tickets_user",
        "assistant_tickets",
        ["user_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_assistant_tickets_user", table_name="assistant_tickets")
    op.drop_table("assistant_tickets")

    op.drop_index("ix_assistant_citations_doc_id", table_name="assistant_citations")
    op.drop_index("ix_assistant_citations_message", table_name="assistant_citations")
    op.drop_table("assistant_citations")

    op.drop_index("ix_assistant_messages_message_id", table_name="assistant_messages")
    op.drop_index("ix_assistant_messages_session", table_name="assistant_messages")
    op.drop_table("assistant_messages")

    if op.get_bind().dialect.name == "postgresql":
        op.execute(
            sa.text(
                "DROP TRIGGER IF EXISTS trg_assistant_sessions_updated_at "
                "ON assistant_sessions;"
            ).execution_options(is_prepared=False)
        )
        op.execute(
            sa.text("DROP FUNCTION IF EXISTS set_updated_at_assistant_sessions();")
            .execution_options(is_prepared=False)
        )
    op.drop_index("ix_assistant_sessions_user_created", table_name="assistant_sessions")
    op.drop_table("assistant_sessions")

    op.drop_index("ix_knowledge_docs_title", table_name="knowledge_docs")
    op.drop_index("ix_knowledge_docs_source", table_name="knowledge_docs")
    op.drop_table("knowledge_docs")
