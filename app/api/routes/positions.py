"""
Positions API — pozisyon durumu, P&L ve geçmiş.

Endpoints:
  GET /api/v1/positions/            — tüm pozisyonlar (filtreli)
  GET /api/v1/positions/open        — sadece açık pozisyonlar
  GET /api/v1/positions/summary     — P&L özeti
  GET /api/v1/positions/{id}        — tek pozisyon + snapshot'lar
"""
from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.storage.db import db_session
from app.storage.models.position import Position, PositionSnapshot

router = APIRouter(prefix="/positions", tags=["positions"])


@router.get("/summary")
async def position_summary(
    session: AsyncSession = Depends(db_session),
) -> dict:
    """Tüm zamanların P&L ve pozisyon özeti."""
    open_count = await session.scalar(
        select(func.count()).select_from(Position).where(Position.status == "open")
    ) or 0

    closed_count = await session.scalar(
        select(func.count()).select_from(Position).where(Position.status == "closed")
    ) or 0

    total_realized = await session.scalar(
        select(func.coalesce(func.sum(Position.realized_pnl), 0.0)).where(
            Position.status == "closed"
        )
    ) or 0.0

    total_unrealized = await session.scalar(
        select(func.coalesce(func.sum(Position.unrealized_pnl), 0.0)).where(
            Position.status == "open"
        )
    ) or 0.0

    wins = await session.scalar(
        select(func.count()).select_from(Position).where(
            Position.status == "closed",
            Position.realized_pnl > 0,
        )
    ) or 0

    losses = await session.scalar(
        select(func.count()).select_from(Position).where(
            Position.status == "closed",
            Position.realized_pnl <= 0,
        )
    ) or 0

    return {
        "open_positions":    open_count,
        "closed_positions":  closed_count,
        "total_realized_pnl":round(float(total_realized), 4),
        "total_unrealized_pnl": round(float(total_unrealized), 4),
        "wins":              wins,
        "losses":            losses,
        "win_rate":          round(wins / closed_count, 3) if closed_count > 0 else 0.0,
    }


@router.get("/open")
async def list_open_positions(
    session: AsyncSession = Depends(db_session),
) -> List[dict]:
    """Açık pozisyonları döner."""
    result = await session.execute(
        select(Position).where(Position.status == "open").order_by(desc(Position.entry_time))
    )
    positions = result.scalars().all()
    return [_pos_to_dict(p) for p in positions]


@router.get("/")
async def list_positions(
    status:  Optional[str] = Query(None, description="open, closed"),
    limit:   int           = Query(50, ge=1, le=500),
    session: AsyncSession  = Depends(db_session),
) -> List[dict]:
    """Pozisyonları listeler (en yeni önce)."""
    q = select(Position).order_by(desc(Position.created_at)).limit(limit)
    if status:
        q = q.where(Position.status == status)
    result = await session.execute(q)
    return [_pos_to_dict(p) for p in result.scalars().all()]


@router.get("/{position_id}")
async def get_position(
    position_id: int,
    session:     AsyncSession = Depends(db_session),
) -> dict:
    """Tek pozisyon detayı ve snapshot'ları."""
    from fastapi import HTTPException

    pos = await session.get(Position, position_id)
    if not pos:
        raise HTTPException(status_code=404, detail="Pozisyon bulunamadı")

    snaps_result = await session.execute(
        select(PositionSnapshot)
        .where(PositionSnapshot.position_id == position_id)
        .order_by(PositionSnapshot.snapshot_time)
    )
    snaps = snaps_result.scalars().all()

    return {
        "position": _pos_to_dict(pos),
        "snapshots": [
            {
                "snapshot_time":       s.snapshot_time.isoformat(),
                "current_price":       s.current_price,
                "unrealized_pnl":      s.unrealized_pnl,
                "time_to_event_end_sec": s.time_to_event_end_sec,
                "exit_signal_active":  s.exit_signal_active,
            }
            for s in snaps
        ],
    }


# ---------------------------------------------------------------------------
# Yardımcı
# ---------------------------------------------------------------------------

def _pos_to_dict(p: Position) -> dict:
    return {
        "id":              p.id,
        "market_id":       p.market_id,
        "side":            p.side,
        "entry_price":     p.entry_price,
        "exit_price":      p.exit_price,
        "position_size":   p.position_size,
        "status":          p.status,
        "entry_time":      p.entry_time.isoformat() if p.entry_time else None,
        "exit_time":       p.exit_time.isoformat() if p.exit_time else None,
        "realized_pnl":    p.realized_pnl,
        "unrealized_pnl":  p.unrealized_pnl,
        "exit_reason":     p.exit_reason,
        "is_simulated":    p.is_simulated,
    }
