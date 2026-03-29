"""
Sinyal tablosu modeli.
Üretilen her işlem adayının tüm kural sonuçlarını ve nihai kararını saklar.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.storage.db import Base


class Signal(Base):
    """
    Strateji motoru tarafından üretilen her sinyalin kaydı.
    Kabul edilen ve reddedilen tüm sinyaller burada tutulur.
    """
    __tablename__ = "signals"

    id:                    Mapped[int]  = mapped_column(Integer, primary_key=True, autoincrement=True)
    market_id:             Mapped[str]  = mapped_column(String(128), nullable=False, index=True)
    strategy_profile_id:   Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    signal_key:            Mapped[str]  = mapped_column(String(64), nullable=False, unique=True, index=True)
    signal_time:           Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)

    # Sinyal yönü
    side:                  Mapped[str | None] = mapped_column(String(8), nullable=True)   # YES/NO

    # Kural sonuçları (her kural geçti mi)
    probability_passed:    Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    time_window_passed:    Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    external_delta_passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    spread_passed:         Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    liquidity_passed:      Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    duplicate_guard_passed: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    cooldown_passed:       Mapped[bool | None] = mapped_column(Boolean, nullable=True)

    # Nihai karar
    final_decision:        Mapped[str | None] = mapped_column(String(32), nullable=True)  # approved/rejected
    confidence_score:      Mapped[float | None] = mapped_column(Float, nullable=True)
    reject_reason:         Mapped[str | None] = mapped_column(String(64), nullable=True)

    # Karar anındaki market snapshot referansı (JSON)
    snapshot_ref:          Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at:            Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    __table_args__ = (
        Index("ix_signals_market_time", "market_id", "signal_time"),
        Index("ix_signals_decision", "final_decision"),
    )

    def __repr__(self) -> str:
        return (
            f"<Signal {self.signal_key} "
            f"market={self.market_id} "
            f"decision={self.final_decision}>"
        )
