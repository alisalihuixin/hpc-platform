"""API routers.  ``api_router`` is mounted under ``/api/v1``."""

from fastapi import APIRouter

from app.routers import (
    assistant,
    audit_logs,
    auth,
    diagnosis,
    groups,
    health,
    jobs,
    nodes,
    quotas,
    reports,
    telemetry,
    usage,
    users,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(users.router)
api_router.include_router(groups.router)
api_router.include_router(nodes.router)
api_router.include_router(quotas.router)
api_router.include_router(jobs.router)
api_router.include_router(usage.router)
api_router.include_router(reports.router)
api_router.include_router(audit_logs.router)
api_router.include_router(diagnosis.router)
api_router.include_router(telemetry.router)
api_router.include_router(assistant.router)

health_router = health.router

__all__ = ["api_router", "health_router"]
