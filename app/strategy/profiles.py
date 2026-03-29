"""
Strateji Profilleri — farklı risk/agresiflik kombinasyonları.

Her profil, kural eşiklerini ve sinyal parametrelerini bir arada tutar.
Engine, hangi profil aktifse ona göre RuleContext oluşturur.

Profiller:
  1. last_minute_high_prob  → Son dakikaya yakın, yüksek olasılıklı işlemler
  2. spread_sensitive_scalp → Dar spread, kısa pencerede scalp
  3. conservative_safe      → Geniş pencere, yüksek eşikler, düşük risk
  4. paper_simulation       → Tüm kurallar gevşek, gerçek işlem yok
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict


@dataclass(frozen=True)
class StrategyProfile:
    """
    Bir strateji profilinin tüm parametre seti.

    Alanlar RuleContext'in beklediği alan adlarıyla birebir örtüşür.
    """
    name: str
    description: str

    # ProbabilityRule
    min_probability_threshold: float = 0.60    # dominant taraf min olasılık

    # TimeWindowRule
    last_entry_window_sec: float  = 90.0       # son kaç saniyede girilebilir
    cutoff_sec:            float  = 10.0       # kapanmaya bu kadar kala dur

    # SpreadRule
    spread_ceiling: float = 0.06               # max izin verilen spread

    # LiquidityRule
    liquidity_min_depth: float = 20.0          # min orderbook derinliği ($)

    # CooldownRule
    cooldown_sec: float = 60.0                 # aynı markette işlemler arası bekleme

    # DuplicateRule
    duplicate_lock_window_sec: float = 300.0   # sinyal tekil penceresi (saniye)

    # Scoring
    min_confidence_score: float = 0.55         # BUY kararı için min güven skoru

    # Risk / pozisyon
    position_size_usd: float = 5.0             # işlem büyüklüğü ($)
    max_open_positions: int  = 3               # aynı anda max açık pozisyon

    # Simülasyon modu (paper_simulation profili True yapar)
    paper_mode: bool = False

    def as_dict(self) -> dict:
        return {
            "name":                      self.name,
            "description":               self.description,
            "min_probability_threshold": self.min_probability_threshold,
            "last_entry_window_sec":     self.last_entry_window_sec,
            "cutoff_sec":                self.cutoff_sec,
            "spread_ceiling":            self.spread_ceiling,
            "liquidity_min_depth":       self.liquidity_min_depth,
            "cooldown_sec":              self.cooldown_sec,
            "duplicate_lock_window_sec": self.duplicate_lock_window_sec,
            "min_confidence_score":      self.min_confidence_score,
            "position_size_usd":         self.position_size_usd,
            "max_open_positions":        self.max_open_positions,
            "paper_mode":                self.paper_mode,
        }


# ---------------------------------------------------------------------------
# Hazır profiller
# ---------------------------------------------------------------------------

LAST_MINUTE_HIGH_PROB = StrategyProfile(
    name        = "last_minute_high_prob",
    description = "Son 90 saniyede, yüksek olasılıklı ve dar spreadli işlemler",
    min_probability_threshold = 0.68,
    last_entry_window_sec     = 90.0,
    cutoff_sec                = 12.0,
    spread_ceiling            = 0.05,
    liquidity_min_depth       = 25.0,
    cooldown_sec              = 90.0,
    duplicate_lock_window_sec = 300.0,
    min_confidence_score      = 0.65,
    position_size_usd         = 5.0,
    max_open_positions        = 2,
    paper_mode                = False,
)

SPREAD_SENSITIVE_SCALP = StrategyProfile(
    name        = "spread_sensitive_scalp",
    description = "Dar spread + kısa pencere: scalp odaklı agresif profil",
    min_probability_threshold = 0.62,
    last_entry_window_sec     = 60.0,
    cutoff_sec                = 8.0,
    spread_ceiling            = 0.03,   # çok dar spread zorunlu
    liquidity_min_depth       = 30.0,
    cooldown_sec              = 60.0,
    duplicate_lock_window_sec = 300.0,
    min_confidence_score      = 0.60,
    position_size_usd         = 5.0,
    max_open_positions        = 3,
    paper_mode                = False,
)

CONSERVATIVE_SAFE = StrategyProfile(
    name        = "conservative_safe",
    description = "Geniş pencere, yüksek eşikler — düşük frekans, düşük risk",
    min_probability_threshold = 0.72,
    last_entry_window_sec     = 120.0,
    cutoff_sec                = 15.0,
    spread_ceiling            = 0.07,
    liquidity_min_depth       = 15.0,
    cooldown_sec              = 120.0,
    duplicate_lock_window_sec = 600.0,
    min_confidence_score      = 0.70,
    position_size_usd         = 5.0,
    max_open_positions        = 2,
    paper_mode                = False,
)

PAPER_SIMULATION = StrategyProfile(
    name        = "paper_simulation",
    description = "Gerçek emir yok — tüm kurallar gevşek, sinyal üretim testi",
    min_probability_threshold = 0.51,
    last_entry_window_sec     = 180.0,
    cutoff_sec                = 5.0,
    spread_ceiling            = 0.15,
    liquidity_min_depth       = 5.0,
    cooldown_sec              = 0.0,    # cooldown devre dışı
    duplicate_lock_window_sec = 60.0,
    min_confidence_score      = 0.40,
    position_size_usd         = 5.0,
    max_open_positions        = 10,
    paper_mode                = True,
)

# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

_PROFILES: Dict[str, StrategyProfile] = {
    p.name: p
    for p in [
        LAST_MINUTE_HIGH_PROB,
        SPREAD_SENSITIVE_SCALP,
        CONSERVATIVE_SAFE,
        PAPER_SIMULATION,
    ]
}

DEFAULT_PROFILE_NAME = "last_minute_high_prob"


def get_profile(name: str) -> StrategyProfile:
    """
    İsme göre profil döndürür.
    Bilinmeyen isim → default profile.
    """
    return _PROFILES.get(name, _PROFILES[DEFAULT_PROFILE_NAME])


def list_profiles() -> list[dict]:
    """Dashboard için tüm profillerin özet listesi."""
    return [p.as_dict() for p in _PROFILES.values()]
