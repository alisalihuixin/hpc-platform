"""D19 tests — admin knowledge_doc CRUD + D21 metrics endpoint."""

from __future__ import annotations

from app.models.assistant import (
    AssistantCitation,
    AssistantMessage,
    AssistantSession,
    AssistantTicket,
    KnowledgeDoc,
)
from app.services.assistant_service import AssistantService
from scripts import import_knowledge

API = "/api/v1"


async def _seed_docs(session_factory) -> None:
    """Seed PROJECT1_DOCS so the admin UI has something to work with."""
    async with session_factory() as db:
        svc = AssistantService(db)
        for p1 in import_knowledge.PROJECT1_DOCS:
            await svc.upsert_doc(
                source_type="project1_doc",
                source_id=p1["source_id"],
                doc_id=p1["doc_id"],
                title=p1["title"],
                body=p1["body"],
                tags=p1["tags"],
            )


async def _auth_headers(client, username: str, password: str) -> dict[str, str]:
    r = await client.post(
        f"{API}/auth/login",
        json={"username": username, "password": password},
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def _create_users(engine) -> tuple:
    from sqlalchemy.ext.asyncio import AsyncSession

    import app.core.security as sec
    from app.models.role import Role
    from app.models.user import User

    async with AsyncSession(engine) as db:
        admin_role = Role(name="admin", description="Platform admin")
        user_role = Role(name="user", description="Standard user")
        db.add_all([admin_role, user_role])
        await db.flush()
        admin = User(
            email="adm@hpc.local",
            username="adm",
            full_name="Admin",
            hashed_password=sec.hash_password("x"),
            roles=[admin_role],
        )
        user = User(
            email="u@hpc.local",
            username="u",
            full_name="User",
            hashed_password=sec.hash_password("x"),
            roles=[user_role],
        )
        db.add_all([admin, user])
        await db.commit()
        await db.refresh(admin)
        await db.refresh(user)
        return admin, user


async def test_admin_create_doc(client, session_factory, engine) -> None:
    _, _ = await _create_users(engine)
    h = await _auth_headers(client, "adm", "x")
    r = await client.post(
        f"{API}/assistant/admin/docs",
        json={
            "source_type": "manual",
            "source_id": "api-test-1",
            "doc_id": "api-test-1",
            "title": "Admin 新建测试",
            "body": "第一段。\n\n第二段。",
            "tags": "测试,admin",
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["doc_id"] == "api-test-1"
    assert body["title"] == "Admin 新建测试"


async def test_admin_update_and_delete_doc(client, session_factory, engine) -> None:
    async with session_factory() as db:
        d = KnowledgeDoc(
            source_type="manual",
            source_id="d2",
            doc_id="d2",
            title="原标题",
            body="body",
            tags="t",
        )
        db.add(d)
        await db.commit()
        await db.refresh(d)
    _, _ = await _create_users(engine)
    h = await _auth_headers(client, "adm", "x")

    # update
    r = await client.put(
        f"{API}/assistant/admin/docs/d2",
        json={"title": "新标题", "tags": "u"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["title"] == "新标题"
    assert r.json()["tags"] == "u"

    # delete
    r = await client.delete(f"{API}/assistant/admin/docs/d2", headers=h)
    assert r.status_code == 204
    r = await client.get(f"{API}/assistant/docs/d2", headers=h)
    assert r.status_code == 404


async def test_non_admin_cannot_write_docs(client, session_factory, engine) -> None:
    async with session_factory() as db:
        d = KnowledgeDoc(
            source_type="manual",
            source_id="d3",
            doc_id="d3",
            title="原标题",
            body="body",
            tags="t",
        )
        db.add(d)
        await db.commit()
    _, _ = await _create_users(engine)
    h = await _auth_headers(client, "u", "x")
    r = await client.post(
        f"{API}/assistant/admin/docs",
        json={
            "source_type": "m",
            "source_id": "x",
            "doc_id": "x",
            "title": "t",
            "body": "b",
            "tags": "",
        },
        headers=h,
    )
    assert r.status_code == 403
    r = await client.put(
        f"{API}/assistant/admin/docs/d3",
        json={"title": "hacked"},
        headers=h,
    )
    assert r.status_code == 403


async def _seed_metrics(session_factory, user_id: int) -> None:
    """4 assistant turns, 3 citations, 1 refusal -> known rates for D21."""
    async with session_factory() as db:
        session = AssistantSession(user_id=user_id, title="指标口径")
        db.add(session)
        await db.flush()

        db.add_all(
            [
                AssistantMessage(session_id=session.id, role="user", content=f"q{index}")
                for index in range(4)
            ]
        )
        assistants = [
            AssistantMessage(
                session_id=session.id,
                role="assistant",
                content=f"a{index}",
                first_frame_ms=value,
                duration_ms=value + 50,
            )
            for index, value in enumerate((100, 200, 300, 400))
        ]
        db.add_all(assistants)
        await db.flush()

        db.add_all(
            [
                AssistantCitation(
                    message_id=assistants[0].id,
                    doc_id="scheduling",
                    anchor="p-1",
                    title="调度",
                    snippet="调度说明",
                    score=0.9,
                ),
                AssistantCitation(
                    message_id=assistants[0].id,
                    doc_id="scheduling",
                    anchor="p-2",
                    title="调度",
                    snippet="调度补充",
                    score=0.8,
                ),
                AssistantCitation(
                    message_id=assistants[1].id,
                    doc_id="billing",
                    anchor="p-1",
                    title="计费",
                    snippet="计费说明",
                    score=0.7,
                ),
                AssistantTicket(
                    user_id=user_id,
                    session_id=session.id,
                    message_id=assistants[2].id,
                    reason="超出知识范围",
                    ticket_prefix="SCH-TEST-001",
                ),
            ]
        )
        await db.commit()


async def test_admin_metrics_counts_and_rates(client, session_factory, engine) -> None:
    _, user = await _create_users(engine)
    await _seed_metrics(session_factory, user.id)
    h = await _auth_headers(client, "adm", "x")

    r = await client.get(f"{API}/assistant/admin/metrics", headers=h)

    assert r.status_code == 200, r.text
    body = r.json()
    assert body["sessions_total"] == 1
    assert body["messages_total"] == 8
    assert body["assistant_messages_total"] == 4
    assert body["citations_total"] == 3
    assert body["tickets_total"] == 1
    assert body["tickets_open"] == 1
    # 1 refusal / 4 assistant turns; 2 of 4 answers carry at least one citation.
    assert body["refusal_rate"] == 0.25
    assert body["citation_coverage"] == 0.5
    # Nearest-rank over (100, 200, 300, 400).
    assert body["first_frame_p50_ms"] == 200.0
    assert body["first_frame_p95_ms"] == 400.0
    assert body["top_docs"] == [
        {"doc_id": "scheduling", "title": "scheduling", "citations": 2},
        {"doc_id": "billing", "title": "billing", "citations": 1},
    ]


async def test_metrics_is_admin_only(client, engine) -> None:
    _, _ = await _create_users(engine)

    anonymous = await client.get(f"{API}/assistant/admin/metrics")
    assert anonymous.status_code == 401

    h = await _auth_headers(client, "u", "x")
    forbidden = await client.get(f"{API}/assistant/admin/metrics", headers=h)
    assert forbidden.status_code == 403
