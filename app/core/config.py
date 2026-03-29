"""
Uygulama konfigürasyonu — Pydantic Settings ile .env dosyasından yüklenir.
Tüm ayarlar buradan merkezi olarak yönetilir.
"""
from __future__ import annotations

import os
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.core.constants import (
    DEFAULT_DAILY_LOSS_LIMIT_USDC,
    DEFAULT_DAILY_TRADE_CAP,
    DEFAULT_DUPLICATE_LOCK_WINDOW_SEC,
    DEFAULT_EXTERNAL_DELTA_THRESHOLD,
    DEFAULT_LAST_ENTRY_WINDOW_SEC,
    DEFAULT_LIQUIDITY_MIN_DEPTH,
    DEFAULT_MAX_CONCURRENT_POSITIONS,
    DEFAULT_MIN_PROBABILITY_THRESHOLD,
    DEFAULT_POSITION_SIZE_USDC,
    DEFAULT_SPREAD_CEILING,
    DEFAULT_STOP_PCT,
    DEFAULT_TAKE_PROFIT_PCT,
    DEFAULT_COOLDOWN_SEC,
    DEFAULT_RETRY_COUNT,
    DEFAULT_RETRY_DELAY_SEC,
    DEFAULT_STALE_ORDER_SEC,
    MAX_SLIPPAGE_TOLERANCE,
    DB_SQLITE_PATH,
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Uygulama ──────────────────────────────────────────────────────────────
    app_name: str = Field("PolymarketBot", description="Uygulama adı")
    app_version: str = Field("0.1.0", description="Uygulama versiyonu")
    environment: Literal["development", "production", "testing"] = Field(
        "development", description="Çalışma ortamı"
    )
    debug: bool = Field(False, description="Debug modu")

    # ── API Sunucu ────────────────────────────────────────────────────────────
    api_host: str = Field("0.0.0.0", description="FastAPI sunucu host")
    api_port: int = Field(8000, description="FastAPI sunucu port")
    api_workers: int = Field(1, description="Uvicorn worker sayısı")
    cors_origins: list[str] = Field(
        default=["http://localhost:3000", "http://127.0.0.1:3000"],
        description="İzin verilen CORS origin'leri",
    )

    # ── Veritabanı ────────────────────────────────────────────────────────────
    database_url: str = Field(
        f"sqlite:///{DB_SQLITE_PATH}",
        description="SQLAlchemy bağlantı URL'i (SQLite veya PostgreSQL)",
    )
    db_echo: bool = Field(False, description="SQLAlchemy SQL echo (debug için)")
    db_pool_size: int = Field(5, description="DB bağlantı havuzu boyutu")
    db_max_overflow: int = Field(10, description="DB bağlantı havuzu max overflow")

    # ── Polymarket Kimlik Bilgileri (hassas — env'den okunur) ─────────────────
    polymarket_private_key: str = Field(
        "", description="EOA private key (0x...)"
    )
    polymarket_api_key: str = Field("", description="CLOB API key")
    polymarket_api_secret: str = Field("", description="CLOB API secret")
    polymarket_api_passphrase: str = Field("", description="CLOB API passphrase")
    polymarket_funder_address: str = Field(
        "", description="Fonlayan cüzdan adresi (0x...)"
    )
    polymarket_chain_id: int = Field(137, description="Polygon mainnet=137, Mumbai=80001")

    # ── Sistem Modu ───────────────────────────────────────────────────────────
    simulation_mode: bool = Field(
        True, description="True=paper/sim mode, gerçek order gönderilmez"
    )
    safe_mode: bool = Field(
        False, description="Safe mode: sadece çok güvenli şartlarda trade"
    )
    manual_approval_mode: bool = Field(
        False, description="Her sinyale manuel onay gerektirir"
    )

    # ── Strateji Varsayılanları ───────────────────────────────────────────────
    default_min_probability: float = Field(
        DEFAULT_MIN_PROBABILITY_THRESHOLD,
        ge=0.5, le=1.0,
        description="Min olasılık eşiği (0.0–1.0)"
    )
    default_last_entry_window_sec: int = Field(
        DEFAULT_LAST_ENTRY_WINDOW_SEC,
        gt=0,
        description="Event bitişine kadar işlem açılabilecek pencere (sn)"
    )
    default_external_delta_threshold: float = Field(
        DEFAULT_EXTERNAL_DELTA_THRESHOLD,
        description="BTC momentum filtresi için min delta ($)"
    )
    default_position_size_usdc: float = Field(
        DEFAULT_POSITION_SIZE_USDC,
        gt=0,
        description="İşlem başına kullanılan USDC miktarı"
    )
    default_max_concurrent_positions: int = Field(
        DEFAULT_MAX_CONCURRENT_POSITIONS,
        ge=1,
        description="Aynı anda max açık pozisyon sayısı"
    )
    default_take_profit_pct: float = Field(
        DEFAULT_TAKE_PROFIT_PCT,
        gt=0,
        description="Take profit yüzdesi (0.05 = %5)"
    )
    default_stop_pct: float = Field(
        DEFAULT_STOP_PCT,
        gt=0,
        description="Stop loss yüzdesi (0.03 = %3)"
    )
    default_cooldown_sec: int = Field(
        DEFAULT_COOLDOWN_SEC,
        ge=0,
        description="Aynı markette ardışık işlem arasındaki bekleme (sn)"
    )
    default_spread_ceiling: float = Field(
        DEFAULT_SPREAD_CEILING,
        gt=0,
        description="Maksimum kabul edilebilir spread (0.05 = %5)"
    )
    default_liquidity_min_depth: float = Field(
        DEFAULT_LIQUIDITY_MIN_DEPTH,
        gt=0,
        description="Orderbook minimum derinlik ($)"
    )
    default_allow_partial_fill: bool = Field(
        True, description="Kısmi dolum kabul edilsin mi"
    )
    default_stale_order_cancel_sec: int = Field(
        DEFAULT_STALE_ORDER_SEC,
        gt=0,
        description="Bu kadar sn sonra hâlâ dolmayan order iptal edilir"
    )

    # ── Risk ──────────────────────────────────────────────────────────────────
    daily_loss_limit_usdc: float = Field(
        DEFAULT_DAILY_LOSS_LIMIT_USDC,
        gt=0,
        description="Günlük maksimum zarar limiti ($)"
    )
    daily_trade_cap: int = Field(
        DEFAULT_DAILY_TRADE_CAP,
        ge=1,
        description="Günlük maksimum işlem sayısı"
    )
    duplicate_lock_window_sec: int = Field(
        DEFAULT_DUPLICATE_LOCK_WINDOW_SEC,
        ge=1,
        description="Duplicate sinyal kilitleme penceresi (sn)"
    )
    slippage_tolerance: float = Field(
        MAX_SLIPPAGE_TOLERANCE,
        gt=0,
        description="Maksimum kayma toleransı (0.02 = %2)"
    )

    # ── Retry ─────────────────────────────────────────────────────────────────
    retry_count: int = Field(DEFAULT_RETRY_COUNT, ge=0, description="Max retry sayısı")
    retry_delay_sec: float = Field(
        DEFAULT_RETRY_DELAY_SEC, gt=0, description="İlk retry gecikmesi (sn)"
    )

    # ── Loglama ───────────────────────────────────────────────────────────────
    log_level: str = Field("INFO", description="Log seviyesi: DEBUG/INFO/WARNING/ERROR")
    log_dir: str = Field("logs", description="Log dosyalarının kök dizini")
    log_to_console: bool = Field(True, description="Console'a da log yaz")
    log_structured: bool = Field(True, description="JSON formatında log yaz")

    # ── Market Filtresi ───────────────────────────────────────────────────────
    watch_categories: list[str] = Field(
        default=[], description="İzlenecek kategoriler (boşsa tümü)"
    )
    watch_slugs: list[str] = Field(
        default=[], description="İzlenecek market slug'ları"
    )
    min_event_duration_sec: int = Field(
        0, ge=0, description="Min event süresi (sn) — kısa event filtresi"
    )
    max_monitored_markets: int = Field(
        50, ge=1, description="Aynı anda max izlenen market sayısı"
    )

    @field_validator("log_level")
    @classmethod
    def validate_log_level(cls, v: str) -> str:
        allowed = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        upper = v.upper()
        if upper not in allowed:
            raise ValueError(f"log_level {v!r} geçersiz. Geçerli: {allowed}")
        return upper

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def is_development(self) -> bool:
        return self.environment == "development"

    @property
    def has_trade_credentials(self) -> bool:
        """Gerçek trade yapabilmek için gerekli tüm credential'lar var mı."""
        return bool(
            self.polymarket_private_key
            and self.polymarket_api_key
            and self.polymarket_api_secret
            and self.polymarket_api_passphrase
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Singleton settings nesnesi döner (lru_cache ile tekil)."""
    return Settings()
