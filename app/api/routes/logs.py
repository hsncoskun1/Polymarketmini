"""
Logs API — sistem logları ve trade audit trail sorgulama.

Endpoints:
  GET /api/v1/logs/system            — sistem logları (filtreli)
  GET /api/v1/logs/audit             — trade audit trail
  GET /api/v1/logs/health-metrics    — sağlık metrikleri
  GET /api/v1/logs/health-snapshot   — son anlık sağlık durumu
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.log_service import get_log_service
from app.services.health_service import get_health_service
from app.storage.db import db_session
from app.storage.models.intervention import HealthMetric

router = APIRouter(prefix="/logs", tags=["logs"])


# ── Yardımcılar ───────────────────────────────────────────────────────────────

def _syslog_to_dict(log) -> dict:
    return {
        "id":         log.id,
        "level":      log.level,
        "category":   log.category,
        "event_name": log.event_name,
        "message":    log.message,
        "created_at": log.created_at.isoformat(),
    }


def _audit_to_dict(entry) -> dict:
    import json
    return {
        "id":           entry.id,
        "stage":        entry.stage,
        "action":       entry.action,
        "result":       entry.result,
        "related_type": entry.related_type,
        "related_id":   entry.related_id,
        "detail":       json.loads(entry.detail_json) if entry.detail_json else None,
        "created_at":   entry.created_at.isoformat(),
    }


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/system")
async def system_logs(
    level:    Optional[str] = Query(None, description="DEBUG/INFO/WARNING/ERROR/CRITICAL"),
    category: Optional[str] = Query(None, description="Kategori filtresi"),
    limit:    int           = Query(100, ge=1, le=1000),
    session:  AsyncSession  = Depends(db_session),
) -> list:
    """Sistem loglarını filtreli listeler (en yeni önce)."""
    svc  = get_log_service()
    logs = await svc.query_system_logs(session, level=level, category=category, limit=limit)
    return [_syslog_to_dict(log) for log in logs]


@router.get("/audit")
async def audit_logs(
    stage:    Optional[str] = Query(None, description="signal/risk/order/position/exit"),
    result:   Optional[str] = Query(None, description="pass/fail/info/skip"),
    related_id: Optional[str] = Query(None, description="İlgili ID (market slug, order ID vb.)"),
    limit:    int           = Query(100, ge=1, le=1000),
    session:  AsyncSession  = Depends(db_session),
) -> list:
    """Trade audit trail'i filtreli listeler."""
    svc     = get_log_service()
    entries = await svc.query_audit_logs(
        session,
        stage         = stage,
        result_filter = result,
        related_id    = related_id,
        limit         = limit,
    )
    return [_audit_to_dict(e) for e in entries]


@router.get("/health-metrics")
async def health_metrics(
    metric_name: Optional[str] = Query(None, description="Metrik adı filtresi"),
    limit:       int           = Query(200, ge=1, le=5000),
    session:     AsyncSession  = Depends(db_session),
) -> list:
    """Sağlık metriklerini listeler."""
    q = select(HealthMetric).order_by(desc(HealthMetric.recorded_at)).limit(limit)
    if metric_name:
        q = q.where(HealthMetric.metric_name == metric_name)
    result = await session.execute(q)
    metrics = result.scalars().all()

    return [
        {
            "id":           m.id,
            "metric_name":  m.metric_name,
            "metric_value": m.metric_value,
            "unit":         m.unit,
            "recorded_at":  m.recorded_at.isoformat(),
        }
        for m in metrics
    ]


@router.get("/health-snapshot")
async def health_snapshot() -> dict:
    """Son anlık sağlık durumunu döner (yeni kontrol yapmaz)."""
    svc  = get_health_service()
    snap = svc.get_last_snapshot()

    if snap is None:
        return {"message": "Henüz health check yapılmadı", "snapshot": None}

    return {"snapshot": snap.as_dict()}


@router.post("/health-check")
async def run_health_check() -> dict:
    """Anlık sağlık kontrolü başlatır ve sonucu döner."""
    svc  = get_health_service()
    snap = await svc.check_now()
    return {"snapshot": snap.as_dict()}
