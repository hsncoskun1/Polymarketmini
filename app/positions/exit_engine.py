"""
Exit Engine — açık pozisyonlar için çıkış kararı üretir.

Çıkış nedenleri (öncelik sırasıyla):
  1. TAKE_PROFIT   — fiyat TP eşiğini aştı
  2. STOP_LOSS     — fiyat SL eşiğinin altına düştü
  3. TIME_CUTOFF   — event'e N saniye kaldı (son dakika)
  4. EVENT_EXPIRED — event sona erdi

ExitSignal.should_exit = True → PositionMonitor.close_position() çağrılmalı
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from app.core.constants import (
    DEFAULT_TAKE_PROFIT_PCT,
    DEFAULT_STOP_PCT as DEFAULT_STOP_LOSS_PCT,
    EVENT_CLOSE_CUTOFF_SEC as DEFAULT_CUTOFF_SEC,
)
from app.storage.models.position import Position

logger = logging.getLogger(__name__)


@dataclass
class ExitSignal:
    """Exit Engine kararı."""
    should_exit:    bool
    exit_reason:    str | None       = None
    exit_price:     float | None     = None
    detail:         dict | None      = None

    def as_dict(self) -> dict:
        return {
            "should_exit": self.should_exit,
            "exit_reason": self.exit_reason,
            "exit_price":  self.exit_price,
            "detail":      self.detail or {},
        }


class ExitEngine:
    """
    Pozisyon başına çıkış kararı üretir.

    Kullanım:
        engine = ExitEngine()
        signal = engine.evaluate(position, current_price, seconds_to_end)
        if signal.should_exit:
            await monitor.close_position(position, signal.exit_price, signal.exit_reason, session)
    """

    def evaluate(
        self,
        position:       Position,
        current_price:  float,
        seconds_to_end: float,
        take_profit_pct: float = DEFAULT_TAKE_PROFIT_PCT,
        stop_loss_pct:   float = DEFAULT_STOP_LOSS_PCT,
        cutoff_sec:      float = DEFAULT_CUTOFF_SEC,
    ) -> ExitSignal:
        """
        Pozisyon için çıkış kararı verir.

        Args:
            position:        İzlenen pozisyon
            current_price:   Güncel piyasa fiyatı (0–1)
            seconds_to_end:  Event bitimine kaç saniye kaldı
            take_profit_pct: Kâr eşiği (örn. 0.25 = %25 kâr)
            stop_loss_pct:   Zarar eşiği (örn. 0.40 = %40 kayıp)
            cutoff_sec:      Kaç saniye kala çıkış yapılacak

        Returns:
            ExitSignal
        """
        entry_price = position.entry_price or 0.0
        if entry_price <= 0.0:
            return ExitSignal(should_exit=False)

        # ── 1. Event sona erdi ────────────────────────────────────────────
        if seconds_to_end <= 0:
            return ExitSignal(
                should_exit = True,
                exit_reason = "event_expired",
                exit_price  = current_price,
                detail      = {"seconds_to_end": seconds_to_end},
            )

        # ── 2. Zaman kesimi (cutoff) ──────────────────────────────────────
        if seconds_to_end <= cutoff_sec:
            return ExitSignal(
                should_exit = True,
                exit_reason = "time_cutoff",
                exit_price  = current_price,
                detail      = {
                    "seconds_to_end": seconds_to_end,
                    "cutoff_sec":     cutoff_sec,
                },
            )

        # ── 3. Kâr al ─────────────────────────────────────────────────────
        price_change_pct = (current_price - entry_price) / entry_price
        if price_change_pct >= take_profit_pct:
            return ExitSignal(
                should_exit = True,
                exit_reason = "take_profit",
                exit_price  = current_price,
                detail      = {
                    "entry_price":      entry_price,
                    "current_price":    current_price,
                    "price_change_pct": round(price_change_pct, 4),
                    "threshold":        take_profit_pct,
                },
            )

        # ── 4. Zarar durdur ───────────────────────────────────────────────
        if price_change_pct <= -stop_loss_pct:
            return ExitSignal(
                should_exit = True,
                exit_reason = "stop_loss",
                exit_price  = current_price,
                detail      = {
                    "entry_price":      entry_price,
                    "current_price":    current_price,
                    "price_change_pct": round(price_change_pct, 4),
                    "threshold":        -stop_loss_pct,
                },
            )

        # ── Çıkış yok ─────────────────────────────────────────────────────
        return ExitSignal(
            should_exit = False,
            detail      = {
                "entry_price":      entry_price,
                "current_price":    current_price,
                "price_change_pct": round(price_change_pct, 4),
                "seconds_to_end":   seconds_to_end,
            },
        )

    def evaluate_batch(
        self,
        positions:      list[Position],
        price_map:      dict[str, float],   # market_id → current_price
        time_map:       dict[str, float],   # market_id → seconds_to_end
        take_profit_pct: float = DEFAULT_TAKE_PROFIT_PCT,
        stop_loss_pct:   float = DEFAULT_STOP_LOSS_PCT,
        cutoff_sec:      float = DEFAULT_CUTOFF_SEC,
    ) -> list[tuple[Position, ExitSignal]]:
        """
        Birden fazla pozisyon için toplu değerlendirme.

        Returns:
            [(position, exit_signal), ...]  sadece should_exit=True olanlar dahil
        """
        results = []
        for pos in positions:
            cur_price  = price_map.get(pos.market_id, 0.0)
            secs       = time_map.get(pos.market_id, -1.0)
            if cur_price <= 0.0:
                continue
            sig = self.evaluate(
                pos, cur_price, secs,
                take_profit_pct, stop_loss_pct, cutoff_sec,
            )
            if sig.should_exit:
                results.append((pos, sig))
        return results


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_exit_engine: ExitEngine | None = None


def get_exit_engine() -> ExitEngine:
    global _exit_engine
    if _exit_engine is None:
        _exit_engine = ExitEngine()
    return _exit_engine
