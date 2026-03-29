"""
Token ID ve outcome eşleştirme — BTC 5m market yapısı için.
Her market'in UP/DOWN token_id'lerini normalize eder.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.core.enums import Side
from app.core.logger import get_logger

logger = get_logger(__name__)


@dataclass
class TokenMapping:
    """
    Bir BTC 5m market'inin tam kimlik ve token haritası.
    Bot bu nesne üzerinden hangi token'a order göndereceğini bilir.
    """
    # Kimlikler
    market_id: str          # Gamma market id (sayısal)
    event_id: str           # Gamma event id
    condition_id: str       # CLOB condition_id (0x...)
    slug: str               # btc-updown-5m-{ts}

    # Zaman
    end_time: datetime
    start_time: datetime | None = None

    # Outcome → token_id haritası
    up_token_id: str = ""
    down_token_id: str = ""

    # Fiyat (son güncelleme)
    up_price: float = 0.0
    down_price: float = 0.0

    # Durum
    active: bool = True
    accepting_orders: bool = True
    closed: bool = False

    # Orderbook kalitesi
    spread: float | None = None
    best_bid: float | None = None
    best_ask: float | None = None
    liquidity: float | None = None

    def token_id_for(self, side: Side | str) -> str:
        """UP veya DOWN için token_id döner."""
        s = side if isinstance(side, str) else side.value
        if s.upper() in ("UP", "YES"):
            return self.up_token_id
        return self.down_token_id

    def price_for(self, side: Side | str) -> float:
        """UP veya DOWN için son fiyat döner."""
        s = side if isinstance(side, str) else side.value
        if s.upper() in ("UP", "YES"):
            return self.up_price
        return self.down_price

    @property
    def seconds_remaining(self) -> float:
        """Market bitişine kaç saniye kaldığını döner."""
        return (self.end_time - datetime.now(timezone.utc)).total_seconds()

    @property
    def is_tradeable(self) -> bool:
        """Trade edilebilir mi?"""
        return self.active and self.accepting_orders and not self.closed and self.seconds_remaining > 5

    def __repr__(self) -> str:
        rem = self.seconds_remaining
        return (
            f"<TokenMapping {self.slug} "
            f"UP={self.up_price:.3f} DOWN={self.down_price:.3f} "
            f"rem={rem:.0f}s tradeable={self.is_tradeable}>"
        )


def parse_token_mapping_from_gamma(market: dict, event: dict | None = None) -> TokenMapping | None:
    """
    Gamma API /markets yanıtından TokenMapping oluşturur.
    market: Gamma markets listesindeki bir market dict'i
    event: üst event dict'i (opsiyonel, id için)
    """
    try:
        slug = market.get("slug", "")
        market_id = str(market.get("id", ""))
        event_id = str(event.get("id", "")) if event else str(market.get("eventId", ""))
        condition_id = market.get("conditionId", "")

        # endDate parse
        end_str = market.get("endDate", "")
        if not end_str:
            logger.warning(f"endDate yok: {slug}")
            return None
        end_time = datetime.fromisoformat(end_str.replace("Z", "+00:00"))

        start_str = market.get("startDate") or market.get("createdAt", "")
        start_time = datetime.fromisoformat(start_str.replace("Z", "+00:00")) if start_str else None

        # Token ID'leri
        clob_tokens_raw = market.get("clobTokenIds", "[]")
        if isinstance(clob_tokens_raw, str):
            clob_tokens = json.loads(clob_tokens_raw)
        else:
            clob_tokens = clob_tokens_raw or []

        # Outcome → token eşleşmesi
        outcomes_raw = market.get("outcomes", '["Up","Down"]')
        if isinstance(outcomes_raw, str):
            outcomes = json.loads(outcomes_raw)
        else:
            outcomes = outcomes_raw or ["Up", "Down"]

        prices_raw = market.get("outcomePrices", '["0.5","0.5"]')
        if isinstance(prices_raw, str):
            prices = json.loads(prices_raw)
        else:
            prices = prices_raw or ["0.5", "0.5"]

        up_token_id = ""
        down_token_id = ""
        up_price = 0.0
        down_price = 0.0

        for i, outcome in enumerate(outcomes):
            token_id = clob_tokens[i] if i < len(clob_tokens) else ""
            price = float(prices[i]) if i < len(prices) else 0.0
            if outcome.lower() in ("up", "yes"):
                up_token_id = token_id
                up_price = price
            elif outcome.lower() in ("down", "no"):
                down_token_id = token_id
                down_price = price

        return TokenMapping(
            market_id=market_id,
            event_id=event_id,
            condition_id=condition_id,
            slug=slug,
            end_time=end_time,
            start_time=start_time,
            up_token_id=up_token_id,
            down_token_id=down_token_id,
            up_price=up_price,
            down_price=down_price,
            active=market.get("active", True),
            accepting_orders=market.get("acceptingOrders", True),
            closed=market.get("closed", False),
            spread=float(market.get("spread", 0) or 0),
            best_bid=float(market.get("bestBid", 0) or 0) if market.get("bestBid") else None,
            best_ask=float(market.get("bestAsk", 0) or 0) if market.get("bestAsk") else None,
            liquidity=float(market.get("liquidityClob") or market.get("liquidity") or 0),
        )

    except Exception as exc:
        logger.error(f"TokenMapping parse hatası ({market.get('slug', '?')}): {exc}")
        return None


def parse_token_mapping_from_clob(clob_market: dict) -> TokenMapping | None:
    """
    CLOB API /markets/{condition_id} yanıtından TokenMapping oluşturur.
    """
    try:
        condition_id = clob_market.get("condition_id", "")
        question = clob_market.get("question", "")
        end_str = clob_market.get("end_date_iso") or clob_market.get("end_date", "")
        if not end_str:
            return None
        if "T" not in end_str:
            end_str += "T00:00:00Z"
        end_time = datetime.fromisoformat(end_str.replace("Z", "+00:00"))

        tokens = clob_market.get("tokens", [])
        up_token_id = ""
        down_token_id = ""
        up_price = 0.0
        down_price = 0.0

        for t in tokens:
            outcome = t.get("outcome", "").lower()
            token_id = t.get("token_id", "")
            price = float(t.get("price", 0) or 0)
            if outcome in ("up", "yes"):
                up_token_id = token_id
                up_price = price
            elif outcome in ("down", "no"):
                down_token_id = token_id
                down_price = price

        return TokenMapping(
            market_id="",
            event_id="",
            condition_id=condition_id,
            slug=clob_market.get("market_slug", ""),
            end_time=end_time,
            up_token_id=up_token_id,
            down_token_id=down_token_id,
            up_price=up_price,
            down_price=down_price,
            active=clob_market.get("active", True),
            accepting_orders=clob_market.get("accepting_orders", True),
            closed=clob_market.get("closed", False),
        )

    except Exception as exc:
        logger.error(f"CLOB TokenMapping parse hatası: {exc}")
        return None
