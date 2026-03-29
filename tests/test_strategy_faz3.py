"""
Faz 3 entegrasyon testi — Strateji Kural Motoru.

Test kapsamı:
  - RuleContext türetilmiş özellikleri
  - Bireysel kural başarı / başarısızlık senaryoları
  - ScoringResult hesaplama mantığı
  - StrategyProfile yükleme
  - make_signal_key tutarlılığı
"""
from __future__ import annotations

import time
from datetime import datetime, timezone, timedelta
from unittest.mock import MagicMock

import pytest

from app.strategy.context import RuleContext
from app.strategy.scoring import compute_score
from app.strategy.profiles import get_profile, list_profiles, PAPER_SIMULATION
from app.strategy.rules import (
    ProbabilityRule, TimeWindowRule, SpreadRule, LiquidityRule,
    CooldownRule, DuplicateRule, MomentumRule, make_signal_key, RuleResult,
)
from app.core.enums import SignalDecision


# ---------------------------------------------------------------------------
# Yardımcılar
# ---------------------------------------------------------------------------

def make_ctx(**kwargs) -> RuleContext:
    """Sağlıklı varsayılan değerlerle RuleContext oluşturur."""
    defaults = dict(
        slug="btc-updown-5m-test",
        up_price=0.72,
        down_price=0.28,
        spread=0.04,
        best_bid=0.70,
        best_ask=0.74,
        liquidity=150.0,
        seconds_remaining=60.0,
        min_probability_threshold=0.60,
        last_entry_window_sec=90.0,
        cutoff_sec=10.0,
        spread_ceiling=0.06,
        liquidity_min_depth=20.0,
        cooldown_sec=60.0,
        duplicate_lock_window_sec=300.0,
        signal_key="abc123",
        existing_signal_keys=set(),
        last_trade_time_for_market=None,
    )
    defaults.update(kwargs)
    return RuleContext(**defaults)


# ---------------------------------------------------------------------------
# RuleContext testleri
# ---------------------------------------------------------------------------

class TestRuleContext:
    def test_dominant_side_up(self):
        ctx = make_ctx(up_price=0.72, down_price=0.28)
        assert ctx.dominant_side == "UP"
        assert ctx.dominant_price == 0.72

    def test_dominant_side_down(self):
        ctx = make_ctx(up_price=0.30, down_price=0.70)
        assert ctx.dominant_side == "DOWN"
        assert ctx.dominant_price == 0.70

    def test_spread_pct(self):
        ctx = make_ctx(spread=0.04, best_ask=0.80)
        assert abs(ctx.spread_pct - 0.05) < 1e-6

    def test_spread_pct_no_ask(self):
        ctx = make_ctx(spread=0.04, best_ask=None)
        assert ctx.spread_pct == 0.04   # fallback

    def test_top3_depth_fallback(self):
        ctx = make_ctx(liquidity=200.0, up_orderbook=None)
        assert ctx.top3_ask_depth == 200.0   # liquidity fallback


# ---------------------------------------------------------------------------
# ProbabilityRule testleri
# ---------------------------------------------------------------------------

class TestProbabilityRule:
    rule = ProbabilityRule()

    def test_pass_when_probability_sufficient(self):
        ctx = make_ctx(up_price=0.72, min_probability_threshold=0.60)
        result = self.rule.evaluate(ctx)
        assert result.passed is True

    def test_fail_when_probability_too_low(self):
        ctx = make_ctx(up_price=0.55, down_price=0.45, min_probability_threshold=0.60)
        result = self.rule.evaluate(ctx)
        assert result.passed is False
        assert result.required is True

    def test_exact_threshold_passes(self):
        ctx = make_ctx(up_price=0.60, down_price=0.40, min_probability_threshold=0.60)
        result = self.rule.evaluate(ctx)
        assert result.passed is True


# ---------------------------------------------------------------------------
# TimeWindowRule testleri
# ---------------------------------------------------------------------------

class TestTimeWindowRule:
    rule = TimeWindowRule()

    def test_pass_in_entry_window(self):
        ctx = make_ctx(seconds_remaining=50.0, last_entry_window_sec=60.0, cutoff_sec=10.0)
        result = self.rule.evaluate(ctx)
        assert result.passed is True

    def test_fail_too_early(self):
        ctx = make_ctx(seconds_remaining=200.0, last_entry_window_sec=60.0, cutoff_sec=10.0)
        result = self.rule.evaluate(ctx)
        assert result.passed is False

    def test_fail_too_late_cutoff(self):
        ctx = make_ctx(seconds_remaining=5.0, last_entry_window_sec=60.0, cutoff_sec=10.0)
        result = self.rule.evaluate(ctx)
        assert result.passed is False

    def test_fail_expired(self):
        ctx = make_ctx(seconds_remaining=0.0, last_entry_window_sec=60.0, cutoff_sec=10.0)
        result = self.rule.evaluate(ctx)
        assert result.passed is False


