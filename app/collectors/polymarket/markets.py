"""
Polymarket BTC 5m market keşif ve veri toplama modülü.
Gamma API + CLOB API kullanarak aktif marketleri bulur ve güncel tutar.

Slug pattern: btc-updown-5m-{unix_end_timestamp}
  - timestamp 300'ün katı (5 dakika = 300 saniye)
  - end_timestamp = ((now // 300) + 1) * 300  →  bir sonraki 5 dakika sonu
"""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from typing import Any

from app.collectors.polymarket.client import make_client
from app.collectors.polymarket.mapping import TokenMapping, parse_token_mapping_from_gamma
from app.collectors.polymarket.orderbook import fetch_orderbook_snapshot
from app.core.constants import POLYMARKET_GAMMA_BASE_URL
from app.core.logger import get_logger, audit_log
from app.core.utils import utcnow

logger = get_logger(__name__)

# ── Slug üretimi ──────────────────────────────────────────────────────────────

BTC_5M_SLUG_PREFIX = "btc-updown-5m"
SLOT_SECONDS = 300  # 5 dakika


def current_slot_end_ts(now_unix: float | None = None) -> int:
    """
    Şu anki 5 dakikalık pencerenin bitiş unix timestamp'ini döner.
    Örn: saat 11:37 → 11:40'ın unix timestamp'i
    """
    now = int(now_unix or time.time())
    return ((now // SLOT_SECONDS) + 1) * SLOT_SECONDS


def make_btc5m_slug(end_ts: int) -> str:
    return f"{BTC_5M_SLUG_PREFIX}-{end_ts}"


def upcoming_slot_end_timestamps(count: int = 4, now_unix: float | None = None) -> list[int]:
    """
    Şimdiden itibaren `count` adet ileriki 5 dakikalık slot bitiş timestamp'lerini döner.
    İlk öğe = mevcut pencere sonu.
    """
    base = current_slot_end_ts(now_unix)
    return [base + i * SLOT_SECONDS for i in range(count)]


# ── Tek market verisi çekme ───────────────────────────────────────────────────

async def fetch_market_by_slug(slug: str) -> TokenMapping | None:
    """
    Gamma API'den slug ile tek market verisini çeker ve TokenMapping döner.
    Market yoksa veya aktif değilse None döner.
    """
    async with make_client() as client:
        data = await client.gamma_get("/markets", params={"slug": slug})

    if not data or not isinstance(data, list) or len(data) == 0:
        return None

    market = data[0]
    mapping = parse_token_mapping_from_gamma(market)

    if mapping is None:
        return None

    # Aktif ve acceptingOrders kontrolü
    if not mapping.active or mapping.closed:
        logger.debug(f"{slug} aktif değil, atlanıyor")
        return None

    return mapping


async def fetch_market_full_data(mapping: TokenMapping) -> TokenMapping:
    """
    Mevcut bir TokenMapping'in fiyat ve orderbook verilerini tazeler.
    Gamma'dan fiyat + CLOB'dan orderbook bilgisi alır.
    """
    async with make_client() as client:
        # Gamma'dan güncel fiyat
        gamma_data = await client.gamma_get("/markets", params={"slug": mapping.slug})
        if gamma_data and isinstance(gamma_data, list) and gamma_data:
            m = gamma_data[0]
            import json as _json
            prices_raw = m.get("outcomePrices", '["0.5","0.5"]')
            prices = _json.loads(prices_raw) if isinstance(prices_raw, str) else prices_raw

            outcomes_raw = m.get("outcomes", '["Up","Down"]')
            outcomes = _json.loads(outcomes_raw) if isinstance(outcomes_raw, str) else outcomes_raw

            for i, outcome in enumerate(outcomes):
                if outcome.lower() in ("up", "yes") and i < len(prices):
                    mapping.up_price = float(prices[i])
                elif outcome.lower() in ("down", "no") and i < len(prices):
                    mapping.down_price = float(prices[i])

            mapping.spread   = float(m.get("spread") or 0)
            mapping.best_bid = float(m.get("bestBid") or 0) if m.get("bestBid") else None
            mapping.best_ask = float(m.get("bestAsk") or 0) if m.get("bestAsk") else None
            mapping.liquidity= float(m.get("liquidityClob") or m.get("liquidity") or 0)
            mapping.accepting_orders = m.get("acceptingOrders", True)
            mapping.closed   = m.get("closed", False)

    return mapping


# ── Aktif BTC 5m marketleri toplu çekme ──────────────────────────────────────

async def discover_active_btc5m_markets(
    look_ahead_slots: int = 3,
    now_unix: float | None = None,
) -> list[TokenMapping]:
    """
    Mevcut pencere + ileriki N slotu tarayarak aktif BTC 5m marketleri döner.

    Strateji:
      1. Şimdiki + look_ahead_slots kadar 5 dakikalık pencereyi sluglara çevir
      2. Gamma API'den paralel sorgula
      3. Aktif olanları döndür
    """
    timestamps = upcoming_slot_end_timestamps(look_ahead_slots + 1, now_unix)
    slugs = [make_btc5m_slug(ts) for ts in timestamps]

    logger.debug(f"BTC 5m tarama: {slugs}")

    tasks = [fetch_market_by_slug(slug) for slug in slugs]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    active: list[TokenMapping] = []
    for slug, result in zip(slugs, results):
        if isinstance(result, Exception):
            logger.warning(f"{slug} çekilirken hata: {result}")
            continue
        if result is not None:
            active.append(result)
            logger.debug(f"Aktif market bulundu: {result}")

    logger.info(
        f"BTC 5m tarama tamamlandı: {len(active)}/{len(slugs)} aktif market",
        extra={"category": "market", "context": {"slugs": slugs, "found": len(active)}},
    )
    return active


async def refresh_market_prices(mappings: list[TokenMapping]) -> list[TokenMapping]:
    """
    Var olan mapping listesinin fiyatlarını paralel olarak yeniler.
    """
    tasks = [fetch_market_full_data(m) for m in mappings]
    updated = await asyncio.gather(*tasks, return_exceptions=True)

    result: list[TokenMapping] = []
    for original, update in zip(mappings, updated):
        if isinstance(update, Exception):
            logger.warning(f"{original.slug} güncelleme hatası: {update}")
            result.append(original)  # eski veriyi koru
        else:
            result.append(update)

    return result


# ── Gamma toplu market tarama (gelecek marketler) ────────────────────────────

async def fetch_upcoming_btc5m_from_gamma(limit: int = 10) -> list[TokenMapping]:
    """
    Gamma API /events endpoint'inden btc-updown-5m slug içeren
    aktif event'leri tarar. Yakın gelecek marketleri keşfeder.
    """
    found: list[TokenMapping] = []

    # Önce birkaç slug'ı doğrudan sorgula (en güvenilir yöntem)
    now = time.time()
    # Geniş arama: son 1 saat + sonraki 1 saat
    start_ts = int((now // SLOT_SECONDS) - 12) * SLOT_SECONDS  # -1 saat
    end_ts   = int((now // SLOT_SECONDS) + 13) * SLOT_SECONDS  # +1 saat

    slugs_to_check = [
        make_btc5m_slug(ts)
        for ts in range(start_ts, end_ts + SLOT_SECONDS, SLOT_SECONDS)
    ]

    async with make_client() as client:
        # Toplu slug listesi — Gamma toplu sorgu desteklemiyor,
        # paralel bireysel istekler gönder (rate limit içinde)
        BATCH = 6  # aynı anda 6 istek
        for i in range(0, len(slugs_to_check), BATCH):
            batch = slugs_to_check[i:i+BATCH]
            tasks = [
                client.gamma_get("/markets", params={"slug": s})
                for s in batch
            ]
            results = await asyncio.gather(*tasks, return_exceptions=True)

            for slug, data in zip(batch, results):
                if isinstance(data, Exception) or not data:
                    continue
                market = data[0] if isinstance(data, list) and data else data
                mapping = parse_token_mapping_from_gamma(market)
                if mapping and mapping.active and not mapping.closed:
                    found.append(mapping)

            if i + BATCH < len(slugs_to_check):
                await asyncio.sleep(0.3)  # rate limit koruması

    logger.info(f"Gamma geniş tarama: {len(found)} aktif BTC 5m market bulundu")
    return found
