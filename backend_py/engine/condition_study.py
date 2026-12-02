"""Condition-by-condition study for every scanner surface.

The walk-forward search picked a different filter set on every fold, which is a
signature of fitting noise. This module does the opposite: it starts from the
live scanner rule, then adds ONE condition at a time only when that condition
improves the development window on its own. Every candidate is evaluated and
recorded, so the result shows exactly which conditions were added and what each
one did.

  development window : 2024-01-01 .. 2025-09-30  (exits + conditions chosen here)
  holdout window     : 2025-10-01 .. 2026-11-23  (scored once, never used to choose)

A strategy is VERIFIED only when the holdout portfolio makes money after costs
on at least 20 trades with profit factor >= 1.

Results: data/scanner_condition_study.json
API:     GET /api/backtest/conditions   POST /api/backtest/conditions/run
"""

import json
import os
import threading
import time
from itertools import product
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from backend_py.engine import scanner_backtest as sb
from backend_py.engine import walkforward as wf

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RESULTS_PATH = os.path.join(BASE_DIR, "data", "scanner_condition_study.json")

DEV_START, DEV_END = 20240101, 20250930
HOLD_START, HOLD_END = 20251001, 20261123

FEATURES = ["rvol", "rs_rating", "dist_high52", "perf1m", "deliv_per",
            "turnover_cr", "range10", "dist_sma20", "day_range_pct"]
QUANTILES = [0.25, 0.5, 0.75]

MIN_TRADES = 30          # development trades needed before a condition is allowed
MIN_HOLDOUT_TRADES = 20  # holdout trades needed to call a strategy verified
MIN_IMPROVEMENT = 0.5    # pct points a condition must add on development
MAX_CONDITIONS = 3

STATE: Dict[str, Any] = {"running": False, "done": 0, "total": 0,
                         "startedAt": None, "finishedAt": None,
                         "error": None, "phase": None}
LOCK = threading.Lock()


# ---------------------------------------------------------------------------
# evaluation
# ---------------------------------------------------------------------------

def _rows(table: pd.DataFrame, lo: int, hi: int) -> pd.DataFrame:
    return table[(table["date"] >= lo) & (table["date"] <= hi)].reset_index(drop=True)


def _stats(rows: pd.DataFrame, hold: int, stop: float, target: float,
           filters: List[Dict[str, Any]]) -> Dict[str, Any]:
    mask = wf._mask_for(rows, filters) if filters else None
    return wf._eval(rows, hold, stop, target, mask)


def _pick_exits(dev: pd.DataFrame) -> Dict[str, Any]:
    best: Optional[Dict[str, Any]] = None
    for hold, stop, target in product(wf.HOLDS, wf.STOPS, wf.TARGETS):
        st = _stats(dev, hold, stop, target, [])
        if st.get("trades", 0) < MIN_TRADES:
            continue
        if best is None or st["return_pct"] > best["dev"]["return_pct"]:
            best = {"hold": hold, "stop": stop, "target": target, "dev": st}
    if best is None:
        return {"hold": 10, "stop": 5.0, "target": 10.0,
                "dev": {"trades": 0, "return_pct": 0.0}}
    return best


def _candidates(dev: pd.DataFrame) -> List[Dict[str, Any]]:
    """Directional thresholds at fixed quantiles of the development window only."""
    out: List[Dict[str, Any]] = []
    for f in FEATURES:
        col = pd.to_numeric(dev[f], errors="coerce")
        for q in QUANTILES:
            v = col.quantile(q)
            if not np.isfinite(v):
                continue
            v = round(float(v), 2)
            out.append({"feature": f, "min": v, "max": None})
            out.append({"feature": f, "min": None, "max": v})
    return out


def _label(c: Dict[str, Any]) -> str:
    if c.get("min") is not None:
        return f"{c['feature']} >= {c['min']:g}"
    return f"{c['feature']} <= {c['max']:g}"


# ---------------------------------------------------------------------------
# study
# ---------------------------------------------------------------------------

def study(preset: Dict[str, Any], table: pd.DataFrame) -> Dict[str, Any]:
    dev = _rows(table, DEV_START, DEV_END)
    hold = _rows(table, HOLD_START, HOLD_END)
    exits = _pick_exits(dev)
    hold_, stop_, target_ = exits["hold"], exits["stop"], exits["target"]

    base_hold = _stats(hold, hold_, stop_, target_, [])
    chain: List[Dict[str, Any]] = []
    steps: List[Dict[str, Any]] = []
    current = exits["dev"]
    candidates = _candidates(dev)

    while len(chain) < MAX_CONDITIONS:
        used = {c["feature"] for c in chain}
        best_cond = None
        best_stats = None
        for c in candidates:
            if c["feature"] in used:
                continue
            st = _stats(dev, hold_, stop_, target_, chain + [c])
            if st.get("trades", 0) < MIN_TRADES:
                continue
            if best_stats is None or st["return_pct"] > best_stats["return_pct"]:
                best_cond, best_stats = c, st
        if best_stats is None:
            break
        if best_stats["return_pct"] <= current["return_pct"] + MIN_IMPROVEMENT:
            break
        chain.append(best_cond)
        steps.append({"condition": best_cond, "label": _label(best_cond),
                      "dev_after": best_stats,
                      "dev_delta": round(best_stats["return_pct"] - current["return_pct"], 2)})
        current = best_stats

    final_hold = _stats(hold, hold_, stop_, target_, chain) if chain else base_hold
    pf = final_hold.get("profit_factor") or 0
    verified = bool(final_hold.get("trades", 0) >= MIN_HOLDOUT_TRADES
                    and (final_hold.get("return_pct") or 0) > 0
                    and pf >= 1.0)
    line = " + ".join(_label(c) for c in chain) if chain else "no extra conditions"
    return {
        "id": preset["id"],
        "name": preset["name"],
        "category": preset["category"],
        "rule": preset.get("rule"),
        "exits": {"hold": hold_, "stop": stop_, "target": target_},
        "dev_base": exits["dev"],
        "dev_final": current if chain else exits["dev"],
        "conditions": chain,
        "steps": steps,
        "candidates_tested": len(candidates) * (len(chain) + 1),
        "holdout_base": base_hold,
        "holdout": final_hold,
        "verified": verified,
        "status": "VERIFIED" if verified else "still verifying",
        "conditions_line": line,
    }


