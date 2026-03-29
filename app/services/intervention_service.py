"""
Intervention Service — manuel müdahale işlemlerini yürütür ve DB'ye kaydeder.

Desteklenen işlemler:
  blacklist_market  — market'ı quarantine'e al (registry + DB)
  whitelist_market  — quarantine'i kaldır
  pause_system      — trading loop duraklat (safe_mode flag)
  resume_system     — safe_mode'u kapat
  emergency_stop    — tüm açık pozisyonları simülasyon fiyatından kapat
  set_exit_only     — sadece çıkış izin ver, yeni giriş yok
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.collectors.polymarket.registry import get_market_registry
from app.core.enums import InterventionType
from app.storage.models.intervention import Intervention
from app.storage.models.position import Position

logger = logging.getLogger(__name__)

# Uygulama geneli durum bayrakları (in-memory, yeniden başlatmada sıfırlanır)
_system_flags: dict[str, bool] = {
    "safe_mode":      False,
    "exit_only_mode": False,
}


def get_system_flags() -> dict[str, bool]:
    return dict(_system_flags)


class InterventionService:
    """Manuel müdahale işlemlerinin tek noktadan yönetimi."""

    # ------------------------------------------------------------------
    # Market Blacklist / Whitelist
    # ------------------------------------------------------------------

    async def blacklist_market(
        self,
        slug:    str,
        reason:  str,
        session: AsyncSession,
    ) -> Intervention:
        registry = get_market_registry()
        registry.blacklist(slug)

        iv = Intervention(
            related_type      = "market",
            related_id        = slug,
            intervention_type = InterventionType.BLACKLIST_MARKET.value,
            reason            = reason,
            priority          = "high",
            status            = "resolved",
            action_taken      = f"Market '{slug}' kara listeye alındı",
            resolved_at       = datetime.now(timezone.utc),
        )
        session.add(iv)
        await session.commit()

        logger.warning("Market kara listeye alındı: %s — %s", slug, reason)
        return iv

    async def whitelist_market(
        self,
        slug:    str,
        reason:  str,
        session: AsyncSession,
    ) -> Intervention:
        registry = get_market_registry()
        registry.whitelist(slug)

        iv = Intervention(
            related_type      = "market",
            related_id        = slug,
            intervention_type = InterventionType.WHITELIST_MARKET.value,
            reason            = reason,
            priority          = "medium",
            status            = "resolved",
            action_taken      = f"Market '{slug}' kara listeden çıkarıldı",
            resolved_at       = datetime.now(timezone.utc),
        )
        session.add(iv)
        await session.commit()

        logger.info("Market kara listeden çıkarıldı: %s", slug)
        return iv

    # ------------------------------------------------------------------
    # Sistem Modu
    # ------------------------------------------------------------------

    async def pause_system(
        self,
        reason:  str,
        session: AsyncSession,
    ) -> Intervention:
        _system_flags["safe_mode"] = True

        iv = Intervention(
            related_type      = "system",
            related_id        = "global",
            intervention_type = InterventionType.PAUSE_ALL.value,
            reason            = reason,
            priority          = "critical",
            status            = "resolved",
            action_taken      = "Sistem duraklatıldı (safe_mode=True)",
            resolved_at       = datetime.now(timezone.utc),
        )
        session.add(iv)
        await session.commit()

        logger.warning("SİSTEM DURAKLATILDI: %s", reason)
        return iv

    async def resume_system(
        self,
        reason:  str,
        session: AsyncSession,
    ) -> Intervention:
        _system_flags["safe_mode"]      = False
        _system_flags["exit_only_mode"] = False

        iv = Intervention(
            related_type      = "system",
            related_id        = "global",
            intervention_type = InterventionType.PAUSE_STRATEGY.value,
            reason            = reason,
            priority          = "medium",
            status            = "resolved",
            action_taken      = "Sistem devam ettirildi (safe_mode=False)",
            resolved_at       = datetime.now(timezone.utc),
        )
        session.add(iv)
        await session.commit()

        logger.info("Sistem devam ettirildi: %s", reason)
        return iv

    async def set_exit_only(
        self,
        enabled: bool,
        reason:  str,
        session: AsyncSession,
    ) -> Intervention:
        _system_flags["exit_only_mode"] = enabled

        iv = Intervention(
            related_type      = "system",
            related_id        = "global",
            intervention_type = InterventionType.EXIT_ONLY_MODE.value,
            reason            = reason,
            priority          = "high",
            status            = "resolved",
            action_taken      = f"exit_only_mode={'açık' if enabled else 'kapalı'}",
            resolved_at       = datetime.now(timezone.utc),
        )
        session.add(iv)
        await session.commit()

        logger.warning("Exit-only modu: %s — %s", "AKTİF" if enabled else "KAPALI", reason)
        return iv

    # ------------------------------------------------------------------
    # Emergency Stop
    # ------------------------------------------------------------------

    async def emergency_stop(
        self,
        reason:  str,
        session: AsyncSession,
    ) -> dict:
        """
        Tüm açık pozisyonları mevcut fiyattan simülasyon modunda kapatır.
        Live modda sadece uyarı verir (manual kapatma gerektirir).
        """
        _system_flags["safe_mode"] = True

        result = await session.execute(
            select(Position).where(Position.status == "open")
        )
        open_positions = list(result.scalars().all())

        closed = []
        skipped = []

        for pos in open_positions:
            if pos.is_simulated:
                # Simülasyon: mevcut entry fiyatından kapat (worst case = 0)
                pos.status       = "closed"
                pos.exit_price   = 0.0   # emergency → tam kayıp
                pos.exit_time    = datetime.now(timezone.utc)
                pos.realized_pnl = -(
                    (pos.position_size or 0.0) * (pos.entry_price or 0.0)
                )
                pos.exit_reason  = "emergency_stop"
                pos.unrealized_pnl = 0.0
                closed.append(pos.id)
            else:
                skipped.append(pos.id)
                logger.warning(
                    "Live pozisyon %d manuel kapatılmalı — emergency_stop",
                    pos.id,
                )

        iv = Intervention(
            related_type      = "system",
            related_id        = "global",
            intervention_type = "emergency_stop",
            reason            = reason,
            priority          = "critical",
            status            = "resolved",
            action_taken      = (
                f"{len(closed)} pozisyon kapatıldı, "
                f"{len(skipped)} live pozisyon manuel gerektirir"
            ),
            resolved_at       = datetime.now(timezone.utc),
        )
        session.add(iv)
        await session.commit()

        logger.error(
            "ACİL DURDURMA — %d kapatıldı, %d atlandı. Neden: %s",
            len(closed), len(skipped), reason,
        )
        return {
            "closed_positions":  closed,
            "skipped_positions": skipped,
            "reason":            reason,
            "safe_mode_active":  True,
        }

    # ------------------------------------------------------------------
    # Geçmiş
    # ------------------------------------------------------------------

    async def get_history(
        self,
        session: AsyncSession,
        limit:   int = 50,
    ) -> list[Intervention]:
        result = await session.execute(
            select(Intervention)
            .order_by(desc(Intervention.created_at))
            .limit(limit)
        )
        return list(result.scalars().all())


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_service: Optional[InterventionService] = None


def get_intervention_service() -> InterventionService:
    global _service
    if _service is None:
        _service = InterventionService()
    return _service
