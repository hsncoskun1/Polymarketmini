"""
Veritabanı bağlantı katmanı.
SQLAlchemy async engine + session factory.
SQLite (dev) ve PostgreSQL (prod) desteklenir.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from app.core.logger import get_logger

logger = get_logger(__name__)

# ── Base Model ────────────────────────────────────────────────────────────────

class Base(DeclarativeBase):
    """Tüm SQLAlchemy modellerinin taban sınıfı."""
    pass


# ── Engine & Session ─────────────────────────────────────────────────────────

_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def _make_async_url(url: str) -> str:
    """
    SQLAlchemy URL'ini async sürücüye çevirir.
    sqlite:/// → sqlite+aiosqlite:///
    postgresql:// → postgresql+asyncpg://
    """
    if url.startswith("sqlite:///"):
        return url.replace("sqlite:///", "sqlite+aiosqlite:///", 1)
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    if url.startswith("postgresql+psycopg2://"):
        return url.replace("postgresql+psycopg2://", "postgresql+asyncpg://", 1)
    return url


def init_db_engine(
    database_url: str,
    echo: bool = False,
    pool_size: int = 5,
    max_overflow: int = 10,
) -> None:
    """
    Uygulama başlangıcında bir kez çağrılır.
    Global engine ve session factory'yi hazırlar.
    """
    global _engine, _session_factory

    async_url = _make_async_url(database_url)
    logger.info(f"DB engine başlatılıyor: {async_url.split('@')[-1]}")  # credential gizle

    connect_args = {}
    if "sqlite" in async_url:
        # SQLite: tek bağlantı, foreign key desteği
        connect_args = {"check_same_thread": False}
        _engine = create_async_engine(
            async_url,
            echo=echo,
            connect_args=connect_args,
        )
    else:
        _engine = create_async_engine(
            async_url,
            echo=echo,
            pool_size=pool_size,
            max_overflow=max_overflow,
        )

    _session_factory = async_sessionmaker(
        _engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autocommit=False,
        autoflush=False,
    )
    logger.info("DB engine hazır")


def get_engine() -> AsyncEngine:
    if _engine is None:
        raise RuntimeError("DB engine başlatılmamış. init_db_engine() çağrılmalı.")
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    if _session_factory is None:
        raise RuntimeError("Session factory hazır değil. init_db_engine() çağrılmalı.")
    return _session_factory


@asynccontextmanager
async def get_session() -> AsyncGenerator[AsyncSession, None]:
    """
    Context manager ile DB session alır.
    Kullanım:
        async with get_session() as session:
            ...
    """
    factory = get_session_factory()
    async with factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# ── FastAPI dependency ────────────────────────────────────────────────────────

async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI Depends() ile kullanım için."""
    async with get_session() as session:
        yield session


# ── Tablo oluşturma ───────────────────────────────────────────────────────────

async def create_all_tables() -> None:
    """Tüm modellerin tablolarını oluşturur (migration yoksa)."""
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Veritabanı tabloları oluşturuldu / doğrulandı")


async def drop_all_tables() -> None:
    """Dikkat: Tüm tabloları siler — yalnızca test ortamında kullanın."""
    engine = get_engine()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    logger.warning("Tüm DB tabloları silindi")
