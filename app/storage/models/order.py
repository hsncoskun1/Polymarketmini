"""
Order ve OrderFill tablosu modelleri.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.storage.db import Base


class Order(Base):
    """
    Gönderilen veya gönderilmeye çalışılan emirler.
    Tüm lifecycle durumları burada izlenir.
    """
    __tablename__ = "orders"

    id:                  Mapped[int]  = mapped_column(Integer, primary_key=True, autoincrement=True)
    market_id:           Mapped[str]  = mapped_column(String(128), nullable=False, index=True)
    strategy_profile_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    signal_id:           Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)

    # Emir tanımlayıcıları
    client_order_id:     Mapped[str]  = mapped_column(String(64), nullable=False, unique=True, index=True)
    exchange_order_id:   Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)

    # Emir detayları
    token_id:            Mapped[str | None] = mapped_column(String(256), nullable=True)
    side:                Mapped[str | None] = mapped_column(String(8), nullable=True)    # YES/NO
    price:               Mapped[float | None] = mapped_column(Float, nullable=True)
    size:                Mapped[float | None] = mapped_column(Float, nullable=True)
    filled_size:         Mapped[float | None] = mapped_column(Float, nullable=True, default=0.0)

    # Durum
    status:              Mapped[str]  = mapped_column(String(32), nullable=False, default="created", index=True)
    failure_reason:      Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count:         Mapped[int]  = mapped_column(Integer, nullable=False, default=0)
    is_simulated:        Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Zaman damgaları
    submit_time:         Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    accepted_time:       Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    filled_time:         Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    cancelled_time:      Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at:          Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at:          Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
        onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_orders_status_simulated", "status", "is_simulated"),
        Index("ix_orders_market_status", "market_id", "status"),
    )

    def __repr__(self) -> str:
        return (
            f"<Order {self.client_order_id} "
            f"status={self.status} "
            f"side={self.side} "
            f"price={self.price}>"
        )


class OrderFill(Base):
    """
    Kısmi dolum veya çoklu dolum olayları.
    Her fill kaydı bir order'ın bir dolum adımına karşılık gelir.
    """
    __tablename__ = "order_fills"

    id:          Mapped[int]  = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id:    Mapped[int]  = mapped_column(Integer, nullable=False, index=True)
    fill_time:   Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    fill_price:  Mapped[float | None] = mapped_column(Float, nullable=True)
    fill_size:   Mapped[float | None] = mapped_column(Float, nullable=True)
    fee:         Mapped[float | None] = mapped_column(Float, nullable=True, default=0.0)

    created_at:  Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_order_fills_order_time", "order_id", "fill_time"),
    )