# ---------------------------------------------------------------------------
# SpreadRule testleri
# ---------------------------------------------------------------------------

class TestSpreadRule:
    rule = SpreadRule()

    def test_pass_within_ceiling(self):
        ctx = make_ctx(spread=0.04, spread_ceiling=0.06)
        result = self.rule.evaluate(ctx)
        assert result.passed is True

    def test_fail_above_ceiling(self):
        ctx = make_ctx(spread=0.08, spread_ceiling=0.06, best_ask=0.74)
        result = self.rule.evaluate(ctx)
        assert result.passed is False

    def test_pass_no_orderbook_data(self):
        ctx = make_ctx(spread=0.0, best_ask=0.0, best_bid=0.0, spread_ceiling=0.06)
        result = self.rule.evaluate(ctx)
        assert result.passed is True  # veri yoksa geç


# ---------------------------------------------------------------------------
# LiquidityRule testleri
# ---------------------------------------------------------------------------

class TestLiquidityRule:
    rule = LiquidityRule()

    def test_pass_sufficient_liquidity(self):
        ctx = make_ctx(liquidity=200.0, liquidity_min_depth=20.0)
        result = self.rule.evaluate(ctx)
        assert result.passed is True

    def test_fail_no_liquidity(self):
        ctx = make_ctx(liquidity=0.0, liquidity_min_depth=20.0)
        result = self.rule.evaluate(ctx)
        assert result.passed is False

    def test_fail_below_min(self):
        ctx = make_ctx(liquidity=10.0, liquidity_min_depth=20.0)
        result = self.rule.evaluate(ctx)
        assert result.passed is False


# ---------------------------------------------------------------------------
# CooldownRule testleri
# ---------------------------------------------------------------------------

class TestCooldownRule:
    rule = CooldownRule()

    def test_pass_cooldown_disabled(self):
        ctx = make_ctx(cooldown_sec=0.0)
        result = self.rule.evaluate(ctx)
        assert result.passed is True

    def test_pass_no_prior_trade(self):
        ctx = make_ctx(cooldown_sec=60.0, last_trade_time_for_market=None)
        result = self.rule.evaluate(ctx)
        assert result.passed is True

    def test_pass_cooldown_elapsed(self):
        old_trade = time.time() - 120.0   # 120 sn önce
        ctx = make_ctx(cooldown_sec=60.0, last_trade_time_for_market=old_trade)
        result = self.rule.evaluate(ctx)
        assert result.passed is True

    def test_fail_cooldown_active(self):
        recent_trade = time.time() - 10.0   # 10 sn önce
        ctx = make_ctx(cooldown_sec=60.0, last_trade_time_for_market=recent_trade)
        result = self.rule.evaluate(ctx)
        assert result.passed is False


# ---------------------------------------------------------------------------
# DuplicateRule testleri
# ---------------------------------------------------------------------------

class TestDuplicateRule:
    rule = DuplicateRule()

    def test_pass_no_existing_key(self):
        ctx = make_ctx(signal_key="unique_key_abc", existing_signal_keys=set())
        result = self.rule.evaluate(ctx)
        assert result.passed is True

    def test_fail_duplicate_key(self):
        ctx = make_ctx(signal_key="dup_key", existing_signal_keys={"dup_key"})
        result = self.rule.evaluate(ctx)
        assert result.passed is False

    def test_pass_no_key_generated(self):
        ctx = make_ctx(signal_key="", existing_signal_keys=set())
        result = self.rule.evaluate(ctx)
        assert result.passed is True   # key üretilmemişse kontrol edemeyiz

    def test_make_signal_key_same_window(self):
        """Aynı pencere içinde aynı parametreler aynı key üretmeli."""
        now = time.time()
        key1 = make_signal_key("slug-a", "UP", "profile-x", 300.0, now=now)
        key2 = make_signal_key("slug-a", "UP", "profile-x", 300.0, now=now + 1)
        assert key1 == key2

    def test_make_signal_key_different_window(self):
        """Farklı pencereler farklı key üretmeli."""
        now = time.time()
        key1 = make_signal_key("slug-a", "UP", "profile-x", 300.0, now=now)
        key2 = make_signal_key("slug-a", "UP", "profile-x", 300.0, now=now + 400)
        assert key1 != key2


