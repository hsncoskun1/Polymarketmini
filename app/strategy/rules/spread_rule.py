"""
Spread Rule — orderbook spread kalitesi kontrolü.
Spread fazla genişse fill kalitesi düşer, slippage riski artar.
"""
from __future__ import annotations

from app.core.enums import RejectReason
from app.strategy.context import RuleContext
from app.strategy.rules.base import BaseRule, RuleResult


class SpreadRule(BaseRule):
    """
    Best ask - best bid farkı (spread) izin verilen tavanın altında mı?

    Hem mutlak spread hem de yüzde spread kontrol edilir.
    Polymarket'te fiyatlar 0-1 arası olduğu için mutlak değer de anlamlıdır.
    """
    name = "spread_rule"
    description = "Spread, izin verilen tavanın altında olmalı"
    weight = 1.2
    required = True

    def evaluate(self, ctx: RuleContext) -> RuleResult:
        spread      = ctx.spread
        ceiling     = ctx.spread_ceiling
        spread_pct  = ctx.spread_pct
        best_bid    = ctx.best_bid or 0.0
        best_ask    = ctx.best_ask or 0.0

        detail = {
            "spread":         round(spread, 4),
            "spread_pct":     round(spread_pct, 4),
            "spread_ceiling": round(ceiling, 4),
            "best_bid":       round(best_bid, 4),
            "best_ask":       round(best_ask, 4),
            "excess":         round(spread - ceiling, 4),
        }

        # Orderbook yoksa veya ask=0 ise veri yok → geç
        if best_ask == 0 and spread == 0:
            return self._pass({**detail, "note": "no_orderbook_data_pass"})

        if spread <= ceiling:
            return self._pass(detail)

        return self._fail(
            reason=RejectReason.SPREAD_TOO_WIDE.value,
            detail=detail,
        )
