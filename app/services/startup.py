"""
Uygulama başlangıç adımları.
FastAPI lifespan event'inde çağrılır.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from app.core.config import get_settings
from app.core.logger import get_logger, setup_logging
from app.storage.db import create_all_tables, init_db_engine

logger = get_logger(__name__)


async def startup() -> None:
    """
    Uygulama ayağa kalkarken sırayla çalıştırılacak adımlar.
    """
    settings = get_settings()

    # 1) Logging kur
    setup_logging(
        log_level=settings.log_level,
        log_dir=settings.log_dir,
        structured=settings.log_structured,
        console=settings.log_to_console,
    )

    logger.info(
        f"=== {settings.app_name} v{settings.app_version} başlatılıyor "
        f"[{settings.environment}] ==="
    )

    # 2) Gerekli dizinleri oluştur
    for dir_path in [
        "data/cache", "data/snapshots", "data/exports",
        "data/backups", "data/paper_mode",
        "logs/app", "logs/trade", "logs/strategy", "logs/system", "logs/audit",
        "configs/profiles", "configs/strategy", "configs/defaults",
    ]:
        Path(dir_path).mkdir(parents=True, exist_ok=True)

    # 3) DB engine başlat
    init_db_engine(
        database_url=settings.database_url,
        echo=settings.db_echo,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
    )

    # 4) Tabloları oluştur (yoksa)
    # Import: modellerin Base'e register olması için
    import app.storage.models  # noqa: F401
    await create_all_tables()

    # 5) Simulation mode uyarısı
    if settings.simulation_mode:
        logger.warning(
            "SİMÜLASYON MODU AKTİF — gerçek order gönderilmeyecek",
            extra={"category": "system"},
        )
    else:
        logger.info("CANLI MOD — gerçek order gönderimi aktif", extra={"category": "system"})

    if not settings.has_trade_credentials:
        logger.warning(
            "Trade credential'ları eksik — simulation mod zorunlu",
            extra={"category": "auth"},
        )

    # 6) MarketRegistry'yi başlat (arka plan discovery döngüleri)
    from app.collectors.polymarket.registry import get_market_registry
    registry = get_market_registry()
    await registry.start()
    logger.info("MarketRegistry başlatıldı")

    # 7) Trading loop'u başlat (simulation veya live)
    from app.trading.loop import get_trading_loop
    from app.trading.position_tracker import get_position_tracker
    loop    = get_trading_loop(interval_sec=5.0)
    tracker = get_position_tracker(interval_sec=10.0)
    await loop.start()
    await tracker.start()
    logger.info("Trading loop ve Position Tracker başlatıldı")

    # 8) Health Service başlat
    from app.services.health_service import get_health_service
    health_svc = get_health_service(interval_sec=30.0)
    await health_svc.start()
    logger.info("Health Service başlatıldı")

    # 9) Başlangıç config snapshot'ı kaydet
    _save_startup_snapshot(settings)

    logger.info("Başlangıç tamamlandı — sistem hazır")


async def shutdown() -> None:
    """
    Uygulama kapanırken temizlik adımları.
    """
    logger.info("Sistem kapatılıyor...")

    # Trading döngülerini durdur
    try:
        from app.trading.loop import get_trading_loop
        from app.trading.position_tracker import get_position_tracker
        await get_trading_loop().stop()
        await get_position_tracker().stop()
    except Exception as exc:
        logger.warning("Trading loop kapatma hatası: %s", exc)

    # Health Service'i durdur
    try:
        from app.services.health_service import get_health_service
        await get_health_service().stop()
    except Exception as exc:
        logger.warning("HealthService kapatma hatası: %s", exc)

    # MarketRegistry'yi durdur
    try:
        from app.collectors.polymarket.registry import get_market_registry
        await get_market_registry().stop()
    except Exception as exc:
        logger.warning("MarketRegistry kapatma hatası: %s", exc)

    logger.info("Sistem düzgün kapatıldı")


def _save_startup_snapshot(settings) -> None:
    """Başlangıç konfigürasyonunu dosyaya kaydeder (audit için)."""
    try:
        snapshot_dir = Path("data/snapshots/configs")
        snapshot_dir.mkdir(parents=True, exist_ok=True)

        safe_config = {
            "app_name": settings.app_name,
            "app_version": settings.app_version,
            "environment": settings.environment,
            "simulation_mode": settings.simulation_mode,
            "safe_mode": settings.safe_mode,
            "manual_approval_mode": settings.manual_approval_mode,
            "database_url": settings.database_url.split("@")[-1],  # credential gizle
            "default_min_probability": settings.default_min_probability,
            "default_position_size_usdc": settings.default_position_size_usdc,
            "daily_loss_limit_usdc": settings.daily_loss_limit_usdc,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        path = snapshot_dir / f"startup_{ts}.json"
        path.write_text(json.dumps(safe_config, indent=2, ensure_ascii=False), encoding="utf-8")
        logger.debug(f"Başlangıç config snapshot kaydedildi: {path}")
    except Exception as exc:
        logger.warning(f"Config snapshot kaydedilemedi: {exc}")
