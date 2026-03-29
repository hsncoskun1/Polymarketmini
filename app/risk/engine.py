"""
Risk Engine — emir göndermeden önce uygulanan güvenlik kontrolleri.

Kontrol listesi (sırayla):
  1. Sistem modu (PAUSED / EXIT_ONLY → blok)
  2. Maksimum eş zamanlı pozisyon sayısı
  3. Günlük işlem adedi limiti
  4. Günlük zarar limiti
  5. Tek pozisyon büyüklüğü (USD)
  6. Market karantinası / kara liste

Herhangi bir required kontrol başarısız olursa
RiskCheckResult.approved=False ve neden döner.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone, timedelta
from typing import List

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.enums import RejectReason
from app.storage.models.order import Order
from app.storage.models.position import Position

logger = logging.getLogger(__name__)


@dataclass
class RiskCheckResult:
    """Pre-trade risk kontrol sonucu."""
    approved:      bool
    reject_reason: str | None       = None
    detail:        dict             = field(default_factory=dict)
    checks:        List[dict]       = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "approved":      self.approved,
            "reject_reason": self.reject_reason,
            "detail":        self.detail,
            "checks":        self.checks,
        }


class RiskEngine:
    """
    Pre-trade risk kontrol motoru.

    Kullanım:
        engine = RiskEngine()
        result = await engine.check(session, market_id, profile)
    """

    async def check(
        self,
        session:            AsyncSession,
        market_id:          str,
        position_size_usd:  float,
        max_open_positions: int       = 3,
        max_daily_trades:   int       = 50,
        daily_loss_limit:   float     = 20.0,
        is_paused:          bool      = False,
        exit_only_mode:     bool      = False,
        market_blacklisted: bool      = False,
    ) -> RiskCheckResult:
        """
        Tüm risk kontrollerini sırayla çalıştırır.
        İlk başarısız zorunlu kontrolde durur.
        """
        checks: List[dict] = []

        # ── 1. Sistem modu ─────────────────────────────────────────────────
        check = await self._check_system_mode(is_paused, exit_only_mode)
        checks.append(check)
        if not check["passed"]:
            return RiskCheckResult(
                approved=False,
                reject_reason=check["reject_reason"],
                detail={"check": "system_mode"},
                checks=checks,
            )

        # ── 2. Market kara liste ───────────────────────────────────────────
        check = self._check_market_blacklist(market_id, market_blacklisted)
        checks.append(check)
        if not check["passed"]:
            return RiskCheckResult(
                approved=False,
                reject_reason=check["reject_reason"],
                detail={"check": "market_blacklist"},
                checks=checks,
            )

        # ── 3. Pozisyon boyutu ─────────────────────────────────────────────
        check = self._check_position_size(position_size_usd)
        checks.append(check)
        if not check["passed"]:
            return RiskCheckResult(
                approved=False,
                reject_reason=check["reject_reason"],
                detail={"check": "position_size"},
                checks=checks,
            )

        # ── 4. Açık pozisyon sayısı ────────────────────────────────────────
        check = await self._check_max_open_positions(session, max_open_positions)
        checks.append(check)
        if not check["passed"]:
            return RiskCheckResult(
                approved=False,
                reject_reason=check["reject_reason"],
                detail={"check": "max_open_positions"},
                checks=checks,
            )

        # ── 5. Günlük işlem adedi ──────────────────────────────────────────
        check = await self._check_daily_trade_cap(session, max_daily_trades)
        checks.append(check)
        if not check["passed"]:
            return RiskCheckResult(
                approved=False,
                reject_reason=check["reject_reason"],
                detail={"check": "daily_trade_cap"},
                checks=checks,
            )

        # ── 6. Günlük zarar limiti ─────────────────────────────────────────
        check = await self._check_daily_loss(session, daily_loss_limit)
        checks.append(check)
        if not check["passed"]:
            return RiskCheckResult(
                approved=False,
                reject_reason=check["reject_reason"],
                detail={"check": "daily_loss_limit"},
                checks=checks,
            )

        return RiskCheckResult(approved=True, checks=checks)

    # ------------------------------------------------------------------
    # Kontrol metodları
    # ------------------------------------------------------------------

    async def _check_system_mode(
        self, is_paused: bool, exit_only_mode: bool
    ) -> dict:
        if is_paused:
            return {
                "name": "system_mode",
                "passed": False,
                "reject_reason": RejectReason.SAFE_MODE_ACTIVE.value,
                "detail": {"reason": "system_paused"},
            }
        if exit_only_mode:
            return {
                "name": "system_mode",
                "passed": False,
                "reject_reason": RejectReason.SAFE_MODE_ACTIVE.value,
                "detail": {"reason": "exit_only_mode"},
            }
        return {"name": "system_mode", "passed": True, "detail": {}}

    def _check_market_blacklist(self, market_id: str, blacklisted: bool) -> dict:
        if blacklisted:
            return {
                "name": "market_blacklist",
                "passed": False,
                "reject_reason": RejectReason.MARKET_BLACKLISTED.value,
                "detail": {"market_id": market_id},
            }
        return {"name": "market_blacklist", "passed": True, "detail": {}}

    def _check_position_size(self, size_usd: float) -> dict:
        MIN_SIZE = 1.0
        MAX_SIZE = 100.0
        if size_usd < MIN_SIZE or size_usd > MAX_SIZE:
            return {
                "name": "position_size",
                "passed": False,
                "reject_reason": RejectReason.PRE_TRADE_REJECTED.value,
                "detail": {
                    "size_usd": size_usd,
                    "min": MIN_SIZE,
                    "max": MAX_SIZE,
                },
            }
        return {
            "name": "position_size",
            "passed": True,
            "detail": {"size_usd": size_usd},
        }

    async def _check_max_open_positions(
        self, session: AsyncSession, max_open: int
    ) -> dict:
        open_count = await session.scalar(
            select(func.count()).select_from(Position).where(
                Position.status == "open"
            )
        ) or 0
        passed = open_count < max_open
        return {
            "name": "max_open_positions",
            "passed": passed,
            "reject_reason": RejectReason.PRE_TRADE_REJECTED.value if not passed else None,
            "detail": {"open_positions": open_count, "max_allowed": max_open},
        }

    async def _check_daily_trade_cap(
        self, session: AsyncSession, max_daily: int
    ) -> dict:
        today_start = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        today_count = await session.scalar(
            select(func.count()).select_from(Order).where(
                Order.created_at >= today_start,
                Order.status.in_(["accepted", "filled", "partially_filled", "submitted"]),
            )
        ) or 0
        passed = today_count < max_daily
        return {
            "name": "daily_trade_cap",
            "passed": passed,
            "reject_reason": RejectReason.PRE_TRADE_REJECTED.value if not passed else None,
            "detail": {"today_orders": today_count, "max_daily": max_daily},
        }

    async def _check_daily_loss(
        self, session: AsyncSession, loss_limit: float
    ) -> dict:
        today_start = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        # Bugün kapanan pozisyonların gerçekleşen PnL toplamı
        daily_pnl = await session.scalar(
            select(func.coalesce(func.sum(Position.realized_pnl), 0.0)).where(
                Position.exit_time >= today_start,
                Position.realized_pnl.isnot(None),
            )
        ) or 0.0

        daily_loss = abs(min(0.0, float(daily_pnl)))   # sadece negatif bölüm
        passed = daily_loss < loss_limit
        return {
            "name": "daily_loss_limit",
            "passed": passed,
            "reject_reason": RejectReason.PRE_TRADE_REJECTED.value if not passed else None,
            "detail": {
                "daily_realized_pnl": round(float(daily_pnl), 4),
                "daily_loss":         round(daily_loss, 4),
                "loss_limit":         loss_limit,
            },
        }


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_risk_engine: RiskEngine | None = None


def get_risk_engine() -> RiskEngine:
    global _risk_engine
    if _risk_engine is None:
        _risk_engine = RiskEngine()
    return _risk_engine
