"""
Probability Rule — olasılık eşiği kontrolü.
UP veya DOWN tarafından biri min_probability_threshold'u geçmeli.
"""
from __future__ import annotations

from app.core.enums import RejectReason
from app.strategy.context import RuleContext
from app.strategy.rules.base import BaseRule, RuleResult


class ProbabilityRule(BaseRule):
    """
    Dominant tarafın olasılığı eşiği geçiyor mu?

    Örn: threshold=0.90 → UP veya DOWN >= 0.90 olmalı.
    Piyasanın net yön göstermediği durumlarda (0.45/0.55 gibi) işlem açmaz.
    """
    name = "probability_rule"
    description = "Dominant taraf olasılığı minimum eşiği geçmeli"
    weight = 2.0   # en kritik kural — ağırlık yüksek
    required = True

    def evaluate(self, ctx: RuleContext) -> RuleResult:
        dominant_price = ctx.dominant_price
        threshold      = ctx.min_probability_threshold
        side           = ctx.dominant_side

        detail = {
            "up_price":   round(ctx.up_price, 4),
            "down_price": round(ctx.down_price, 4),
            "dominant_side":  side,
            "dominant_price": round(dominant_price, 4),
            "threshold":      round(threshold, 4),
            "gap_to_threshold": round(dominant_price - threshold, 4),
        }

        if dominant_price >= threshold:
            return self._pass(detail)

        return self._fail(
            reason=RejectReason.PROBABILITY_TOO_LOW.value,
            detail=detail,
        )
