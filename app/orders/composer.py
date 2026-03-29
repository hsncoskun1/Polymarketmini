"""
Order Composer — sinyal + profil → emir parametreleri.

Çalışma prensibi:
  - Dominant tarafın token_id'sini TokenMapping'ten alır
  - Fiyatı orderbook'tan hesaplar (slippage ekler)
  - USDC büyüklüğünü kontrat büyüklüğüne çevirir
  - OrderRequest dataclass'ı üretir — bu nesne executor'a gider
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from app.collectors.polymarket.registry import MarketState
from app.core.utils import generate_client_order_id, round_price

logger = logging.getLogger(__name__)

# Polymarket minimum fiyat adımı
PRICE_TICK = 0.01
# Slippage tampon katsayısı (alış için fiyatı biraz yukarı it)
DEFAULT_SLIPPAGE_BPS = 50   # 0.50%


@dataclass
class OrderRequest:
    """
    Executor'a iletilen emir isteği.
    Hem paper hem de live modda aynı yapı kullanılır.
    """
    client_order_id: str
    market_id:       str            # slug
    token_id:        str            # CLOB token_id
    side:            str            # "UP" veya "DOWN"
    price:           float          # 0.0 – 1.0
    size_usdc:       float          # USD cinsinden işlem büyüklüğü
    size_shares:     float          # kontrat adedi (size_usdc / price)
    slippage_bps:    int            # uygulandı bps
    profile_name:    str
    is_simulated:    bool = False

    def as_dict(self) -> dict:
        return {
            "client_order_id": self.client_order_id,
            "market_id":       self.market_id,
            "token_id":        self.token_id,
            "side":            self.side,
            "price":           self.price,
            "size_usdc":       self.size_usdc,
            "size_shares":     round(self.size_shares, 4),
            "slippage_bps":    self.slippage_bps,
            "profile_name":    self.profile_name,
            "is_simulated":    self.is_simulated,
        }


class OrderComposer:
    """
    ScoringResult + MarketState + profil parametrelerinden OrderRequest üretir.
    """

    def compose(
        self,
        state:         MarketState,
        dominant_side: str,
        size_usdc:     float,
        profile_name:  str,
        slippage_bps:  int  = DEFAULT_SLIPPAGE_BPS,
        is_simulated:  bool = False,
    ) -> OrderRequest | None:
        """
        Emir parametrelerini hesaplar.

        Args:
            state:         MarketRegistry'den gelen piyasa durumu
            dominant_side: "UP" veya "DOWN"
            size_usdc:     İşlem büyüklüğü (USD)
            profile_name:  Strateji profil adı (kayıt için)
            slippage_bps:  Slippage toleransı (bps cinsinden)
            is_simulated:  Paper trade mi?

        Returns:
            OrderRequest veya None (yetersiz veri)
        """
        m = state.mapping

        # Token ID
        try:
            token_id = m.token_id_for(dominant_side)
        except Exception:
            logger.warning("token_id bulunamadı: %s / %s", m.slug, dominant_side)
            return None

        # Baz fiyat
        base_price = m.up_price if dominant_side == "UP" else m.down_price
        if base_price <= 0.0 or base_price >= 1.0:
            logger.warning("Geçersiz fiyat: %s", base_price)
            return None

        # Slippage uygula (alış → fiyatı yukarı it)
        slip_factor = 1.0 + (slippage_bps / 10_000.0)
        raw_price   = base_price * slip_factor
        price       = round_price(min(raw_price, 0.99), tick=PRICE_TICK)

        # Kontrat adedi
        if price <= 0.0:
            return None
        size_shares = round(size_usdc / price, 4)

        client_oid = generate_client_order_id(m.slug, dominant_side)

        req = OrderRequest(
            client_order_id = client_oid,
            market_id       = m.slug,
            token_id        = token_id,
            side            = dominant_side,
            price           = price,
            size_usdc       = size_usdc,
            size_shares     = size_shares,
            slippage_bps    = slippage_bps,
            profile_name    = profile_name,
            is_simulated    = is_simulated,
        )

        logger.debug(
            "OrderRequest oluşturuldu: %s %s @ %.4f (%.2f USDC / %.4f shares)",
            dominant_side, m.slug, price, size_usdc, size_shares,
        )
        return req
