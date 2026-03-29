"""
Signal Scoring — kural sonuçlarından güven skoru hesaplar.

Çalışma prensibi:
  - Her kural bir weight (ağırlık) taşır
  - Geçen kuralların ağırlıkları toplanır
  - Maksimum mümkün ağırlığa bölünür → 0.0–1.0 arası confidence_score
  - required=True kural başarısız → REJECT kararı (skora bakılmaz)
  - Tüm required kurallar geçti → skor eşiğine göre BUY / SKIP
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

from app.core.enums import SignalDecision, RejectReason
from app.strategy.rules.base import RuleResult


@dataclass
class ScoringResult:
    """
    Kural değerlendirme özeti ve nihai karar.
    """
    decision:         SignalDecision
    confidence_score: float                     # 0.0 – 1.0
    reject_reason:    str | None = None         # ilk başarısız required kural
    rule_results:     List[RuleResult] = field(default_factory=list)

    # Ayrıntı istatistikleri
    total_rules:      int  = 0
    passed_rules:     int  = 0
    failed_rules:     int  = 0
    required_failed:  bool = False

    def as_dict(self) -> dict:
        return {
            "decision":         self.decision.value,
            "confidence_score": round(self.confidence_score, 4),
            "reject_reason":    self.reject_reason,
            "total_rules":      self.total_rules,
            "passed_rules":     self.passed_rules,
            "failed_rules":     self.failed_rules,
            "required_failed":  self.required_failed,
            "rule_results": [
                {
                    "rule":          r.rule_name,
                    "passed":        r.passed,
                    "weight":        r.weight,
                    "reject_reason": r.reject_reason,
                    "detail":        r.detail,
                }
                for r in self.rule_results
            ],
        }


def compute_score(
    rule_results: List[RuleResult],
    min_confidence: float = 0.50,
) -> ScoringResult:
    """
    Kural sonuçlarından güven skoru hesaplar ve nihai karar üretir.

    Algoritma:
      1. Herhangi bir required kural başarısızsa → REJECT
      2. Geçen kuralların ağırlıkları toplanır / toplam ağırlık → confidence
      3. confidence < min_confidence → SKIP
      4. Aksi hâlde → BUY
    """
    if not rule_results:
        return ScoringResult(
            decision=SignalDecision.SKIP,
            confidence_score=0.0,
            reject_reason=RejectReason.UNKNOWN.value,
            rule_results=[],
            total_rules=0,
            passed_rules=0,
            failed_rules=0,
            required_failed=False,
        )

    total_weight  = sum(r.weight for r in rule_results)
    passed_weight = sum(r.weight for r in rule_results if r.passed)

    confidence = (passed_weight / total_weight) if total_weight > 0 else 0.0

    total_rules   = len(rule_results)
    passed_rules  = sum(1 for r in rule_results if r.passed)
    failed_rules  = total_rules - passed_rules

    # required kural başarısız mı?
    first_required_fail: RuleResult | None = next(
        (r for r in rule_results if not r.passed and r.required), None
    )

    if first_required_fail is not None:
        return ScoringResult(
            decision=SignalDecision.REJECT,
            confidence_score=round(confidence, 4),
            reject_reason=first_required_fail.reject_reason or RejectReason.UNKNOWN.value,
            rule_results=rule_results,
            total_rules=total_rules,
            passed_rules=passed_rules,
            failed_rules=failed_rules,
            required_failed=True,
        )

    if confidence < min_confidence:
        return ScoringResult(
            decision=SignalDecision.SKIP,
            confidence_score=round(confidence, 4),
            reject_reason=RejectReason.LOW_CONFIDENCE.value,
            rule_results=rule_results,
            total_rules=total_rules,
            passed_rules=passed_rules,
            failed_rules=failed_rules,
            required_failed=False,
        )

    return ScoringResult(
        decision=SignalDecision.BUY,
        confidence_score=round(confidence, 4),
        reject_reason=None,
        rule_results=rule_results,
        total_rules=total_rules,
        passed_rules=passed_rules,
        failed_rules=failed_rules,
        required_failed=False,
    )
