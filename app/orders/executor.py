"""
Order Executor — OrderRequest'i alır, DB'ye kaydeder ve:
  - Paper mode → simüle edilmiş fill üretir
  - Live mode  → Polymarket CLOB API'ye gönderir

CLOB Auth (L1):
  Her istek için HMAC-SHA256 imzası:
  message = timestamp + "POST" + path + body
  signature = HMAC(api_secret, message, SHA256).hexdigest()
  Header: Authorization: L1 api_key:passphrase:signature:timestamp

Emir formatı (Polymarket CLOB /order):
  {
    "orderType": "GTC",
    "tokenID":   "...",
    "price":     "0.72",
    "size":      "6.9444",   # shares
    "side":      "BUY",
    "funder":    "0x...",
    "expiration":"0",
    "nonce":     "0"
  }
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import time
from datetime import datetime, timezone

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import POLYMARKET_CLOB_BASE_URL
from app.core.secrets import get_credentials
from app.orders.composer import OrderRequest
from app.storage.models.order import Order, OrderFill

logger = logging.getLogger(__name__)

_CLOB_ORDER_PATH = "/order"


class OrderExecutor:
    """
    Emir göndericisi.

    Paper mode: DB'ye simulated=True olarak kaydeder, anında fill simüle eder.
    Live mode:  CLOB API'ye gönderir, exchange_order_id'yi kaydeder.
    """

    # ------------------------------------------------------------------
    # Ana metod
    # ------------------------------------------------------------------

    async def execute(
        self,
        req:     OrderRequest,
        session: AsyncSession,
    ) -> Order:
        """
        OrderRequest'i çalıştırır.

        Returns:
            Oluşturulan veya güncellenen Order nesnesi.
        """
        if req.is_simulated:
            return await self._execute_paper(req, session)
        return await self._execute_live(req, session)

    # ------------------------------------------------------------------
    # Paper (simülasyon) modu
    # ------------------------------------------------------------------

    async def _execute_paper(
        self, req: OrderRequest, session: AsyncSession
    ) -> Order:
        """
        Gerçek API çağrısı yapmadan siparişi simüle eder.
        Anında fill kabul edilir (optimistik simülasyon).
        """
        now = datetime.now(timezone.utc)

        order = Order(
            market_id        = req.market_id,
            client_order_id  = req.client_order_id,
            token_id         = req.token_id,
            side             = req.side,
            price            = req.price,
            size             = req.size_usdc,
            filled_size      = req.size_usdc,   # anında dolu
            status           = "filled",
            submit_time      = now,
            accepted_time    = now,
            filled_time      = now,
            is_simulated     = True,
        )
        session.add(order)
        await session.flush()    # ID al

        # Fill kaydı
        fill = OrderFill(
            order_id   = order.id,
            fill_time  = now,
            fill_price = req.price,
            fill_size  = req.size_usdc,
            fee        = 0.0,
        )
        session.add(fill)
        await session.commit()

        logger.info(
            "[PAPER] Emir simüle edildi: %s %s @ %.4f (%.2f USDC)",
            req.side, req.market_id, req.price, req.size_usdc,
        )
        return order

    # ------------------------------------------------------------------
    # Live (gerçek) modu
    # ------------------------------------------------------------------

    async def _execute_live(
        self, req: OrderRequest, session: AsyncSession
    ) -> Order:
        """
        Polymarket CLOB API'ye gerçek emir gönderir.
        """
        creds = get_credentials()
        if creds is None:
            raise RuntimeError(
                "Live order gönderimi için credential gerekli. "
                "Lütfen .env dosyasını kontrol edin."
            )

        # DB'ye submitted olarak kaydet
        now = datetime.now(timezone.utc)
        order = Order(
            market_id       = req.market_id,
            client_order_id = req.client_order_id,
            token_id        = req.token_id,
            side            = req.side,
            price           = req.price,
            size            = req.size_usdc,
            filled_size     = 0.0,
            status          = "submitted",
            submit_time     = now,
            is_simulated    = False,
        )
        session.add(order)
        await session.flush()

        # API isteği gönder
        body = self._build_order_body(req, creds.funder_address)
        headers = self._build_auth_headers(
            api_key       = creds.api_key,
            api_secret    = creds.api_secret,
            api_passphrase= creds.api_passphrase,
            method        = "POST",
            path          = _CLOB_ORDER_PATH,
            body          = json.dumps(body),
        )

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(
                    POLYMARKET_CLOB_BASE_URL + _CLOB_ORDER_PATH,
                    json=body,
                    headers=headers,
                )
            resp.raise_for_status()
            data = resp.json()

            exchange_id   = data.get("orderID") or data.get("id") or ""
            order.exchange_order_id = exchange_id
            order.status            = "accepted"
            order.accepted_time     = datetime.now(timezone.utc)

            logger.info(
                "[LIVE] Emir kabul edildi: %s %s @ %.4f exchange_id=%s",
                req.side, req.market_id, req.price, exchange_id,
            )

        except httpx.HTTPStatusError as exc:
            order.status         = "failed"
            order.failure_reason = f"HTTP {exc.response.status_code}: {exc.response.text[:200]}"
            logger.error(
                "[LIVE] Emir başarısız: %s — %s",
                req.client_order_id, order.failure_reason,
            )

        except Exception as exc:  # noqa: BLE001
            order.status         = "failed"
            order.failure_reason = str(exc)[:200]
            logger.error("[LIVE] Emir hatası: %s", exc, exc_info=True)

        await session.commit()
        return order

    # ------------------------------------------------------------------
    # Yardımcılar
    # ------------------------------------------------------------------

    def _build_order_body(self, req: OrderRequest, funder: str) -> dict:
        """Polymarket CLOB emir gövdesi."""
        return {
            "orderType":  "GTC",
            "tokenID":    req.token_id,
            "price":      str(round(req.price, 4)),
            "size":       str(round(req.size_shares, 4)),
            "side":       "BUY",           # Polymarket'te her zaman BUY (token satın al)
            "funder":     funder,
            "expiration": "0",
            "nonce":      "0",
        }

    def _build_auth_headers(
        self,
        api_key:        str,
        api_secret:     str,
        api_passphrase: str,
        method:         str,
        path:           str,
        body:           str,
    ) -> dict:
        """
        Polymarket L1 HMAC auth header'ları oluşturur.
        message = timestamp + method + path + body
        """
        timestamp = str(int(time.time()))
        message   = timestamp + method.upper() + path + body
        signature = hmac.new(
            api_secret.encode("utf-8"),
            message.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()

        return {
            "Authorization": f"L1 {api_key}:{api_passphrase}:{signature}:{timestamp}",
            "Content-Type":  "application/json",
        }


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------

_executor: OrderExecutor | None = None


def get_order_executor() -> OrderExecutor:
    global _executor
    if _executor is None:
        _executor = OrderExecutor()
    return _executor
