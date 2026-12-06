"""Import knowledge base docs into ``knowledge_docs`` for the assistant.

Sources:
- Existing ``runbooks`` table (diagnosis domain)
- Inline snippets for project 1 docs (scheduling, billing, quota, gpu-rates,
  group-limits) until those get full Markdown files

Usage:
    uv run python scripts/import_knowledge.py          # run with current DB_URL
    DATABASE_URL=sqlite+aiosqlite:////tmp/t.db uv run python scripts/import_knowledge.py
"""

from __future__ import annotations

import asyncio
import os

os.environ.setdefault("ENV", "dev")
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://hpc:hpc@localhost:5432/hpc")

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.models.assistant import KnowledgeDoc  # noqa: E402
from app.models.diagnosis import Runbook  # noqa: E402
from app.services.assistant_service import AssistantService  # noqa: E402

# --- Inline project-1 docs (will be replaced by Markdown import later) --------

PROJECT1_DOCS = [
    {
        "source_id": "p1-scheduling",
        "doc_id": "scheduling",
        "title": "调度队列说明",
        "body": (
            "超算中心采用多层队列调度：debug 队列单作业最长 30 分钟，"
            "normal 队列最长 72 小时，long 队列需提前申请。"
            "同一用户在同一队列并发运行作业数不超过 2。\n\n"
            "排队时长主要受三方面影响：目标 GPU 型号的空闲卡数、"
            "所属组剩余配额、以及队列内优先级更高的作业数量。"
        ),
        "tags": "scheduling,队列",
    },
    {
        "source_id": "p1-job-lifecycle",
        "doc_id": "job-lifecycle",
        "title": "作业生命周期与排队原因排查",
        "body": (
            "作业生命周期：PENDING → QUEUED → RUNNING → SUCCEEDED/FAILED/CANCELLED。\n\n"
            "常见排队原因排查步骤：\n"
            "1. 检查目标 GPU 型号当前空闲卡数\n"
            "2. 检查所属 group 的剩余配额\n"
            "3. 检查队列内是否有更高优先级作业\n"
            "4. 检查节点健康状态（schedulable=True）"
        ),
        "tags": "scheduling,排查",
    },
    {
        "source_id": "p1-billing",
        "doc_id": "billing",
        "title": "计费模型与账单查询",
        "body": (
            "超算中心按 GPU·小时计费，统计粒度为每分钟。\n\n"
            "计费单位 = 实际运行的 GPU 数量 × 运行时长（小时）。"
            "系统每小时自动结算一次，生成月度账单。"
        ),
        "tags": "billing,计费",
    },
    {
        "source_id": "p1-gpu-rates",
        "doc_id": "gpu-rates",
        "title": "GPU 卡时单价表",
        "body": (
            "当前 GPU 型号卡时单价（元/GPU·小时）：\n"
            "- A100-80G: 16.0\n"
            "- A100-40G: 13.0\n"
            "- V100-32G: 12.0\n"
            "- A10: 10.0\n"
            "- H100-80G: 28.0\n\n"
            "价格按季度调整，以最新公告为准。"
        ),
        "tags": "billing,gpu",
    },
    {
        "source_id": "p1-quota",
        "doc_id": "quota",
        "title": "用户与组配额说明",
        "body": (
            "每个用户和用户组都有月度 GPU·小时配额。"
            "配额在每月 1 日 00:00 自动重置。\n\n"
            "超出配额后作业会被拒绝提交。"
            "如需临时扩容，请联系运维组申请。"
        ),
        "tags": "quota,配额",
    },
    {
        "source_id": "p1-group-limits",
        "doc_id": "group-limits",
        "title": "用户组并发与资源限制",
        "body": (
            "用户组级别的并发和资源限制：\n"
            "- 最大并发作业数：每组 20\n"
            "- 单作业最大 GPU 数：A100 集群 64，V100 集群 32\n"
            "- 单作业最大运行时长：normal 队列 72h，long 队列 168h\n\n"
            "管理员可在组管理页面灵活配置。"
        ),
        "tags": "quota,用户组",
    },
]


async def run() -> None:
    eng = create_async_engine(settings.database_url, echo=False)
    factory = async_sessionmaker(eng, class_=AsyncSession, expire_on_commit=False)

    imported = 0

    # --- runbooks ---
    async with factory() as db:
        result = await db.execute(select(Runbook))
        for rb in result.scalars():
            doc_id = f"runbook-{rb.id}"
            async with factory() as db_inner:
                svc = AssistantService(db_inner)
                await svc.upsert_doc(
                    source_type="runbook",
                    source_id=str(rb.id),
                    doc_id=doc_id,
                    title=rb.title,
                    body=rb.body,
                    tags=rb.tags or "",
                )
            imported += 1

    # --- project-1 inline docs ---
    for p1 in PROJECT1_DOCS:
        async with factory() as db:
            svc = AssistantService(db)
            await svc.upsert_doc(
                source_type="project1_doc",
                source_id=p1["source_id"],
                doc_id=p1["doc_id"],
                title=p1["title"],
                body=p1["body"],
                tags=p1["tags"],
            )
        imported += 1

    # --- final count ---
    async with factory() as db:
        from sqlalchemy import func

        result = await db.execute(select(func.count(KnowledgeDoc.id)))
        total = result.scalar()

    print(f"Imported {imported} docs. Total in knowledge_docs: {total}")
    await eng.dispose()


if __name__ == "__main__":
    asyncio.run(run())
