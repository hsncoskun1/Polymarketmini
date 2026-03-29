"""
Time Window Rule — giriş zaman penceresi kontrolü.
Event bitimine 'last_entry_window_sec' kadar kalmışsa işlem açılabilir,
'cutoff_sec' içine girildiyse artık çok geç.
"""
from __future__ import annotations

from app.core.enums import RejectReason
from app.strategy.context import RuleContext
from app.strategy.rules.base import BaseRule, RuleResult


class TimeWindowRule(BaseRule):
    """
    Şu anki zaman, işlem açma penceresinde mi?

    Faz mantığı:
      waiting      → remaining > last_entry_window_sec   → FAIL (henüz erken)
      entry_window → cutoff_sec < remaining <= window_sec → PASS
      cutoff       → remaining <= cutoff_sec              → FAIL (çok geç)
      expired      → remaining <= 0                       → FAIL
    """
    name = "time_window_rule"
    description = "Event bitimine giriş penceresi kadar kalmış olmalı, cutoff geçmemiş olmalı"
    weight = 1.8
    required = True

    def evaluate(self, ctx: RuleContext) -> RuleResult:
        rem     = ctx.seconds_remaining
        window  = ctx.last_entry_window_sec
        cutoff  = ctx.cutoff_sec

        detail = {
            "seconds_remaining":      round(rem, 1),
            "last_entry_window_sec":  window,
            "cutoff_sec":             cutoff,
            "seconds_until_window":   max(0.0, round(rem - window, 1)),
        }

        if rem <= 0:
            return self._fail(
                reason=RejectReason.TIME_WINDOW_CLOSED.value,
                detail={**detail, "sub": "expired"},
            )
        if rem <= cutoff:
            return self._fail(
                reason=RejectReason.TIME_WINDOW_CLOSED.value,
                detail={**detail, "sub": "cutoff_zone"},
            )
        if rem > window:
            return self._fail(
                reason=RejectReason.TIME_WINDOW_CLOSED.value,
                detail={**detail, "sub": "too_early"},
            )

        # cutoff < rem <= window → PASS
        return self._pass(detail)
