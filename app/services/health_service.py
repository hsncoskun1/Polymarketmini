"""
Health Service — sistem sağlık metriklerini periyodik olarak kaydeder.

Ölçülen metrikler:
  db_latency_ms       — DB SELECT 1 cevap süresi
  gamma_latency_ms    — Polymarket Gamma API ping süresi
  clob_latency_ms     — Polymarket CLOB API ping süresi
  open_positions      — anlık açık pozisyon sayısı
  loop_count          — trading loop döngü sayısı
  error_storm_active  — hata fırtınası bayrağı (0/1)

Background task olarak asyncio.Task içinde çalışır.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.storage.models.intervention import HealthMetric

logger = logging.getLogger(__name__)

# Hata fırtınası: son N saniyede X'ten fazla hata → sistem uyarısı
_ERROR_WINDOW_SEC  = 60
_ERROR_THRESHOLD   = 5
_error_timestamps: list[float] = []


def record_error_event() -> bool:
    """Hata olayı kaydeder; eşik aşıldıysa True döner."""
    now = time.monotonic()
    _error_timestamps.append(now)
    # Pencere dışındakileri temizle
    cutoff = now - _ERROR_WINDOW_SEC
    while _error_timestamps and _error_timestamps[0] < cutoff:
        _error_timestamps.pop(0)
    return len(_error_timestamps) >= _ERROR_THRESHOLD


def is_error_storm_active() -> bool:
    now    = time.monotonic()
    cutoff = now - _ERROR_WINDOW_SEC
    recent = [t for t in _error_timestamps if t >= cutoff]
    return len(recent) >= _ERROR_THRESHOLD


@dataclass
class HealthSnapshot:
    """Tek bir health check'in sonucu."""
    db_ok:           bool            = False
    db_latency_ms:   float | None    = None
    gamma_ok:        bool            = False
    gamma_latency_ms:float | None    = None
    clob_ok:         bool            = False
    clob_latency_ms: float | None    = None
    open_positions:  int             = 0
    loop_count:      int             = 0
    error_storm:     bool            = False
    checked_at:      datetime        = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )

    @property
    def overall_healthy(self) -> bool:
        return self.db_ok and not self.error_storm

    def as_dict(self) -> dict:
        return {
            "db_ok":            self.db_ok,
            "db_latency_ms":    self.db_latency_ms,
            "gamma_ok":         self.gamma_ok,
            "gamma_latency_ms": self.gamma_latency_ms,
            "clob_ok":          self.clob_ok,
            "clob_latency_ms":  self.clob_latency_ms,
            "open_positions":   self.open_positions,
            "loop_count":       self.loop_count,
            "error_storm":      self.error_storm,
            "overall_healthy":  self.overall_healthy,
            "checked_at":       self.checked_at.isoformat(),
        }


