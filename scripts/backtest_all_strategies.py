"""Backtest every strategy the app ships, on the same data and the same exits.

Two families are covered:

  * the 16 scanner presets in `scanner_preset_backtests.PRESETS` (12 rules plus 4
    filter-only strategies: fresh_52w_high, volume_breakout, minervini_stage2,
    momentum_leaders), each run over the in-sample and the holdout window;
  * the 5 swing engines in `scripts/backtest_engines_individually.py`, which reads
    data/ohlcv_3y and is run separately (see docs/ALL-STRATEGIES-BACKTEST.md).

Exits, sizing and friction are identical for every row: hold 15 sessions, stop
8 %, target 15 %, 10,000 per position, 20 positions, 0.28 % round-trip, entries at
the next session's open. Nothing is hard-coded: every figure comes from
scanner_backtest's own simulation.

    python scripts/backtest_all_strategies.py
"""
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend_py.engine import scanner_backtest as sb
from backend_py.engine import scanner_rules as rules
from backend_py.engine.scanner_preset_backtests import PRESETS

WINDOWS = [
    ("in_sample", "2024-01-01", "2025-05-30"),
    ("holdout", "2025-06-01", "2026-11-23"),
]
EXIT = {"hold_days": 15, "stop_loss_pct": 8.0, "target_pct": 15.0}
SIZING = {"initial_capital": 100000, "position_size": 10000, "max_positions": 20}
OUT = os.path.join("data", "backtest_all_strategies.json")


def config_for(preset, start, end):
    cfg = {
        "name": preset["name"],
        "scannerId": preset["id"],
        "category": preset.get("category"),
        "filters": preset.get("filters") or [],
        "logic": preset.get("logic", "AND"),
        "date_start": start,
        "date_end": end,
        "exit_strategy": dict(EXIT),
        "universe": "all",
        **SIZING,
    }
    if preset.get("rule"):
        cfg["rule"] = preset["rule"]
    return cfg


def summarise(job):
    m = (job or {}).get("metrics") or {}
    return {
        k: m.get(k) for k in (
            "total_trades", "win_rate", "profit_factor", "total_return_pct",
            "max_drawdown_pct", "avg_holding_days", "sharpe_ratio", "expectancy",
        )
    }


def main():
    t0 = time.time()
    print("loading panel and indicators...", flush=True)
    raw = sb.load_panel()
    feats = rules.enrich(sb._features(raw))
    print(f"features ready: {len(feats):,} rows, {feats['SYMBOL'].nunique()} symbols", flush=True)

    results = {}
    for preset in PRESETS:
        pid = preset["id"]
        results[pid] = {"name": preset["name"], "category": preset.get("category"),
                        "rule": preset.get("rule")}
        for label, start, end in WINDOWS:
            jid = sb._new_job(config_for(preset, start, end))
            sb._run_job(jid, df_feat=feats, enriched=True)
            job = sb.get_job(jid) or {}
            results[pid][label] = summarise(job)
            if job.get("error"):
                results[pid][label]["error"] = job["error"]
            m = results[pid][label]
            print(f"{pid:24s} {label:10s} n={m.get('total_trades')} "
                  f"win={m.get('win_rate')} pf={m.get('profit_factor')} "
                  f"ret={m.get('total_return_pct')} dd={m.get('max_drawdown_pct')}", flush=True)

    payload = {
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "exitStrategy": EXIT,
        "sizing": SIZING,
        "windows": {k: [a, b] for k, a, b in WINDOWS},
        "method": "scanner rules and filters replayed on the bhavcopy panel, next-open entries",
        "elapsedSeconds": round(time.time() - t0, 1),
        "results": results,
    }
    os.makedirs("data", exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=1)
    os.replace(tmp, OUT)
    print("wrote", OUT, "in", payload["elapsedSeconds"], "s")


if __name__ == "__main__":
    main()
