"""
Faz 5 entegrasyon testleri — Trading Loop ve Position Tracker.

Gerçek API çağrısı yapılmaz; tüm dış bağımlılıklar mock'lanır.
DB: in-memory SQLite.
"""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.pool import StaticPool

from app.storage.db import Base
from app.storage.models.order import Order
from app.storage.models.position import Position


# ── DB yardımcısı ──────────────────────────────────────────────────────────────

async def _make_engine():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine


def run(coro):
    return asyncio.run(coro)


# ── TradingLoop unit testleri ─────────────────────────────────────────────────

class TestTradingLoopLifecycle:
    def test_start_and_stop(self):
        """Loop başlayıp durabilmeli."""
        async def _():
            from app.trading.loop import TradingLoop

            loop = TradingLoop(interval_sec=0.1)
            # Registry ve strategy mock
            loop._registry = MagicMock()
            loop._registry.get_tradeable_states.return_value = []

            await loop.start()
            assert loop.stats.is_running is True
            await asyncio.sleep(0.15)   # bir tick geçsin
            await loop.stop()
            assert loop.stats.is_running is False

        run(_())

    def test_double_start_ignored(self):
        """İki kez start çağrısı hata üretmemeli."""
        async def _():
            from app.trading.loop import TradingLoop
            loop = TradingLoop(interval_sec=60.0)
            loop._registry = MagicMock()
            loop._registry.get_tradeable_states.return_value = []
            await loop.start()
            await loop.start()   # ikinci çağrı
            assert loop.stats.is_running is True
            await loop.stop()

        run(_())

    def test_loop_count_increments(self):
        """Her tick sonunda loop_count artmalı."""
        async def _():
            from app.trading.loop import TradingLoop
            loop = TradingLoop(interval_sec=0.05)
            loop._registry = MagicMock()
            loop._registry.get_tradeable_states.return_value = []

            # Settings mock (safe_mode=True → tick hızlı döner)
            with patch("app.trading.loop.get_settings") as mock_settings:
                s = MagicMock()
                s.safe_mode = True
                mock_settings.return_value = s

                await loop.start()
                await asyncio.sleep(0.25)
                await loop.stop()

            return loop.stats.loop_count

        count = run(_())
        assert count >= 2


class TestTradingLoopProcessMarket:
    def _make_state(self, slug="btc-updown-5m-test", up_price=0.72):
        m = MagicMock()
        m.slug      = slug
        m.up_price  = up_price
        m.down_price = 1.0 - up_price
        m.seconds_remaining = 45
        m.is_tradeable = True

        state = MagicMock()
        state.mapping      = m
        state.is_quarantined = False
        return state

    def test_skip_signal_does_not_create_order(self):
        """SKIP kararında order oluşturulmamalı."""
        from app.strategy.scoring import ScoringResult
        from app.core.enums import SignalDecision

        async def _():
            engine = await _make_engine()
            factory = async_sessionmaker(engine, expire_on_commit=False)

            from app.trading.loop import TradingLoop
            loop = TradingLoop(interval_sec=60.0)
            loop._registry = MagicMock()

            # Strategy → SKIP
            skip_result = ScoringResult(
                decision=SignalDecision.SKIP,
                confidence_score=0.1,
                reject_reason="TEST_SKIP",
                rule_results=[],
            )
            loop._strategy = MagicMock()
            loop._strategy.evaluate = AsyncMock(return_value=skip_result)

            settings = MagicMock()
            settings.safe_mode = False
            settings.simulation_mode = True
            settings.has_trade_credentials = False
            settings.default_position_size_usdc = 5.0
            settings.default_max_concurrent_positions = 3
            settings.daily_trade_cap = 50
            settings.daily_loss_limit_usdc = 20.0
            settings.default_strategy_profile = "last_minute_high_prob"

            state = self._make_state()
            async with factory() as session:
                await loop._process_market(state, session, settings)

            # Hiç order oluşturulmamalı
            from sqlalchemy import select
            async with factory() as session:
                count = await session.scalar(
                    select(__import__("sqlalchemy", fromlist=["func"]).func.count())
                    .select_from(Order)
                )
            await engine.dispose()
            return count

        count = run(_())
        assert count == 0

    def test_buy_signal_paper_creates_order(self):
        """BUY kararında paper order oluşturulmalı."""
        from app.strategy.scoring import ScoringResult
        from app.core.enums import SignalDecision
        from sqlalchemy import select, func

        async def _():
            engine = await _make_engine()
            factory = async_sessionmaker(engine, expire_on_commit=False)

            from app.trading.loop import TradingLoop
            from app.risk.engine import RiskCheckResult

            loop = TradingLoop(interval_sec=60.0)
            loop._registry = MagicMock()

            buy_result = ScoringResult(
                decision=SignalDecision.BUY,
                confidence_score=0.85,
                reject_reason=None,
                rule_results=[],
            )
            loop._strategy = MagicMock()
            loop._strategy.evaluate = AsyncMock(return_value=buy_result)
            loop._risk = MagicMock()
            loop._risk.check = AsyncMock(return_value=RiskCheckResult(approved=True))

            settings = MagicMock()
            settings.safe_mode = False
            settings.simulation_mode = True
            settings.has_trade_credentials = False
            settings.default_position_size_usdc = 5.0
            settings.default_max_concurrent_positions = 3
            settings.daily_trade_cap = 50
            settings.daily_loss_limit_usdc = 20.0
            settings.default_strategy_profile = "last_minute_high_prob"

            # token_id_for gerçek string döndürmeli
            state = self._make_state(up_price=0.72)
            state.mapping.token_id_for.side_effect = lambda s: "token_UP_test"

            async with factory() as session:
                await loop._process_market(state, session, settings)

            async with factory() as session:
                count = await session.scalar(
                    select(func.count()).select_from(Order)
                )
            await engine.dispose()
            return count

        count = run(_())
        assert count >= 1


