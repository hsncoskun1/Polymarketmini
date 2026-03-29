"""
RuleContext — kural motoruna aktarılan değerlendirme bağlamı.
MarketState + profil ayarları + durum bilgisi tek nesnede toplanır.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app.collectors.polymarket.registry import MarketState
    from app.collectors.polymarket.orderbook import OrderbookSnapshot
    from app.storage.models.strategy_profile import StrategyProfile


@dataclass
class RuleContext:
    """
    Bir sinyal değerlendirmesi için gereken tüm veri.
    Her kural bu context'ten ihtiyacı olan değeri alır.
    """

    # ── Piyasa verisi ──────────────────────────────────────────────────────
    slug: str
    up_price: float               # UP outcome olasılığı (0.0 – 1.0)
    down_price: float             # DOWN outcome olasılığı
    spread: float                 # best_ask - best_bid
    best_bid: float | None
    best_ask: float | None
    liquidity: float              # toplam orderbook likiditesi ($)

    # Orderbook snapshot (derinlik analizi için)
    up_orderbook: "OrderbookSnapshot | None" = None

    # ── Zaman bilgisi ──────────────────────────────────────────────────────
    seconds_remaining: float = 0.0
    event_end_time: datetime | None = None

    # ── Strateji profili parametreleri ────────────────────────────────────
    min_probability_threshold: float = 0.90
    last_entry_window_sec: float = 60.0
    cutoff_sec: float = 30.0
    spread_ceiling: float = 0.05
    liquidity_min_depth: float = 100.0
    cooldown_sec: float = 60.0
    duplicate_lock_window_sec: float = 10.0
    strategy_profile_id: int | None = None
    strategy_profile_name: str = "default"

    # ── Durum bilgisi (duplicate / cooldown için) ─────────────────────────
    last_trade_time_for_market: float | None = None   # unix timestamp
    existing_signal_keys: set[str] = field(default_factory=set)
    signal_key: str = ""

    # ── Ek bağlam ──────────────────────────────────────────────────────────
    evaluation_time: datetime = field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    extra: dict[str, Any] = field(default_factory=dict)

    # ── Türetilmiş özellikler ──────────────────────────────────────────────

    @property
    def dominant_side(self) -> str:
        """Daha yüksek olasılıklı taraf: UP veya DOWN."""
        return "UP" if self.up_price >= self.down_price else "DOWN"

    @property
    def dominant_price(self) -> float:
        return max(self.up_price, self.down_price)

    @property
    def spread_pct(self) -> float:
        if self.best_ask and self.best_ask > 0:
            return self.spread / self.best_ask
        return self.spread

    @property
    def top3_ask_depth(self) -> float:
        if self.up_orderbook:
            return self.up_orderbook.top3_ask_depth
        return self.liquidity  # fallback

    @classmethod
    def from_market_state(
        cls,
        state: "MarketState",
        profile_params: dict | None = None,
        last_trade_time: float | None = None,
        existing_signal_keys: set[str] | None = None,
        signal_key: str = "",
    ) -> "RuleContext":
        """MarketState'ten RuleContext oluşturur."""
        params = profile_params or {}
        m = state.mapping
        ob = state.up_orderbook

        return cls(
            slug=m.slug,
            up_price=m.up_price,
            down_price=m.down_price,
            spread=m.spread or 0.0,
            best_bid=m.best_bid,
            best_ask=m.best_ask,
            liquidity=m.liquidity or 0.0,
            up_orderbook=ob,
            seconds_remaining=state.timer.seconds_remaining,
            event_end_time=m.end_time,
            min_probability_threshold=params.get("min_probability_threshold", 0.90),
            last_entry_window_sec=params.get("last_entry_window_sec", 60.0),
            cutoff_sec=params.get("cutoff_sec", 30.0),
            spread_ceiling=params.get("spread_ceiling", 0.05),
            liquidity_min_depth=params.get("liquidity_min_depth", 100.0),
            cooldown_sec=params.get("cooldown_sec", 60.0),
            duplicate_lock_window_sec=params.get("duplicate_lock_window_sec", 10.0),
            strategy_profile_id=params.get("strategy_profile_id"),
            strategy_profile_name=params.get("strategy_profile_name", "default"),
            last_trade_time_for_market=last_trade_time,
            existing_signal_keys=existing_signal_keys or set(),
            signal_key=signal_key,
        )
