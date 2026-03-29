"""
Faz 6 entegrasyon testleri — Dashboard API ve Intervention sistemi.

DB: in-memory SQLite.
Registry / loop: mock.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.pool import StaticPool

from app.storage.db import Base
from app.storage.models.position import Position
from app.storage.models.intervention import Intervention


# ── Yardımcılar ───────────────────────────────────────────────────────────────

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


# ── Intervention Service testleri ─────────────────────────────────────────────

class TestInterventionService:

    def test_blacklist_market_sets_registry(self):
        async def _():
            engine  = await _make_engine()
            factory = async_sessionmaker(engine, expire_on_commit=False)

            registry = MagicMock()

            with patch("app.services.intervention_service.get_market_registry",
                       return_value=registry):
                from app.services.intervention_service import InterventionService
                svc = InterventionService()

                async with factory() as session:
                    iv = await svc.blacklist_market("btc-updown-5m-test", "test", session)

            await engine.dispose()
            registry.blacklist.assert_called_once_with("btc-updown-5m-test")
            return iv

        iv = run(_())
        assert iv.intervention_type == "blacklist_market"
        assert iv.status == "resolved"

    def test_whitelist_market_calls_registry(self):
        async def _():
            engine  = await _make_engine()
            factory = async_sessionmaker(engine, expire_on_commit=False)
            registry = MagicMock()

            with patch("app.services.intervention_service.get_market_registry",
                       return_value=registry):
                from app.services.intervention_service import InterventionService
                svc = InterventionService()
                async with factory() as session:
                    iv = await svc.whitelist_market("btc-updown-5m-test", "test", session)

            await engine.dispose()
            registry.whitelist.assert_called_once_with("btc-updown-5m-test")
            return iv

        iv = run(_())
        assert iv.intervention_type == "whitelist_market"

    def test_pause_sets_safe_mode_flag(self):
        async def _():
            engine  = await _make_engine()
            factory = async_sessionmaker(engine, expire_on_commit=False)

            import app.services.intervention_service as svc_mod
            svc_mod._system_flags["safe_mode"] = False   # başlangıç

            with patch("app.services.intervention_service.get_market_registry",
                       return_value=MagicMock()):
                from app.services.intervention_service import InterventionService
                svc = InterventionService()
                async with factory() as session:
                    await svc.pause_system("test pause", session)

            flag = svc_mod._system_flags["safe_mode"]
            svc_mod._system_flags["safe_mode"] = False   # temizle
            await engine.dispose()
            return flag

        assert run(_()) is True

    def test_resume_clears_flags(self):
        async def _():
            engine  = await _make_engine()
            factory = async_sessionmaker(engine, expire_on_commit=False)

            import app.services.intervention_service as svc_mod
            svc_mod._system_flags["safe_mode"]      = True
            svc_mod._system_flags["exit_only_mode"] = True

            with patch("app.services.intervention_service.get_market_registry",
                       return_value=MagicMock()):
                from app.services.intervention_service import InterventionService
                svc = InterventionService()
                async with factory() as session:
                    await svc.resume_system("test resume", session)

            flags = dict(svc_mod._system_flags)
            svc_mod._system_flags["safe_mode"]      = False
            svc_mod._system_flags["exit_only_mode"] = False
            await engine.dispose()
            return flags

        flags = run(_())
        assert flags["safe_mode"]      is False
        assert flags["exit_only_mode"] is False

    def test_emergency_stop_closes_simulated_positions(self):
        async def _():
            engine  = await _make_engine()
            factory = async_sessionmaker(engine, expire_on_commit=False)

            # 2 simüle + 1 live pozisyon
            async with factory() as session:
                for i in range(2):
                    session.add(Position(
                        market_id="m", side="UP", entry_price=0.70,
                        position_size=10.0, status="open", is_simulated=True,
                    ))
                session.add(Position(
                    market_id="m2", side="DOWN", entry_price=0.60,
                    position_size=5.0, status="open", is_simulated=False,
                ))
                await session.commit()

            with patch("app.services.intervention_service.get_market_registry",
                       return_value=MagicMock()):
                from app.services.intervention_service import InterventionService
                svc = InterventionService()
                async with factory() as session:
                    result = await svc.emergency_stop("test emergency", session)

            # Pozisyonları kontrol et
            from sqlalchemy import select
            async with factory() as session:
                all_pos = (await session.execute(select(Position))).scalars().all()

            await engine.dispose()
            return result, all_pos

        result, positions = run(_())
        assert len(result["closed_positions"]) == 2    # simüle olanlar kapandı
        assert len(result["skipped_positions"]) == 1   # live olan atlandı
        closed = [p for p in positions if p.status == "closed"]
        assert len(closed) == 2
        for p in closed:
            assert p.exit_reason == "emergency_stop"
            assert p.realized_pnl < 0                 # tam kayıp

    def test_get_history_returns_recent(self):
        async def _():
            engine  = await _make_engine()
            factory = async_sessionmaker(engine, expire_on_commit=False)

            async with factory() as session:
                for i in range(3):
                    session.add(Intervention(
                        intervention_type="pause_all",
                        status="resolved",
                        priority="high",
                    ))
                await session.commit()

            from app.services.intervention_service import InterventionService
            svc = InterventionService()
            async with factory() as session:
                history = await svc.get_history(session, limit=10)

            await engine.dispose()
            return len(history)

        assert run(_()) == 3


# ── Dashboard endpoint testleri ───────────────────────────────────────────────

class TestDashboardEndpoint:

    def _mock_deps(self):
        """Ortak mock'lar."""
        loop    = MagicMock(); loop.stats = MagicMock()
        loop.stats.as_dict.return_value    = {"is_running": False, "loop_count": 0}
        tracker = MagicMock(); tracker.stats = MagicMock()
        tracker.stats.as_dict.return_value  = {"is_running": False, "tick_count": 0}
        registry = MagicMock()
        registry.dashboard_summary.return_value = {
            "total_monitored": 0, "tradeable_count": 0,
        }
        return loop, tracker, registry

    def test_dashboard_returns_all_sections(self):
        async def _():
            engine  = await _make_engine()
            factory = async_sessionmaker(engine, expire_on_commit=False)
            loop, tracker, registry = self._mock_deps()

            with patch("app.api.routes.dashboard.get_trading_loop",     return_value=loop), \
                 patch("app.api.routes.dashboard.get_position_tracker", return_value=tracker), \
                 patch("app.api.routes.dashboard.get_market_registry",  return_value=registry), \
                 patch("app.api.routes.dashboard.get_settings") as mock_s:

                mock_s.return_value = MagicMock(
                    simulation_mode=True, safe_mode=False,
                    has_trade_credentials=False, environment="testing",
                    app_version="0.6.0",
                )

                from fastapi import FastAPI
                from app.api.routes.dashboard import router as dash_router
                from app.storage.db import db_session as _orig_dep

                app = FastAPI()

                # db_session override
                async def override_session():
                    async with factory() as s:
                        yield s

                app.dependency_overrides[_orig_dep] = override_session
                app.include_router(dash_router)

                from httpx import AsyncClient, ASGITransport
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                    resp = await ac.get("/dashboard/")

            await engine.dispose()
            return resp.json()

        data = run(_())
        assert "system"               in data
        assert "loop"                 in data
        assert "tracker"              in data
        assert "registry"             in data
        assert "positions"            in data
        assert "orders"               in data
        assert "recent_signals"       in data
        assert "recent_orders"        in data
        assert "recent_interventions" in data

    def test_dashboard_positions_summary_correct(self):
        async def _():
            engine  = await _make_engine()
            factory = async_sessionmaker(engine, expire_on_commit=False)

            # 2 kazanan + 1 kaybeden pozisyon
            async with factory() as session:
                session.add(Position(
                    market_id="m1", status="closed",
                    realized_pnl=2.0, exit_time=datetime.now(timezone.utc),
                    is_simulated=True,
                ))
                session.add(Position(
                    market_id="m2", status="closed",
                    realized_pnl=1.5, exit_time=datetime.now(timezone.utc),
                    is_simulated=True,
                ))
                session.add(Position(
                    market_id="m3", status="closed",
                    realized_pnl=-1.0, exit_time=datetime.now(timezone.utc),
                    is_simulated=True,
                ))
                session.add(Position(
                    market_id="m4", status="open",
                    unrealized_pnl=0.5, is_simulated=True,
                ))
                await session.commit()

            loop, tracker, registry = self._mock_deps()

            with patch("app.api.routes.dashboard.get_trading_loop",     return_value=loop), \
                 patch("app.api.routes.dashboard.get_position_tracker", return_value=tracker), \
                 patch("app.api.routes.dashboard.get_market_registry",  return_value=registry), \
                 patch("app.api.routes.dashboard.get_settings") as mock_s:

                mock_s.return_value = MagicMock(
                    simulation_mode=True, safe_mode=False,
                    has_trade_credentials=False, environment="testing",
                    app_version="0.6.0",
                )

                from fastapi import FastAPI
                from app.api.routes.dashboard import router as dash_router
                from app.storage.db import db_session as _orig_dep

                app = FastAPI()

                async def override_session():
                    async with factory() as s:
                        yield s

                app.dependency_overrides[_orig_dep] = override_session
                app.include_router(dash_router)

                from httpx import AsyncClient, ASGITransport
                async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                    resp = await ac.get("/dashboard/")

            await engine.dispose()
            return resp.json()["positions"]

        pos = run(_())
        assert pos["open_count"]           == 1
        assert pos["wins"]                 == 2
        assert pos["losses"]               == 1
        assert abs(pos["total_realized_pnl"] - 2.5) < 0.01
        assert abs(pos["total_unrealized_pnl"] - 0.5) < 0.01
        assert abs(pos["win_rate"] - 0.667) < 0.01


# ── Intervention API endpoint testleri ───────────────────────────────────────

class TestInterventionAPIRoutes:

    def test_router_endpoints_exist(self):
        from app.api.routes.interventions import router
        paths = {r.path for r in router.routes}
        assert "/interventions/"                    in paths
        assert "/interventions/flags"               in paths
        assert "/interventions/pause"               in paths
        assert "/interventions/resume"              in paths
        assert "/interventions/exit-only"           in paths
        assert "/interventions/emergency-stop"      in paths
        assert "/interventions/blacklist/{slug}"    in paths
        assert "/interventions/whitelist/{slug}"    in paths

    def test_flags_endpoint_returns_dict(self):
        async def _():
            import app.services.intervention_service as svc_mod
            svc_mod._system_flags["safe_mode"]      = False
            svc_mod._system_flags["exit_only_mode"] = False

            from fastapi import FastAPI
            from app.api.routes.interventions import router as iv_router
            app = FastAPI()
            app.include_router(iv_router)

            from httpx import AsyncClient, ASGITransport
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                resp = await ac.get("/interventions/flags")

            return resp.json()

        flags = run(_())
        assert "safe_mode"      in flags
        assert "exit_only_mode" in flags
        assert flags["safe_mode"] is False
