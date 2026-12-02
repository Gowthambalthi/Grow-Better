"""A/B the scanner quality gates on the same data.

Runs every rule twice - with `scanner_rules.USE_GATES` off and on - over the full
window and over the holdout window, using the same exit/sizing as the preset
panel. Writes scratch/ab_gates.json and prints one row per rule.

Nothing here is a hard-coded result: every number comes from scanner_backtest's
own simulation.
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from backend_py.engine import scanner_backtest as sb
from backend_py.engine import scanner_rules as rules

RULES = [
    "rocket_breakout", "rocket_reversal", "engine_1_breakout",
    "engine_2_trend_follow", "sepa", "sepa_vcp",
    "delivery_accumulation", "delivery_breakout", "delivery_pullback",
    "delivery_exhaustion",
]
WINDOWS = [("full", "2024-01-01", "2026-11-23"), ("holdout", "2025-06-01", "2026-11-23")]
EXIT = {"hold_days": 10, "stop_loss_pct": 5.0, "target_pct": 10.0}
OUT = os.path.join("scratch", "ab_gates.json")


def config(rule, label, start, end):
    return {
        "name": f"{rule} [{label}]",
        "scannerId": rule,
        "category": "ab",
        "rule": rule,
        "filters": [],
        "logic": "AND",
        "date_start": start,
        "date_end": end,
        "exit_strategy": dict(EXIT),
        "universe": "all",
        "initial_capital": 100000,
        "position_size": 10000,
        "max_positions": 20,
    }


def main():
    print("loading panel...", flush=True)
    raw = sb.load_panel()
    feats = sb._features(raw)
    feats = rules.enrich(feats)
    print("features ready:", len(feats), "rows", flush=True)

    out = {}
    for rule in RULES:
        out[rule] = {}
        for gate in (False, True):
            rules.USE_GATES = gate
            for label, start, end in WINDOWS:
                jid = sb._new_job(config(rule, label, start, end))
                sb._run_job(jid, df_feat=feats, enriched=True)
                job = sb.get_job(jid) or {}
                m = job.get("metrics") or {}
                out[rule].setdefault("gate" if gate else "nogate", {})[label] = {
                    k: m.get(k) for k in (
                        "total_trades", "win_rate", "profit_factor", "total_return_pct",
                        "max_drawdown_pct", "avg_holding_days",
                    )
                }
                if job.get("error"):
                    out[rule].setdefault("gate" if gate else "nogate", {})[label]["error"] = job["error"]
                print(f"{rule:26s} gate={gate!s:5s} {label:8s} "
                      f"n={m.get('total_trades')} win={m.get('win_rate')} "
                      f"pf={m.get('profit_factor')} ret={m.get('total_return_pct')}", flush=True)

    os.makedirs("scratch", exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1)
    print("wrote", OUT)


if __name__ == "__main__":
    main()
