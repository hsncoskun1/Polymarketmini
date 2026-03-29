"""
Genel yardımcı fonksiyonlar.
"""
from __future__ import annotations

import hashlib
import time
import uuid
from datetime import datetime, timezone
from typing import Any


# ── Zaman ─────────────────────────────────────────────────────────────────────

def utcnow() -> datetime:
    """Timezone-aware UTC datetime döner."""
    return datetime.now(timezone.utc)


def utcnow_iso() -> str:
    """UTC datetime'ı ISO-8601 string olarak döner."""
    return utcnow().isoformat()


def seconds_until(target: datetime) -> float:
    """Hedef zamana kaç saniye kaldığını döner. Geçmişse negatif."""
    return (target - utcnow()).total_seconds()


def event_is_expired(end_time: datetime, buffer_sec: float = 0.0) -> bool:
    """Event bitmişse (opsiyonel buffer ile) True döner."""
    return seconds_until(end_time) <= buffer_sec


def is_within_entry_window(end_time: datetime, window_sec: float) -> bool:
    """
    Şu an event bitimine `window_sec` saniye veya daha az kalmışsa True.
    Son dakika stratejisi gibi zaman kısıtlı girişler için kullanılır.
    """
    remaining = seconds_until(end_time)
    return 0 < remaining <= window_sec


# ── ID üretimi ────────────────────────────────────────────────────────────────

def new_uuid() -> str:
    """Yeni UUID4 string döner."""
    return str(uuid.uuid4())


def generate_client_order_id(market_id: str, side: str, ts: float | None = None) -> str:
    """
    Polymarket'e gönderilecek client order ID üretir.
    market_id + side + timestamp kombinasyonundan türetilir.
    """
    ts = ts or time.time()
    raw = f"{market_id}:{side}:{ts}"
    return hashlib.sha256(raw.encode()).hexdigest()[:24]


def generate_signal_key(
    market_id: str,
    outcome: str,
    strategy_profile: str,
    window_start_ts: float,
) -> str:
    """
    Duplicate guard için unique sinyal anahtarı üretir.
    Aynı pencerede aynı market/yön/strateji kombinasyonu için aynı key üretilir.
    """
    raw = f"{market_id}:{outcome}:{strategy_profile}:{window_start_ts}"
    return hashlib.md5(raw.encode()).hexdigest()


# ── Sayısal / Fiyat yardımcıları ──────────────────────────────────────────────

def clamp(value: float, min_val: float, max_val: float) -> float:
    """Değeri [min_val, max_val] aralığına sıkıştırır."""
    return max(min_val, min(max_val, value))


def round_price(price: float, tick: float = 0.001) -> float:
    """
    Polymarket tick boyutuna göre fiyatı yuvarlar.
    Varsayılan tick: 0.001 (1/1000)
    """
    if tick <= 0:
        return price
    return round(round(price / tick) * tick, 10)


def pct_change(old_val: float, new_val: float) -> float:
    """Yüzde değişim hesaplar. old_val 0 ise 0.0 döner."""
    if old_val == 0:
        return 0.0
    return (new_val - old_val) / abs(old_val)


def usdc_to_display(usdc: float) -> str:
    """USDC miktarını $ formatında gösterir."""
    return f"${usdc:,.4f}"


# ── Sözlük / Veri yardımcıları ────────────────────────────────────────────────

def safe_get(d: dict, *keys: str, default: Any = None) -> Any:
    """İç içe dict'ten güvenli şekilde değer alır."""
    current = d
    for key in keys:
        if not isinstance(current, dict):
            return default
        current = current.get(key, default)
    return current


def flatten_dict(d: dict, parent_key: str = "", sep: str = ".") -> dict:
    """İç içe dict'i düz bir dict'e açar."""
    items: list = []
    for k, v in d.items():
        new_key = f"{parent_key}{sep}{k}" if parent_key else k
        if isinstance(v, dict):
            items.extend(flatten_dict(v, new_key, sep).items())
        else:
            items.append((new_key, v))
    return dict(items)


# ── Güvenlik yardımcıları ─────────────────────────────────────────────────────

def mask_secret(secret: str, visible_chars: int = 4) -> str:
    """Secret değerini maskeler — log'da güvenli gösterim için."""
    if not secret or len(secret) <= visible_chars:
        return "***"
    return secret[:visible_chars] + "*" * (len(secret) - visible_chars)


def is_valid_ethereum_address(address: str) -> bool:
    """Basit Ethereum adresi doğrulama (0x + 40 hex karakter)."""
    if not address.startswith("0x"):
        return False
    hex_part = address[2:]
    if len(hex_part) != 40:
        return False
    try:
        int(hex_part, 16)
        return True
    except ValueError:
        return False
