"""Assistant API tests — SSE stream, sessions, tickets, knowledge_docs."""

from __future__ import annotations

import json

from app.models.assistant import MessageRole, TicketStatus
from app.services.assistant_service import (
    AssistantService,
    classify_prompt,
    frame_to_sse,
)

API = "/api/v1"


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
            email="assistant_admin@hpc.local",
            username="assistant_admin",
            full_name="Assistant Admin",
            hashed_password=sec.hash_password("admin12345"),
            roles=[admin_role],
        )
        user = User(
            email="assistant_user@hpc.local",
            username="assistant_user",
            full_name="Assistant User",
            hashed_password=sec.hash_password("user12345"),
            roles=[user_role],
        )
        db.add_all([admin, user])
        await db.commit()
        await db.refresh(admin)
        await db.refresh(user)
        return admin, user


# ------------------------------------------------------------------------- unit


def test_frame_to_sse_roundtrip() -> None:
    frame = {"type": "meta", "messageId": "abc123", "scenario": "scheduling"}
    raw = frame_to_sse(frame)
    assert raw == b'data: {"type": "meta", "messageId": "abc123", "scenario": "scheduling"}\n\n'


async def test_classify_prompt_scenarios() -> None:
    assert classify_prompt("能保证 24h 完成吗") == "refusal"
    assert classify_prompt("这个一定能跑通吗") == "refusal"
    assert classify_prompt("排队多久") == "scheduling"
    assert classify_prompt("GPU 卡时怎么计费") == "billing"
    assert classify_prompt("我配额快用完了") == "quota"
    assert classify_prompt("你能写诗吗") == "out-of-scope"


# ------------------------------------------------------------------ service CRUD


async def test_session_crud(session_factory, engine) -> None:
    _, user = await _create_users(engine)
    async with session_factory() as db:
        svc = AssistantService(db)
        s = await svc.create_session(user.id, title="测试会话")
        assert s.id is not None
        assert s.user_id == user.id
        assert s.title == "测试会话"

        sessions = await svc.list_sessions(user.id)
        assert len(sessions) == 1

        got = await svc.get_session(s.id, user.id)
        assert got and got.id == s.id

        assert await svc.get_session(s.id, user.id + 99999) is None

        assert await svc.delete_session(s.id, user.id) is True
        assert await svc.delete_session(s.id, user.id) is False


async def test_stream_normal_scenario_persists(session_factory, engine) -> None:
    from app.models.assistant import AssistantCitation

    _, user = await _create_users(engine)
    async with session_factory() as db:
        svc = AssistantService(db)
        s = await svc.create_session(user.id)
        frames: list[dict] = []

        async def _yield(f: dict) -> None:
            frames.append(f)

        await svc.stream_answer(s, "排队原因", yield_frame=_yield)

        types = [f["type"] for f in frames]
        assert types == ["meta", "citation", "citation", "delta", "done"]

        msgs = await svc.list_messages(s.id, user.id)
        assert len(msgs) == 2
        assert msgs[0].role == MessageRole.USER.value
        assert msgs[1].role == MessageRole.ASSISTANT.value
        # D21: TTFT is recorded on the assistant row and never fabricated.
        assert msgs[1].first_frame_ms is not None
        assert msgs[1].duration_ms is not None
        assert msgs[1].duration_ms >= msgs[1].first_frame_ms
        assert frames[-1]["stats"]["elapsedMs"] == msgs[1].duration_ms

        from sqlalchemy import select

        result = await db.execute(
            select(AssistantCitation).where(AssistantCitation.message_id == msgs[1].id)
        )
        cits = list(result.scalars())
        assert len(cits) == 2


async def test_stream_refusal_creates_ticket(session_factory, engine) -> None:
    _, user = await _create_users(engine)
    async with session_factory() as db:
        svc = AssistantService(db)
        s = await svc.create_session(user.id)
        frames: list[dict] = []

        async def _yield(f: dict) -> None:
            frames.append(f)

        await svc.stream_answer(s, "能保证吗", yield_frame=_yield)

        types = [f["type"] for f in frames]
        assert types == ["meta", "refusal", "done"]

        refusal = [f for f in frames if f["type"] == "refusal"][0]
        assert refusal["handoff"]["ticketPrefix"].startswith("SCH-")

        msgs = await svc.list_messages(s.id, user.id)
        assert len(msgs) == 2
        assert msgs[1].first_frame_ms is not None
        assert frames[-1]["stats"]["elapsedMs"] == msgs[1].duration_ms

        tickets = await svc.list_tickets(user.id)
        assert len(tickets) == 1
        assert tickets[0].ticket_prefix == refusal["handoff"]["ticketPrefix"]
        assert tickets[0].status == TicketStatus.OPEN.value


# ------------------------------------------------------------------- API routes


