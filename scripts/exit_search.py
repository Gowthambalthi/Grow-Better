"""Find the best exit geometry per scanner, using the real portfolio engine.

Discipline:
  * exits are chosen on the DEVELOPMENT window (2024-01-01 .. 2025-09-30) only
  * the chosen config is then scored once on the HOLDOUT window
    (2025-10-01 .. 2026-11-23) and that score is never used to choose anything

The entry rule and its tuned conditions come from the condition study (also
chosen on development only), so the holdout number is genuinely out of sample.

Output: data/exit_search.json
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend_py.engine import condition_study, scanner_backtest as sb
from backend_py.engine import scanner_rules
from backend_py.engine.scanner_preset_backtests import PRESETS, _config

DEV = ("2024-01-01", "2025-09-30")
HOLD = ("2025-10-01", "2026-11-23")
HOLDS = [10, 20]
STOPS = [5.0, 8.0]
TARGETS = [10.0, 15.0, 25.0]
MIN_TRADES = 40
OUT = os.path.join(sb.BASE_DIR, "data", "exit_search.json")


def main() -> None:
    results = condition_study.get_results().get("results") or []
    presets = {p["id"]: p for p in PRESETS}

    print("loading panel + indicators once...", flush=True)
    raw = sb.load_panel()
    feats = scanner_rules.enrich(sb._features(raw))
    needed = sorted({c["feature"] for r in results for c in (r.get("conditions") or [])})
    sb._condition_mask(feats, [{"feature": f} for f in needed])
    print(f"ready: {len(feats)} rows", flush=True)

    payload = {"generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
               "windows": {"development": DEV, "holdout": HOLD},
               "grid": {"hold": HOLDS, "stop": STOPS, "target": TARGETS},
               "min_trades": MIN_TRADES, "strategies": []}

    def run(preset, study_row, hold, stop, target, window):
        cfg = _config(preset)
        cfg.update({
            "scannerId": study_row["id"],
            "date_start": window[0],
            "date_end": window[1],
            "exit_strategy": {"hold_days": hold, "stop_loss_pct": stop,
                              "target_pct": target},
            "max_positions": 10,
            "conditions": study_row.get("conditions") or [],
        })
        jid = sb._new_job(cfg)
        sb._run_job(jid, df_feat=feats, enriched=True)
        job = sb.JOBS[jid]
        m = job.get("metrics") or {}
        return {
            "hold": hold, "stop": stop, "target": target,
            "status": job["status"],
            "return_pct": m.get("total_return_pct"),
            "trades": m.get("total_trades"),
            "win_rate": m.get("win_rate"),
            "profit_factor": m.get("profit_factor"),
            "max_drawdown": m.get("max_drawdown_pct"),
            "avg_win": m.get("avg_win_pct"),
            "avg_loss": m.get("avg_loss_pct"),
            "alpha": m.get("alpha_vs_nifty"),
        }

    for row in results:
        preset = presets.get(row["id"])
        if not preset:
            continue
        name = preset["name"]
        started = time.time()
        dev_runs = []
        for hold in HOLDS:
            for stop in STOPS:
                for target in TARGETS:
                    dev_runs.append(run(preset, row, hold, stop, target, DEV))
        eligible = [r for r in dev_runs
                    if (r.get("trades") or 0) >= MIN_TRADES and r.get("return_pct") is not None]
        best = max(eligible, key=lambda r: r["return_pct"]) if eligible else None
        entry = {"id": row["id"], "name": name, "dev_runs": dev_runs,
                 "dev_best": best, "holdout": None}
        if best:
            entry["holdout"] = run(preset, row, best["hold"], best["stop"],
                                   best["target"], HOLD)
            h = entry["holdout"]
            print(f"{row['id']:22} dev {best['return_pct']:>7}% "
                  f"({best['hold']}d/{best['stop']:.0f}s/{best['target']:.0f}t) "
                  f"-> holdout {h['return_pct']:>7}% n={h['trades']} "
                  f"pf={h['profit_factor']} {time.time()-started:.0f}s", flush=True)
        else:
            print(f"{row['id']:22} no eligible dev config", flush=True)
        payload["strategies"].append(entry)
        tmp = OUT + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=1)
        os.replace(tmp, OUT)

    ranked = sorted(
        [s for s in payload["strategies"] if s.get("holdout")],
        key=lambda s: (s["holdout"].get("return_pct") or -999), reverse=True)
    print("\nranked by holdout:", flush=True)
    for i, s in enumerate(ranked, 1):
        h = s["holdout"]
        print(f"{i:2}. {s['name'][:40]:40} {h['return_pct']:>7}%  "
              f"n={h['trades']:>4}  wr={h['win_rate']}%  pf={h['profit_factor']}", flush=True)
    print(f"\nwrote {OUT}", flush=True)


if __name__ == "__main__":
    main()
