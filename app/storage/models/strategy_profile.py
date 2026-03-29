"""
Strateji profili tablosu modeli.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.storage.db import Base


class StrategyProfile(Base):
    """
    Kullanıcının tanımladığı strateji profilleri.
    Her profil bağımsız kural seti ve risk parametresi taşır.
    """
    __tablename__ = "strategy_profiles"

    id:                       Mapped[int]  = mapped_column(Integer, primary_key=True, autoincrement=True)
    profile_name:             Mapped[str]  = mapped_column(String(64), nullable=False, unique=True)
    description:              Mapped[str | None] = mapped_column(Text, nullable=True)
    profile_type:             Mapped[str]  = mapped_column(String(64), nullable=False, default="custom")
    is_active:                Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Giriş koşulları
    min_probability_threshold:   Mapped[float] = mapped_column(Float, nullable=False, default=0.90)
    last_entry_window_sec:       Mapped[int]   = mapped_column(Integer, nullable=False, default=60)
    external_delta_threshold:    Mapped[float] = mapped_column(Float, nullable=False, default=50.0)
    spread_ceiling:              Mapped[float] = mapped_column(Float, nullable=False, default=0.05)
    liquidity_min_depth:         Mapped[float] = mapped_column(Float, nullable=False, default=100.0)
    cooldown_sec:                Mapped[int]   = mapped_column(Integer, nullable=False, default=60)
    duplicate_lock_window_sec:   Mapped[int]   = mapped_column(Integer, nullable=False, default=10)

    # Pozisyon boyutu ve risk
    position_size:               Mapped[float] = mapped_column(Float, nullable=False, default=5.0)
    max_concurrent_positions:    Mapped[int]   = mapped_column(Integer, nullable=False, default=3)
    take_profit_percent:         Mapped[float] = mapped_column(Float, nullable=False, default=0.05)
    stop_percent:                Mapped[float] = mapped_column(Float, nullable=False, default=0.03)
    allow_partial_fill:          Mapped[bool]  = mapped_column(Boolean, nullable=False, default=True)
    stale_order_cancel_sec:      Mapped[int]   = mapped_column(Integer, nullable=False, default=30)
    daily_loss_limit:            Mapped[float] = mapped_column(Float, nullable=False, default=50.0)
    daily_trade_cap:             Mapped[int]   = mapped_column(Integer, nullable=False, default=20)

    # Mod ayarları
    simulation_mode:             Mapped[bool]  = mapped_column(Boolean, nullable=False, default=True)
    safe_mode:                   Mapped[bool]  = mapped_column(Boolean, nullable=False, default=False)
    manual_approval_mode:        Mapped[bool]  = mapped_column(Boolean, nullable=False, default=False)

    created_at:  Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at:  Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
        onupdate=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<StrategyProfile {self.profile_name!r} active={self.is_active}>"
