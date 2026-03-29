"""
Yapılandırılmış (structured) log sistemi.
Her modül bu dosyadan logger alır.
Hem console hem dönen dosya logları desteklenir.
"""
from __future__ import annotations

import json
import logging
import logging.handlers
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


# ── JSON Formatter ────────────────────────────────────────────────────────────

class JSONFormatter(logging.Formatter):
    """Log kayıtlarını JSON formatında üretir."""

    def format(self, record: logging.LogRecord) -> str:
        log_obj: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }

        # Ekstra alanlar (category, context vs.)
        for key in ("category", "event_name", "context", "market_id",
                    "order_id", "position_id", "signal_id"):
            if hasattr(record, key):
                log_obj[key] = getattr(record, key)

        if record.exc_info:
            log_obj["exception"] = self.formatException(record.exc_info)

        return json.dumps(log_obj, ensure_ascii=False)


class PlainFormatter(logging.Formatter):
    """Geliştirme ortamı için okunabilir düz metin formatı."""

    FMT = "%(asctime)s | %(levelname)-8s | %(name)-30s | %(message)s"
    DATEFMT = "%Y-%m-%d %H:%M:%S"

    def __init__(self):
        super().__init__(fmt=self.FMT, datefmt=self.DATEFMT)


# ── Logger kurulumu ───────────────────────────────────────────────────────────

_initialized = False


def setup_logging(
    log_level: str = "INFO",
    log_dir: str = "logs",
    structured: bool = True,
    console: bool = True,
) -> None:
    """
    Uygulama başlangıcında bir kez çağrılır.
    Tüm handler'ları root logger'a bağlar.
    """
    global _initialized
    if _initialized:
        return
    _initialized = True

    numeric_level = getattr(logging, log_level.upper(), logging.INFO)
    root = logging.getLogger()
    root.setLevel(numeric_level)

    formatter: logging.Formatter = (
        JSONFormatter() if structured else PlainFormatter()
    )

    # Console handler
    if console:
        ch = logging.StreamHandler(sys.stdout)
        ch.setLevel(numeric_level)
        ch.setFormatter(formatter)
        root.addHandler(ch)

    # Dosya handler'ları — her kategori kendi alt klasörüne
    log_dirs = {
        "app":      os.path.join(log_dir, "app", "app.log"),
        "trade":    os.path.join(log_dir, "trade", "trade.log"),
        "strategy": os.path.join(log_dir, "strategy", "strategy.log"),
        "system":   os.path.join(log_dir, "system", "system.log"),
        "audit":    os.path.join(log_dir, "audit", "audit.log"),
    }

    for _cat, path in log_dirs.items():
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        fh = logging.handlers.RotatingFileHandler(
            path,
            maxBytes=50 * 1024 * 1024,  # 50 MB
            backupCount=10,
            encoding="utf-8",
        )
        fh.setLevel(numeric_level)
        fh.setFormatter(formatter)
        root.addHandler(fh)

    # Çok gürültülü kütüphaneleri sustur
    for noisy in ("httpx", "httpcore", "websockets", "asyncio",
                  "sqlalchemy.engine", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    """Modüllerin kullanacağı logger'ı döner."""
    return logging.getLogger(name)


# ── Audit logger yardımcısı ───────────────────────────────────────────────────

def audit_log(
    stage: str,
    action: str,
    result: str,
    related_type: str | None = None,
    related_id: str | None = None,
    detail: dict | None = None,
) -> None:
    """
    Karar akışını izlemek için audit log yazar.
    Her trade adımı bu fonksiyonla kayıt altına alınır.
    """
    logger = logging.getLogger("audit")
    extra: dict[str, Any] = {
        "category": "audit",
        "event_name": stage,
        "context": {
            "action": action,
            "result": result,
            "related_type": related_type,
            "related_id": related_id,
            **(detail or {}),
        },
    }
    logger.info(
        f"[AUDIT] stage={stage} action={action} result={result}",
        extra=extra,
    )
