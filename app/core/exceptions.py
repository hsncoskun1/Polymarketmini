"""
Uygulama genelinde kullanılan özel hata sınıfları.
"""


# ── Temel hata sınıfı ─────────────────────────────────────────────────────────

class PolymarketBotError(Exception):
    """Tüm uygulama hatalarının taban sınıfı."""
    def __init__(self, message: str, code: str | None = None, detail: dict | None = None):
        super().__init__(message)
        self.message = message
        self.code = code or self.__class__.__name__
        self.detail = detail or {}

    def __repr__(self) -> str:
        return f"{self.__class__.__name__}(code={self.code!r}, message={self.message!r})"


# ── Konfigürasyon hataları ────────────────────────────────────────────────────

class ConfigError(PolymarketBotError):
    """Konfigürasyon yükleme veya doğrulama hatası."""


class MissingSecretError(ConfigError):
    """Zorunlu bir secret eksik."""


# ── Veri toplama hataları ─────────────────────────────────────────────────────

class CollectorError(PolymarketBotError):
    """Veri toplayıcı genel hatası."""


class PolymarketAPIError(CollectorError):
    """Polymarket API'den gelen hata."""
    def __init__(self, message: str, status_code: int | None = None, endpoint: str | None = None):
        super().__init__(message, code="POLYMARKET_API_ERROR")
        self.status_code = status_code
        self.endpoint = endpoint


class PolymarketRateLimitError(PolymarketAPIError):
    """Rate limit aşıldı."""
    def __init__(self, endpoint: str | None = None, retry_after: float | None = None):
        super().__init__("Rate limit exceeded", status_code=429, endpoint=endpoint)
        self.retry_after = retry_after


class MarketNotFoundError(CollectorError):
    """Market bulunamadı."""


class BinanceWSError(CollectorError):
    """Binance WebSocket bağlantı hatası."""


class StaleDataError(CollectorError):
    """Veri güncel değil / donmuş."""


# ── Strateji hataları ─────────────────────────────────────────────────────────

class StrategyError(PolymarketBotError):
    """Strateji motoru hatası."""


class InvalidStrategyProfileError(StrategyError):
    """Geçersiz strateji profili."""


class RuleEvaluationError(StrategyError):
    """Kural değerlendirme hatası."""


# ── Pre-trade / Risk hataları ─────────────────────────────────────────────────

class PreTradeCheckError(PolymarketBotError):
    """Pre-trade güvenlik kontrolü başarısız."""
    def __init__(self, message: str, failed_check: str | None = None):
        super().__init__(message, code="PRE_TRADE_FAILED")
        self.failed_check = failed_check


class DailyLossLimitError(PreTradeCheckError):
    """Günlük zarar limiti aşıldı."""


class DuplicateOrderError(PreTradeCheckError):
    """Aynı sinyal için duplicate order riski."""


class SafeModeError(PreTradeCheckError):
    """Sistem safe modda, order çıkamaz."""


class MarketQuarantineError(PreTradeCheckError):
    """Market quarantine'de."""


# ── Emir / Auth hataları ──────────────────────────────────────────────────────

class OrderError(PolymarketBotError):
    """Emir oluşturma veya gönderme hatası."""


class OrderSigningError(OrderError):
    """İmzalama hatası."""


class OrderSubmitError(OrderError):
    """Emir gönderim hatası."""
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message, code="ORDER_SUBMIT_ERROR")
        self.status_code = status_code


class OrderCancelError(OrderError):
    """Emir iptal hatası."""


class AuthenticationError(PolymarketBotError):
    """CLOB kimlik doğrulama hatası."""


class InvalidCredentialsError(AuthenticationError):
    """Geçersiz kimlik bilgisi."""


# ── State / Storage hataları ──────────────────────────────────────────────────

class StateError(PolymarketBotError):
    """State yönetim hatası."""


class StateRecoveryError(StateError):
    """State recovery başarısız."""


class DatabaseError(PolymarketBotError):
    """Veritabanı hatası."""


class MigrationError(DatabaseError):
    """Migration hatası."""


# ── Sistem hataları ───────────────────────────────────────────────────────────

class SystemPauseError(PolymarketBotError):
    """Sistem duraklatıldı, işlem yapılamaz."""


class ErrorStormError(PolymarketBotError):
    """Çok fazla ardışık hata — sistem otomatik duraklatıldı."""


class WebPanelError(PolymarketBotError):
    """Web panel / API katmanı hatası."""
