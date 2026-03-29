"""
Position Monitor — açık pozisyonları izler, P&L hesaplar, snapshot kaydeder.

Çalışma prensibi:
  - Order fill olduğunda pozisyon oluşturur (open_from_order)
  - Periyodik snapshot alarak unrealized P&L'i günceller
  - Exit Engine'e veri sağlar

P&L formülü (Polymarket binary markets):
  entry_cost   = size_usdc                         # ödenen
  current_val  = size_shares * current_price       # şimdiki değer
  unrealized   = current_val - entry_cost
  realized     = size_shares * exit_price - entry_cost  (çıkışta)
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import List

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.storage.models.order import Order
from app.storage.models.position import Position, PositionSnapshot

logger = logging.getLogger(__name__)


class PositionMonitor:
    """
    Order fill → Position oluşturma ve P&L izleme.
    """

    # ------------------------------------------------------------------
    # Pozisyon oluştur
    # ------------------------------------------------------------------

    async def open_from_order(
        self,
        order:   Order,
        session: AsyncSession,
    ) -> Position | None:
        """
        Dolu bir emirden pozisyon oluşturur.
        Zaten bu emir için pozisyon varsa None döner.
        """
        if order.status not in ("filled", "partially_filled"):
            logger.debug(
                "Pozisyon açılamaz — emir henüz dolu değil: %s (%s)",
                order.client_order_id, order.status,
            )
            return None

        # Mevcut pozisyon kontrolü
        existing = await session.scalar(
            select(Position).where(Position.entry_order_id == order.id)
        )
        if existing:
            return existing

        filled_size = order.filled_size or order.size or 0.0
        price       = order.price or 0.0
        size_shares = round(filled_size / price, 4) if price > 0 else 0.0

        pos = Position(
            market_id        = order.market_id,
            entry_order_id   = order.id,
            side             = order.side,
            entry_price      = price,
            position_size    = size_shares,
            status           = "open",
            entry_time       = order.filled_time or datetime.now(timezone.utc),
            unrealized_pnl   = 0.0,
            is_simulated     = order.is_simulated,
        )
        session.add(pos)
        await session.commit()

        logger.info(
            "Pozisyon açıldı: market=%s side=%s entry=%.4f shares=%.4f simulated=%s",
            pos.market_id, pos.side, pos.entry_price, pos.position_size, pos.is_simulated,
        )
        return pos

    # ------------------------------------------------------------------
    # Snapshot al
    # ------------------------------------------------------------------

    async def take_snapshot(
        self,
        position:        Position,
        current_price:   float,
        seconds_to_end:  float,
        session:         AsyncSession,
    ) -> PositionSnapshot:
        """
        Anlık P&L hesaplayıp snapshot kaydeder.
        Position.unrealized_pnl güncellenir.
        """
        entry_cost   = (position.position_size or 0.0) * (position.entry_price or 0.0)
        current_val  = (position.position_size or 0.0) * current_price
        unrealized   = current_val - entry_cost

        snap = PositionSnapshot(
            position_id        = position.id,
            snapshot_time      = datetime.now(timezone.utc),
            current_price      = current_price,
            current_probability= current_price,
            unrealized_pnl     = round(unrealized, 4),
            time_to_event_end_sec = seconds_to_end,
        )
        session.add(snap)

        # Position güncelle
        position.unrealized_pnl = round(unrealized, 4)

        await session.commit()
        return snap

    # ------------------------------------------------------------------
    # Pozisyon kapat
    # ------------------------------------------------------------------

    async def close_position(
        self,
        position:    Position,
        exit_price:  float,
        exit_reason: str,
        session:     AsyncSession,
        exit_order_id: int | None = None,
    ) -> Position:
        """
        Pozisyonu kapatır ve realized P&L hesaplar.
        """
        entry_cost  = (position.position_size or 0.0) * (position.entry_price or 0.0)
        exit_value  = (position.position_size or 0.0) * exit_price
        realized    = exit_value - entry_cost

        position.status          = "closed"
        position.exit_price      = exit_price
        position.exit_time       = datetime.now(timezone.utc)
        position.realized_pnl    = round(realized, 4)
        position.unrealized_pnl  = 0.0
        position.exit_reason     = exit_reason
        if exit_order_id:
            position.exit_order_id = exit_order_id

        await session.commit()

        logger.info(
            "Pozisyon kapandı: id=%s reason=%s realized_pnl=%.4f",
            position.id, exit_reason, realized,
        )
        return position

    # ------------------------------------------------------------------
    # Tüm açık pozisyonları getir
    # ------------------------------------------------------------------

    async def get_open_positions(self, session: AsyncSession) -> List[Position]:
        """DB'deki tüm açık pozisyonları döner."""
        result = await session.execute(
            select(Position).where(Position.status == "open")
        )
        return list(result.scalars().all())

    async def get_position_by_market(
        self, market_id: str, session: AsyncSession
    ) -> Position | None:
        """Market ID'ye göre açık pozisyon döner."""
        return await session.scalar(
            select(Position).where(
                Position.market_id == market_id,
                Position.status    == "open",
            )
        )


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_monitor: PositionMonitor | None = None


def get_position_monitor() -> PositionMonitor:
    global _monitor
    if _monitor is None:
        _monitor = PositionMonitor()
    return _monitor
