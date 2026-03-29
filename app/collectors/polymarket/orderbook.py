"""
Polymarket CLOB orderbook veri çekme modülü.
Token ID bazlı orderbook, spread, derinlik ve fill kalitesi hesaplar.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from app.collectors.polymarket.client import make_client
from app.core.logger import get_logger

logger = get_logger(__name__)


@dataclass
class OrderbookSnapshot:
    """Bir token'ın anlık orderbook durumu."""
    token_id: str
    market_slug: str = ""

    # En iyi fiyatlar
    best_bid: float = 0.0
    best_ask: float = 0.0
    spread: float = 0.0
    midpoint: float = 0.0
    last_trade_price: float = 0.0

    # Derinlik
    bid_depth_total: float = 0.0   # toplam bid tarafı hacmi ($)
    ask_depth_total: float = 0.0   # toplam ask tarafı hacmi ($)
    top3_bid_depth: float = 0.0    # ilk 3 level bid hacmi
    top3_ask_depth: float = 0.0    # ilk 3 level ask hacmi

    # CLOB meta
    min_order_size: float = 5.0
    tick_size: float = 0.01

    # Ham veri
    bids: list[dict] = field(default_factory=list)  # [{"price": "0.95", "size": "100"}, ...]
    asks: list[dict] = field(default_factory=list)

    # Kalite skoru (0-1)
    quality_score: float = 0.0

    # Hata durumu
    fetch_error: str | None = None
    timestamp: float = 0.0

    @property
    def is_valid(self) -> bool:
        return self.fetch_error is None and self.best_ask > 0

    @property
    def spread_pct(self) -> float:
        """Spread yüzde olarak (ask bazında)."""
        if self.best_ask <= 0:
            return 1.0
        return self.spread / self.best_ask

    def expected_fill_price(self, size: float, side: str = "buy") -> float:
        """
        Belirli bir size için beklenen ortalama fill fiyatını hesaplar.
        side: "buy" → ask tarafından, "sell" → bid tarafından
        """
        levels = self.asks if side == "buy" else self.bids
        if not levels:
            return self.best_ask if side == "buy" else self.best_bid

        remaining = size
        total_cost = 0.0
        for level in levels:
            price = float(level.get("price", 0))
            available = float(level.get("size", 0))
            fill = min(remaining, available)
            total_cost += fill * price
            remaining -= fill
            if remaining <= 0:
                break

        if remaining > 0:
            # Orderbook yetersiz, son bilinen fiyatı kullan
            last_price = float(levels[-1].get("price", 0)) if levels else 0
            total_cost += remaining * last_price

        return total_cost / size if size > 0 else 0.0


def _calculate_quality_score(snap: OrderbookSnapshot) -> float:
    """
    Orderbook kalite skoru (0.0 - 1.0):
    - spread dar ise puan yüksek
    - derinlik yeterli ise puan yüksek
    """
    score = 1.0

    # Spread penaltısı
    if snap.spread_pct > 0.10:
        score -= 0.5
    elif snap.spread_pct > 0.05:
        score -= 0.3
    elif snap.spread_pct > 0.02:
        score -= 0.1

    # Derinlik kontrolü ($100 minimum)
    if snap.top3_ask_depth < 50:
        score -= 0.3
    elif snap.top3_ask_depth < 100:
        score -= 0.15

    return max(0.0, round(score, 3))


async def fetch_orderbook_snapshot(
    token_id: str,
    market_slug: str = "",
) -> OrderbookSnapshot:
    """
    CLOB API'den token_id için orderbook snapshot çeker.
    """
    import time

    snap = OrderbookSnapshot(token_id=token_id, market_slug=market_slug, timestamp=time.time())

    try:
        async with make_client() as client:
            data = await client.clob_get("/book", params={"token_id": token_id})

        if not data or isinstance(data, str):
            snap.fetch_error = "Boş yanıt"
            return snap

        snap.bids = sorted(
            data.get("bids", []),
            key=lambda x: float(x.get("price", 0)),
            reverse=True,  # yüksekten düşüğe
        )
        snap.asks = sorted(
            data.get("asks", []),
            key=lambda x: float(x.get("price", 0)),
        )

        # Best bid / ask
        if snap.bids:
            snap.best_bid = float(snap.bids[0].get("price", 0))
        if snap.asks:
            snap.best_ask = float(snap.asks[0].get("price", 0))

        snap.last_trade_price = float(data.get("last_trade_price", 0) or 0)
        snap.min_order_size   = float(data.get("min_order_size", 5))
        snap.tick_size        = float(data.get("tick_size", 0.01))

        # Spread ve midpoint
        if snap.best_bid > 0 and snap.best_ask > 0:
            snap.spread   = snap.best_ask - snap.best_bid
            snap.midpoint = (snap.best_bid + snap.best_ask) / 2
        elif snap.best_ask > 0:
            snap.midpoint = snap.best_ask

        # Derinlik hesapla
        snap.bid_depth_total = sum(float(l.get("size", 0)) for l in snap.bids)
        snap.ask_depth_total = sum(float(l.get("size", 0)) for l in snap.asks)
        snap.top3_bid_depth  = sum(float(l.get("size", 0)) for l in snap.bids[:3])
        snap.top3_ask_depth  = sum(float(l.get("size", 0)) for l in snap.asks[:3])

        snap.quality_score = _calculate_quality_score(snap)

    except Exception as exc:
        snap.fetch_error = str(exc)[:200]
        logger.warning(f"Orderbook çekme hatası ({token_id[:20]}...): {exc}")

    return snap


async def fetch_both_sides_orderbook(
    up_token_id: str,
    down_token_id: str,
    slug: str = "",
) -> tuple[OrderbookSnapshot, OrderbookSnapshot]:
    """UP ve DOWN tokenlarının orderbooklarını paralel çeker."""
    up_snap, down_snap = await asyncio.gather(
        fetch_orderbook_snapshot(up_token_id, slug),
        fetch_orderbook_snapshot(down_token_id, slug),
    )
    return up_snap, down_snap


import asyncio  # noqa: E402 (circular import önlemi için sona koy)
