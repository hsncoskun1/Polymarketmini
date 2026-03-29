"""v0.3.0 yedek scripti."""
import shutil, os, sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

SRC  = r"D:\polymarketbotclaude"
DST  = r"D:\polymarketclaudeYEDEKLER\v0.3.0"

EXCLUDE_DIRS  = {"__pycache__", ".venv", "data", "logs", ".git"}
EXCLUDE_FILES = {".env"}
EXCLUDE_EXTS  = {".db", ".pyc", ".pyo"}

def ignore_filter(directory, contents):
    ignored = []
    for name in contents:
        full = os.path.join(directory, name)
        if os.path.isdir(full) and name in EXCLUDE_DIRS:
            ignored.append(name)
        elif os.path.isfile(full):
            if name in EXCLUDE_FILES or os.path.splitext(name)[1] in EXCLUDE_EXTS:
                ignored.append(name)
    return ignored

if os.path.exists(DST):
    shutil.rmtree(DST)

shutil.copytree(SRC, DST, ignore=ignore_filter)
print(f"Kopyalandı: {DST}")

note = r"""# v0.3.0 — Faz 3: Strateji Kural Motoru

## Bu versiyonda tamamlananlar

### Strateji Kural Altyapısı
- app/strategy/rules/base.py: BaseRule ABC + RuleResult (required alanı eklendi)
- app/strategy/context.py: RuleContext
- app/strategy/rules/probability_rule.py: ProbabilityRule (weight=2.0, required)
- app/strategy/rules/time_window_rule.py: TimeWindowRule (weight=1.8, required)
- app/strategy/rules/spread_rule.py: SpreadRule (weight=1.2, required)
- app/strategy/rules/liquidity_rule.py: LiquidityRule (weight=1.0, required)
- app/strategy/rules/cooldown_rule.py: CooldownRule (weight=0.8, required)
- app/strategy/rules/duplicate_rule.py: DuplicateRule + make_signal_key() (weight=1.5)
- app/strategy/rules/momentum_rule.py: MomentumRule (weight=0.6, required=False, soft)

### Puanlama ve Profil Sistemi
- app/strategy/scoring.py: compute_score() BUY/REJECT/SKIP kararı
- app/strategy/profiles.py: 4 strateji profili

### Strateji Engine
- app/strategy/engine.py: StrategyEngine — pipeline + DB kayit

### API
- app/api/routes/signals.py: /signals/ endpoint grubu
- app/main.py: signals router entegre

### Enum Güncellemeleri
- app/core/enums.py: SignalDecision.BUY/REJECT/SKIP, RejectReason.LOW_CONFIDENCE

### Test
- tests/test_strategy_faz3.py: 40 test — 40 PASSED

## Sonraki Adım
Faz 4: Risk Engine, Emir Olusturma ve Pozisyon Yonetimi
"""

with open(os.path.join(DST, "VERSIYON_NOTU.md"), "w", encoding="utf-8") as f:
    f.write(note)

count = sum(len(files) for _, _, files in os.walk(DST))
print(f"Toplam dosya: {count}")
print("Yedek TAMAM.")
