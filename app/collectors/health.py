"""
Collector sağlık izleme servisi.
API bağlantı durumu, gecikme metrikleri ve veri tazeliğini izler.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

from app.collectors.polymarket.client import make_client
from app.core.enums import HealthStatus
from app.core.logger import get_logger

logger = get_logger(__name__)


@dataclass
class CollectorHealth:
    """Tüm collector bileşenlerinin anlık sağlık durumu."""
    gamma_api: HealthStatus = HealthStatus.UNKNOWN
    clob_api: HealthStatus = HealthStatus.UNKNOWN
    gamma_latency_ms: float | None = None
    clob_latency_ms: float | None = None
    last_check: float = 0.0
    error_details: dict[str, str] = field(default_factory=dict)

    @property
    def overall(self) -> HealthStatus:
        statuses = [self.gamma_api, self.clob_api]
        if all(s == HealthStatus.HEALTHY for s in statuses):
            return HealthStatus.HEALTHY
        if any(s == HealthStatus.UNHEALTHY for s in statuses):
            return HealthStatus.UNHEALTHY
        return HealthStatus.DEGRADED

    def to_dict(self) -> dict:
        return {
            "overall": self.overall.value,
            "gamma_api": {
                "status": self.gamma_api.value,
                "latency_ms": self.gamma_latency_ms,
            },
            "clob_api": {
                "status": self.clob_api.value,
                "latency_ms": self.clob_latency_ms,
            },
            "last_check": self.last_check,
            "errors": self.error_details,
        }


_health_state = CollectorHealth()


async def check_collector_health() -> CollectorHealth:
    """
    Polymarket API endpoint'lerinin sağlığını kontrol eder.
    Hem Gamma hem CLOB basit ping yapar.
    """
    global _health_state
    now = time.monotonic()

    async with make_client(timeout=8.0) as client:
        # Gamma API sağlık kontrolü
        try:
            t0 = time.monotonic()
            data = await client.gamma_get("/markets", params={"limit": 1})
            _health_state.gamma_latency_ms = round((time.monotonic() - t0) * 1000, 1)
            _health_state.gamma_api = (
                HealthStatus.HEALTHY if data else HealthStatus.DEGRADED
            )
            _health_state.error_details.pop("gamma_api", None)
        except Exception as exc:
            _health_state.gamma_api = HealthStatus.UNHEALTHY
            _health_state.gamma_latency_ms = None
            _health_state.error_details["gamma_api"] = str(exc)[:120]

        # CLOB API sağlık kontrolü
        try:
            t0 = time.monotonic()
            data = await client.clob_get("/markets", params={"limit": 1})
            _health_state.clob_latency_ms = round((time.monotonic() - t0) * 1000, 1)
            _health_state.clob_api = (
                HealthStatus.HEALTHY if data else HealthStatus.DEGRADED
            )
            _health_state.error_details.pop("clob_api", None)
        except Exception as exc:
            _health_state.clob_api = HealthStatus.UNHEALTHY
            _health_state.clob_latency_ms = None
            _health_state.error_details["clob_api"] = str(exc)[:120]

    _health_state.last_check = time.time()

    logger.debug(
        f"Collector sağlık: {_health_state.overall.value} | "
        f"gamma={_health_state.gamma_latency_ms}ms | clob={_health_state.clob_latency_ms}ms",
        extra={"category": "health"},
    )
    return _health_state


def get_collector_health() -> CollectorHealth:
    """Son bilinen sağlık durumunu döner (async çağrı yapmaz)."""
    return _health_state
