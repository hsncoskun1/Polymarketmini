"""
Event zamanlayıcı ve BTC 5m slot yönetimi.
Her event'in countdown'ını, işlem pencerelerini ve cutoff zamanını izler.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable

from app.collectors.polymarket.mapping import TokenMapping
from app.core.constants import EVENT_CLOSE_CUTOFF_SEC, DEFAULT_LAST_ENTRY_WINDOW_SEC
from app.core.logger import get_logger

logger = get_logger(__name__)


@dataclass
class EventTimer:
    """
    Bir BTC 5m event'inin zaman durumu.
    Strateji motoru bu nesneyi kullanarak zaman bazlı kural değerlendirmesi yapar.
    """
    slug: str
    end_time: datetime

    # Zaman aralıkları (saniye)
    last_entry_window_sec: float = DEFAULT_LAST_ENTRY_WINDOW_SEC
    cutoff_sec: float = EVENT_CLOSE_CUTOFF_SEC

    @property
    def now_utc(self) -> datetime:
        return datetime.now(timezone.utc)

    @property
    def seconds_remaining(self) -> float:
        """Bitime kaç saniye kaldı."""
        return (self.end_time - self.now_utc).total_seconds()

    @property
    def is_expired(self) -> bool:
        """Event bitti mi?"""
        return self.seconds_remaining <= 0

    @property
    def is_in_cutoff_zone(self) -> bool:
        """
        Event bitimine çok yakın mı? (cutoff_sec içinde)
        Bu bölgede yeni order açılmaz.
        """
        return 0 < self.seconds_remaining <= self.cutoff_sec

    @property
    def is_in_entry_window(self) -> bool:
        """
        Son giriş penceresinde mi?
        (cutoff_sec'ten büyük, last_entry_window_sec'ten küçük)
        """
        remaining = self.seconds_remaining
        return self.cutoff_sec < remaining <= self.last_entry_window_sec

    @property
    def can_enter(self) -> bool:
        """
        Şu an giriş yapılabilir mi?
        Cutoff geçmemişse ve entry window içindeyse.
        """
        remaining = self.seconds_remaining
        return self.cutoff_sec < remaining <= self.last_entry_window_sec

    @property
    def phase(self) -> str:
        """
        Mevcut zaman fazı:
        - waiting: henüz giriş penceresine girilmedi
        - entry_window: strateji kural kontrolü yapılabilir
        - cutoff: çok geç, giriş yapılamaz
        - expired: event bitti
        """
        remaining = self.seconds_remaining
        if remaining <= 0:
            return "expired"
        if remaining <= self.cutoff_sec:
            return "cutoff"
        if remaining <= self.last_entry_window_sec:
            return "entry_window"
        return "waiting"

    def time_until_entry_window(self) -> float:
        """Giriş penceresine kaç saniye kaldı (henüz girmemişse)."""
        remaining = self.seconds_remaining
        if remaining <= self.last_entry_window_sec:
            return 0.0
        return remaining - self.last_entry_window_sec

    def __repr__(self) -> str:
        rem = self.seconds_remaining
        return (
            f"<EventTimer {self.slug} "
            f"rem={rem:.0f}s "
            f"phase={self.phase}>"
        )


def make_event_timer(mapping: TokenMapping, last_entry_window_sec: float | None = None) -> EventTimer:
    """TokenMapping'den EventTimer oluşturur."""
    return EventTimer(
        slug=mapping.slug,
        end_time=mapping.end_time,
        last_entry_window_sec=last_entry_window_sec or DEFAULT_LAST_ENTRY_WINDOW_SEC,
    )


class EventTimerRegistry:
    """
    Aktif tüm event timer'larını yöneten in-memory registry.
    Market registry ile koordineli çalışır.
    """

    def __init__(self):
        self._timers: dict[str, EventTimer] = {}

    def register(self, mapping: TokenMapping, last_entry_window_sec: float | None = None) -> EventTimer:
        """Market için timer kaydet veya güncelle."""
        timer = make_event_timer(mapping, last_entry_window_sec)
        self._timers[mapping.slug] = timer
        return timer

    def remove(self, slug: str) -> None:
        self._timers.pop(slug, None)

    def get(self, slug: str) -> EventTimer | None:
        return self._timers.get(slug)

    def get_all(self) -> list[EventTimer]:
        return list(self._timers.values())

    def get_in_entry_window(self) -> list[EventTimer]:
        """Şu an giriş penceresinde olan marketlerin timer'larını döner."""
        return [t for t in self._timers.values() if t.can_enter]

    def get_expired(self) -> list[EventTimer]:
        return [t for t in self._timers.values() if t.is_expired]

    def cleanup_expired(self) -> list[str]:
        """Süresi dolmuş timer'ları siler, silinen slug listesini döner."""
        expired_slugs = [slug for slug, t in self._timers.items() if t.is_expired]
        for slug in expired_slugs:
            del self._timers[slug]
        if expired_slugs:
            logger.info(f"Süresi dolan {len(expired_slugs)} event temizlendi: {expired_slugs}")
        return expired_slugs

    def summary(self) -> list[dict]:
        """Dashboard için özet bilgi listesi döner."""
        return [
            {
                "slug": t.slug,
                "end_time": t.end_time.isoformat(),
                "seconds_remaining": round(t.seconds_remaining, 1),
                "phase": t.phase,
                "can_enter": t.can_enter,
            }
            for t in sorted(self._timers.values(), key=lambda x: x.seconds_remaining)
        ]

    def __len__(self) -> int:
        return len(self._timers)
