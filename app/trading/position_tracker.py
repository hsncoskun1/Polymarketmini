"""
Position Tracker — açık pozisyonları periyodik olarak izler.

Her iterasyonda:
  1. DB'deki tüm açık pozisyonları al
  2. MarketRegistry'den güncel fiyat / kalan süre al
  3. PositionSnapshot kaydet (P&L güncelle)
  4. ExitEngine.evaluate() çalıştır
  5. Çıkış sinyali varsa → exit order gönder → pozisyon kapat

Bağımsız asyncio.Task olarak çalışır.
"""
from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from app.collectors.polymarket.registry import get_market_registry
from app.core.config import get_settings
from app.orders.composer import OrderComposer
from app.orders.executor import get_order_executor
from app.positions.exit_engine import get_exit_engine
from app.positions.monitor import get_position_monitor
from app.storage.models.position import Position

logger = logging.getLogger(__name__)


@dataclass
class TrackerStats:
    is_running:      bool            = False
    tick_count:      int             = 0
    exits_triggered: int             = 0
    errors_total:    int             = 0
    last_run_at:     Optional[datetime] = None

    def as_dict(self) -> dict:
        return {
            "is_running":      self.is_running,
            "tick_count":      self.tick_count,
            "exits_triggered": self.exits_triggered,
            "errors_total":    self.errors_total,
            "last_run_at":     self.last_run_at.isoformat() if self.last_run_at else None,
        }


class PositionTracker:
    """
    Açık pozisyon izleyici.

    Kullanım:
        tracker = PositionTracker()
        await tracker.start()
        await tracker.stop()
    """

    def __init__(self, interval_sec: float = 10.0) -> None:
        self.interval_sec = interval_sec
        self.stats        = TrackerStats()
        self._task:       asyncio.Task | None = None
        self._stop_event  = asyncio.Event()

        self._registry = get_market_registry()
        self._monitor  = get_position_monitor()
        self._exit_eng = get_exit_engine()
        self._composer = OrderComposer()
        self._executor = get_order_executor()

    # ------------------------------------------------------------------
    # Yaşam döngüsü
    # ------------------------------------------------------------------

    async def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run(), name="position_tracker")
        self.stats.is_running = True
        logger.info("Position Tracker başlatıldı (interval=%.1fs)", self.interval_sec)

    async def stop(self) -> None:
        if not self._task or self._task.done():
            return
        self._stop_event.set()
        try:
            await asyncio.wait_for(self._task, timeout=15.0)
        except asyncio.TimeoutError:
            self._task.cancel()
        self.stats.is_running = False
        logger.info("Position Tracker durduruldu")

    # ------------------------------------------------------------------
    # Ana döngü
    # ------------------------------------------------------------------

    async def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                await self._tick()
            except Exception as exc:  # noqa: BLE001
                self.stats.errors_total += 1
                logger.error("Position tracker tick hatası: %s", exc, exc_info=True)
            try:
                await asyncio.wait_for(
                    asyncio.shield(asyncio.Event().wait()),
                    timeout=self.interval_sec,
                )
            except asyncio.TimeoutError:
                pass
            except asyncio.CancelledError:
                break

    async def _tick(self) -> None:
        self.stats.tick_count  += 1
        self.stats.last_run_at  = datetime.now(timezone.utc)
        settings = get_settings()

        from sqlalchemy.ext.asyncio import async_sessionmaker
        from app.storage.db import get_engine
        try:
            eng = get_engine()
        except RuntimeError:
            return

        factory = async_sessionmaker(eng, expire_on_commit=False)

        async with factory() as session:
            open_positions = await self._monitor.get_open_positions(session)

        if not open_positions:
            return

        logger.debug("%d açık pozisyon izleniyor", len(open_positions))

        # Fiyat ve süre haritaları
        price_map: dict[str, float] = {}
        time_map:  dict[str, float] = {}

        for pos in open_positions:
            state = self._registry.get_state(pos.market_id)
            if state is None:
                continue
            m = state.mapping
            price_map[pos.market_id] = m.up_price if pos.side == "UP" else m.down_price
            time_map[pos.market_id]  = float(m.seconds_remaining)

        # Exit değerlendirmesi (toplu)
        to_exit = self._exit_eng.evaluate_batch(
            positions       = open_positions,
            price_map       = price_map,
            time_map        = time_map,
            take_profit_pct = settings.default_take_profit_pct,
            stop_loss_pct   = settings.default_stop_pct,
            cutoff_sec      = 30.0,
        )

        # Snapshot + exit işlemleri
        async with factory() as session:
            for pos in open_positions:
                cur_price = price_map.get(pos.market_id, 0.0)
                secs      = time_map.get(pos.market_id, -1.0)
                if cur_price <= 0.0:
                    continue
                await self._monitor.take_snapshot(pos, cur_price, secs, session)

            for pos, sig in to_exit:
                await self._handle_exit(pos, sig, session, settings)

    async def _handle_exit(self, pos: Position, sig, session, settings) -> None:
        """Pozisyon için çıkış emirini gönderir ve pozisyonu kapatır."""
        logger.info(
            "Çıkış sinyali: pos=%d market=%s reason=%s price=%.4f",
            pos.id, pos.market_id, sig.exit_reason, sig.exit_price or 0.0,
        )

        is_simulated = settings.simulation_mode or not settings.has_trade_credentials

        # Ters yön exit emri — Polymarket'te aynı token'ı sat (market order yok,
        # simülasyonda direkt kapanır; live'da implementasyon Faz 6'da)
        if is_simulated:
            await self._monitor.close_position(
                pos,
                exit_price  = sig.exit_price or 0.0,
                exit_reason = sig.exit_reason or "unknown",
                session     = session,
            )
            self.stats.exits_triggered += 1
            logger.info("Pozisyon kapatıldı [SIM]: pos=%d reason=%s", pos.id, sig.exit_reason)
        else:
            # Live mod: exit order gönder (Faz 6'da tam implementasyon)
            logger.warning(
                "Live exit henüz implement edilmedi: pos=%d — manuel kapatma gerekiyor",
                pos.id,
            )


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_tracker_instance: PositionTracker | None = None


def get_position_tracker(interval_sec: float = 10.0) -> PositionTracker:
    global _tracker_instance
    if _tracker_instance is None:
        _tracker_instance = PositionTracker(interval_sec=interval_sec)
    return _tracker_instance
