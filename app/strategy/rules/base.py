"""
Strateji kural taban sınıfı.
Tüm kurallar bu sınıftan türer ve evaluate() metodunu uygular.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any


@dataclass
class RuleResult:
    """
    Bir kural değerlendirmesinin sonucu.
    passed=True → kural geçildi, işleme devam et.
    passed=False → kural reddetti, reject_reason açıklar.
    """
    rule_name: str
    passed: bool
    reject_reason: str | None = None      # reddedildiyse neden
    detail: dict[str, Any] = field(default_factory=dict)  # sayısal değerler
    weight: float = 1.0                   # sinyal skoruna katkı ağırlığı
    required: bool = True                 # False → soft rule, başarısız olsa sinyal devam eder

    def __repr__(self) -> str:
        status = "PASS" if self.passed else f"FAIL({self.reject_reason})"
        return f"<RuleResult {self.rule_name}: {status}>"


class BaseRule(ABC):
    """
    Her strateji kuralının uygulaması gereken arayüz.
    Kurallar durumsuz (stateless) olmalıdır; durum MarketState'te tutulur.
    """

    name: str = "base_rule"
    description: str = ""
    weight: float = 1.0      # skorlamada bu kuralın ağırlığı (0.0 – 2.0)
    required: bool = True    # True → bu kural başarısız olursa signal kesinlikle reddedilir

    @abstractmethod
    def evaluate(self, context: "RuleContext") -> RuleResult:  # type: ignore[name-defined]
        """
        Kuralı değerlendirir.
        context: değerlendirme için gereken tüm verileri taşır.
        """
        ...

    def _pass(self, detail: dict | None = None) -> RuleResult:
        return RuleResult(
            rule_name=self.name,
            passed=True,
            detail=detail or {},
            weight=self.weight,
            required=self.required,
        )

    def _fail(self, reason: str, detail: dict | None = None) -> RuleResult:
        return RuleResult(
            rule_name=self.name,
            passed=False,
            reject_reason=reason,
            detail=detail or {},
            weight=self.weight,
            required=self.required,
        )
