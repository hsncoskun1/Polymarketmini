"""
/api/v1/signals endpoint'leri — üretilen sinyallerin görüntülenmesi ve tetiklenmesi.

GET  /api/v1/signals/            — Son N sinyali listele
GET  /api/v1/signals/{id}        — Tek sinyal detayı
GET  /api/v1/signals/stats       — Özet istatistikler
POST /api/v1/signals/evaluate    — Manuel sinyal değerlendirmesi tetikle
GET  /api/v1/signals/profiles    — Mevcut strateji profilleri
"""
from __future__ import annotations

import logging
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.storage.db import db_session
from app.storage.models.signal import Signal
from app.strategy.profiles import list_profiles, get_profile
from app.strategy.engine import get_strategy_engine
from app.collectors.polymarket.registry import get_market_registry

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/signals", tags=["signals"])


# ---------------------------------------------------------------------------
# Yardımcı — Signal satırını dict'e çevir
# ---------------------------------------------------------------------------

def _signal_to_dict(s: Signal) -> dict:
    return {
        "id":                    s.id,
        "market_id":             s.market_id,
        "signal_key":            s.signal_key,
        "signal_time":           s.signal_time.isoformat() if s.signal_time else None,
        "side":                  s.side,
        "final_decision":        s.final_decision,
        "confidence_score":      s.confidence_score,
        "reject_reason":         s.reject_reason,
        "probability_passed":    s.probability_passed,
        "time_window_passed":    s.time_window_passed,
        "spread_passed":         s.spread_passed,
        "liquidity_passed":      s.liquidity_passed,
        "duplicate_guard_passed":s.duplicate_guard_passed,
        "cooldown_passed":       s.cooldown_passed,
        "external_delta_passed": s.external_delta_passed,
        "created_at":            s.created_at.isoformat() if s.created_at else None,
    }


# ---------------------------------------------------------------------------
# Endpoint'ler
# ---------------------------------------------------------------------------

@router.get("/profiles", summary="Mevcut strateji profilleri")
async def get_profiles():
    """Sistemdeki tüm strateji profillerini listeler."""
    return {"profiles": list_profiles()}


@router.get("/stats", summary="Sinyal istatistikleri")
async def signal_stats(
    session: AsyncSession = Depends(db_session),
):
    """Karar dağılımı ve özet istatistikler."""
    total_q   = await session.scalar(select(func.count()).select_from(Signal))
    buy_q     = await session.scalar(
        select(func.count()).select_from(Signal).where(Signal.final_decision == "BUY")
    )
    reject_q  = await session.scalar(
        select(func.count()).select_from(Signal).where(Signal.final_decision == "REJECT")
    )
    skip_q    = await session.scalar(
        select(func.count()).select_from(Signal).where(Signal.final_decision == "SKIP")
    )

    # Ortalama confidence
    avg_conf = await session.scalar(
        select(func.avg(Signal.confidence_score)).select_from(Signal)
    )

    return {
        "total":           total_q or 0,
        "buy":             buy_q   or 0,
        "reject":          reject_q or 0,
        "skip":            skip_q  or 0,
        "avg_confidence":  round(float(avg_conf or 0.0), 4),
    }


@router.get("/", summary="Son sinyaller")
async def list_signals(
    limit:    int = Query(50, ge=1, le=500),
    offset:   int = Query(0,  ge=0),
    decision: Optional[str] = Query(None, description="BUY / REJECT / SKIP"),
    market:   Optional[str] = Query(None, description="Market slug filtresi"),
    session:  AsyncSession  = Depends(db_session),
):
    """Son sinyalleri sayfalı olarak döner."""
    q = select(Signal).order_by(desc(Signal.signal_time))

    if decision:
        q = q.where(Signal.final_decision == decision.upper())
    if market:
        q = q.where(Signal.market_id == market)

    q = q.offset(offset).limit(limit)
    result = await session.execute(q)
    signals = result.scalars().all()

    return {
        "count":   len(signals),
        "offset":  offset,
        "limit":   limit,
        "signals": [_signal_to_dict(s) for s in signals],
    }


@router.get("/{signal_id}", summary="Tek sinyal detayı")
async def get_signal(
    signal_id: int,
    session:   AsyncSession = Depends(db_session),
):
    """Belirtilen ID'ye sahip sinyalin tüm detaylarını döner."""
    sig = await session.get(Signal, signal_id)
    if sig is None:
        raise HTTPException(status_code=404, detail="Sinyal bulunamadı")
    return _signal_to_dict(sig)


@router.post("/evaluate", summary="Manuel sinyal değerlendirmesi")
async def evaluate_signal(
    slug:         str = Query(..., description="Market slug"),
    profile_name: str = Query("last_minute_high_prob", description="Strateji profili adı"),
    session:      AsyncSession = Depends(db_session),
):
    """
    Belirtilen market için anlık sinyal değerlendirmesi yapar.
    Sonucu DB'ye kaydeder ve kural detaylarını döner.

    Bu endpoint test ve dashboard için kullanılır.
    Gerçek ticaret döngüsü engine.evaluate() metodunu direkt çağırır.
    """
    registry = get_market_registry()
    state    = registry.get_state(slug)

    if state is None:
        raise HTTPException(
            status_code=404,
            detail=f"Market registry'de bulunamadı: {slug}",
        )

    # Profil varlığını kontrol et
    profile = get_profile(profile_name)

    engine  = get_strategy_engine()
    scoring = await engine.evaluate(
        state=state,
        session=session,
        profile_name=profile.name,
    )

    return {
        "slug":             slug,
        "profile":          profile.name,
        "decision":         scoring.decision.value,
        "confidence_score": scoring.confidence_score,
        "reject_reason":    scoring.reject_reason,
        "total_rules":      scoring.total_rules,
        "passed_rules":     scoring.passed_rules,
        "failed_rules":     scoring.failed_rules,
        "required_failed":  scoring.required_failed,
        "rule_results": [
            {
                "rule":          r.rule_name,
                "passed":        r.passed,
                "required":      r.required,
                "weight":        r.weight,
                "reject_reason": r.reject_reason,
                "detail":        r.detail,
            }
            for r in scoring.rule_results
        ],
    }
