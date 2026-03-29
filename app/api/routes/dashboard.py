"""
Dashboard API — tek çağrıyla tam sistem durumu.

GET /api/v1/dashboard — aşağıdaki verileri birleştirir:
  • Sistem bayrakları (safe_mode, exit_only_mode, simulation_mode)
  • Trading loop + position tracker istatistikleri
  • Market registry özeti (toplam, tradeable, kara liste)
  • Pozisyon özeti (açık sayısı, bugünkü P&L, toplam P&L)
  • Son 10 sinyal
  • Son 10 emir
  • Son 5 müdahale
"""
from __future__ import annotations

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.collectors.polymarket.registry import get_market_registry
from app.core.config import get_settings
from app.services.intervention_service import get_system_flags
from app.storage.db import db_session
from app.storage.models.intervention import Intervention
from app.storage.models.order import Order
from app.storage.models.position import Position
from app.storage.models.signal import Signal
from app.trading.loop import get_trading_loop
from app.trading.position_tracker import get_position_tracker

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("")
@router.get("/")
async def dashboard(
    session: AsyncSession = Depends(db_session),
) -> dict:
    """Tam sistem durumu — dashboard için tek endpoint."""

    settings = get_settings()
    now      = datetime.now(timezone.utc)
    today    = now.replace(hour=0, minute=0, second=0, microsecond=0)

    # ── Sistem bayrakları ─────────────────────────────────────────────
    flags = get_system_flags()
    system = {
        "simulation_mode":  settings.simulation_mode,
        "safe_mode":        flags["safe_mode"] or settings.safe_mode,
        "exit_only_mode":   flags["exit_only_mode"],
        "has_credentials":  settings.has_trade_credentials,
        "environment":      settings.environment,
        "app_version":      settings.app_version,
        "server_time_utc":  now.isoformat(),
    }

    # ── Loop istatistikleri ───────────────────────────────────────────
    loop_stats    = get_trading_loop().stats.as_dict()
    tracker_stats = get_position_tracker().stats.as_dict()

    # ── Market registry ───────────────────────────────────────────────
    registry = get_market_registry().dashboard_summary()

    # ── Pozisyon özeti ────────────────────────────────────────────────
    open_count = await session.scalar(
        select(func.count()).select_from(Position).where(Position.status == "open")
    ) or 0

    today_pnl = await session.scalar(
        select(func.coalesce(func.sum(Position.realized_pnl), 0.0)).where(
            Position.exit_time >= today,
            Position.status == "closed",
        )
    ) or 0.0

    total_pnl = await session.scalar(
        select(func.coalesce(func.sum(Position.realized_pnl), 0.0)).where(
            Position.status == "closed"
        )
    ) or 0.0

    unrealized = await session.scalar(
        select(func.coalesce(func.sum(Position.unrealized_pnl), 0.0)).where(
            Position.status == "open"
        )
    ) or 0.0

    wins = await session.scalar(
        select(func.count()).select_from(Position).where(
            Position.status == "closed", Position.realized_pnl > 0
        )
    ) or 0

    losses = await session.scalar(
        select(func.count()).select_from(Position).where(
            Position.status == "closed", Position.realized_pnl <= 0
        )
    ) or 0

    positions_summary = {
        "open_count":       open_count,
        "today_pnl":        round(float(today_pnl), 4),
        "total_realized_pnl": round(float(total_pnl), 4),
        "total_unrealized_pnl": round(float(unrealized), 4),
        "wins":             wins,
        "losses":           losses,
        "win_rate":         round(wins / (wins + losses), 3) if (wins + losses) > 0 else 0.0,
    }

    # ── Bugünkü emir özeti ────────────────────────────────────────────
    today_orders = await session.scalar(
        select(func.count()).select_from(Order).where(Order.created_at >= today)
    ) or 0

    today_filled = await session.scalar(
        select(func.count()).select_from(Order).where(
            Order.created_at >= today, Order.status == "filled"
        )
    ) or 0

    orders_summary = {
        "today_total":  today_orders,
        "today_filled": today_filled,
    }

    # ── Son 10 sinyal ─────────────────────────────────────────────────
    sig_result = await session.execute(
        select(Signal).order_by(desc(Signal.signal_time)).limit(10)
    )
    recent_signals = [
        {
            "id":               s.id,
            "market_id":        s.market_id,
            "side":             s.side,
            "decision":         s.final_decision,
            "confidence":       s.confidence_score,
            "reject_reason":    s.reject_reason,
            "signal_time":      s.signal_time.isoformat() if s.signal_time else None,
        }
        for s in sig_result.scalars().all()
    ]

    # ── Son 10 emir ───────────────────────────────────────────────────
    ord_result = await session.execute(
        select(Order).order_by(desc(Order.created_at)).limit(10)
    )
    recent_orders = [
        {
            "id":              o.id,
            "market_id":       o.market_id,
            "side":            o.side,
            "price":           o.price,
            "size":            o.size,
            "status":          o.status,
            "is_simulated":    o.is_simulated,
            "created_at":      o.created_at.isoformat(),
        }
        for o in ord_result.scalars().all()
    ]

    # ── Son 5 müdahale ────────────────────────────────────────────────
    iv_result = await session.execute(
        select(Intervention).order_by(desc(Intervention.created_at)).limit(5)
    )
    recent_interventions = [
        {
            "id":               iv.id,
            "type":             iv.intervention_type,
            "related_id":       iv.related_id,
            "priority":         iv.priority,
            "status":           iv.status,
            "action_taken":     iv.action_taken,
            "created_at":       iv.created_at.isoformat(),
        }
        for iv in iv_result.scalars().all()
    ]

    return {
        "system":                system,
        "loop":                  loop_stats,
        "tracker":               tracker_stats,
        "registry":              registry,
        "positions":             positions_summary,
        "orders":                orders_summary,
        "recent_signals":        recent_signals,
        "recent_orders":         recent_orders,
        "recent_interventions":  recent_interventions,
    }
