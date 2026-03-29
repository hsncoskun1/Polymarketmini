"""
PolymarketBot — FastAPI giriş noktası.
Tüm route'lar, middleware'ler ve lifespan event'leri burada tanımlanır.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncGenerator

import os

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.core.config import get_settings
from app.core.exceptions import PolymarketBotError
from app.core.logger import get_logger
from app.services.startup import shutdown, startup

logger = get_logger(__name__)
settings = get_settings()


# ── Lifespan ──────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Uygulama başlangıç ve kapatma yönetimi."""
    await startup()
    yield
    await shutdown()


# ── FastAPI uygulaması ────────────────────────────────────────────────────────

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "Polymarket üzerinde otomatik karar verip kontrollü işlem açabilen, "
        "canlı piyasa verisini takip eden, kurallı strateji yürüten ve "
        "risk yönetimi uygulayan trade automation sistemi."
    ),
    docs_url="/docs" if settings.is_development else None,
    redoc_url="/redoc" if settings.is_development else None,
    lifespan=lifespan,
)


# ── CORS ──────────────────────────────────────────────────────────────────────

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ── Global exception handler ──────────────────────────────────────────────────

@app.exception_handler(PolymarketBotError)
async def bot_error_handler(request: Request, exc: PolymarketBotError) -> JSONResponse:
    logger.error(
        f"Bot hatası: {exc.message}",
        extra={"category": "system", "context": exc.detail},
    )
    return JSONResponse(
        status_code=500,
        content={
            "error": exc.code,
            "message": exc.message,
            "detail": exc.detail,
        },
    )


@app.exception_handler(Exception)
async def generic_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.exception(f"Beklenmeyen hata: {exc}")
    return JSONResponse(
        status_code=500,
        content={"error": "INTERNAL_ERROR", "message": "Beklenmeyen bir hata oluştu."},
    )


# ── Route'ları kaydet ─────────────────────────────────────────────────────────

from app.api.routes import (  # noqa: E402
    health, markets, signals, orders, positions,
    trading, interventions, dashboard, logs,
)

app.include_router(health.router,         prefix="/api/v1")
app.include_router(markets.router,        prefix="/api/v1")
app.include_router(signals.router,        prefix="/api/v1")
app.include_router(orders.router,         prefix="/api/v1")
app.include_router(positions.router,      prefix="/api/v1")
app.include_router(trading.router,        prefix="/api/v1")
app.include_router(interventions.router,  prefix="/api/v1")
app.include_router(dashboard.router,      prefix="/api/v1")
app.include_router(logs.router,           prefix="/api/v1")


# ── Static files (Web UI) ─────────────────────────────────────────────────────

_WEB_DIR = os.path.join(os.path.dirname(__file__), "..", "web")
if os.path.isdir(_WEB_DIR):
    app.mount("/static", StaticFiles(directory=_WEB_DIR), name="static")


# ── Root ──────────────────────────────────────────────────────────────────────

@app.get("/", include_in_schema=False)
async def root():
    if os.path.isdir(_WEB_DIR):
        return RedirectResponse(url="/static/index.html")
    return {
        "app": settings.app_name,
        "version": settings.app_version,
        "docs": "/docs",
        "health": "/api/v1/health",
    }
