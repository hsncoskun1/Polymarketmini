"""
Strateji Engine — Faz 3 kalbi.

Tek sorumluluğu:
  1. MarketState + StrategyProfile al
  2. RuleContext oluştur
  3. Tüm kuralları sırayla çalıştır
  4. ScoringResult hesapla
  5. Sonucu Signal olarak DB'ye kaydet
  6. ScoringResult döndür

Engine, dış sistemlere (order, risk) karar geçmez;
sadece sinyal üretir ve kaydeder.
"""
from __future__ import annotations

import json
import time
import logging
from datetime import datetime, timezone
from typing import List, Set

from sqlalchemy.ext.asyncio import AsyncSession

from app.collectors.polymarket.registry import MarketState
from app.strategy.context import RuleContext
from app.strategy.profiles import StrategyProfile, get_profile
from app.strategy.rules import (
    ProbabilityRule, TimeWindowRule, SpreadRule, LiquidityRule,
    CooldownRule, DuplicateRule, MomentumRule,
    RuleResult, make_signal_key,
)
from app.strategy.scoring import compute_score, ScoringResult
from app.storage.models.signal import Signal
from app.core.enums import SignalDecision

logger = logging.getLogger(__name__)

# Kural çalıştırma sırası (required kurallar önce, sonra soft)
_RULE_PIPELINE = [
    ProbabilityRule(),
    TimeWindowRule(),
    SpreadRule(),
    LiquidityRule(),
    DuplicateRule(),
    CooldownRule(),
    MomentumRule(),   # required=False — soft rule
]


class StrategyEngine:
    """
    Strateji değerlendirme motoru.

    Kullanım:
        engine = StrategyEngine()
        result = await engine.evaluate(state, session, profile_name="last_minute_high_prob")
    """

    def __init__(self) -> None:
        self._rules = _RULE_PIPELINE

    # ------------------------------------------------------------------
    # Ana değerlendirme metodu
    # ------------------------------------------------------------------

    async def evaluate(
        self,
        state: MarketState,
        session: AsyncSession,
        profile_name: str = "last_minute_high_prob",
        existing_signal_keys: Set[str] | None = None,
        last_trade_time: float | None = None,
        extra: dict | None = None,
    ) -> ScoringResult:
        """
        Bir MarketState için sinyal değerlendirmesi yapar.

        Args:
            state: MarketRegistry'den gelen piyasa durumu
            session: Async DB oturumu
            profile_name: Kullanılacak strateji profili adı
            existing_signal_keys: Bu döngüde daha önce üretilen sinyal anahtarları
            last_trade_time: Bu market'te son işlem zamanı (unix timestamp)
            extra: MomentumRule için price_delta_5m gibi ek veriler

        Returns:
            ScoringResult — karar, skor ve detaylar
        """
        profile = get_profile(profile_name)
        params  = profile.as_dict()

        # Sinyal anahtarı üret
        sig_key = make_signal_key(
            slug=state.mapping.slug,
            side=_dominant_side(state),
            profile_name=profile.name,
            lock_window_sec=profile.duplicate_lock_window_sec,
        )

        # RuleContext oluştur
        ctx = RuleContext.from_market_state(
            state=state,
            profile_params=params,
            last_trade_time=last_trade_time,
            existing_signal_keys=existing_signal_keys or set(),
            signal_key=sig_key,
        )
        if extra:
            ctx.extra.update(extra)

        # Kuralları çalıştır
        rule_results: List[RuleResult] = []
        for rule in self._rules:
            try:
                result = rule.evaluate(ctx)
                rule_results.append(result)
                # required kural başarısız → erken çık (opsiyonel optimizasyon)
                # Şimdilik tüm kuralları çalıştırıyoruz (log bütünlüğü için)
            except Exception as exc:  # noqa: BLE001
                logger.error(
                    "Kural hatası: %s — %s",
                    rule.name,
                    exc,
                    exc_info=True,
                )
                # Kural patlarsa güvenli fail üret
                rule_results.append(
                    RuleResult(
                        rule_name=rule.name,
                        passed=False,
                        required=rule.required,
                        weight=rule.weight,
                        reject_reason="RULE_EXCEPTION",
                        detail={"error": str(exc)},
                    )
                )

        # Skoru hesapla
        scoring = compute_score(rule_results, min_confidence=profile.min_confidence_score)

        # DB'ye kaydet
        try:
            await self._save_signal(
                session=session,
                state=state,
                ctx=ctx,
                profile=profile,
                sig_key=sig_key,
                scoring=scoring,
            )
        except Exception as exc:  # noqa: BLE001
            logger.error("Signal DB kayıt hatası: %s", exc, exc_info=True)
            # Kayıt hatası kararı etkilemez

        # Log
        logger.info(
            "SIGNAL [%s] slug=%s side=%s score=%.2f decision=%s",
            profile.name,
            state.mapping.slug,
            ctx.dominant_side,
            scoring.confidence_score,
            scoring.decision.value,
        )

        return scoring

    # ------------------------------------------------------------------
    # DB kayıt yardımcısı
    # ------------------------------------------------------------------

    async def _save_signal(
        self,
        session: AsyncSession,
        state: MarketState,
        ctx: RuleContext,
        profile: StrategyProfile,
        sig_key: str,
        scoring: ScoringResult,
    ) -> None:
        """Signal satırını DB'ye ekler (upsert değil, insert)."""

        # Kural sonuçlarını ada göre map'le
        results_by_name = {r.rule_name: r for r in scoring.rule_results}

        def _passed(name: str) -> bool | None:
            r = results_by_name.get(name)
            return r.passed if r else None

        # Snapshot JSON
        snapshot = {
            "up_price":   ctx.up_price,
            "down_price": ctx.down_price,
            "spread":     ctx.spread,
            "liquidity":  ctx.liquidity,
            "seconds_remaining": ctx.seconds_remaining,
        }

        signal = Signal(
            market_id=state.mapping.slug,
            strategy_profile_id=profile.as_dict().get("strategy_profile_id"),
            signal_key=sig_key,
            signal_time=datetime.now(timezone.utc),
            side=ctx.dominant_side,
            probability_passed=_passed("probability_rule"),
            time_window_passed=_passed("time_window_rule"),
            external_delta_passed=_passed("momentum_rule"),
            spread_passed=_passed("spread_rule"),
            liquidity_passed=_passed("liquidity_rule"),
            duplicate_guard_passed=_passed("duplicate_rule"),
            cooldown_passed=_passed("cooldown_rule"),
            final_decision=scoring.decision.value,
            confidence_score=scoring.confidence_score,
            reject_reason=scoring.reject_reason,
            snapshot_ref=json.dumps(snapshot),
        )

        session.add(signal)
        await session.commit()


# ---------------------------------------------------------------------------
# Singleton erişim
# ---------------------------------------------------------------------------

_engine_instance: StrategyEngine | None = None


def get_strategy_engine() -> StrategyEngine:
    """Uygulama geneli tek StrategyEngine instance'ı döndürür."""
    global _engine_instance
    if _engine_instance is None:
        _engine_instance = StrategyEngine()
    return _engine_instance


# ---------------------------------------------------------------------------
# Yardımcı
# ---------------------------------------------------------------------------

def _dominant_side(state: MarketState) -> str:
    m = state.mapping
    return "UP" if m.up_price >= m.down_price else "DOWN"
