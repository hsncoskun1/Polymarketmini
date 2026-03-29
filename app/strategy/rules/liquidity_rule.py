"""
Liquidity Rule — orderbook derinlik kontrolü.
Yeterli derinlik yoksa istenen size fill olmayabilir.
"""
from __future__ import annotations

from app.core.enums import RejectReason
from app.strategy.context import RuleContext
from app.strategy.rules.base import BaseRule, RuleResult


class LiquidityRule(BaseRule):
    """
    Orderbook'un ilk 3 level ask derinliği minimum eşiği karşılıyor mu?

    Küçük işlem boyutu (~$5) için bile market çok sığsa fill imkânsız olabilir.
    Ek olarak toplam likidite de kontrol edilir.
    """
    name = "liquidity_rule"
    description = "Orderbook derinliği minimum eşiği karşılamalı"
    weight = 1.0
    required = True

    def evaluate(self, ctx: RuleContext) -> RuleResult:
        min_depth    = ctx.liquidity_min_depth
        total_liq    = ctx.liquidity
        top3_depth   = ctx.top3_ask_depth   # orderbook varsa gerçek, yoksa fallback

        detail = {
            "min_depth_required": round(min_depth, 2),
            "top3_ask_depth":     round(top3_depth, 2),
            "total_liquidity":    round(total_liq, 2),
        }

        # Orderbook verisi yoksa toplam likiditeye bak
        if top3_depth == 0 and total_liq == 0:
            return self._fail(
                reason=RejectReason.LIQUIDITY_TOO_LOW.value,
                detail={**detail, "note": "no_depth_data"},
            )

        check_value = top3_depth if top3_depth > 0 else total_liq

        if check_value >= min_depth:
            return self._pass(detail)

        return self._fail(
            reason=RejectReason.LIQUIDITY_TOO_LOW.value,
            detail=detail,
        )
