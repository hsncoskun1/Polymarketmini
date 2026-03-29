"""
Health endpoint için Pydantic şemaları.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ServiceHealth(BaseModel):
    name: str
    status: str          # healthy / degraded / unhealthy
    latency_ms: float | None = None
    detail: str | None = None


class HealthResponse(BaseModel):
    status: str = Field(..., description="Genel sistem durumu: healthy/degraded/unhealthy")
    version: str
    environment: str
    timestamp: datetime
    uptime_sec: float
    simulation_mode: bool
    services: list[ServiceHealth] = Field(default_factory=list)
    summary: dict[str, Any] = Field(default_factory=dict)