# ---------------------------------------------------------------------------
# runner
# ---------------------------------------------------------------------------

def _payload(results: List[Dict[str, Any]], sessions: List[int], partial: bool) -> Dict[str, Any]:
    return {
        "success": True,
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "partial": partial,
        "windows": {"development": [DEV_START, DEV_END],
                    "holdout": [HOLD_START, HOLD_END]},
        "range": {"start": int(sessions[0]), "end": int(sessions[-1]),
                  "sessions": len(sessions)},
        "rules": {"exits": {"holds": wf.HOLDS, "stops": wf.STOPS, "targets": wf.TARGETS},
                  "friction_pct": wf.FRICTION, "capital": wf.CAPITAL,
                  "position": wf.POSITION, "max_positions": wf.TOP_PER_DAY},
        "method": ("exits and conditions chosen on the development window only, "
                   "one condition at a time; holdout scored once and never used to choose"),
        "results": results,
    }


def _write(payload: Dict[str, Any]) -> None:
    tmp = RESULTS_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=1)
    os.replace(tmp, RESULTS_PATH)


def _run() -> None:
    try:
        STATE["phase"] = "loading history"
        df = wf.prepare_frame()
        sessions = sorted(df["DATE_INT"].unique().tolist())
        wf.SESSION_IDX.clear()
        wf.SESSION_IDX.update({int(d): i for i, d in enumerate(sessions)})

        # one preset at a time: keeps peak memory low and persists progress, so a
        # crash or kill never loses more than the strategy in flight
        results: List[Dict[str, Any]] = []
        for i, p in enumerate(wf.PRESETS):
            STATE["phase"] = f"studying {p['name']}"
            t0 = time.time()
            try:
                mask = wf._signal_mask(df, p)
                table = wf._build_tables(df, {p["id"]: mask})[p["id"]]
                results.append(study(p, table))
                del table, mask
            except Exception as exc:
                results.append({"id": p["id"], "name": p["name"],
                                "error": f"{type(exc).__name__}: {exc}",
                                "verified": False, "status": "still verifying",
                                "conditions_line": "study failed"})
            STATE["done"] = i + 1
            _write(_payload(results, sessions, partial=True))
            print(f"  {p['id']:<24} {round(time.time() - t0, 1)}s", flush=True)

        payload = _payload(results, sessions, partial=False)
        _write(payload)
        STATE["finishedAt"] = payload["generatedAt"]
    except Exception as exc:
        STATE["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        STATE["running"] = False
        STATE["phase"] = None


def run_foreground() -> None:
    """Synchronous run for the CLI script (no daemon thread)."""
    STATE.update({"running": True, "done": 0, "total": len(wf.PRESETS),
                  "startedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
                  "finishedAt": None, "error": None, "phase": "starting"})
    _run()


def start_run() -> Dict[str, Any]:
    with LOCK:
        if STATE["running"]:
            return {"success": True, "status": "running", "running": True,
                    "done": STATE["done"], "total": STATE["total"]}
        STATE.update({"running": True, "done": 0, "total": len(wf.PRESETS),
                      "startedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
                      "finishedAt": None, "error": None, "phase": "starting"})
        threading.Thread(target=_run, daemon=True).start()
    return {"success": True, "status": "running", "running": True, "total": len(wf.PRESETS)}


def get_results() -> Dict[str, Any]:
    payload: Dict[str, Any] = {}
    if os.path.exists(RESULTS_PATH):
        try:
            with open(RESULTS_PATH, "r", encoding="utf-8") as f:
                payload = json.load(f)
        except Exception:
            payload = {}
    payload = dict(payload or {})
    payload.setdefault("success", True)
    payload.setdefault("results", [])
    payload["running"] = STATE["running"]
    payload["phase"] = STATE["phase"]
    payload["progress"] = {"done": STATE["done"], "total": STATE["total"]}
    payload["error"] = STATE["error"]
    return payload


def conditions_map() -> Dict[str, str]:
    """scanner id -> human readable condition chain, for the backtest list."""
    out: Dict[str, str] = {}
    for r in get_results().get("results", []) or []:
        if r.get("conditions_line"):
            out[str(r.get("id"))] = str(r["conditions_line"])
    return out


def results_by_scanner() -> Dict[str, Dict[str, Any]]:
    """scanner id -> holdout verdict, used for the label under the strategy name."""
    out: Dict[str, Dict[str, Any]] = {}
    for r in get_results().get("results", []) or []:
        if r.get("error"):
            continue
        out[str(r.get("id"))] = {
            "status": r.get("status") or "still verifying",
            "verified": bool(r.get("verified")),
            "out_of_sample": r.get("holdout") or {},
            "conditions_line": r.get("conditions_line") or "",
            "method": "holdout",
        }
    return out
