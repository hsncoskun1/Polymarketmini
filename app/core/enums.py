"""
Sistem genelinde kullanılan enum tanımları.
"""
from enum import Enum


# ── Market / Event durumları ──────────────────────────────────────────────────

class MarketStatus(str, Enum):
    ACTIVE = "active"
    CLOSED = "closed"
    RESOLVED = "resolved"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


class Side(str, Enum):
    YES = "YES"
    NO = "NO"


# ── Sinyal durumları ──────────────────────────────────────────────────────────

class SignalDecision(str, Enum):
    BUY      = "BUY"               # tüm kurallar geçti, sinyal onaylandı
    REJECT   = "REJECT"            # required kural başarısız — sinyal reddedildi
    SKIP     = "SKIP"              # kural geçti ama güven skoru düşük
    APPROVED = "approved"          # (eski uyumluluk)
    REJECTED = "rejected"          # (eski uyumluluk)
    PENDING_APPROVAL = "pending_approval"   # manual approval mode


class RejectReason(str, Enum):
    PROBABILITY_TOO_LOW = "probability_too_low"
    TIME_WINDOW_CLOSED = "time_window_closed"
    EXTERNAL_DELTA_FAILED = "external_delta_failed"
    SPREAD_TOO_WIDE = "spread_too_wide"
    LIQUIDITY_TOO_LOW = "liquidity_too_low"
    DUPLICATE_SIGNAL = "duplicate_signal"
    COOLDOWN_ACTIVE = "cooldown_active"
    PRE_TRADE_REJECTED = "pre_trade_rejected"
    SAFE_MODE_ACTIVE = "safe_mode_active"
    SIMULATION_MODE = "simulation_mode"
    MANUAL_APPROVAL_REQUIRED = "manual_approval_required"
    STRATEGY_DISABLED = "strategy_disabled"
    MARKET_BLACKLISTED = "market_blacklisted"
    LOW_CONFIDENCE = "low_confidence"       # skor eşiğin altında
    UNKNOWN = "unknown"


# ── Emir durumları ────────────────────────────────────────────────────────────

class OrderStatus(str, Enum):
    CREATED = "created"
    SUBMITTED = "submitted"
    ACCEPTED = "accepted"
    PARTIALLY_FILLED = "partially_filled"
    FILLED = "filled"
    CANCELLED = "cancelled"
    EXPIRED = "expired"
    FAILED = "failed"
    ORPHAN = "orphan_state_review"


# ── Pozisyon durumları ────────────────────────────────────────────────────────

class PositionStatus(str, Enum):
    OPEN = "open"
    CLOSED = "closed"
    PARTIALLY_CLOSED = "partially_closed"


class ExitReason(str, Enum):
    TAKE_PROFIT = "take_profit"
    STOP_LOSS = "stop_loss"
    TIMEOUT = "timeout"
    TRAILING = "trailing"
    SPREAD_DEGRADED = "spread_degraded"
    MOMENTUM_REVERSED = "momentum_reversed"
    MANUAL = "manual"
    FORCED = "forced"
    EMERGENCY = "emergency"


# ── İntervensiyon türleri ─────────────────────────────────────────────────────

class InterventionType(str, Enum):
    CANCEL_ORDER = "cancel_order"
    PAUSE_STRATEGY = "pause_strategy"
    BLACKLIST_MARKET = "blacklist_market"
    WHITELIST_MARKET = "whitelist_market"
    RETRY_ORDER = "retry_order"
    PAUSE_ALL = "pause_all"
    EXIT_ONLY_MODE = "exit_only_mode"
    MANUAL_APPROVAL = "manual_approval"


class InterventionStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    RESOLVED = "resolved"
    DISMISSED = "dismissed"


class InterventionPriority(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


# ── Log seviyeleri ve kategorileri ────────────────────────────────────────────

class LogLevel(str, Enum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class LogCategory(str, Enum):
    MARKET = "market"
    SIGNAL = "signal"
    ORDER = "order"
    POSITION = "position"
    STRATEGY = "strategy"
    RISK = "risk"
    AUTH = "auth"
    SYSTEM = "system"
    HEALTH = "health"
    INTERVENTION = "intervention"
    AUDIT = "audit"


# ── Audit aşamaları ───────────────────────────────────────────────────────────

class AuditStage(str, Enum):
    MARKET_MATCHED = "market_matched"
    PRICE_THRESHOLD_PASSED = "price_threshold_passed"
    TIME_WINDOW_CHECKED = "time_window_checked"
    BTC_DELTA_CHECKED = "btc_delta_checked"
    SPREAD_CHECKED = "spread_checked"
    LIQUIDITY_CHECKED = "liquidity_checked"
    DUPLICATE_GUARD_CHECKED = "duplicate_guard_checked"
    PRE_TRADE_CHECK = "pre_trade_check"
    ORDER_COMPOSED = "order_composed"
    ORDER_SIGNED = "order_signed"
    ORDER_SUBMITTED = "order_submitted"
    FILL_TRACKED = "fill_tracked"
    FILL_DELAYED = "fill_delayed"
    TP_HIT = "tp_hit"
    STOP_HIT = "stop_hit"
    TIMEOUT_EXIT = "timeout_exit"
    EMERGENCY_PAUSE = "emergency_pause"
    SIGNAL_REJECTED = "signal_rejected"


# ── Strateji profil türleri ───────────────────────────────────────────────────

class StrategyProfileType(str, Enum):
    LAST_MINUTE_HIGH_PROB = "last_minute_high_prob"
    SPREAD_SENSITIVE_SCALP = "spread_sensitive_scalp"
    MOMENTUM_CONFIRM = "momentum_confirm"
    CONSERVATIVE_SAFE = "conservative_safe"
    PAPER_SIMULATION = "paper_simulation"
    CUSTOM = "custom"


# ── Sistem çalışma modları ────────────────────────────────────────────────────

class SystemMode(str, Enum):
    LIVE = "live"
    SIMULATION = "simulation"
    SAFE = "safe"
    PAUSED = "paused"
    EXIT_ONLY = "exit_only"
    MAINTENANCE = "maintenance"


# ── Sağlık durumu ─────────────────────────────────────────────────────────────

class HealthStatus(str, Enum):
    HEALTHY = "healthy"
    DEGRADED = "degraded"
    UNHEALTHY = "unhealthy"
    UNKNOWN = "unknown"
