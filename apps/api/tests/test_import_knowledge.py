"""Test import_knowledge upserts PROJECT1_DOCS into KnowledgeDoc table."""

from __future__ import annotations

from sqlalchemy import select

from app.models.assistant import KnowledgeDoc
from app.models.diagnosis import Runbook
from app.services.assistant_service import AssistantService
from scripts import import_knowledge


async def test_import_knowledge_populates_docs(session_factory) -> None:
    # Seed runbooks first (project 2 domain).
    async with session_factory() as db:
        db.add_all(
            [
                Runbook(title="Runbook One", body="Step A then step B.", tags="test"),
                Runbook(title="Runbook Two", body="Diagnose node health.", tags="node"),
            ]
        )
        await db.commit()

    # Import runbooks via service.
    async with session_factory() as db:
        svc = AssistantService(db)
        result = await db.execute(select(Runbook))
        for rb in result.scalars():
            await svc.upsert_doc(
                source_type="runbook",
                source_id=str(rb.id),
                doc_id=f"runbook-{rb.id}",
                title=rb.title,
                body=rb.body,
                tags=rb.tags or "",
            )

    # Import inline project-1 docs.
    for p1 in import_knowledge.PROJECT1_DOCS:
        async with session_factory() as db:
            svc = AssistantService(db)
            await svc.upsert_doc(
                source_type="project1_doc",
                source_id=p1["source_id"],
                doc_id=p1["doc_id"],
                title=p1["title"],
                body=p1["body"],
                tags=p1["tags"],
            )

    # Verify.
    async with session_factory() as db:
        result = await db.execute(select(KnowledgeDoc.doc_id))
        doc_ids = {row[0] for row in result.all()}

    expected_p1 = {d["doc_id"] for d in import_knowledge.PROJECT1_DOCS}
    assert expected_p1.issubset(doc_ids)
    assert "runbook-1" in doc_ids
    assert "runbook-2" in doc_ids

    async with session_factory() as db:
        from sqlalchemy import func

        result = await db.execute(select(func.count(KnowledgeDoc.id)))
        total = result.scalar()
    assert total >= 8  # 2 runbooks + 6 p1 docs

    # Idempotent re-import keeps same total.
    for p1 in import_knowledge.PROJECT1_DOCS:
        async with session_factory() as db:
            svc = AssistantService(db)
            await svc.upsert_doc(
                source_type="project1_doc",
                source_id=p1["source_id"],
                doc_id=p1["doc_id"],
                title=p1["title"],
                body=p1["body"],
                tags=p1["tags"],
            )
    async with session_factory() as db:
        from sqlalchemy import func

        result = await db.execute(select(func.count(KnowledgeDoc.id)))
        assert result.scalar() == total
