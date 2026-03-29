"""
Faz 7 entegrasyon testleri — Log Service, Health Service, Log API.

DB: in-memory SQLite.
Dış API çağrıları: mock.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.pool import StaticPool

from app.storage.db import Base
from app.storage.models.log_event import SystemLog, TradeAuditLog
from app.storage.models.intervention import HealthMetric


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


# ── LogService testleri ────────────────────────────────────────────────────────

class TestLogService:

    def test_write_system_log(self):
        async def _():
            engine  = await _make_engine()
            factory = async_sessionmaker(engine, expire_on_commit=False)

            from app.services.log_service import LogService
            svc = LogService()

            async with factory() as session:
                log = await svc.write(
                    session, level="INFO", message="Test log",
                    category="trading", event_name="test_event",
                    context={"key": "value"},
                )
                await session.commit()
                log_id = log.id

            from sqlalchemy import select
            async with factory() as session:
                fetched = await session.get(SystemLog, log_id)

            await engine.dispose()
            return fetched

        log = run(_())
        assert log.level    == "INFO"
        assert log.message  == "Test log"
        assert log.category == "trading"

    def test_write_audit_log(self):
        async def _():
            engine  = await _make_engine()
            factory = async_sessionmaker(engine, expire_on_commit=False)

            from app.services.log_service import LogService
            svc = LogService()

            async with factory() as session:
                entry = await svc.audit(
                    session,
                    stage="signal", action="evaluate", result="pass",
                    related_type="market", related_id="btc-updown-5m-test",
                    detail={"confidence": 0.87},
                )
                await session.commit()
                entry_id = entry.id

            from sqlalchemy import select
            async with factory() as session:
                fetched = await session.get(TradeAuditLog, entry_id)

            await engine.dispose()
            return fetched

        entry = run(_())
        assert entry.stage      == "signal"
        assert entry.result     == "pass"
        assert entry.related_id == "btc-updown-5m-test"

    def test_query_system_logs_filter_level(self):
        async def _():
            engine  = await _make_engine()
            factory = async_sessionmaker(engine, expire_on_commit=False)

            from app.services.log_service import LogService
            svc = LogService()

            async with factory() as session:
                await svc.write(session, "INFO",    "info msg",    category="cat")
                await svc.write(session, "WARNING", "warn msg",    category="cat")
                await svc.write(session, "ERROR",   "error msg",   category="cat")
                await session.commit()

                warnings = await svc.query_system_logs(session, level="WARNING")

            await engine.dispose()
            return warnings

        logs = run(_())
        assert len(logs) == 1
        assert logs[0].level == "WARNING"

    def test_query_audit_logs_filter_stage(self):
        async def _():
            engine  = await _make_engine()
            factory = async_sessionmaker(engine, expire_on_commit=False)

            from app.services.log_service import LogService
            svc = LogService()

            async with factory() as session:
                await svc.audit(session, stage="signal",   action="eval",   result="pass")
                await svc.audit(session, stage="risk",     action="check",  result="pass")
                await svc.audit(session, stage="order",    action="submit", result="fail")
                await session.commit()

                risk_entries = await svc.query_audit_logs(session, stage="risk")

            await engine.dispose()
            return risk_entries

        entries = run(_())
        assert len(entries) == 1
        assert entries[0].stage == "risk"

    def test_shortcut_methods(self):
        async def _():
            engine  = await _make_engine()
            factory = async_sessionmaker(engine, expire_on_commit=False)

            from app.services.log_service import LogService
            svc = LogService()

            async with factory() as session:
                await svc.info(session,    "info message",    category="test")
                await svc.warning(session, "warning message", category="test")
                await svc.error(session,   "error message",   category="test")
                await session.commit()

                all_logs = await svc.query_system_logs(session, category="test")

            await engine.dispose()
            return all_logs

        logs = run(_())
        levels = {l.level for l in logs}
        assert "INFO"    in levels
        assert "WARNING" in levels
        assert "ERROR"   in levels


# ── HealthService testleri ────────────────────────────────────────────────────

class TestHealthService:

    def _mock_engine(self):
        """DB engine + httpx mock yardımcısı."""
        mock_conn = AsyncMock()
        mock_conn.__aenter__ = AsyncMock(return_value=mock_conn)
        mock_conn.__aexit__  = AsyncMock(return_value=None)
        mock_conn.execute    = AsyncMock()
        mock_eng_inst = MagicMock()
        mock_eng_inst.connect.return_value          = mock_conn
        mock_eng_inst.connect.return_value.__aenter__ = AsyncMock(return_value=mock_conn)
        mock_eng_inst.connect.return_value.__aexit__  = AsyncMock(return_value=None)

        mock_http_inst = AsyncMock()
        mock_http_inst.__aenter__ = AsyncMock(return_value=mock_http_inst)
        mock_http_inst.__aexit__  = AsyncMock(return_value=None)
        mock_http_inst.get = AsyncMock(side_effect=Exception("timeout"))
        return mock_eng_inst, mock_http_inst

    def test_check_now_returns_snapshot(self):
        """check_now() bir HealthSnapshot döndürmeli."""
        async def _():
            from app.services.health_service import HealthService
            svc = HealthService()
            eng_inst, http_inst = self._mock_engine()

            with patch("app.storage.db.get_engine", return_value=eng_inst), \
                 patch("httpx.AsyncClient", return_value=http_inst):
                snap = await svc.check_now()
            return snap

        snap = run(_())
        assert snap is not None
        assert hasattr(snap, "db_ok")
        assert hasattr(snap, "overall_healthy")
        assert hasattr(snap, "checked_at")

    def test_last_snapshot_stored(self):
        async def _():
            from app.services.health_service import HealthService
            svc = HealthService()
            assert svc.get_last_snapshot() is None

            eng_inst, http_inst = self._mock_engine()
            with patch("app.storage.db.get_engine", return_value=eng_inst), \
                 patch("httpx.AsyncClient", return_value=http_inst):
                await svc.check_now()
            return svc.get_last_snapshot()

        snap = run(_())
        assert snap is not None

    def test_start_stop(self):
        async def _():
            from app.services.health_service import HealthService

            svc = HealthService(interval_sec=0.05)

            with patch.object(svc, "check_now", new_callable=AsyncMock) as mock_check, \
                 patch.object(svc, "_persist", new_callable=AsyncMock):
                mock_check.return_value = MagicMock(overall_healthy=True)

                await svc.start()
                assert svc._task is not None
                await asyncio.sleep(0.15)
                await svc.stop()

            return mock_check.call_count

        count = run(_())
        assert count >= 2   # en az 2 kontrol yapılmış olmalı

    def test_error_storm_detection(self):
        """Kısa sürede çok hata → is_error_storm_active() True."""
        import app.services.health_service as hs_mod
        hs_mod._error_timestamps.clear()

        for _ in range(6):
            hs_mod.record_error_event()

        assert hs_mod.is_error_storm_active() is True
        hs_mod._error_timestamps.clear()   # temizle

    def test_no_error_storm_initially(self):
        import app.services.health_service as hs_mod
        hs_mod._error_timestamps.clear()
        assert hs_mod.is_error_storm_active() is False


# ── Log API endpoint testleri ─────────────────────────────────────────────────

class TestLogAPIRoutes:

    def test_router_endpoints_exist(self):
        from app.api.routes.logs import router
        paths = {r.path for r in router.routes}
        assert "/logs/system"          in paths
        assert "/logs/audit"           in paths
        assert "/logs/health-metrics"  in paths
        assert "/logs/health-snapshot" in paths
        assert "/logs/health-check"    in paths

    def test_system_logs_endpoint(self):
        async def _():
            engine  = await _make_engine()
            factory = async_sessionmaker(engine, expire_on_commit=False)

            # Birkaç log yaz
            from app.services.log_service import LogService
            svc = LogService()
            async with factory() as session:
                await svc.write(session, "INFO",    "log1", category="trading")
                await svc.write(session, "WARNING", "log2", category="risk")
                await session.commit()

            # API üzerinden sorgula
            from fastapi import FastAPI
            from app.api.routes.logs import router as log_router
            from app.storage.db import db_session as _orig_dep

            app = FastAPI()

            async def override_session():
                async with factory() as s:
                    yield s

            app.dependency_overrides[_orig_dep] = override_session
            app.include_router(log_router)

            from httpx import AsyncClient, ASGITransport
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                resp_all = await ac.get("/logs/system")
                resp_cat = await ac.get("/logs/system?category=risk")

            await engine.dispose()
            return resp_all.json(), resp_cat.json()

        all_logs, risk_logs = run(_())
        assert len(all_logs) == 2
        assert len(risk_logs) == 1
        assert risk_logs[0]["category"] == "risk"

    def test_health_snapshot_empty(self):
        async def _():
            # Yeni (temiz) service — henüz check yapılmamış
            from app.services import health_service as hs_mod
            old = hs_mod._health_service
            hs_mod._health_service = None   # sıfırla

            from fastapi import FastAPI
            from app.api.routes.logs import router as log_router
            app = FastAPI()
            app.include_router(log_router)

            from httpx import AsyncClient, ASGITransport
            async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
                resp = await ac.get("/logs/health-snapshot")

            hs_mod._health_service = old   # geri yükle
            return resp.json()

        data = run(_())
        assert "snapshot" in data
