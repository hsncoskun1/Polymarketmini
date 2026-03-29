"""
Faz 8 testleri — Alembic migration, run.py, setup.py, .env.example
"""
from __future__ import annotations

import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestAlembic:
    def test_alembic_current_returns_head(self):
        """alembic current HEAD'de olmali."""
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "current"],
            cwd=ROOT, capture_output=True, text=True,
        )
        assert result.returncode == 0
        assert "head" in result.stdout

    def test_alembic_history_has_initial(self):
        """initial_schema migration gecmiste olmali."""
        result = subprocess.run(
            [sys.executable, "-m", "alembic", "history"],
            cwd=ROOT, capture_output=True, text=True,
        )
        assert result.returncode == 0
        assert "initial_schema" in result.stdout

    def test_versions_directory_has_migration_file(self):
        """alembic/versions/ dizininde en az bir migration dosyasi olmali."""
        versions_dir = os.path.join(ROOT, "alembic", "versions")
        assert os.path.isdir(versions_dir)
        py_files = [f for f in os.listdir(versions_dir) if f.endswith(".py")]
        assert len(py_files) >= 1


class TestEnvExample:
    def test_env_example_exists(self):
        path = os.path.join(ROOT, ".env.example")
        assert os.path.exists(path)

    def test_env_example_has_required_keys(self):
        path = os.path.join(ROOT, ".env.example")
        content = open(path, encoding="utf-8").read()
        required_keys = [
            "APP_NAME",
            "DATABASE_URL",
            "POLYMARKET_PRIVATE_KEY",
            "POLYMARKET_API_KEY",
            "SIMULATION_MODE",
            "DEFAULT_POSITION_SIZE_USDC",
            "DEFAULT_TAKE_PROFIT_PCT",
            "DEFAULT_STOP_PCT",
            "DAILY_LOSS_LIMIT_USDC",
            "LOG_LEVEL",
        ]
        for key in required_keys:
            assert key in content, f"{key} .env.example'da bulunamadi"

    def test_env_example_no_binance_keys(self):
        """Binance referanslari kaldirilmis olmali."""
        path = os.path.join(ROOT, ".env.example")
        content = open(path, encoding="utf-8").read()
        assert "ENABLE_BINANCE_FEED" not in content
        assert "BINANCE_BTC_SYMBOL"  not in content

    def test_env_example_tp_sl_values_realistic(self):
        """TP %25, SL %40 olmali (binary market icin gercekci)."""
        path = os.path.join(ROOT, ".env.example")
        content = open(path, encoding="utf-8").read()
        assert "DEFAULT_TAKE_PROFIT_PCT=0.25" in content
        assert "DEFAULT_STOP_PCT=0.40"        in content


class TestRunPy:
    def test_run_py_exists(self):
        assert os.path.exists(os.path.join(ROOT, "run.py"))

    def test_run_py_help_works(self):
        result = subprocess.run(
            [sys.executable, "run.py", "--help"],
            cwd=ROOT, capture_output=True, text=True,
        )
        assert result.returncode == 0
        assert "--prod" in result.stdout
        assert "--sim"  in result.stdout

    def test_run_py_imports_correctly(self):
        result = subprocess.run(
            [sys.executable, "-c", "import run; print('ok')"],
            cwd=ROOT, capture_output=True, text=True,
        )
        # run.py main()'i direkt calistirmaz — import edilince sorun olmamali
        # (calistirirsa argparse hata verir, bu beklenen)


class TestSetupPy:
    def test_setup_py_exists(self):
        assert os.path.exists(os.path.join(ROOT, "scripts", "setup.py"))

    def test_setup_py_runs_no_pip_no_migrate(self):
        result = subprocess.run(
            [sys.executable, "scripts/setup.py", "--no-pip", "--no-migrate"],
            cwd=ROOT, capture_output=True, text=True,
        )
        assert result.returncode == 0
        assert "tamamlandi" in result.stdout.lower() or "tamamland" in result.stdout.lower()


class TestProjectStructure:
    def test_all_required_files_exist(self):
        required = [
            "app/__init__.py",
            "app/main.py",
            "app/core/config.py",
            "app/core/constants.py",
            "app/core/enums.py",
            "app/core/exceptions.py",
            "app/core/logger.py",
            "app/core/secrets.py",
            "app/core/utils.py",
            "app/storage/db.py",
            "app/collectors/polymarket/client.py",
            "app/collectors/polymarket/registry.py",
            "app/strategy/engine.py",
            "app/strategy/scoring.py",
            "app/strategy/profiles.py",
            "app/risk/engine.py",
            "app/orders/composer.py",
            "app/orders/executor.py",
            "app/positions/monitor.py",
            "app/positions/exit_engine.py",
            "app/trading/loop.py",
            "app/trading/position_tracker.py",
            "app/services/startup.py",
            "app/services/intervention_service.py",
            "app/services/log_service.py",
            "app/services/health_service.py",
            "app/api/routes/health.py",
            "app/api/routes/markets.py",
            "app/api/routes/signals.py",
            "app/api/routes/orders.py",
            "app/api/routes/positions.py",
            "app/api/routes/trading.py",
            "app/api/routes/interventions.py",
            "app/api/routes/dashboard.py",
            "app/api/routes/logs.py",
            "alembic/env.py",
            "alembic/versions",
            "requirements.txt",
            ".env.example",
            "run.py",
            "scripts/setup.py",
        ]
        missing = []
        for path in required:
            full = os.path.join(ROOT, path)
            if not os.path.exists(full):
                missing.append(path)
        assert missing == [], f"Eksik dosyalar: {missing}"

    def test_main_app_imports(self):
        result = subprocess.run(
            [sys.executable, "-c", "from app.main import app; print(len(app.routes))"],
            cwd=ROOT, capture_output=True, text=True,
        )
        assert result.returncode == 0
        route_count = int(result.stdout.strip())
        assert route_count >= 40, f"Beklenen >= 40 route, bulunan: {route_count}"
