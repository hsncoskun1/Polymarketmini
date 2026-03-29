"""
Duplicate Rule — aynı sinyalin iki kez üretilmesini engeller.
Market ID + outcome + strateji + zaman penceresi kombinasyonuna göre unique key üretir.
"""
from __future__ import annotations

import hashlib
import math
import time

from app.core.enums import RejectReason
from app.strategy.context import RuleContext
from app.strategy.rules.base import BaseRule, RuleResult


def make_signal_key(
    slug: str,
    side: str,
    profile_name: str,
    lock_window_sec: float,
    now: float | None = None,
) -> str:
    """
    Zaman penceresine hizalanmış unique sinyal anahtarı.
    Aynı pencere içinde aynı slug+side+profil için hep aynı key üretilir.
    """
    ts = now or time.time()
    window_bucket = math.floor(ts / lock_window_sec) * lock_window_sec
    raw = f"{slug}:{side}:{profile_name}:{window_bucket}"
    return hashlib.md5(raw.encode()).hexdigest()


class DuplicateRule(BaseRule):
    """
    Bu sinyal daha önce bu zaman penceresi içinde üretildi mi?

    Anti-duplicate guard: aynı slug + side + profil kombinasyonu
    lock_window_sec içinde tekrar tetiklenmez.
    """
    name = "duplicate_rule"
    description = "Aynı zaman penceresi içinde aynı sinyal tekrar üretilemez"
    weight = 1.5
    required = True

    def evaluate(self, ctx: RuleContext) -> RuleResult:
        signal_key = ctx.signal_key
        existing   = ctx.existing_signal_keys
        window     = ctx.duplicate_lock_window_sec

        detail = {
            "signal_key":              signal_key[:16] + "..." if signal_key else "",
            "duplicate_lock_window":   window,
            "existing_key_count":      len(existing),
        }

        if not signal_key:
            # Key üretilmemişse kontrol edilemez — geç
            return self._pass({**detail, "note": "no_key_generated"})

        if signal_key not in existing:
            return self._pass(detail)

        return self._fail(
            reason=RejectReason.DUPLICATE_SIGNAL.value,
            detail=detail,
        )
