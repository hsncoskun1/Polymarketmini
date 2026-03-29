"""
Faz 4 entegrasyon testleri — Risk Engine, Order Composer, Executor (paper),
Position Monitor, Exit Engine.

Tüm async testler asyncio.run() ile çalıştırılır;
pytest-asyncio gerektirmez.
"""
from __future__ import annotations

import asyncio
import pytest
from datetime import datetime, timezone
from unittest.mock import MagicMock

from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.pool import StaticPool

from app.storage.db import Base
from app.storage.models.order import Order, OrderFill
from app.storage.models.position import Position, PositionSnapshot


# ── Yardımcı: in-memory session üret ─────────────────────────────────────────

async def _make_session() -> tuple:
    """(engine, session) döner — test bitince engine.dispose() çağır."""
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    return engine, factory


def run(coro):
    """asyncio.run() kısayolu."""
    return asyncio.run(coro)


# ── Risk Engine testleri ───────────────────────────────────────────────────────

class TestRiskEngine:
    def test_paused_system_blocked(self):
        from app.risk.engine import RiskEngine

        async def _():
            engine, factory = await _make_session()
            async with factory() as s:
                result = await RiskEngine().check(
                    s, "btc-updown-5m-test", 5.0, is_paused=True
                )
            await engine.dispose()
            return result

        result = run(_())
        assert result.approved is False
        assert result.reject_reason is not None

    def test_blacklisted_market_blocked(self):
        from app.risk.engine import RiskEngine

        async def _():
            engine, factory = await _make_session()
            async with factory() as s:
                result = await RiskEngine().check(
                    s, "btc-updown-5m-test", 5.0, market_blacklisted=True
                )
            await engine.dispose()
            return result

        result = run(_())
        assert result.approved is False

    def test_invalid_position_size_blocked(self):
        from app.risk.engine import RiskEngine

        async def _():
            engine, factory = await _make_session()
            async with factory() as s:
                result = await RiskEngine().check(
                    s, "btc-updown-5m-test", position_size_usd=0.0
                )
            await engine.dispose()
            return result

        result = run(_())
        assert result.approved is False

    def test_clean_state_approved(self):
        from app.risk.engine import RiskEngine

        async def _():
            engine, factory = await _make_session()
            async with factory() as s:
                result = await RiskEngine().check(
                    s, "btc-updown-5m-test",
                    position_size_usd=5.0,
                    max_open_positions=3,
                    max_daily_trades=50,
                    daily_loss_limit=20.0,
                )
            await engine.dispose()
            return result

        result = run(_())
        assert result.approved is True

    def test_max_open_positions_blocked(self):
        from app.risk.engine import RiskEngine

        async def _():
            engine, factory = await _make_session()
            async with factory() as s:
                for _ in range(2):
                    s.add(Position(market_id="x", status="open", is_simulated=True))
                await s.commit()
                result = await RiskEngine().check(
                    s, "btc-updown-5m-test",
                    position_size_usd=5.0,
                    max_open_positions=2,
                )
            await engine.dispose()
            return result

        result = run(_())
        assert result.approved is False

    def test_daily_loss_limit_blocked(self):
        from app.risk.engine import RiskEngine

        async def _():
            engine, factory = await _make_session()
            async with factory() as s:
                s.add(Position(
                    market_id="x", status="closed",
                    realized_pnl=-25.0,
                    exit_time=datetime.now(timezone.utc),
                    is_simulated=True,
                ))
                await s.commit()
                result = await RiskEngine().check(
                    s, "btc-updown-5m-test",
                    position_size_usd=5.0,
                    daily_loss_limit=20.0,
                )
            await engine.dispose()
            return result

        result = run(_())
        assert result.approved is False


# ── Order Composer testleri ───────────────────────────────────────────────────

class TestOrderComposer:
    def _make_state(self, slug="btc-updown-5m-test", up_price=0.72, down_price=0.28):
        mapping = MagicMock()
        mapping.slug       = slug
        mapping.up_price   = up_price
        mapping.down_price = down_price
        mapping.token_id_for.side_effect = lambda s: "token_UP" if s == "UP" else "token_DOWN"
        state = MagicMock()
        state.mapping = mapping
        return state

    def test_compose_up_order(self):
        from app.orders.composer import OrderComposer
        req = OrderComposer().compose(
            self._make_state(up_price=0.72), "UP",
            size_usdc=10.0, profile_name="test", is_simulated=True
        )
        assert req is not None
        assert req.side == "UP"
        assert req.token_id == "token_UP"
        assert req.size_usdc == 10.0
        assert req.price >= 0.72        # slippage eklendi
        assert req.size_shares > 0
        assert req.is_simulated is True

    def test_compose_invalid_price_returns_none(self):
        from app.orders.composer import OrderComposer
        req = OrderComposer().compose(
            self._make_state(up_price=0.0), "UP",
            size_usdc=10.0, profile_name="test"
        )
        assert req is None

    def test_slippage_bps_applied(self):
        from app.orders.composer import OrderComposer
        req = OrderComposer().compose(
            self._make_state(up_price=0.70), "UP",
            size_usdc=10.0, profile_name="test", slippage_bps=100
        )
        assert req is not None
        assert req.price >= 0.70
        assert req.slippage_bps == 100


# ── Order Executor (paper) testleri ──────────────────────────────────────────