async def test_sessions_endpoints(client, engine) -> None:
    await _create_users(engine)
    headers = await _auth_headers(client, "assistant_user", "user12345")

    r = await client.post(
        f"{API}/assistant/sessions",
        json={"title": "API 测试"},
        headers=headers,
    )
    assert r.status_code == 200, r.text
    sid = r.json()["id"]

    r = await client.get(f"{API}/assistant/sessions", headers=headers)
    assert r.status_code == 200
    assert any(s["id"] == sid for s in r.json())

    r = await client.get(f"{API}/assistant/sessions/{sid}", headers=headers)
    assert r.status_code == 200
    assert r.json()["title"] == "API 测试"

    r = await client.delete(f"{API}/assistant/sessions/{sid}", headers=headers)
    assert r.status_code == 204

    r = await client.get(f"{API}/assistant/sessions/{sid}", headers=headers)
    assert r.status_code == 404


async def test_stream_scheduling_via_api(client, engine) -> None:
    await _create_users(engine)
    headers = await _auth_headers(client, "assistant_user", "user12345")

    async with client.stream(
        "POST",
        f"{API}/assistant/stream",
        json={"prompt": "排队原因"},
        headers=headers,
    ) as resp:
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers["content-type"]
        raw = (await resp.aread()).decode("utf-8")

    frames: list[dict] = []
    for chunk in raw.split("\n\n"):
        if chunk.startswith("data:"):
            frames.append(json.loads(chunk[5:].strip()))

    types = [f["type"] for f in frames]
    assert "meta" in types
    assert "citation" in types
    assert "delta" in types
    assert "done" in types

    r = await client.get(f"{API}/assistant/sessions", headers=headers)
    sessions = r.json()
    assert len(sessions) >= 1
    session_id = sessions[0]["id"]

    r = await client.get(f"{API}/assistant/sessions/{session_id}/messages", headers=headers)
    assert r.status_code == 200
    assert len(r.json()) == 2


async def test_stream_refusal_via_api(client, engine) -> None:
    await _create_users(engine)
    headers = await _auth_headers(client, "assistant_user", "user12345")

    async with client.stream(
        "POST",
        f"{API}/assistant/stream",
        json={"prompt": "能保证这个一定跑通吗"},
        headers=headers,
    ) as resp:
        raw = (await resp.aread()).decode("utf-8")

    frames: list[dict] = []
    for chunk in raw.split("\n\n"):
        if chunk.startswith("data:"):
            frames.append(json.loads(chunk[5:].strip()))

    types = [f["type"] for f in frames]
    assert "refusal" in types
    assert "done" in types

    refusal = [f for f in frames if f["type"] == "refusal"][0]
    prefix = refusal["handoff"]["ticketPrefix"]

    r = await client.get(f"{API}/assistant/tickets", headers=headers)
    assert r.status_code == 200
    assert any(t["ticket_prefix"] == prefix for t in r.json())


async def test_user_isolation(client, engine) -> None:
    await _create_users(engine)
    headers_user = await _auth_headers(client, "assistant_user", "user12345")
    headers_admin = await _auth_headers(client, "assistant_admin", "admin12345")

    r = await client.post(
        f"{API}/assistant/sessions",
        json={"title": "user A session"},
        headers=headers_user,
    )
    sid = r.json()["id"]

    r = await client.get(f"{API}/assistant/sessions/{sid}", headers=headers_admin)
    assert r.status_code == 404

    async with client.stream(
        "POST",
        f"{API}/assistant/stream",
        json={"prompt": "能保证吗"},
        headers=headers_user,
    ) as resp:
        raw = (await resp.aread()).decode("utf-8")
    assert "refusal" in raw

    r = await client.get(f"{API}/assistant/admin/tickets", headers=headers_admin)
    assert r.status_code == 200
    assert len(r.json()) >= 1

    r = await client.get(f"{API}/assistant/admin/tickets", headers=headers_user)
    assert r.status_code == 403


async def test_knowledge_docs_endpoints(client, session_factory, engine) -> None:
    _, user = await _create_users(engine)

    async with session_factory() as db:
        svc = AssistantService(db)
        await svc.upsert_doc(
            source_type="runbook",
            source_id="1",
            doc_id="scheduling",
            title="调度队列说明",
            body="集群有独立 FIFO 队列；优先级作业走 high-priority 队列。",
            tags="scheduling,队列",
        )

    headers = await _auth_headers(client, "assistant_user", "user12345")

    r = await client.get(f"{API}/assistant/docs", headers=headers)
    assert r.status_code == 200
    assert len(r.json()) == 1

    r = await client.get(f"{API}/assistant/docs/scheduling", headers=headers)
    assert r.status_code == 200
    assert r.json()["title"] == "调度队列说明"

    r = await client.get(f"{API}/assistant/docs/nonexistent", headers=headers)
    assert r.status_code == 404
