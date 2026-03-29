"""
/api/v1/markets endpoint'leri — aktif BTC 5m market verileri.
"""
from __future__ import annotations

from fastapi import APIRouter, Query

from app.collectors.polymarket.registry import get_market_registry
from app.collectors.polymarket.markets import discover_active_btc5m_markets
from app.collectors.health import check_collector_health, get_collector_health

router = APIRouter(prefix="/markets", tags=["markets"])


@router.get("/", summary="Aktif BTC 5m market listesi")
async def list_markets():
    """Registry'deki tüm aktif BTC 5m marketleri döner."""
    registry = get_market_registry()
    return registry.dashboard_summary()


@router.get("/tradeable", summary="Trade edilebilir marketler")
async def tradeable_markets():
    """Şu an giriş penceresinde ve trade edilebilir marketleri döner."""
    registry = get_market_registry()
    states = registry.get_tradeable_states()
    return {
        "count": len(states),
        "markets": [s.to_dashboard_dict() for s in states],
    }


@router.get("/scan", summary="Polymarket'ten anlık aktif market taraması")
async def scan_markets(look_ahead: int = Query(default=3, ge=1, le=10)):
    """
    Polymarket Gamma API'den anlık aktif BTC 5m market taraması yapar.
    Registry'yi günceller ve bulunan marketleri döner.
    """
    mappings = await discover_active_btc5m_markets(look_ahead_slots=look_ahead)
    return {
        "found": len(mappings),
        "markets": [
            {
                "slug": m.slug,
                "up_price": round(m.up_price, 4),
                "down_price": round(m.down_price, 4),
                "spread": round(m.spread or 0, 4),
                "end_time": m.end_time.isoformat(),
                "seconds_remaining": round(m.seconds_remaining, 1),
                "accepting_orders": m.accepting_orders,
                "up_token_id": m.up_token_id[:20] + "..." if m.up_token_id else "",
                "down_token_id": m.down_token_id[:20] + "..." if m.down_token_id else "",
            }
            for m in mappings
        ],
    }


@router.get("/collector-health", summary="Collector API sağlık durumu")
async def collector_health():
    """Polymarket Gamma ve CLOB API bağlantı sağlığını kontrol eder."""
    health = await check_collector_health()
    return health.to_dict()


@router.get("/{slug}", summary="Belirli bir market'in detay verisi")
async def get_market(slug: str):
    """Slug ile belirli bir market'in tam durumunu döner."""
    registry = get_market_registry()
    state = registry.get_state(slug)
    if not state:
        return {"error": "Market bulunamadı veya aktif değil", "slug": slug}
    return state.to_dashboard_dict()