class TestOrderExecutorPaper:
    def test_paper_execute_creates_order_and_fill(self):
        from app.orders.composer import OrderRequest
        from app.orders.executor import OrderExecutor
        from sqlalchemy import select

        async def _():
            engine, factory = await _make_session()
            async with factory() as s:
                req = OrderRequest(
                    client_order_id="test-oid-001",
                    market_id="btc-updown-5m-test",
                    token_id="tok_up",
                    side="UP",
                    price=0.72,
                    size_usdc=5.0,
                    size_shares=6.9444,
                    slippage_bps=50,
                    profile_name="test_profile",
                    is_simulated=True,
                )
                order = await OrderExecutor().execute(req, s)
                fills_result = await s.execute(
                    select(OrderFill).where(OrderFill.order_id == order.id)
                )
                fills = fills_result.scalars().all()
            await engine.dispose()
            return order, fills

        order, fills = run(_())
        assert order.status == "filled"
        assert order.is_simulated is True
        assert order.filled_size == 5.0
        assert len(fills) == 1
        assert fills[0].fill_price == 0.72


# ── Position Monitor testleri ─────────────────────────────────────────────────

class TestPositionMonitor:
    def test_open_from_filled_order(self):
        from app.positions.monitor import PositionMonitor

        async def _():
            engine, factory = await _make_session()
            async with factory() as s:
                order = Order(
                    market_id="btc-updown-5m-test",
                    client_order_id="test-pm-001",
                    side="UP",
                    price=0.72,
                    size=10.0,
                    filled_size=10.0,
                    status="filled",
                    filled_time=datetime.now(timezone.utc),
                    is_simulated=True,
                )
                s.add(order)
                await s.flush()
                pos = await PositionMonitor().open_from_order(order, s)
            await engine.dispose()
            return pos

        pos = run(_())
        assert pos is not None
        assert pos.status == "open"
        assert pos.side == "UP"
        assert pos.entry_price == 0.72

    def test_take_snapshot_updates_unrealized(self):
        from app.positions.monitor import PositionMonitor

        async def _():
            engine, factory = await _make_session()
            async with factory() as s:
                pos = Position(
                    market_id="btc-updown-5m-test",
                    side="UP",
                    entry_price=0.70,
                    position_size=10.0,
                    status="open",
                    is_simulated=True,
                )
                s.add(pos)
                await s.flush()
                snap = await PositionMonitor().take_snapshot(
                    pos, current_price=0.80, seconds_to_end=120.0, session=s
                )
            await engine.dispose()
            return snap

        snap = run(_())
        # (10 * 0.80) - (10 * 0.70) = 1.0
        assert abs(snap.unrealized_pnl - 1.0) < 0.01

    def test_close_position_realized_pnl(self):
        from app.positions.monitor import PositionMonitor

        async def _():
            engine, factory = await _make_session()
            async with factory() as s:
                pos = Position(
                    market_id="btc-updown-5m-test",
                    side="UP",
                    entry_price=0.60,
                    position_size=10.0,
                    status="open",
                    is_simulated=True,
                )
                s.add(pos)
                await s.flush()
                closed = await PositionMonitor().close_position(
                    pos, exit_price=0.75, exit_reason="take_profit", session=s
                )
            await engine.dispose()
            return closed

        closed = run(_())
        assert closed.status == "closed"
        assert closed.exit_reason == "take_profit"
        # (10 * 0.75) - (10 * 0.60) = 1.5
        assert abs(closed.realized_pnl - 1.5) < 0.01


# ── Exit Engine testleri ──────────────────────────────────────────────────────

class TestExitEngine:
    def _pos(self, entry_price: float, market_id: str = "m") -> Position:
        p = Position()
        p.entry_price   = entry_price
        p.position_size = 10.0
        p.status        = "open"
        p.market_id     = market_id
        return p

    def test_take_profit_triggered(self):
        from app.positions.exit_engine import ExitEngine
        pos = self._pos(0.60)
        sig = ExitEngine().evaluate(pos, current_price=0.78, seconds_to_end=60.0, take_profit_pct=0.25)
        assert sig.should_exit is True
        assert sig.exit_reason == "take_profit"

    def test_stop_loss_triggered(self):
        from app.positions.exit_engine import ExitEngine
        pos = self._pos(0.70)
        sig = ExitEngine().evaluate(pos, current_price=0.40, seconds_to_end=60.0, stop_loss_pct=0.40)
        assert sig.should_exit is True
        assert sig.exit_reason == "stop_loss"

    def test_time_cutoff_triggered(self):
        from app.positions.exit_engine import ExitEngine
        pos = self._pos(0.65)
        sig = ExitEngine().evaluate(pos, current_price=0.66, seconds_to_end=25.0, cutoff_sec=30.0)
        assert sig.should_exit is True
        assert sig.exit_reason == "time_cutoff"

    def test_event_expired_triggered(self):
        from app.positions.exit_engine import ExitEngine
        pos = self._pos(0.65)
        sig = ExitEngine().evaluate(pos, current_price=1.0, seconds_to_end=-1.0)
        assert sig.should_exit is True
        assert sig.exit_reason == "event_expired"

    def test_no_exit_in_middle(self):
        from app.positions.exit_engine import ExitEngine
        pos = self._pos(0.70)
        sig = ExitEngine().evaluate(
            pos, current_price=0.73, seconds_to_end=120.0,
            take_profit_pct=0.25, stop_loss_pct=0.40
        )
        assert sig.should_exit is False

    def test_batch_evaluate(self):
        from app.positions.exit_engine import ExitEngine
        pos_tp = self._pos(0.60, "mkt-a")
        pos_ok = self._pos(0.70, "mkt-b")
        results = ExitEngine().evaluate_batch(
            positions=[pos_tp, pos_ok],
            price_map={"mkt-a": 0.80, "mkt-b": 0.72},
            time_map={"mkt-a": 90.0, "mkt-b": 90.0},
            take_profit_pct=0.25,
        )
        assert len(results) == 1
        assert results[0][0].market_id == "mkt-a"
