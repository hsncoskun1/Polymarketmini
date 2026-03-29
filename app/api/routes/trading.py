"""
Trading API — loop kontrolü ve durum bilgisi.

Endpoints:
  POST /api/v1/trading/start    — trading loop + position tracker'ı başlat
  POST /api/v1/trading/stop     — döngüleri durdur
  GET  /api/v1/trading/status   — loop istatistikleri
  GET  /api/v1/trading/registry — market registry özeti
"""
from __future__ import annotations

from fastapi import APIRouter

from app.trading.loop import get_trading_loop
from app.trading.position_tracker import get_position_tracker
from app.collectors.polymarket.registry import get_market_registry

router = APIRouter(prefix="/trading", tags=["trading"])


@router.post("/start")
async def start_trading() -> dict:
    """Trading loop ve position tracker'ı başlatır."""
    loop    = get_trading_loop()
    tracker = get_position_tracker()

    await loop.start()
    await tracker.start()

    return {
        "message": "Trading loop başlatıldı",
        "loop":    loop.stats.as_dict(),
        "tracker": tracker.stats.as_dict(),
    }


@router.post("/stop")
async def stop_trading() -> dict:
    """Trading loop ve position tracker'ı durdurur."""
    loop    = get_trading_loop()
    tracker = get_position_tracker()

    await loop.stop()
    await tracker.stop()

    return {
        "message": "Trading loop durduruldu",
        "loop":    loop.stats.as_dict(),
        "tracker": tracker.stats.as_dict(),
    }


@router.get("/status")
async def trading_status() -> dict:
    """Loop ve tracker istatistiklerini döner."""
    loop    = get_trading_loop()
    tracker = get_position_tracker()
    registry = get_market_registry()

    return {
        "loop":     loop.stats.as_dict(),
        "tracker":  tracker.stats.as_dict(),
        "registry": registry.dashboard_summary(),
    }


@router.get("/registry")
async def registry_summary() -> dict:
    """Market registry anlık durumu."""
    return get_market_registry().dashboard_summary()
