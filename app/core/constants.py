"""
Sistem genelinde kullanılan sabit değerler.
"""

# ── Versiyon ──────────────────────────────────────────────────────────────────
APP_VERSION = "0.1.0"
APP_NAME = "PolymarketBot"

# ── Polymarket API ────────────────────────────────────────────────────────────
POLYMARKET_GAMMA_BASE_URL = "https://gamma-api.polymarket.com"
POLYMARKET_CLOB_BASE_URL  = "https://clob.polymarket.com"
POLYMARKET_DATA_API_URL   = "https://data-api.polymarket.com"

# Polymarket CLOB auth endpoint'leri
POLYMARKET_AUTH_DERIVE_KEY   = "/auth/derive-api-key"
POLYMARKET_AUTH_CREATE_KEY   = "/auth/api-key"
POLYMARKET_ORDERS_ENDPOINT   = "/orders"
POLYMARKET_ORDER_ENDPOINT    = "/order"
POLYMARKET_CANCEL_ENDPOINT   = "/cancel"
POLYMARKET_TRADES_ENDPOINT   = "/trades"
POLYMARKET_POSITIONS_ENDPOINT = "/positions"
POLYMARKET_BALANCE_ENDPOINT  = "/balance"
POLYMARKET_BOOK_ENDPOINT     = "/book"
POLYMARKET_MIDPOINTS_ENDPOINT = "/midpoints"
POLYMARKET_PRICES_ENDPOINT   = "/prices"
POLYMARKET_SPREADS_ENDPOINT  = "/spreads"

# ── WebSocket ─────────────────────────────────────────────────────────────────
WS_PING_INTERVAL_SEC      = 20
WS_PING_TIMEOUT_SEC       = 10
WS_RECONNECT_DELAY_SEC    = 5
WS_MAX_RECONNECT_ATTEMPTS = 10
WS_MESSAGE_RATE_LIMIT_PER_SEC = 5

# ── API Rate Limits ───────────────────────────────────────────────────────────
POLYMARKET_READ_RATE_LIMIT_PER_MIN  = 600
POLYMARKET_TRADE_RATE_LIMIT_PER_MIN = 60

# ── Retry ─────────────────────────────────────────────────────────────────────
DEFAULT_RETRY_COUNT         = 3
DEFAULT_RETRY_DELAY_SEC     = 1.0
DEFAULT_RETRY_BACKOFF_MULT  = 2.0
MAX_RETRY_DELAY_SEC         = 30.0
DATA_ENDPOINT_RETRY_COUNT   = 5
TRADE_ENDPOINT_RETRY_COUNT  = 2   # trade endpoint'lerinde daha az retry

# ── Order ─────────────────────────────────────────────────────────────────────
MIN_ORDER_SIZE_USDC         = 1.0
DEFAULT_STALE_ORDER_SEC     = 30
DEFAULT_PRICE_OFFSET        = 0.001   # agresif limit order için tick offset
MAX_SLIPPAGE_TOLERANCE      = 0.02    # %2

# ── Risk ──────────────────────────────────────────────────────────────────────
DEFAULT_DAILY_LOSS_LIMIT_USDC    = 50.0
DEFAULT_MAX_CONCURRENT_POSITIONS = 3
DEFAULT_POSITION_SIZE_USDC       = 5.0
DEFAULT_TAKE_PROFIT_PCT          = 0.25   # %25 — binary market için gerçekçi hedef
DEFAULT_STOP_PCT                 = 0.40   # %40 — binary market için stop
DEFAULT_COOLDOWN_SEC             = 60
DEFAULT_DUPLICATE_LOCK_WINDOW_SEC = 10
DEFAULT_DAILY_TRADE_CAP          = 20
ERROR_STORM_THRESHOLD            = 5      # X saniye içinde bu kadar hata → pause
ERROR_STORM_WINDOW_SEC           = 60

# ── Strateji ──────────────────────────────────────────────────────────────────
DEFAULT_MIN_PROBABILITY_THRESHOLD = 0.90   # %90
DEFAULT_LAST_ENTRY_WINDOW_SEC     = 60     # son 60 saniye
DEFAULT_EXTERNAL_DELTA_THRESHOLD  = 50.0   # $50 BTC hareketi
DEFAULT_SPREAD_CEILING            = 0.05   # %5
DEFAULT_LIQUIDITY_MIN_DEPTH       = 100.0  # $100 min depth

# ── State & Storage ───────────────────────────────────────────────────────────
STATE_FILE_PATH             = "data/snapshots/bot_state.json"
DB_SQLITE_PATH              = "data/polymarketbot.db"
LOG_MAX_FILE_SIZE_MB        = 50
LOG_BACKUP_COUNT            = 10
CONFIG_SNAPSHOT_DIR         = "data/snapshots/configs"
PAPER_MODE_LOG_DIR          = "data/paper_mode"

# ── Dashboard ─────────────────────────────────────────────────────────────────
DASHBOARD_REFRESH_SEC       = 2
MAX_LOG_ENTRIES_API         = 500
MAX_SIGNAL_HISTORY          = 200

# ── Zaman ─────────────────────────────────────────────────────────────────────
EVENT_CLOSE_CUTOFF_SEC      = 30    # event'e bu kadar kala yeni order açma
POSITION_SNAPSHOT_INTERVAL_SEC = 10

# ── Güvenlik ──────────────────────────────────────────────────────────────────
SECRET_MIN_LENGTH           = 8
API_KEY_HEADER              = "POLY-API-KEY"
CLOB_AUTH_HEADER            = "POLY-ADDRESS"