class HealthService:
    """
    Periyodik sağlık metrik servisi.

    Kullanım:
        svc = HealthService()
        await svc.start()     # arka planda çalışmaya başlar
        snap = await svc.check_now()
    """

    def __init__(self, interval_sec: float = 30.0) -> None:
        self.interval_sec  = interval_sec
        self._task: asyncio.Task | None = None
        self._stop_event   = asyncio.Event()
        self._last_snapshot: HealthSnapshot | None = None

    # ------------------------------------------------------------------
    # Yaşam döngüsü
    # ------------------------------------------------------------------

    async def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._stop_event.clear()
        self._task = asyncio.create_task(self._run(), name="health_service")
        logger.info("HealthService başlatıldı (interval=%.0fs)", self.interval_sec)

    async def stop(self) -> None:
        if not self._task or self._task.done():
            return
        self._stop_event.set()
        try:
            await asyncio.wait_for(self._task, timeout=10.0)
        except asyncio.TimeoutError:
            self._task.cancel()
        logger.info("HealthService durduruldu")

    # ------------------------------------------------------------------
    # Döngü
    # ------------------------------------------------------------------

    async def _run(self) -> None:
        while not self._stop_event.is_set():
            try:
                snap = await self.check_now()
                await self._persist(snap)
            except Exception as exc:  # noqa: BLE001
                logger.error("HealthService hata: %s", exc, exc_info=True)
            try:
                await asyncio.wait_for(
                    asyncio.shield(asyncio.Event().wait()),
                    timeout=self.interval_sec,
                )
            except asyncio.TimeoutError:
                pass
            except asyncio.CancelledError:
                break

    # ------------------------------------------------------------------
    # Anlık kontrol
    # ------------------------------------------------------------------

    async def check_now(self) -> HealthSnapshot:
        """Tüm bileşenleri test eder, HealthSnapshot döner."""
        snap = HealthSnapshot()

        # DB
        try:
            from app.storage.db import get_engine
            from sqlalchemy import text
            engine = get_engine()
            t0 = time.monotonic()
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            snap.db_latency_ms = round((time.monotonic() - t0) * 1000, 2)
            snap.db_ok = True
        except Exception as exc:
            logger.warning("DB sağlık hatası: %s", exc)

        # Gamma API
        try:
            import httpx
            t0 = time.monotonic()
            async with httpx.AsyncClient(timeout=5.0) as c:
                r = await c.get("https://gamma-api.polymarket.com/markets?limit=1")
            snap.gamma_latency_ms = round((time.monotonic() - t0) * 1000, 2)
            snap.gamma_ok = r.status_code < 500
        except Exception:
            pass

        # CLOB API
        try:
            import httpx
            t0 = time.monotonic()
            async with httpx.AsyncClient(timeout=5.0) as c:
                r = await c.get("https://clob.polymarket.com/")
            snap.clob_latency_ms = round((time.monotonic() - t0) * 1000, 2)
            snap.clob_ok = r.status_code < 500
        except Exception:
            pass

        # Trading loop sayacı
        try:
            from app.trading.loop import get_trading_loop
            snap.loop_count = get_trading_loop().stats.loop_count
        except Exception:
            pass

        # Açık pozisyon sayısı
        try:
            from sqlalchemy import select, func
            from app.storage.models.position import Position
            engine = get_engine()
            from sqlalchemy.ext.asyncio import async_sessionmaker
            factory = async_sessionmaker(engine, expire_on_commit=False)
            async with factory() as session:
                snap.open_positions = await session.scalar(
                    select(func.count()).select_from(Position).where(
                        Position.status == "open"
                    )
                ) or 0
        except Exception:
            pass

        # Hata fırtınası
        snap.error_storm = is_error_storm_active()

        self._last_snapshot = snap

        if not snap.overall_healthy:
            logger.warning(
                "Sağlık uyarısı: db_ok=%s error_storm=%s",
                snap.db_ok, snap.error_storm,
            )

        return snap

    def get_last_snapshot(self) -> HealthSnapshot | None:
        return self._last_snapshot

    # ------------------------------------------------------------------
    # DB'ye kaydet
    # ------------------------------------------------------------------

    async def _persist(self, snap: HealthSnapshot) -> None:
        """HealthMetric kayıtlarını DB'ye yazar."""
        try:
            from app.storage.db import get_engine
            from sqlalchemy.ext.asyncio import async_sessionmaker
            engine  = get_engine()
            factory = async_sessionmaker(engine, expire_on_commit=False)

            metrics = [
                ("db_latency_ms",    snap.db_latency_ms,    "ms"),
                ("gamma_latency_ms", snap.gamma_latency_ms, "ms"),
                ("clob_latency_ms",  snap.clob_latency_ms,  "ms"),
                ("open_positions",   float(snap.open_positions), "count"),
                ("loop_count",       float(snap.loop_count),     "count"),
                ("error_storm",      1.0 if snap.error_storm else 0.0, "bool"),
                ("db_healthy",       1.0 if snap.db_ok else 0.0,       "bool"),
                ("gamma_healthy",    1.0 if snap.gamma_ok else 0.0,    "bool"),
                ("clob_healthy",     1.0 if snap.clob_ok else 0.0,     "bool"),
            ]

            async with factory() as session:
                for name, value, unit in metrics:
                    if value is None:
                        continue
                    session.add(HealthMetric(
                        metric_name  = name,
                        metric_value = value,
                        unit         = unit,
                    ))
                await session.commit()
        except Exception as exc:  # noqa: BLE001
            logger.debug("HealthMetric kayıt hatası: %s", exc)


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_health_service: HealthService | None = None


def get_health_service(interval_sec: float = 30.0) -> HealthService:
    global _health_service
    if _health_service is None:
        _health_service = HealthService(interval_sec=interval_sec)
    return _health_service
