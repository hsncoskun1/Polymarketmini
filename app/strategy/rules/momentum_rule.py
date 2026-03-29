"""
Momentum Rule — Polymarket içi fiyat hareketi filtresi.
Binance bağımlılığı olmaksızın Polymarket'teki UP/DOWN oranı değişiminden
kısa vadeli momentum sinyali üretir.

Çalışma prensibi:
  - Son N saniyedeki probability değişimi (delta) hesaplanır
  - Dominant taraf lehine yeterli hareket varsa kural geçer
  - Kural 'required=False' → başarısız olsa bile signal iptal olmaz,
    sadece confidence skoru düşer
"""
from __future__ import annotations

from app.core.enums import RejectReason
from app.strategy.context import RuleContext
from app.strategy.rules.base import BaseRule, RuleResult


class MomentumRule(BaseRule):
    """
    Fiyat momentum filtresi (Polymarket iç verisi).

    Kullanım:
      ctx.extra["price_delta_5m"] = float  →  son 5 dakikadaki probability değişimi
      Pozitif delta → UP yönü güçleniyor
      Negatif delta → DOWN yönü güçleniyor

    Bu veri MarketState'e snapshot geçmişinden beslenecek (Faz 5+).
    Henüz snapshot yoksa kural otomatik geçer (veri yoksa bloklama yapmaz).
    """
    name = "momentum_rule"
    description = "Dominant taraf lehine fiyat momentumu olmalı (opsiyonel)"
    weight = 0.6
    required = False   # soft rule — başarısız olsa bile signal devam eder

    # Minimum delta eşiği (probability puanı cinsinden, örn. 0.02 = 2 puan)
    MIN_DELTA_THRESHOLD: float = 0.02

    def evaluate(self, ctx: RuleContext) -> RuleResult:
        # Fiyat delta verisi yoksa geç (veri beklenmez)
        price_delta = ctx.extra.get("price_delta_5m")
        if price_delta is None:
            return self._pass({"note": "no_delta_data_pass", "required": False})

        side  = ctx.dominant_side
        delta = float(price_delta)

        # UP için pozitif delta, DOWN için negatif delta beklenir
        aligned_delta = delta if side == "UP" else -delta

        detail = {
            "dominant_side":   side,
            "price_delta_5m":  round(delta, 4),
            "aligned_delta":   round(aligned_delta, 4),
            "threshold":       self.MIN_DELTA_THRESHOLD,
        }

        if aligned_delta >= self.MIN_DELTA_THRESHOLD:
            return self._pass(detail)

        # Soft fail — skora etkisi var ama signal durmaz
        return self._fail(
            reason=RejectReason.EXTERNAL_DELTA_FAILED.value,
            detail={**detail, "note": "soft_rule_no_block"},
        )
