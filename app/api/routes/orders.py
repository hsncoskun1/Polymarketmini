"""
Orders API — emir durumu ve geçmişi.

Endpoints:
  GET  /api/v1/orders/             — tüm emirler (filtreli)
  GET  /api/v1/orders/{client_id}  — tek emir detayı
  GET  /api/v1/orders/stats        — bugünkü özet istatistik
"""
from __future__ import annotations

from typing import List, Optional

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.storage.db import db_session
from app.storage.models.order import Order, OrderFill

router = APIRouter(prefix="/orders", tags=["orders"])


@router.get("/stats")
async def order_stats(
    session: AsyncSession = Depends(db_session),
) -> dict:
    """Bugünkü emir özet istatistikleri."""
    from datetime import datetime, timezone
    today_start = datetime.now(timezone.utc).replace(
        hour=0, minute=0, second=0, microsecond=0
    )

    total = await session.scalar(
        select(func.count()).select_from(Order).where(Order.created_at >= today_start)
    ) or 0

    filled = await session.scalar(
        select(func.count()).select_from(Order).where(
            Order.created_at >= today_start,
            Order.status == "filled",
        )
    ) or 0

    failed = await session.scalar(
        select(func.count()).select_from(Order).where(
            Order.created_at >= today_start,
            Order.status == "failed",
        )
    ) or 0

    simulated = await session.scalar(
        select(func.count()).select_from(Order).where(
            Order.created_at >= today_start,
            Order.is_simulated == True,
        )
    ) or 0

    return {
        "today_total":    total,
        "today_filled":   filled,
        "today_failed":   failed,
        "today_simulated":simulated,
        "fill_rate":      round(filled / total, 3) if total > 0 else 0.0,
    }


@router.get("/")
async def list_orders(
    status:      Optional[str] = Query(None, description="Filtre: filled, failed, submitted ..."),
    is_simulated:Optional[bool] = Query(None, description="Filtre: paper trade mi?"),
    limit:       int            = Query(50, ge=1, le=500),
    session:     AsyncSession   = Depends(db_session),
) -> List[dict]:
    """Emirleri listeler (en yeni önce)."""
    q = select(Order).order_by(desc(Order.created_at)).limit(limit)
    if status:
        q = q.where(Order.status == status)
    if is_simulated is not None:
        q = q.where(Order.is_simulated == is_simulated)

    result = await session.execute(q)
    orders = result.scalars().all()

    return [
        {
            "id":               o.id,
            "client_order_id":  o.client_order_id,
            "exchange_order_id":o.exchange_order_id,
            "market_id":        o.market_id,
            "side":             o.side,
            "price":            o.price,
            "size":             o.size,
            "filled_size":      o.filled_size,
            "status":           o.status,
            "is_simulated":     o.is_simulated,
            "failure_reason":   o.failure_reason,
            "submit_time":      o.submit_time.isoformat() if o.submit_time else None,
            "filled_time":      o.filled_time.isoformat() if o.filled_time else None,
            "created_at":       o.created_at.isoformat(),
        }
        for o in orders
    ]


@router.get("/{client_order_id}")
async def get_order(
    client_order_id: str,
    session:         AsyncSession = Depends(db_session),
) -> dict:
    """Tek emir detayı ve fill kayıtları."""
    from fastapi import HTTPException

    order = await session.scalar(
        select(Order).where(Order.client_order_id == client_order_id)
    )
    if not order:
        raise HTTPException(status_code=404, detail="Emir bulunamadı")

    fills_result = await session.execute(
        select(OrderFill).where(OrderFill.order_id == order.id)
    )
    fills = fills_result.scalars().all()

    return {
        "order": {
            "id":               order.id,
            "client_order_id":  order.client_order_id,
            "exchange_order_id":order.exchange_order_id,
            "market_id":        order.market_id,
            "token_id":         order.token_id,
            "side":             order.side,
            "price":            order.price,
            "size":             order.size,
            "filled_size":      order.filled_size,
            "status":           order.status,
            "is_simulated":     order.is_simulated,
            "failure_reason":   order.failure_reason,
            "retry_count":      order.retry_count,
            "submit_time":      order.submit_time.isoformat() if order.submit_time else None,
            "accepted_time":    order.accepted_time.isoformat() if order.accepted_time else None,
            "filled_time":      order.filled_time.isoformat() if order.filled_time else None,
        },
        "fills": [
            {
                "fill_time":  f.fill_time.isoformat(),
                "fill_price": f.fill_price,
                "fill_size":  f.fill_size,
                "fee":        f.fee,
            }
            for f in fills
        ],
    }
