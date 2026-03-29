"""
PolymarketBot başlatıcı.

Kullanım:
  python run.py              # varsayılan (geliştirme, port 8000)
  python run.py --prod       # üretim modu (workers=4, no reload)
  python run.py --port 9000  # farklı port
  python run.py --sim        # simulation_mode'u geçersiz kılarak başlat

Gereksinimler:
  pip install -r requirements.txt
  .env dosyası mevcut olmalı (.env.example'dan kopyalayın)
"""
from __future__ import annotations

import argparse
import os
import sys


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="PolymarketBot API server starter",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--host",    default=None,  help="Server host (default: from .env)")
    parser.add_argument("--port",    default=None,  type=int, help="Server port (default: from .env)")
    parser.add_argument("--prod",    action="store_true", help="Production mode (no reload, more workers)")
    parser.add_argument("--sim",     action="store_true", help="Force simulation mode on")
    parser.add_argument("--workers", default=None,  type=int, help="Uvicorn worker count")
    return parser.parse_args()


def check_env() -> None:
    """Kritik yapılandırmaları başlamadan kontrol eder."""
    if not os.path.exists(".env"):
        print("[UYARI] .env dosyası bulunamadı.")
        print("  Lütfen .env.example'ı kopyalayın: copy .env.example .env")
        print("  Devam etmek için SIMULATION_MODE=true ayarlı .env gereklidir.\n")

    # Gerekli dizinler
    for d in ["data", "logs", "configs"]:
        os.makedirs(d, exist_ok=True)


def main() -> None:
    args = parse_args()
    check_env()

    # Simulation modu zorlaması
    if args.sim:
        os.environ["SIMULATION_MODE"] = "true"
        print("[RUN] Simulation modu aktif — gerçek order gönderilmeyecek")

    # Uvicorn parametreleri
    try:
        from app.core.config import get_settings
        settings = get_settings()
    except Exception as exc:
        print(f"[HATA] Yapılandırma yüklenemedi: {exc}")
        sys.exit(1)

    host    = args.host    or settings.api_host
    port    = args.port    or settings.api_port
    workers = args.workers or (4 if args.prod else 1)
    reload  = not args.prod and settings.is_development

    print(f"""
╔══════════════════════════════════════════════════╗
║          PolymarketBot v{settings.app_version:<22}  ║
║  Mod:     {'CANLI' if not settings.simulation_mode else 'SİMÜLASYON':<43}  ║
║  Ortam:   {settings.environment:<43}  ║
║  Adres:   http://{host}:{port:<31}  ║
║  Docs:    http://{host}:{port}/docs{'':<25}  ║
║  Sağlık:  http://{host}:{port}/api/v1/health{'':<14}  ║
╚══════════════════════════════════════════════════╝
""")

    if not settings.has_trade_credentials:
        print("[UYARI] Polymarket credential'ları eksik — simulation modu zorunlu\n")

    import uvicorn
    uvicorn.run(
        "app.main:app",
        host=host,
        port=port,
        workers=workers,
        reload=reload,
        log_level=settings.log_level.lower(),
    )


if __name__ == "__main__":
    main()
