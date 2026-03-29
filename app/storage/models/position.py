"""
Position ve PositionSnapshot tablosu modelleri.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.storage.db import Base


class Position(Base):
    """
    Açık ve kapanmış pozisyonların temel kaydı.
    """
    __tablename__ = "positions"

    id:                  Mapped[int]  = mapped_column(Integer, primary_key=True, autoincrement=True)
    market_id:           Mapped[str]  = mapped_column(String(128), nullable=False, index=True)
    strategy_profile_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    entry_order_id:      Mapped[int | None] = mapped_column(Integer, nullable=True)
    exit_order_id:       Mapped[int | None] = mapped_column(Integer, nullable=True)

    side:                Mapped[str | None] = mapped_column(String(8), nullable=True)
    entry_price:         Mapped[float | None] = mapped_column(Float, nullable=True)
    exit_price:          Mapped[float | None] = mapped_column(Float, nullable=True)
    position_size:       Mapped[float | None] = mapped_column(Float, nullable=True)

    status:              Mapped[str]  = mapped_column(String(32), nullable=False, default="open", index=True)
    entry_time:          Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    exit_time:           Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    realized_pnl:        Mapped[float | None] = mapped_column(Float, nullable=True)
    unrealized_pnl:      Mapped[float | None] = mapped_column(Float, nullable=True)
    exit_reason:         Mapped[str | None] = mapped_column(String(64), nullable=True)

    is_simulated:        Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    created_at:          Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at:          Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
        onupdate=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_positions_status_market", "status", "market_id"),
    )

    def __repr__(self) -> str:
        return (
            f"<Position {self.id} "
            f"market={self.market_id} "
            f"status={self.status} "
            f"pnl={self.realized_pnl}>"
        )


class PositionSnapshot(Base):
    """
    Açık pozisyonların zaman içindeki izleri.
    Exit engine ve trailing için kullanılır.
    """
    __tablename__ = "position_snapshots"

    id:                  Mapped[int]  = mapped_column(Integer, primary_key=True, autoincrement=True)
    position_id:         Mapped[int]  = mapped_column(Integer, nullable=False, index=True)
    snapshot_time:       Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    current_price:       Mapped[float | None] = mapped_column(Float, nullable=True)
    current_probability: Mapped[float | None] = mapped_column(Float, nullable=True)
    unrealized_pnl:      Mapped[float | None] = mapped_column(Float, nullable=True)
    time_to_event_end_sec: Mapped[float | None] = mapped_column(Float, nullable=True)
    exit_signal_active:  Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    created_at:          Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_position_snapshots_pos_time", "position_id", "snapshot_time"),
    )
