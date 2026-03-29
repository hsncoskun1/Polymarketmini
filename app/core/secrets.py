"""
Secret yönetimi — private key ve API credential'ları güvenli şekilde saklar.
UI katmanı bu modüle erişemez; yalnızca trading/auth katmanı kullanır.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache

from app.core.exceptions import InvalidCredentialsError, MissingSecretError
from app.core.logger import get_logger
from app.core.utils import is_valid_ethereum_address, mask_secret

logger = get_logger(__name__)


@dataclass(frozen=True)
class PolymarketCredentials:
    """Polymarket CLOB kimlik bilgileri — immutable."""
    private_key: str
    api_key: str
    api_secret: str
    api_passphrase: str
    funder_address: str
    chain_id: int = 137

    def validate(self) -> None:
        """Credential değerlerinin formatını doğrular."""
        if not self.private_key.startswith("0x") or len(self.private_key) != 66:
            raise InvalidCredentialsError(
                "private_key geçersiz format (0x + 64 hex karakter bekleniyor)"
            )
        if not self.funder_address or not is_valid_ethereum_address(self.funder_address):
            raise InvalidCredentialsError(
                f"funder_address geçersiz: {self.funder_address!r}"
            )
        if not self.api_key:
            raise InvalidCredentialsError("api_key boş olamaz")
        if not self.api_secret:
            raise InvalidCredentialsError("api_secret boş olamaz")
        if not self.api_passphrase:
            raise InvalidCredentialsError("api_passphrase boş olamaz")

    def masked_repr(self) -> dict:
        """Log dostu maskeli temsil döner."""
        return {
            "private_key": mask_secret(self.private_key, 6),
            "api_key":     mask_secret(self.api_key, 6),
            "api_secret":  mask_secret(self.api_secret, 4),
            "funder":      self.funder_address[:10] + "...",
            "chain_id":    self.chain_id,
        }


def load_credentials_from_env() -> PolymarketCredentials | None:
    """
    .env / ortam değişkenlerinden credential'ları yükler.
    Eksik veya geçersizse None döner (simulation mode için uygundur).
    """
    private_key     = os.getenv("POLYMARKET_PRIVATE_KEY", "")
    api_key         = os.getenv("POLYMARKET_API_KEY", "")
    api_secret      = os.getenv("POLYMARKET_API_SECRET", "")
    api_passphrase  = os.getenv("POLYMARKET_API_PASSPHRASE", "")
    funder_address  = os.getenv("POLYMARKET_FUNDER_ADDRESS", "")
    chain_id        = int(os.getenv("POLYMARKET_CHAIN_ID", "137"))

    if not all([private_key, api_key, api_secret, api_passphrase, funder_address]):
        logger.warning(
            "Polymarket credential'ları eksik — simulation mode aktif olmalı",
            extra={"category": "auth"},
        )
        return None

    creds = PolymarketCredentials(
        private_key=private_key,
        api_key=api_key,
        api_secret=api_secret,
        api_passphrase=api_passphrase,
        funder_address=funder_address,
        chain_id=chain_id,
    )
    try:
        creds.validate()
        logger.info(
            "Polymarket credential'ları yüklendi",
            extra={"category": "auth", "context": creds.masked_repr()},
        )
    except InvalidCredentialsError as exc:
        logger.error(f"Credential doğrulama hatası: {exc}", extra={"category": "auth"})
        raise

    return creds


@lru_cache(maxsize=1)
def get_credentials() -> PolymarketCredentials | None:
    """Singleton credential nesnesi döner."""
    return load_credentials_from_env()
