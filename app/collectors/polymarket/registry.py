"""
Market Registry — aktif BTC 5m marketlerinin merkezi in-memory deposu.
Tüm modüller (strateji, risk, exit engine) buradan market verisini okur.
Periyodik olarak Polymarket API'den güncellenir.
"""
from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from app.collectors.polymarket.events import EventTimer, EventTimerRegistry, make_event_timer
from app.collectors.polymarket.mapping import TokenMapping
from app.collectors.polymarket.markets import (
    discover_active_btc5m_markets,
    refresh_market_prices,
)
from app.collectors.polymarket.orderbook import OrderbookSnapshot, fetch_orderbook_snapshot
from app.core.constants import DEFAULT_LAST_ENTRY_WINDOW_SEC
from app.core.logger import get_logger, audit_log

logger = get_logger(__name__)


@dataclass
class MarketState:
    """Registry'deki her market için tam durum."""
    mapping: TokenMapping
    timer: EventTimer
    up_orderbook: OrderbookSnapshot | None = None
    down_orderbook: OrderbookSnapshot | None = None
    last_price_update: float = 0.0
    last_orderbook_update: float = 0.0
    error_count: int = 0
    is_quarantined: bool = False

    @property
    def slug(self) -> str:
        return self.mapping.slug

    @property
    def up_price(self) -> float:
        return self.mapping.up_price

    @property
    def down_price(self) -> float:
        return self.mapping.down_price

    @property
    def spread(self) -> float | None:
        return self.mapping.spread

    @property
    def is_tradeable(self) -> bool:
        return (
            self.mapping.is_tradeable
            and not self.is_quarantined
            and self.timer.can_enter
        )

    def to_dashboard_dict(self) -> dict:
        """Dashboard API için özet."""
        return {
            "slug": self.slug,
            "up_price": round(self.up_price, 4),
            "down_price": round(self.down_price, 4),
            "spread": round(self.spread or 0, 4),
            "best_bid": self.mapping.best_bid,
            "best_ask": self.mapping.best_ask,
            "liquidity": self.mapping.liquidity,
            "end_time": self.mapping.end_time.isoformat(),
            "seconds_remaining": round(self.timer.seconds_remaining, 1),
            "phase": self.timer.phase,
            "can_enter": self.timer.can_enter,
            "accepting_orders": self.mapping.accepting_orders,
            "is_quarantined": self.is_quarantined,
            "last_update": self.last_price_update,
        }