# ── PositionTracker testleri ───────────────────────────────────────────────────

class TestPositionTracker:
    def test_start_stop(self):
        async def _():
            from app.trading.position_tracker import PositionTracker

            tracker = PositionTracker(interval_sec=0.1)
            tracker._registry = MagicMock()

            # get_engine modülünün bulunduğu yerde patch'le
            with patch("app.storage.db.get_engine") as mock_eng:
                mock_eng.side_effect = RuntimeError("no engine")
                await tracker.start()
                assert tracker.stats.is_running is True
                await asyncio.sleep(0.15)
                await tracker.stop()
                assert tracker.stats.is_running is False

        run(_())

    def test_no_open_positions_no_exit(self):
        """Açık pozisyon yoksa exit çalışmamalı."""
        async def _():
            from app.trading.position_tracker import PositionTracker

            tracker = PositionTracker(interval_sec=60.0)
            tracker._monitor = MagicMock()
            tracker._monitor.get_open_positions = AsyncMock(return_value=[])
            tracker._registry = MagicMock()

            engine = await _make_engine()
            with patch("app.storage.db.get_engine", return_value=engine), \
                 patch("app.trading.position_tracker.get_settings") as mock_set:
                mock_set.return_value = MagicMock(
                    simulation_mode=True, has_trade_credentials=False,
                    default_take_profit_pct=0.25, default_stop_pct=0.40
                )
                await tracker._tick()
            await engine.dispose()

            return tracker.stats.exits_triggered

        count = run(_())
        assert count == 0


# ── ExitEngine entegrasyon testi ──────────────────────────────────────────────

class TestExitTriggerEndToEnd:
    def test_stop_loss_closes_position_in_db(self):
        """Stop loss tetiklenince pozisyon DB'de closed olmalı."""
        async def _():
            engine = await _make_engine()
            factory = async_sessionmaker(engine, expire_on_commit=False)

            # Açık pozisyon oluştur
            async with factory() as session:
                pos = Position(
                    market_id="btc-updown-5m-test",
                    side="UP",
                    entry_price=0.80,
                    position_size=10.0,
                    status="open",
                    is_simulated=True,
                )
                session.add(pos)
                await session.commit()
                pos_id = pos.id

            # Exit engine çalıştır (stop loss: 0.80 → 0.40 = -%50)
            from app.positions.monitor import PositionMonitor
            monitor = PositionMonitor()

            async with factory() as session:
                from sqlalchemy import select
                live_pos = await session.get(Position, pos_id)
                await monitor.close_position(
                    live_pos,
                    exit_price=0.40,
                    exit_reason="stop_loss",
                    session=session,
                )

            # DB'de closed mı?
            async with factory() as session:
                final = await session.get(Position, pos_id)

            await engine.dispose()
            return final

        pos = run(_())
        assert pos.status == "closed"
        assert pos.exit_reason == "stop_loss"
        assert pos.realized_pnl < 0   # zarar


# ── Trading API endpoint testleri ────────────────────────────────────────────

class TestTradingAPIRouter:
    def test_router_has_required_endpoints(self):
        from app.api.routes.trading import router
        paths = {r.path for r in router.routes}
        # Router prefix=/trading içermiyor, sadece method path'leri
        assert "/trading/start"    in paths
        assert "/trading/stop"     in paths
        assert "/trading/status"   in paths
        assert "/trading/registry" in paths

    def test_status_returns_dict_keys(self):
        async def _():
            loop    = MagicMock(); loop.stats = MagicMock(); loop.stats.as_dict.return_value = {"is_running": False}
            tracker = MagicMock(); tracker.stats = MagicMock(); tracker.stats.as_dict.return_value = {"is_running": False}
            registry = MagicMock(); registry.dashboard_summary.return_value = {"total_monitored": 0}

            with patch("app.api.routes.trading.get_trading_loop",     return_value=loop), \
                 patch("app.api.routes.trading.get_position_tracker", return_value=tracker), \
                 patch("app.api.routes.trading.get_market_registry",  return_value=registry):

                from fastapi import FastAPI
                from app.api.routes.trading import router as trading_router
                app = FastAPI()
                app.include_router(trading_router)

                from httpx import AsyncClient, ASGITransport
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                    resp = await ac.get("/trading/status")

            return resp.json()

        data = run(_())
        assert "loop"     in data
        assert "tracker"  in data
        assert "registry" in data
