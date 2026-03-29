"""
Interventions API — manuel müdahale endpoint'leri.

Endpoints:
  POST /api/v1/interventions/blacklist/{slug}   — market'ı kara listeye al
  POST /api/v1/interventions/whitelist/{slug}   — kara listeden çıkar
  POST /api/v1/interventions/pause              — sistemi duraklat
  POST /api/v1/interventions/resume             — sistemi devam ettir
  POST /api/v1/interventions/exit-only          — sadece çıkış modu
  POST /api/v1/interventions/emergency-stop     — tüm pozisyonları kapat
  GET  /api/v1/interventions/                   — müdahale geçmişi
  GET  /api/v1/interventions/flags              — sistem durum bayrakları
"""
from __future__ import annotations

from typing import Optional
from fastapi import APIRouter, Depends, Body
from sqlalchemy.ext.asyncio import AsyncSession

from app.services.intervention_service import (
    get_intervention_service,
    get_system_flags,
)
from app.storage.db import db_session

router = APIRouter(prefix="/interventions", tags=["interventions"])


# ── Yardımcı model ────────────────────────────────────────────────────────────

def _iv_to_dict(iv) -> dict:
    return {
        "id":               iv.id,
        "intervention_type":iv.intervention_type,
        "related_type":     iv.related_type,
        "related_id":       iv.related_id,
        "reason":           iv.reason,
        "priority":         iv.priority,
        "status":           iv.status,
        "action_taken":     iv.action_taken,
        "created_at":       iv.created_at.isoformat(),
        "resolved_at":      iv.resolved_at.isoformat() if iv.resolved_at else None,
    }


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/flags")
async def system_flags() -> dict:
    """Aktif sistem durum bayraklarını döner."""
    return get_system_flags()


@router.get("/")
async def list_interventions(
    limit:   int           = 50,
    session: AsyncSession  = Depends(db_session),
) -> list:
    """Son müdahaleleri listeler."""
    svc  = get_intervention_service()
    ivs  = await svc.get_history(session, limit=limit)
    return [_iv_to_dict(iv) for iv in ivs]


@router.post("/blacklist/{slug}")
async def blacklist_market(
    slug:    str,
    reason:  str           = Body("Kullanıcı tarafından kara listeye alındı", embed=True),
    session: AsyncSession  = Depends(db_session),
) -> dict:
    """Market'ı kara listeye alır — yeni sinyal üretilmez."""
    svc = get_intervention_service()
    iv  = await svc.blacklist_market(slug, reason, session)
    return {"message": f"'{slug}' kara listeye alındı", "intervention": _iv_to_dict(iv)}


@router.post("/whitelist/{slug}")
async def whitelist_market(
    slug:    str,
    reason:  str           = Body("Kullanıcı tarafından kara listeden çıkarıldı", embed=True),
    session: AsyncSession  = Depends(db_session),
) -> dict:
    """Market'ı kara listeden çıkarır."""
    svc = get_intervention_service()
    iv  = await svc.whitelist_market(slug, reason, session)
    return {"message": f"'{slug}' kara listeden çıkarıldı", "intervention": _iv_to_dict(iv)}


@router.post("/pause")
async def pause_system(
    reason:  str           = Body("Kullanıcı tarafından duraklatıldı", embed=True),
    session: AsyncSession  = Depends(db_session),
) -> dict:
    """Trading loop'u duraklat (safe_mode=True)."""
    svc = get_intervention_service()
    iv  = await svc.pause_system(reason, session)
    return {"message": "Sistem duraklatıldı", "intervention": _iv_to_dict(iv)}


@router.post("/resume")
async def resume_system(
    reason:  str           = Body("Kullanıcı tarafından devam ettirildi", embed=True),
    session: AsyncSession  = Depends(db_session),
) -> dict:
    """Sistemi devam ettirir (safe_mode=False)."""
    svc = get_intervention_service()
    iv  = await svc.resume_system(reason, session)
    return {"message": "Sistem devam ettirildi", "intervention": _iv_to_dict(iv)}


@router.post("/exit-only")
async def set_exit_only(
    enabled: bool          = Body(True, embed=True),
    reason:  str           = Body("Manuel exit-only modu", embed=True),
    session: AsyncSession  = Depends(db_session),
) -> dict:
    """Sadece çıkış modunu aç/kapat — yeni position açılmaz."""
    svc = get_intervention_service()
    iv  = await svc.set_exit_only(enabled, reason, session)
    state = "açıldı" if enabled else "kapatıldı"
    return {"message": f"Exit-only modu {state}", "intervention": _iv_to_dict(iv)}


@router.post("/emergency-stop")
async def emergency_stop(
    reason:  str           = Body("Acil durdurma", embed=True),
    session: AsyncSession  = Depends(db_session),
) -> dict:
    """
    Tüm açık pozisyonları kapat ve sistemi duraklat.
    Simüle edilmiş pozisyonlar anında kapatılır;
    live pozisyonlar için manuel müdahale gerekir.
    """
    svc    = get_intervention_service()
    result = await svc.emergency_stop(reason, session)
    return {"message": "Acil durdurma uygulandı", **result}
