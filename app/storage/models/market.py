"""
Market ve MarketSnapshot tablosu modelleri.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.storage.db import Base


class Market(Base):
    """
    İzlenen Polymarket event ve outcome kayıtları.
    Her satır bir outcome token'ını temsil eder.
    """
    __tablename__ = "markets"

    id:               Mapped[int]   = mapped_column(Integer, primary_key=True, autoincrement=True)
    market_id:        Mapped[str]   = mapped_column(String(128), nullable=False, index=True)
    event_id:         Mapped[str | None] = mapped_column(String(128), nullable=True)
    slug:             Mapped[str | None] = mapped_column(String(256), nullable=True)
    question:         Mapped[str | None] = mapped_column(Text, nullable=True)
    category:         Mapped[str | None] = mapped_column(String(64), nullable=True)
    status:           Mapped[str]   = mapped_column(String(32), nullable=False, default="active")
    end_time:         Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Outcome bilgisi
    outcome_name:     Mapped[str | None] = mapped_column(String(64), nullable=True)
    token_id:         Mapped[str | None] = mapped_column(String(256), nullable=True, unique=True)
    side_normalized:  Mapped[str | None] = mapped_column(String(8), nullable=True)  # YES/NO

    # Fiyat verileri (son güncelleme)
    last_probability: Mapped[float | None] = mapped_column(Float, nullable=True)
    best_bid:         Mapped[float | None] = mapped_column(Float, nullable=True)
    best_ask:         Mapped[float | None] = mapped_column(Float, nullable=True)
    spread:           Mapped[float | None] = mapped_column(Float, nullable=True)
    liquidity_score:  Mapped[float | None] = mapped_column(Float, nullable=True)

    # İzleme durumu
    is_watchlisted:   Mapped[bool]  = mapped_column(Boolean, nullable=False, default=False)
    is_blacklisted:   Mapped[bool]  = mapped_column(Boolean, nullable=False, default=False)
    is_whitelisted:   Mapped[bool]  = mapped_column(Boolean, nullable=False, default=False)

    created_at:       Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at:       Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
        onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_markets_status_watchlisted", "status", "is_watchlisted"),
        Index("ix_markets_end_time", "end_time"),
    )

    def __repr__(self) -> str:
        return f"<Market {self.market_id} outcome={self.outcome_name} p={self.last_probability}>"


class MarketSnapshot(Base):
    """
    Market verisinin zaman içindeki durumunu arşivler.
    Karar geçmişi ve backtest incelemesi için kullanılır.
    """
    __tablename__ = "market_snapshots"

    id:                       Mapped[int]   = mapped_column(Integer, primary_key=True, autoincrement=True)
    market_id:                Mapped[str]   = mapped_column(String(128), nullable=False, index=True)
    snapshot_time:            Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )

    probability:              Mapped[float | None] = mapped_column(Float, nullable=True)
    best_bid:                 Mapped[float | None] = mapped_column(Float, nullable=True)
    best_ask:                 Mapped[float | None] = mapped_column(Float, nullable=True)
    spread:                   Mapped[float | None] = mapped_column(Float, nullable=True)
    orderbook_depth:          Mapped[float | None] = mapped_column(Float, nullable=True)
    event_time_remaining_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    source_latency_ms:        Mapped[float | None] = mapped_column(Float, nullable=True)

    # Dış fiyat verisi (Binance BTC)
    external_price:           Mapped[float | None] = mapped_column(Float, nullable=True)
    external_delta_5m:        Mapped[float | None] = mapped_column(Float, nullable=True)

    created_at:               Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_market_snapshots_market_time", "market_id", "snapshot_time"),
    )
