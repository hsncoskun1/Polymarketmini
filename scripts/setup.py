"""
Ilk kurulum scripti — PolymarketBot'u sifirdan kurar.

Adimlar:
  1. Gerekli dizinleri olusturur
  2. .env dosyasi yoksa .env.example'dan kopyalar
  3. Bagimliliklari yukler (pip)
  4. DB migration'larini calistirir (alembic upgrade head)
  5. Ilk saglik testini calistirir

Kullanim (proje kok dizininde):
  python scripts/setup.py
  python scripts/setup.py --no-pip     # pip install'i atla
  python scripts/setup.py --no-migrate # alembic'i atla
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def step(msg: str) -> None:
    print(f"\n{'='*55}")
    print(f"  {msg}")
    print(f"{'='*55}")


def run_cmd(cmd: list[str], cwd: str = ROOT) -> bool:
    print(f"  >> {' '.join(cmd)}")
    result = subprocess.run(cmd, cwd=cwd)
    return result.returncode == 0


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="PolymarketBot kurulum scripti")
    p.add_argument("--no-pip",     action="store_true", help="pip install'i atla")
    p.add_argument("--no-migrate", action="store_true", help="alembic migration'i atla")
    return p.parse_args()


def main() -> None:
    args = parse_args()
    os.chdir(ROOT)

    print("\n  PolymarketBot — Kurulum Basliyor")

    # ── 1. Dizinler ───────────────────────────────────────────────────
    step("1/5  Dizinler olusturuluyor")
    dirs = [
        "data", "data/snapshots", "data/snapshots/configs",
        "data/paper_mode", "data/exports",
        "logs/app", "logs/trade", "logs/strategy", "logs/system", "logs/audit",
        "configs/profiles", "configs/strategy", "configs/defaults",
    ]
    for d in dirs:
        os.makedirs(d, exist_ok=True)
        print(f"  [OK] {d}")

    # ── 2. .env dosyasi ────────────────────────────────────────────────
    step("2/5  .env dosyasi kontrol ediliyor")
    env_path     = os.path.join(ROOT, ".env")
    example_path = os.path.join(ROOT, ".env.example")

    if os.path.exists(env_path):
        print("  [OK] .env dosyasi mevcut - atlaniyor")
    elif os.path.exists(example_path):
        shutil.copy(example_path, env_path)
        print("  [OK] .env.example → .env kopyalandi")
        print("  [!!] Lutfen .env dosyasini duzenleyin (ozellikle Polymarket credential'lari)")
    else:
        print("  [HATA] .env.example bulunamadi!")
        sys.exit(1)

    # ── 3. pip bagimliliklari ──────────────────────────────────────────
    step("3/5  Bagimliliklar yukleniyor")
    if args.no_pip:
        print("  [ATLA] --no-pip secenegi verildi")
    else:
        ok = run_cmd([sys.executable, "-m", "pip", "install", "-r", "requirements.txt", "-q"])
        if not ok:
            print("  [HATA] pip install basarisiz!")
            sys.exit(1)
        print("  [OK] Bagimliliklar yuklendi")

    # ── 4. DB migration ────────────────────────────────────────────────
    step("4/5  Veritabani migration'i calistiriliyor")
    if args.no_migrate:
        print("  [ATLA] --no-migrate secenegi verildi")
    else:
        ok = run_cmd([sys.executable, "-m", "alembic", "upgrade", "head"])
        if not ok:
            print("  [HATA] Alembic migration basarisiz!")
            sys.exit(1)
        print("  [OK] DB migration tamamlandi")

    # ── 5. Hizli test ─────────────────────────────────────────────────
    step("5/5  Import testi calistiriliyor")
    ok = run_cmd([sys.executable, "-c", "from app.main import app; print('  Import OK')"])
    if not ok:
        print("  [HATA] Import testi basarisiz — kurulumu kontrol edin")
        sys.exit(1)

    print(f"""
{'='*55}
  Kurulum tamamlandi!

  Botu baslatmak icin:
    python run.py              # gelistirme (simulation)
    python run.py --prod       # uretim
    python run.py --sim        # simulation zorunlu

  API dokumantasyonu:
    http://localhost:8000/docs

  Dashboard:
    GET http://localhost:8000/api/v1/dashboard/
{'='*55}
""")


if __name__ == "__main__":
    main()