# ---------------------------------------------------------------------------
# MomentumRule testleri
# ---------------------------------------------------------------------------

class TestMomentumRule:
    rule = MomentumRule()

    def test_pass_no_delta_data(self):
        """Veri yoksa kural otomatik geçer (soft rule)."""
        ctx = make_ctx()
        result = self.rule.evaluate(ctx)
        assert result.passed is True
        assert result.required is False

    def test_pass_positive_delta_up_side(self):
        ctx = make_ctx(up_price=0.72, down_price=0.28)
        ctx.extra["price_delta_5m"] = 0.03   # UP tarafı güçleniyor
        result = self.rule.evaluate(ctx)
        assert result.passed is True

    def test_fail_negative_delta_up_side(self):
        """UP tarafı için negatif delta → soft fail."""
        ctx = make_ctx(up_price=0.72, down_price=0.28)
        ctx.extra["price_delta_5m"] = -0.03
        result = self.rule.evaluate(ctx)
        assert result.passed is False
        assert result.required is False   # soft rule: required=False


# ---------------------------------------------------------------------------
# Scoring testleri
# ---------------------------------------------------------------------------

class TestComputeScore:
    def _pass_result(self, name: str, weight: float, required: bool = True) -> RuleResult:
        return RuleResult(rule_name=name, passed=True, required=required, weight=weight)

    def _fail_result(self, name: str, weight: float, required: bool = True) -> RuleResult:
        return RuleResult(
            rule_name=name, passed=False, required=required, weight=weight,
            reject_reason="test_reason"
        )

    def test_all_pass_gives_buy(self):
        results = [
            self._pass_result("rule_a", 2.0),
            self._pass_result("rule_b", 1.0),
        ]
        scoring = compute_score(results, min_confidence=0.50)
        assert scoring.decision == SignalDecision.BUY
        assert scoring.confidence_score == 1.0

    def test_required_fail_gives_reject(self):
        results = [
            self._pass_result("rule_a", 2.0),
            self._fail_result("rule_b", 1.0, required=True),
        ]
        scoring = compute_score(results, min_confidence=0.50)
        assert scoring.decision == SignalDecision.REJECT
        assert scoring.required_failed is True

    def test_soft_fail_lowers_score(self):
        results = [
            self._pass_result("rule_a", 2.0),
            self._fail_result("rule_b", 1.0, required=False),  # soft
        ]
        scoring = compute_score(results, min_confidence=0.50)
        # score = 2/3 ≈ 0.667 → BUY (eşiğin üstünde)
        assert scoring.decision == SignalDecision.BUY
        assert abs(scoring.confidence_score - 2/3) < 0.01

    def test_low_score_gives_skip(self):
        results = [
            self._pass_result("rule_a", 1.0, required=False),
            self._fail_result("rule_b", 3.0, required=False),  # ağırlıklı fail
        ]
        scoring = compute_score(results, min_confidence=0.50)
        # score = 1/4 = 0.25 < 0.50
        assert scoring.decision == SignalDecision.SKIP

    def test_empty_results_gives_skip(self):
        scoring = compute_score([], min_confidence=0.50)
        assert scoring.decision == SignalDecision.SKIP
        assert scoring.confidence_score == 0.0


# ---------------------------------------------------------------------------
# Profile testleri
# ---------------------------------------------------------------------------

class TestStrategyProfiles:
    def test_known_profile_loads(self):
        profile = get_profile("last_minute_high_prob")
        assert profile.name == "last_minute_high_prob"
        assert profile.min_probability_threshold > 0.5

    def test_unknown_profile_returns_default(self):
        profile = get_profile("nonexistent_profile")
        assert profile.name == "last_minute_high_prob"

    def test_paper_simulation_paper_mode(self):
        assert PAPER_SIMULATION.paper_mode is True

    def test_list_profiles_returns_all(self):
        profiles = list_profiles()
        names = [p["name"] for p in profiles]
        assert "last_minute_high_prob"  in names
        assert "spread_sensitive_scalp" in names
        assert "conservative_safe"      in names
        assert "paper_simulation"       in names

    def test_profile_as_dict_has_required_keys(self):
        profile = get_profile("conservative_safe")
        d = profile.as_dict()
        for key in [
            "name", "min_probability_threshold", "last_entry_window_sec",
            "cutoff_sec", "spread_ceiling", "liquidity_min_depth",
            "cooldown_sec", "min_confidence_score",
        ]:
            assert key in d, f"Eksik key: {key}"
