"""
Trading Loop — sistemi ayağa kaldıran ana döngü.

Her iterasyonda:
  1. MarketRegistry'den tradeable market'ları al
  2. Her market için StrategyEngine.evaluate() çalıştır
  3. Karar BUY ise → RiskEngine.check()
  4. Risk onaylıysa → OrderComposer → OrderExecutor
  5. Order fill olduysa → PositionMonitor.open_from_order()

Döngü asyncio.Task olarak çalışır; start() / stop() ile kontrol edilir.
"""
from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.collectors.polymarket.registry import get_market_registry, MarketState
from app.core.config import get_settings
from app.core.enums import SignalDecision
from app.orders.composer import OrderComposer
from app.orders.executor import get_order_executor
from app.positions.monitor import get_position_monitor
from app.risk.engine import get_risk_engine
from app.storage.db import get_engine
from app.strategy.engine import get_strategy_engine

logger = logging.getLogger(__name__)


@dataclass
class LoopStats:
    """Döngü istatistikleri — dashboard ve API için."""
    is_running:     bool  = False
    loop_count:     int   = 0
    signals_total:  int   = 0
    orders_total:   int   = 0
    errors_total:   int   = 0
    last_run_at:    Optional[datetime] = None
    last_error:     Optional[str]      = None
    started_at:     Optional[datetime] = None

    def as_dict(self) -> dict:
        return {
            "is_running":    self.is_running,
            "loop_count":    self.loop_count,
            "signals_total": self.signals_total,
            "orders_total":  self.orders_total,
            "errors_total":  self.errors_total,
            "last_run_at":   self.last_run_at.isoformat() if self.last_run_at else None,
            "last_error":    self.last_error,
            "started_at":    self.started_at.isoformat() if self.started_at else None,
        }


