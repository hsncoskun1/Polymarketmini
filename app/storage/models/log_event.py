"""
system_logs ve trade_audit_logs tablosu modelleri.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.storage.db import Base


class SystemLog(Base):
    """
    Genel sistem logları — yapısal log kayıtları.
    """
    __tablename__ = "system_logs"

    id:           Mapped[int]  = mapped_column(Integer, primary_key=True, autoincrement=True)
    level:        Mapped[str]  = mapped_column(String(16), nullable=False, index=True)
    category:     Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    event_name:   Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    message:      Mapped[str]  = mapped_column(Text, nullable=False)
    context_json: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at:   Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    __table_args__ = (
        Index("ix_system_logs_level_cat", "level", "category"),
        Index("ix_system_logs_created", "created_at"),
    )


class TradeAuditLog(Base):
    """
    Trade kararı akışının detaylı audit kaydı.
    Her trade adımı (signal → order → fill → exit) burada kayıt altına alınır.
    """
    __tablename__ = "trade_audit_logs"

    id:           Mapped[int]  = mapped_column(Integer, primary_key=True, autoincrement=True)
    related_type: Mapped[str | None] = mapped_column(String(32), nullable=True)   # signal/order/position
    related_id:   Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    stage:        Mapped[str]  = mapped_column(String(64), nullable=False, index=True)
    action:       Mapped[str]  = mapped_column(String(64), nullable=False)
    result:       Mapped[str]  = mapped_column(String(32), nullable=False)         # pass/fail/info
    detail_json:  Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at:   Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    __table_args__ = (
        Index("ix_audit_stage_result", "stage", "result"),
        Index("ix_audit_related", "related_type", "related_id"),
    )
