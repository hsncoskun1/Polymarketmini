"""
Polymarket API istemcisi — Gamma ve CLOB endpoint'leri için ortak HTTP katmanı.
Rate limit farkındalıklı, retry destekli, async.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any

import httpx

from app.core.constants import (
    POLYMARKET_CLOB_BASE_URL,
    POLYMARKET_GAMMA_BASE_URL,
    DATA_ENDPOINT_RETRY_COUNT,
    DEFAULT_RETRY_DELAY_SEC,
    DEFAULT_RETRY_BACKOFF_MULT,
    MAX_RETRY_DELAY_SEC,
)
from app.core.exceptions import PolymarketAPIError, PolymarketRateLimitError
from app.core.logger import get_logger

logger = get_logger(__name__)

# Basit sliding-window rate limiter
_gamma_last_calls: list[float] = []
_clob_last_calls: list[float] = []
_GAMMA_RATE_WINDOW = 60.0
_GAMMA_RATE_MAX    = 120       # 120 istek / dakika (güvenli sınır)
_CLOB_RATE_MAX     = 100


def _rate_check(calls: list[float], window: float, max_calls: int) -> None:
    now = time.monotonic()
    calls[:] = [t for t in calls if now - t < window]
    if len(calls) >= max_calls:
        oldest = calls[0]
        sleep_time = window - (now - oldest) + 0.05
        if sleep_time > 0:
            logger.debug(f"Rate limit: {sleep_time:.2f}s bekleniyor")
            time.sleep(sleep_time)  # sync — async context'te çağırmayın
    calls.append(time.monotonic())


class PolymarketClient:
    """
    Gamma ve CLOB API için tek istemci sınıfı.
    İstek bazlı retry + rate limit koruması.
    """

    def __init__(self, timeout: float = 12.0):
        self._timeout = timeout
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "PolymarketClient":
        self._client = httpx.AsyncClient(
            timeout=self._timeout,
            headers={"User-Agent": "PolymarketBot/0.2.0"},
            follow_redirects=True,
        )
        return self

    async def __aexit__(self, *_) -> None:
        if self._client:
            await self._client.aclose()

    # ── Gamma API ─────────────────────────────────────────────────────────────

    async def gamma_get(self, path: str, params: dict | None = None) -> Any:
        """Gamma REST API GET isteği."""
        url = POLYMARKET_GAMMA_BASE_URL + path
        return await self._get(url, params, _gamma_last_calls, _GAMMA_RATE_MAX)

    # ── CLOB API ──────────────────────────────────────────────────────────────

    async def clob_get(self, path: str, params: dict | None = None) -> Any:
        """CLOB REST API public GET isteği (auth gerektirmez)."""
        url = POLYMARKET_CLOB_BASE_URL + path
        return await self._get(url, params, _clob_last_calls, _CLOB_RATE_MAX)

    # ── Ortak GET mantığı ─────────────────────────────────────────────────────

    async def _get(
        self,
        url: str,
        params: dict | None,
        call_log: list[float],
        rate_max: int,
        retries: int = DATA_ENDPOINT_RETRY_COUNT,
    ) -> Any:
        assert self._client, "PolymarketClient context manager içinde kullanın"

        delay = DEFAULT_RETRY_DELAY_SEC
        last_exc: Exception | None = None

        for attempt in range(retries + 1):
            try:
                resp = await self._client.get(url, params=params)

                if resp.status_code == 429:
                    retry_after = float(resp.headers.get("Retry-After", delay * 2))
                    logger.warning(f"Rate limited ({url}), {retry_after:.1f}s bekleniyor")
                    await asyncio.sleep(retry_after)
                    raise PolymarketRateLimitError(endpoint=url, retry_after=retry_after)

                if resp.status_code >= 500:
                    raise PolymarketAPIError(
                        f"Sunucu hatası {resp.status_code}",
                        status_code=resp.status_code,
                        endpoint=url,
                    )

                if resp.status_code == 404:
                    return None  # Market bulunamadı → None döner

                if resp.status_code >= 400:
                    raise PolymarketAPIError(
                        f"İstek hatası {resp.status_code}: {resp.text[:200]}",
                        status_code=resp.status_code,
                        endpoint=url,
                    )

                call_log.append(time.monotonic())
                return resp.json()

            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_exc = exc
                if attempt < retries:
                    logger.warning(f"Bağlantı hatası ({url}), {delay:.1f}s sonra retry {attempt+1}/{retries}")
                    await asyncio.sleep(delay)
                    delay = min(delay * DEFAULT_RETRY_BACKOFF_MULT, MAX_RETRY_DELAY_SEC)
            except PolymarketRateLimitError:
                delay = min(delay * 3, MAX_RETRY_DELAY_SEC)
                if attempt < retries:
                    await asyncio.sleep(delay)
            except PolymarketAPIError:
                raise

        raise PolymarketAPIError(
            f"Max retry aşıldı ({url}): {last_exc}",
            endpoint=url,
        )


# Singleton factory — kısa ömürlü istekler için context kullan
def make_client(timeout: float = 12.0) -> PolymarketClient:
    return PolymarketClient(timeout=timeout)