class TradingLoop:
    """
    Ana trading döngüsü.

    Kullanım:
        loop = TradingLoop()
        await loop.start()      # arka planda çalışmaya başlar
        await loop.stop()       # temiz kapatma
    """

    def __init__(self, interval_sec: float = 5.0) -> None:
        self.interval_sec = interval_sec
        self.stats        = LoopStats()
        self._task:       asyncio.Task | None = None
        self._stop_event: asyncio.Event       = asyncio.Event()

        # Bileşenler
        self._registry    = get_market_registry()
        self._strategy    = get_strategy_engine()
        self._risk        = get_risk_engine()
        self._composer    = OrderComposer()
        self._executor    = get_order_executor()
        self._monitor     = get_position_monitor()

    # ------------------------------------------------------------------
    # Yaşam döngüsü
    # ------------------------------------------------------------------

    async def start(self) -> None:
        if self._task and not self._task.done():
            logger.warning("Trading loop zaten çalışıyor")
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run(), name="trading_loop")
        self.stats.is_running = True
        self.stats.started_at = datetime.now(timezone.utc)
        logger.info("Trading loop başlatıldı (interval=%.1fs)", self.interval_sec)

    async def stop(self) -> None:
        if not self._task or self._task.done():
            return
        self._stop_event.set()
        try:
            await asyncio.wait_for(self._task, timeout=15.0)
        except asyncio.TimeoutError:
            self._task.cancel()
        self.stats.is_running = False
        logger.info("Trading loop durduruldu")

    # ------------------------------------------------------------------
    # Ana döngü
    # ------------------------------------------------------------------

    async def _run(self) -> None:
        while not self._stop_event.is_set():
            t0 = time.monotonic()
            try:
                await self._tick()
            except Exception as exc:  # noqa: BLE001
                self.stats.errors_total += 1
                self.stats.last_error    = str(exc)[:200]
                logger.error("Trading loop tick hatası: %s", exc, exc_info=True)

            elapsed  = time.monotonic() - t0
            sleep_for = max(0.0, self.interval_sec - elapsed)
            try:
                await asyncio.wait_for(
                    asyncio.shield(asyncio.Event().wait()),
                    timeout=sleep_for,
                )
            except asyncio.TimeoutError:
                pass   # normal — bekleme süresi doldu
            except asyncio.CancelledError:
                break

    async def _tick(self) -> None:
        """Bir döngü iterasyonu."""
        settings = get_settings()
        self.stats.loop_count  += 1
        self.stats.last_run_at  = datetime.now(timezone.utc)

        # Sistem duraklama kontrolü
        if settings.safe_mode:
            logger.debug("Safe mode aktif — tick atlandı")
            return

        # Tradeable market'ları al
        tradeable = self._registry.get_tradeable_states()
        if not tradeable:
            logger.debug("Aktif/tradeable market yok")
            return

        logger.debug("%d tradeable market bulundu", len(tradeable))

        # Her market için strateji → risk → order
        from sqlalchemy.ext.asyncio import async_sessionmaker
        try:
            eng = get_engine()
        except RuntimeError:
            logger.warning("DB engine hazır değil — tick atlandı")
            return

        factory = async_sessionmaker(eng, expire_on_commit=False)

        for state in tradeable:
            async with factory() as session:
                await self._process_market(state, session, settings)

    async def _process_market(
        self,
        state:    MarketState,
        session:  AsyncSession,
        settings,
    ) -> None:
        slug = state.mapping.slug

        # ── 1. Strateji değerlendirmesi ─────────────────────────────────
        try:
            scoring = await self._strategy.evaluate(
                state,
                session,
                profile_name=settings.default_strategy_profile
                    if hasattr(settings, "default_strategy_profile")
                    else "last_minute_high_prob",
            )
        except Exception as exc:
            logger.error("Strateji hatası [%s]: %s", slug, exc)
            return

        self.stats.signals_total += 1

        if scoring.decision != SignalDecision.BUY:
            logger.debug(
                "[%s] Signal: %s — %s",
                slug, scoring.decision.value, scoring.reject_reason or "-"
            )
            return

        logger.info("[%s] BUY sinyali üretildi (conf=%.3f)", slug, scoring.confidence_score)

        # ── 2. Risk kontrolü ────────────────────────────────────────────
        is_simulated = settings.simulation_mode or not settings.has_trade_credentials

        risk_result = await self._risk.check(
            session,
            market_id           = slug,
            position_size_usd   = settings.default_position_size_usdc,
            max_open_positions  = settings.default_max_concurrent_positions,
            max_daily_trades    = settings.daily_trade_cap,
            daily_loss_limit    = settings.daily_loss_limit_usdc,
            is_paused           = settings.safe_mode,
            exit_only_mode      = False,
            market_blacklisted  = state.is_quarantined,
        )

        if not risk_result.approved:
            logger.info(
                "[%s] Risk reddi: %s",
                slug, risk_result.reject_reason
            )
            return

        # ── 3. Emir oluştur ─────────────────────────────────────────────
        m = state.mapping
        dominant_side = "UP" if m.up_price >= m.down_price else "DOWN"

        req = self._composer.compose(
            state,
            dominant_side = dominant_side,
            size_usdc     = settings.default_position_size_usdc,
            profile_name  = "last_minute_high_prob",
            is_simulated  = is_simulated,
        )

        if req is None:
            logger.warning("[%s] OrderRequest oluşturulamadı", slug)
            return

        # ── 4. Emir gönder ───────────────────────────────────────────────
        try:
            order = await self._executor.execute(req, session)
        except Exception as exc:
            logger.error("[%s] Emir gönderilemedi: %s", slug, exc)
            return

        self.stats.orders_total += 1
        logger.info(
            "[%s] Emir gönderildi: %s %s @ %.4f — status=%s",
            slug, req.side, req.market_id, req.price, order.status,
        )

        # ── 5. Pozisyon aç ──────────────────────────────────────────────
        if order.status in ("filled", "partially_filled"):
            pos = await self._monitor.open_from_order(order, session)
            if pos:
                logger.info(
                    "[%s] Pozisyon açıldı: id=%d side=%s",
                    slug, pos.id, pos.side,
                )


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_loop_instance: TradingLoop | None = None


def get_trading_loop(interval_sec: float = 5.0) -> TradingLoop:
    global _loop_instance
    if _loop_instance is None:
        _loop_instance = TradingLoop(interval_sec=interval_sec)
    return _loop_instance
