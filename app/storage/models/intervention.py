"""
Intervention, ConfigSnapshot ve HealthMetric tablosu modelleri.
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.storage.db import Base


class Intervention(Base):
    """
    Manuel müdahale gerektiren durumlar ve kullanıcı aksiyonları.
    """
    __tablename__ = "interventions"

    id:               Mapped[int]  = mapped_column(Integer, primary_key=True, autoincrement=True)
    related_type:     Mapped[str | None] = mapped_column(String(32), nullable=True)   # order/market/strategy
    related_id:       Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    intervention_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    reason:           Mapped[str | None] = mapped_column(Text, nullable=True)
    priority:         Mapped[str]  = mapped_column(String(16), nullable=False, default="medium")
    status:           Mapped[str]  = mapped_column(String(32), nullable=False, default="pending", index=True)
    assigned_to:      Mapped[str | None] = mapped_column(String(64), nullable=True)
    action_taken:     Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at:       Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    resolved_at:      Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        Index("ix_interventions_status_priority", "status", "priority"),
    )


class ConfigSnapshot(Base):
    """
    Konfigürasyon değişim geçmişi.
    Her önemli ayar değişikliği versiyonlanır.
    """
    __tablename__ = "config_snapshots"

    id:             Mapped[int]  = mapped_column(Integer, primary_key=True, autoincrement=True)
    snapshot_name:  Mapped[str]  = mapped_column(String(128), nullable=False)
    source_type:    Mapped[str | None] = mapped_column(String(32), nullable=True)   # env/panel/api
    version_label:  Mapped[str | None] = mapped_column(String(64), nullable=True)
    config_json:    Mapped[str]  = mapped_column(Text, nullable=False)
    created_by:     Mapped[str | None] = mapped_column(String(64), nullable=True)

    created_at:     Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )


class HealthMetric(Base):
    """
    Servis sağlık verileri — API latency, WS durumu, hata sayaçları vs.
    """
    __tablename__ = "health_metrics"

    id:           Mapped[int]   = mapped_column(Integer, primary_key=True, autoincrement=True)
    metric_name:  Mapped[str]   = mapped_column(String(64), nullable=False, index=True)
    metric_value: Mapped[float | None] = mapped_column(Float, nullable=True)
    unit:         Mapped[str | None] = mapped_column(String(16), nullable=True)   # ms/count/bool
    tags_json:    Mapped[str | None] = mapped_column(Text, nullable=True)

    recorded_at:  Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )

    __table_args__ = (
        Index("ix_health_metrics_name_time", "metric_name", "recorded_at"),
    )