class MarketRegistry:
    """
    Aktif BTC 5m marketlerinin merkezi yöneticisi.

    Sorumluluğu:
    - Düzenli aralıklarla Polymarket'ten aktif market listesini çeker
    - Her market için fiyat ve orderbook verisini güncel tutar
    - Strateji motoruna hazır MarketState nesneleri sunar
    - Süresi dolan marketleri temizler
    - Hata sayılarını izler, quarantine uygular
    """

    def __init__(
        self,
        price_refresh_interval: float = 10.0,    # fiyat güncelleme sıklığı (sn)
        orderbook_refresh_interval: float = 15.0, # orderbook güncelleme (sn)
        discovery_interval: float = 30.0,         # yeni market tarama sıklığı (sn)
        look_ahead_slots: int = 3,                 # kaç sonraki slotu tara
        last_entry_window_sec: float = DEFAULT_LAST_ENTRY_WINDOW_SEC,
        max_error_count: int = 5,                  # quarantine eşiği
    ):
        self._states: dict[str, MarketState] = {}
        self._timer_registry = EventTimerRegistry()
        self._blacklist: set[str] = set()
        self._whitelist: set[str] = set()

        self.price_refresh_interval = price_refresh_interval
        self.orderbook_refresh_interval = orderbook_refresh_interval
        self.discovery_interval = discovery_interval
        self.look_ahead_slots = look_ahead_slots
        self.last_entry_window_sec = last_entry_window_sec
        self.max_error_count = max_error_count

        self._running = False
        self._tasks: list[asyncio.Task] = []
        self._last_discovery: float = 0.0

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    async def start(self) -> None:
        """Registry döngülerini başlatır."""
        if self._running:
            return
        self._running = True
        logger.info("MarketRegistry başlatılıyor...")

        # İlk tarama hemen yap
        await self._discover_markets()

        # Arka plan döngülerini başlat
        self._tasks = [
            asyncio.create_task(self._discovery_loop(), name="market_discovery"),
            asyncio.create_task(self._price_refresh_loop(), name="price_refresh"),
            asyncio.create_task(self._orderbook_refresh_loop(), name="orderbook_refresh"),
            asyncio.create_task(self._cleanup_loop(), name="cleanup"),
        ]
        logger.info(f"MarketRegistry hazır — {len(self._states)} aktif market")

    async def stop(self) -> None:
        """Tüm döngüleri durdurur."""
        self._running = False
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        logger.info("MarketRegistry durduruldu")

    # ── Döngüler ──────────────────────────────────────────────────────────────

    async def _discovery_loop(self) -> None:
        """Belirli aralıklarla yeni aktif market tarar."""
        while self._running:
            await asyncio.sleep(self.discovery_interval)
            try:
                await self._discover_markets()
            except Exception as exc:
                logger.error(f"Market discovery hatası: {exc}", extra={"category": "market"})

    async def _price_refresh_loop(self) -> None:
        """Kayıtlı marketlerin fiyatlarını günceller."""
        while self._running:
            await asyncio.sleep(self.price_refresh_interval)
            try:
                await self._refresh_all_prices()
            except Exception as exc:
                logger.error(f"Fiyat güncelleme hatası: {exc}", extra={"category": "market"})

    async def _orderbook_refresh_loop(self) -> None:
        """Giriş penceresindeki marketlerin orderbooklarını günceller."""
        while self._running:
            await asyncio.sleep(self.orderbook_refresh_interval)
            try:
                await self._refresh_orderbooks()
            except Exception as exc:
                logger.error(f"Orderbook güncelleme hatası: {exc}", extra={"category": "market"})

    async def _cleanup_loop(self) -> None:
        """Süresi dolan ve kapanan marketleri temizler."""
        while self._running:
            await asyncio.sleep(60)
            self._cleanup_expired()

    # ── Keşif ve güncelleme ───────────────────────────────────────────────────

    async def _discover_markets(self) -> None:
        """Aktif BTC 5m marketlerini Polymarket'ten tarar ve registry'e ekler."""
        try:
            mappings = await discover_active_btc5m_markets(
                look_ahead_slots=self.look_ahead_slots,
            )
        except Exception as exc:
            logger.error(f"Market discovery başarısız: {exc}")
            return

        now = time.time()
        added = 0

        for mapping in mappings:
            slug = mapping.slug

            # Blacklist kontrolü
            if slug in self._blacklist:
                continue

            # Zaten varsa mapping'i güncelle
            if slug in self._states:
                self._states[slug].mapping = mapping
                continue

            # Yeni market — kaydet
            timer = make_event_timer(mapping, self.last_entry_window_sec)
            state = MarketState(mapping=mapping, timer=timer)
            self._states[slug] = state
            self._timer_registry.register(mapping, self.last_entry_window_sec)

            audit_log(
                stage="market_matched",
                action="discovered",
                result="added",
                related_type="market",
                related_id=slug,
                detail={
                    "up_price": mapping.up_price,
                    "down_price": mapping.down_price,
                    "end_time": mapping.end_time.isoformat(),
                    "seconds_remaining": round(mapping.end_time.timestamp() - now, 1),
                },
            )
            added += 1

        self._last_discovery = now
        if added:
            logger.info(
                f"Registry güncellendi: +{added} yeni market, toplam={len(self._states)}",
                extra={"category": "market"},
            )

    async def _refresh_all_prices(self) -> None:
        """Tüm aktif marketlerin fiyatlarını günceller."""
        if not self._states:
            return

        mappings = [s.mapping for s in self._states.values()]
        updated = await refresh_market_prices(mappings)

        for mapping in updated:
            if mapping.slug in self._states:
                state = self._states[mapping.slug]
                state.mapping = mapping
                state.last_price_update = time.time()

        logger.debug(f"{len(updated)} market fiyatı güncellendi")

    async def _refresh_orderbooks(self) -> None:
        """
        Giriş penceresindeki veya yakın marketlerin orderbooklarını günceller.
        Tüm marketleri değil, sadece ilgili olanları günceller.
        """
        relevant = [
            state for state in self._states.values()
            if (state.timer.can_enter or state.timer.seconds_remaining < 120)
            and not state.is_quarantined
            and state.mapping.up_token_id
        ]

        if not relevant:
            return

        tasks = []
        for state in relevant:
            tasks.append(
                fetch_orderbook_snapshot(state.mapping.up_token_id, state.slug)
            )

        results = await asyncio.gather(*tasks, return_exceptions=True)

        for state, result in zip(relevant, results):
            if isinstance(result, Exception):
                state.error_count += 1
                if state.error_count >= self.max_error_count:
                    state.is_quarantined = True
                    logger.warning(f"{state.slug} quarantine'e alındı (hata={state.error_count})")
            else:
                state.up_orderbook = result
                state.last_orderbook_update = time.time()
                state.error_count = max(0, state.error_count - 1)

    def _cleanup_expired(self) -> None:
        """Süresi dolan ve kapanan marketleri temizler."""
        expired = [slug for slug, s in self._states.items() if s.timer.is_expired]
        for slug in expired:
            del self._states[slug]
        self._timer_registry.cleanup_expired()
        if expired:
            logger.info(f"Temizlendi: {len(expired)} süresi dolmuş market")

    # ── Public API ────────────────────────────────────────────────────────────

    def get_state(self, slug: str) -> MarketState | None:
        return self._states.get(slug)

    def get_all_states(self) -> list[MarketState]:
        return list(self._states.values())

    def get_tradeable_states(self) -> list[MarketState]:
        """Şu an trade edilebilir (entry window içinde) marketleri döner."""
        return [s for s in self._states.values() if s.is_tradeable]

    def get_active_count(self) -> int:
        return len([s for s in self._states.values() if not s.timer.is_expired])

    def blacklist(self, slug: str) -> None:
        self._blacklist.add(slug)
        self._states.pop(slug, None)
        logger.info(f"{slug} blacklist'e eklendi")

    def whitelist(self, slug: str) -> None:
        self._whitelist.add(slug)
        self._blacklist.discard(slug)
        logger.info(f"{slug} whitelist'e eklendi")

    def remove_quarantine(self, slug: str) -> None:
        if slug in self._states:
            self._states[slug].is_quarantined = False
            self._states[slug].error_count = 0
            logger.info(f"{slug} quarantine kaldırıldı")

    def dashboard_summary(self) -> dict:
        """Dashboard API için tam özet."""
        states = list(self._states.values())
        return {
            "total_monitored": len(states),
            "tradeable_count": len([s for s in states if s.is_tradeable]),
            "quarantined_count": len([s for s in states if s.is_quarantined]),
            "blacklist_count": len(self._blacklist),
            "last_discovery": self._last_discovery,
            "markets": [s.to_dashboard_dict() for s in sorted(
                states, key=lambda x: x.timer.seconds_remaining
            )],
        }

    def __len__(self) -> int:
        return len(self._states)


# Singleton instance (servisler bu instance'ı kullanır)
_registry_instance: MarketRegistry | None = None


def get_market_registry() -> MarketRegistry:
    global _registry_instance
    if _registry_instance is None:
        _registry_instance = MarketRegistry()
    return _registry_instance
