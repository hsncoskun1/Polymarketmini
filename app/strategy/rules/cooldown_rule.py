"""
Cooldown Rule — aynı markette ardışık işlem bekleme süresi.
Aynı market'te çok kısa aralıkta birden fazla işlem açılmasını engeller.
"""
from __future__ import annotations

import time

from app.core.enums import RejectReason
from app.strategy.context import RuleContext
from app.strategy.rules.base import BaseRule, RuleResult


class CooldownRule(BaseRule):
    """
    Bu market'te son işlemden bu yana yeterli süre geçmiş mi?

    cooldown_sec = 0 ise kural devre dışı (her zaman geçer).
    """
    name = "cooldown_rule"
    description = "Aynı markette son işlemden bu yana bekleme süresi dolmuş olmalı"
    weight = 0.8
    required = True

    def evaluate(self, ctx: RuleContext) -> RuleResult:
        cooldown = ctx.cooldown_sec

        # Cooldown devre dışıysa her zaman geç
        if cooldown <= 0:
            return self._pass({"cooldown_disabled": True})

        last_trade = ctx.last_trade_time_for_market

        # Bu market'te daha önce işlem açılmamışsa geç
        if last_trade is None:
            return self._pass({"last_trade": None, "cooldown_sec": cooldown})

        elapsed = time.time() - last_trade
        remaining_cooldown = cooldown - elapsed

        detail = {
            "cooldown_sec":       cooldown,
            "elapsed_since_last": round(elapsed, 1),
            "remaining_cooldown": round(max(0, remaining_cooldown), 1),
        }

        if elapsed >= cooldown:
            return self._pass(detail)

        return self._fail(
            reason=RejectReason.COOLDOWN_ACTIVE.value,
            detail=detail,
        )
