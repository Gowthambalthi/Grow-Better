"""Build real out-of-sample backtest runs for every scanner strategy.

The condition study (data/scanner_condition_study.json) picks exits and entry
conditions on the development window only (2024-01-01 .. 2025-09-30) and scores
them once on the holdout window (2025-10-01 .. 2026-11-23). This script replays
those exact tuned rules through the scanner backtest engine on the holdout
window only, so the Backtest History shows a report that matches its verdict.

Output: data/scanner_backtest_verified.json (same shape as
        scanner_backtest_presets_detail.json)
"""

import json
import os
import sys
import time

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from backend_py.engine import condition_study, scanner_backtest as sb
from backend_py.engine.scanner_preset_backtests import PRESETS, _config

HOLD_START = "2025-10-01"
HOLD_END = "2026-11-23"
EXIT_SEARCH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "data", "exit_search.json")


def _dev_best_exits() -> dict:
    """Exits picked on the development window by scripts/exit_search.py."""
    try:
        with open(EXIT_SEARCH, "r", encoding="utf-8") as f:
            payload = json.load(f)
        return {s["id"]: s["dev_best"] for s in payload.get("strategies", [])
                if s.get("dev_best")}
    except Exception:
        return {}


def main() -> None:
    study = condition_study.get_results()
    results = study.get("results") or []
    by_id = {p["id"]: p for p in PRESETS}
    dev_exits = _dev_best_exits()

    print(f"loading panel + indicators for {len(results)} strategies...", flush=True)
    from backend_py.engine import scanner_rules
    raw = sb.load_panel()
    feats = sb._features(raw)
    feats = scanner_rules.enrich(feats)
    # compute every study feature once; _run_job then only builds the masks
    needed = sorted({c["feature"] for r in results for c in (r.get("conditions") or [])})
    sb._condition_mask(feats, [{"feature": f} for f in needed])
    print(f"panel ready: {len(feats)} rows, features {needed}", flush=True)

    ids = []
    for r in results:
        preset = by_id.get(r["id"])
        if not preset:
            print("skip (no preset):", r["id"], flush=True)
            continue
        exits = r.get("exits") or {}
        picked = dev_exits.get(r["id"])
        if picked:
            # development-window portfolio grid beats the signal-level defaults
            exits = {"hold": picked["hold"], "stop": picked["stop"],
                     "target": picked["target"]}
        cfg = _config(preset)
        cfg.update({
            "name": f"{preset['name']} · out-of-sample holdout",
            "scannerId": r["id"],
            "date_start": HOLD_START,
            "date_end": HOLD_END,
            "exit_strategy": {
                "hold_days": int(exits.get("hold") or 10),
                "stop_loss_pct": float(exits.get("stop") or 5.0),
                "target_pct": float(exits.get("target") or 10.0),
            },
            "max_positions": 10,
            "conditions": r.get("conditions") or [],
            "run_kind": "holdout",
            "note": (f"Exits and entry conditions chosen on 2024-01-01..2025-09-30; "
                     f"scored once on {HOLD_START}..{HOLD_END}. {r.get('conditions_line') or ''}").strip(),
        })
        jid = sb._new_job(cfg)
        started = time.time()
        sb._run_job(jid, df_feat=feats, enriched=True)
        job = sb.JOBS[jid]
        m = job.get("metrics") or {}
        print(f"{r['id']:24} {job['status']:9} {m.get('total_return_pct')}% "
              f"trades={m.get('total_trades')} {time.time()-started:.0f}s", flush=True)
        ids.append(jid)

    details = sb.export_jobs(ids)
    tmp = sb.VERIFIED_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(details, f, separators=(",", ":"))
    os.replace(tmp, sb.VERIFIED_PATH)
    print(f"wrote {len(details)} holdout runs -> {sb.VERIFIED_PATH}", flush=True)


if __name__ == "__main__":
    main()
