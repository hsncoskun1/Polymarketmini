"""
/health endpoint — sistem sağlık durumunu döner.
"""
from __future__ import annotations

import time

from fastapi import APIRouter

from app.api.schemas.health import HealthResponse, ServiceHealth
from app.core.config import get_settings
from app.core.utils import utcnow
from app.storage.db import get_engine

router = APIRouter(tags=["health"])

_START_TIME = time.monotonic()


@router.get("/health", response_model=HealthResponse, summary="Sistem sağlık kontrolü")
async def health_check() -> HealthResponse:
    """
    Sistem bileşenlerinin sağlık durumunu döner.
    Dashboard ve izleme araçları için kullanılır.
    """
    settings = get_settings()
    services: list[ServiceHealth] = []

    # ── DB sağlık kontrolü ─────────────────────────────────────────────────
    db_status = "unhealthy"
    db_latency = None
    try:
        engine = get_engine()
        t0 = time.monotonic()
        async with engine.connect() as conn:
            await conn.execute(__import__("sqlalchemy", fromlist=["text"]).text("SELECT 1"))
        db_latency = round((time.monotonic() - t0) * 1000, 2)
        db_status = "healthy"
    except Exception as exc:
        db_detail = str(exc)[:120]
        services.append(ServiceHealth(name="database", status="unhealthy", detail=db_detail))
    else:
        services.append(
            ServiceHealth(name="database", status=db_status, latency_ms=db_latency)
        )

    # ── Genel durum ────────────────────────────────────────────────────────
    all_healthy = all(s.status == "healthy" for s in services)
    any_unhealthy = any(s.status == "unhealthy" for s in services)
    overall = "healthy" if all_healthy else ("unhealthy" if any_unhealthy else "degraded")

    return HealthResponse(
        status=overall,
        version=settings.app_version,
        environment=settings.environment,
        timestamp=utcnow(),
        uptime_sec=round(time.monotonic() - _START_TIME, 1),
        simulation_mode=settings.simulation_mode,
        services=services,
        summary={
            "has_trade_credentials": settings.has_trade_credentials,
            "safe_mode": settings.safe_mode,
            "manual_approval_mode": settings.manual_approval_mode,
        },
    )
