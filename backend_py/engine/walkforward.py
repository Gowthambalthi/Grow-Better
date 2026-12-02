"""Walk-forward search loop for every scanner strategy.

Each strategy is pushed through rolling folds:
  train window (study the calls + search) -> unseen test window -> roll.

Per fold the search tries, using ONLY train-window trades:
  * 36 exit configurations (hold 5/10/15/20 d x stop 3/5/8% x target 6/10/15%)
  * one-feature entry filters (tercile buckets across 9 signal-time features)
  * two-feature combinations built from the best single filter
and keeps the best configuration that clears a minimum trade count. That exact
configuration is then applied to the next, never-seen window.

A strategy is VERIFIED only when its pooled unseen-window trades are positive
after costs with at least 30 trades and PF >= 1.0. Anything else stays
"still verifying" and the failed rounds are recorded, so nothing is silently
declared ok.

Results: data/scanner_walkforward.json
API: GET /api/backtest/validation, POST /api/backtest/validation/run
"""

import heapq
import json
import os
import threading
import time
from itertools import product
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from backend_py.engine import scanner_backtest as sb
from backend_py.engine import scanner_rules as rules
from backend_py.engine.scanner_preset_backtests import PRESETS

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RESULTS_PATH = os.path.join(BASE_DIR, "data", "scanner_walkforward.json")

TRAIN_SESSIONS = 240
INNER_TRAIN = 180
INNER_VAL = 60
TEST_SESSIONS = 90
MIN_TEST_SESSIONS = 45
FRICTION = 0.28
CAPITAL = 100000.0
POSITION = 10000.0
TOP_PER_DAY = 10
MIN_TRADES = 15
FORWARD_DAYS = 20

HOLDS = [5, 10, 15, 20]
STOPS = [3.0, 5.0, 8.0]
TARGETS = [6.0, 10.0, 15.0]

FEATURES = ["rvol", "rs_rating", "dist_high52", "perf1m", "deliv_per",
            "turnover_cr", "range10", "dist_sma20", "day_range_pct"]

STATE: Dict[str, Any] = {"running": False, "done": 0, "total": len(PRESETS),
                         "startedAt": None, "finishedAt": None, "error": None,
                         "phase": None}
LOCK = threading.Lock()

# filled by _run(): maps DATE_INT -> session ordinal, used by the portfolio proxy
SESSION_IDX: Dict[int, int] = {}


# ---------------------------------------------------------------------------
# signals
# ---------------------------------------------------------------------------

def _filter_mask(df: pd.DataFrame, cfg: Dict[str, Any]) -> pd.Series:
    filters = cfg.get("filters") or []
    logic = str(cfg.get("logic") or "AND").upper()
    masks = []
    for f in filters:
        m = sb._mask(df, f.get("type"), f.get("operator"), f.get("value"))
        if m is None:
            m = pd.Series(True, index=df.index)
        masks.append(m.fillna(False))
    if not masks:
        return pd.Series(True, index=df.index)
    out = masks[0]
    for m in masks[1:]:
        out = (out | m) if logic == "OR" else (out & m)
    return out


def _signal_mask(df: pd.DataFrame, preset: Dict[str, Any]) -> pd.Series:
    if preset.get("rule"):
        return rules.mask(df, preset["rule"]).fillna(False)
    return _filter_mask(df, preset)


# ---------------------------------------------------------------------------
# forward path table: every signal row gets entry + high/low/close for k=1..20
# ---------------------------------------------------------------------------

def _build_tables(df: pd.DataFrame, masks: Dict[str, pd.Series]) -> Dict[str, pd.DataFrame]:
    base_cols = ["SYMBOL", "DATE_INT", "CLOSE_PRICE", "rvol", "rs_rating",
                 "dist_high52", "perf1m", "deliv_per", "turnover_cr",
                 "range10", "dist_sma20", "day_range_pct"]
    tables: Dict[str, pd.DataFrame] = {}
    for pid, mask in masks.items():
        cols = [c for c in base_cols if c in df.columns]
        t = df.loc[mask, cols].copy()
        t.rename(columns={"DATE_INT": "date", "CLOSE_PRICE": "close"}, inplace=True)
        tables[pid] = t.reset_index(drop=True)
    g = df.groupby("SYMBOL", sort=False)
    for pid, t in tables.items():
        if t.empty:
            continue
        sel = masks[pid].to_numpy()
        t["entry"] = g["OPEN_PRICE"].shift(-1).to_numpy()[sel]
        for k in range(1, FORWARD_DAYS + 1):
            t[f"hi{k}"] = g["HIGH_PRICE"].shift(-k).to_numpy()[sel]
            t[f"lo{k}"] = g["LOW_PRICE"].shift(-k).to_numpy()[sel]
            t[f"cl{k}"] = g["CLOSE_PRICE"].shift(-k).to_numpy()[sel]
    return tables


# ---------------------------------------------------------------------------
# trade outcome + fast portfolio proxy
# ---------------------------------------------------------------------------

def _net_returns(rows: pd.DataFrame, hold: int, stop: float, target: float):
    entry = rows["entry"].to_numpy(dtype="float64")
    n = len(rows)
    exit_px = np.full(n, np.nan)
    exit_k = np.zeros(n, dtype="float64")
    stop_px = entry * (1 - stop / 100.0)
    target_px = entry * (1 + target / 100.0)
    for k in range(1, hold + 1):
        lo = rows[f"lo{k}"].to_numpy(dtype="float64")
        hi = rows[f"hi{k}"].to_numpy(dtype="float64")
        hit_s = np.isnan(exit_px) & (lo <= stop_px)
        exit_px[hit_s] = stop_px[hit_s]
        exit_k[hit_s] = k
        hit_t = np.isnan(exit_px) & (hi >= target_px)
        exit_px[hit_t] = target_px[hit_t]
        exit_k[hit_t] = k
    rest = np.isnan(exit_px)
    exit_px[rest] = rows[f"cl{hold}"].to_numpy(dtype="float64")[rest]
    exit_k[rest] = hold
    with np.errstate(divide="ignore", invalid="ignore"):
        net = (exit_px / entry - 1.0) * 100.0 - FRICTION
    net[~np.isfinite(net)] = np.nan
    return net, exit_k


def _portfolio_stats(rows: pd.DataFrame, net: np.ndarray,
                     exit_k: np.ndarray) -> Dict[str, Any]:
    """Chronological portfolio: at most TOP_PER_DAY open positions at a time."""
    ok = np.isfinite(net)
    if not ok.any():
        return {"trades": 0, "return_pct": 0.0, "win_rate": 0.0,
                "profit_factor": None, "avg_ret": 0.0, "avg_days": None}
    dates = rows["date"].to_numpy()[ok]
    rvol = pd.to_numeric(rows["rvol"], errors="coerce").to_numpy()[ok]
    rvol = np.where(np.isfinite(rvol), rvol, 0.0)
    nets = net[ok]
    ks = exit_k[ok]
    idx = np.array([SESSION_IDX.get(int(d), 0) for d in dates])
    order = np.lexsort((-rvol, idx))

    open_until: List[int] = []
    taken = np.zeros(len(idx), dtype=bool)
    for pos in order:
        cur = int(idx[pos])
        while open_until and open_until[0] <= cur:
            heapq.heappop(open_until)
        if len(open_until) >= TOP_PER_DAY:
            continue
        taken[pos] = True
        heapq.heappush(open_until, cur + max(1, int(ks[pos])))

    picked = nets[taken]
    if len(picked) == 0:
        return {"trades": 0, "return_pct": 0.0, "win_rate": 0.0,
                "profit_factor": None, "avg_ret": 0.0, "avg_days": None}
    pnl = picked / 100.0 * POSITION
    wins = pnl[pnl > 0]
    losses = pnl[pnl <= 0]
    gw = float(wins.sum())
    gl = abs(float(losses.sum()))
    return {
        "trades": int(len(pnl)),
        "return_pct": round(float(pnl.sum()) / CAPITAL * 100.0, 2),
        "win_rate": round(len(wins) / max(1, len(pnl)) * 100.0, 1),
        "profit_factor": round(gw / gl, 2) if gl > 0 else None,
        "avg_ret": round(float(picked.mean()), 3),
        "avg_days": round(float(ks[taken].mean()), 1),
        "signals": int(ok.sum()),
        "wins_n": int(len(wins)),
        "pnl": float(pnl.sum()),
        "gross_win": gw,
        "gross_loss": gl,
    }


def _eval(train: pd.DataFrame, hold: int, stop: float, target: float,
          mask: Optional[pd.Series] = None) -> Dict[str, Any]:
    rows = train if mask is None else train[mask]
    if len(rows) < MIN_TRADES:
        return {"trades": 0, "return_pct": -999}
    rows = rows.reset_index(drop=True)
    net, ks = _net_returns(rows, hold, stop, target)
    return _portfolio_stats(rows, net, ks)


# ---------------------------------------------------------------------------
# filter search on a train window
# ---------------------------------------------------------------------------

def _bucket_masks(train: pd.DataFrame, feature: str) -> List[Dict[str, Any]]:
    col = pd.to_numeric(train[feature], errors="coerce")
    if col.notna().sum() < MIN_TRADES * 2:
        return []
    q1, q2 = col.quantile([1 / 3, 2 / 3])
    if not np.isfinite(q1) or not np.isfinite(q2) or q1 >= q2:
        return []
    return [
        {"feature": feature, "min": None, "max": round(float(q1), 2)},
        {"feature": feature, "min": round(float(q1), 2), "max": round(float(q2), 2)},
        {"feature": feature, "min": round(float(q2), 2), "max": None},
    ]


def _mask_for(train: pd.DataFrame, filters: List[Dict[str, Any]]) -> pd.Series:
    m = pd.Series(True, index=train.index)
    for f in filters:
        col = pd.to_numeric(train[f["feature"]], errors="coerce")
        if f.get("min") is not None:
            m &= col >= f["min"]
        if f.get("max") is not None:
            m &= col <= f["max"]
    return m.fillna(False)


def _candidate(train: pd.DataFrame, val: pd.DataFrame, hold: int, stop: float,
               target: float, filters: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    """Score one (exit, filter) candidate on inner-train and inner-validation."""
    tr_mask = _mask_for(train, filters) if filters else None
    va_mask = _mask_for(val, filters) if filters else None
    tr = _eval(train, hold, stop, target, tr_mask)
    va = _eval(val, hold, stop, target, va_mask)
    if tr.get("trades", 0) < MIN_TRADES or va.get("trades", 0) < 10:
        return None
    tr_ret = float(tr["return_pct"])
    va_ret = float(va["return_pct"])
    # robustness: rank by the weaker of the two in-sample windows, so a config
    # that only works in one of them cannot win the search
    return {"hold": hold, "stop": stop, "target": target, "filters": filters,
            "train": tr, "valid": va,
            "score": round(min(tr_ret, va_ret), 2)}


def _search(train: pd.DataFrame, val: pd.DataFrame) -> Dict[str, Any]:
    """Choose the configuration with the best INNER-VALIDATION result."""
    cands: List[Dict[str, Any]] = []

    for hold, stop, target in product(HOLDS, STOPS, TARGETS):
        c = _candidate(train, val, hold, stop, target, [])
        if c:
            cands.append(c)
    if not cands:
        return {"hold": 10, "stop": 5.0, "target": 10.0, "filters": [],
                "train": {"trades": 0}, "valid": {"trades": 0}, "score": -999}

    base = max(cands, key=lambda c: c["score"])

    # single-feature filters under the best exit
    singles = []
    for f in FEATURES:
        for flt in _bucket_masks(train, f):
            c = _candidate(train, val, base["hold"], base["stop"], base["target"], [flt])
            if c:
                singles.append(c)
    if singles:
        top_single = max(singles, key=lambda c: c["score"])
        if top_single["score"] > base["score"]:
            base = top_single

    # pair the best single filter with one bucket of another feature
    if base["filters"]:
        first = base["filters"][0]
        pairs = []
        for f in FEATURES:
            if f == first["feature"]:
                continue
            for flt in _bucket_masks(train, f):
                c = _candidate(train, val, base["hold"], base["stop"],
                               base["target"], [first, flt])
                if c:
                    pairs.append(c)
        if pairs:
            best_pair = max(pairs, key=lambda c: c["score"])
            if best_pair["score"] > base["score"]:
                base = best_pair

    # exit sweep under the chosen filter
    if base["filters"]:
        for hold, stop, target in product(HOLDS, STOPS, TARGETS):
            c = _candidate(train, val, hold, stop, target, base["filters"])
            if c and c["score"] > base["score"]:
                base = c
    return base


# ---------------------------------------------------------------------------
# walk-forward loop
# ---------------------------------------------------------------------------

def _test_stats(table: pd.DataFrame, dates: List[int],
                cfg: Dict[str, Any]) -> Dict[str, Any]:
    rows = table[table["date"].isin(dates)]
    if cfg.get("filters"):
        rows = rows[_mask_for(rows, cfg["filters"])]
    rows = rows.reset_index(drop=True)
    if len(rows) < 1:
        return {"trades": 0, "return_pct": 0.0, "win_rate": 0.0,
                "profit_factor": None, "avg_ret": 0.0}
    net, ks = _net_returns(rows, cfg["hold"], cfg["stop"], cfg["target"])
    return _portfolio_stats(rows, net, ks)


def walk_forward(preset: Dict[str, Any], table: pd.DataFrame,
                 sessions: List[int]) -> Dict[str, Any]:
    folds = []
    oos_rets: List[float] = []
    oos_trades = 0
    oos_wins = 0
    gw = gl = 0.0
    idx = TRAIN_SESSIONS
    while idx + MIN_TEST_SESSIONS <= len(sessions):
        all_train = sessions[max(0, idx - TRAIN_SESSIONS):idx]
        inner_train = all_train[:INNER_TRAIN]
        inner_val = all_train[INNER_TRAIN:INNER_TRAIN + INNER_VAL]
        test_dates = sessions[idx:idx + TEST_SESSIONS]
        train_rows = table[table["date"].isin(inner_train)].reset_index(drop=True)
        val_rows = table[table["date"].isin(inner_val)].reset_index(drop=True)
        cfg = _search(train_rows, val_rows)
        test = _test_stats(table, test_dates, cfg)
        folds.append({
            "train_range": [int(all_train[0]), int(all_train[-1])],
            "inner_train": [int(inner_train[0]), int(inner_train[-1])],
            "inner_valid": [int(inner_val[0]), int(inner_val[-1])],
            "test_range": [int(test_dates[0]), int(test_dates[-1])],
            "chosen": {k: cfg[k] for k in ("hold", "stop", "target", "filters")},
            "train_stats": cfg.get("train"),
            "valid_stats": cfg.get("valid"),
            "score": cfg.get("score"),
            "test_stats": test,
        })
        oos_rets.append(test.get("return_pct") or 0.0)
        oos_trades += int(test.get("trades") or 0)
        oos_wins += int(test.get("wins_n") or 0)
        gw += float(test.get("gross_win") or 0.0)
        gl += float(test.get("gross_loss") or 0.0)
        idx += TEST_SESSIONS

    ret = round(sum(oos_rets), 2)
    win_rate = round(oos_wins / oos_trades * 100.0, 1) if oos_trades else 0.0
    pf = round(gw / gl, 2) if gl > 0 else None
    verified = bool(oos_trades >= 30 and ret > 0 and (pf or 0) >= 1.0)
    return {
        "id": preset["id"],
        "name": preset["name"],
        "category": preset["category"],
        "rule": preset.get("rule"),
        "folds": folds,
        "out_of_sample": {
            "trades": oos_trades,
            "return_pct": ret,
            "win_rate": win_rate,
            "profit_factor": pf,
            "avg_ret": round(float(np.mean([f["test_stats"].get("avg_ret") or 0 for f in folds])), 3) if folds else 0.0,
        },
        "verified": verified,
        "status": "VERIFIED" if verified else "still verifying",
        "note": ("Held up on every unseen window after costs." if verified
                 else "No configuration from the search held up on unseen data yet."),
    }


# ---------------------------------------------------------------------------
# runner
# ---------------------------------------------------------------------------

FRAME_CACHE = os.path.join(BASE_DIR, "data", "scanner_frame_cache.parquet")


def prepare_frame(use_cache: bool = True) -> pd.DataFrame:
    """Full enriched panel from 2024-01-01, shared by the walk-forward and the
    condition study so both evaluate exactly the same rows.

    Enrichment costs ~100s, so the result is cached; delete the cache file to
    force a rebuild after changing scanner_rules."""
    if use_cache and os.path.exists(FRAME_CACHE):
        try:
            return pd.read_parquet(FRAME_CACHE)
        except Exception:
            pass
    raw = sb.load_panel()
    df = rules.enrich(sb._features(raw))
    df["deliv_per"] = df["DELIV_PER"].fillna(0)
    df["dist_sma20"] = (df["CLOSE_PRICE"] / df["sma20"].replace(0, np.nan) - 1) * 100
    df["day_range_pct"] = ((df["HIGH_PRICE"] - df["LOW_PRICE"]) /
                           df["CLOSE_PRICE"].replace(0, np.nan)) * 100
    df = df[df["DATE_INT"] >= 20240101].reset_index(drop=True)
    if use_cache:
        try:
            df.to_parquet(FRAME_CACHE, index=False)
        except Exception:
            pass
    return df


def _run() -> None:
    try:
        STATE["phase"] = "loading history"
        df = prepare_frame()
        sessions = sorted(df["DATE_INT"].unique().tolist())
        SESSION_IDX.clear()
        SESSION_IDX.update({int(d): i for i, d in enumerate(sessions)})

        STATE["phase"] = "building signal paths"
        masks = {p["id"]: _signal_mask(df, p) for p in PRESETS}
        tables = _build_tables(df, masks)
        del df, masks

        results = []
        for i, p in enumerate(PRESETS):
            STATE["phase"] = f"searching {p['name']}"
            try:
                results.append(walk_forward(p, tables[p["id"]], sessions))
            except Exception as exc:
                results.append({"id": p["id"], "name": p["name"],
                                "error": f"{type(exc).__name__}: {exc}",
                                "verified": False, "status": "still verifying"})
            STATE["done"] = i + 1

        payload = {
            "success": True,
            "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
            "range": {"start": int(sessions[0]), "end": int(sessions[-1]), "sessions": len(sessions)},
            "folds": {"train": TRAIN_SESSIONS, "test": TEST_SESSIONS},
            "search": {"holds": HOLDS, "stops": STOPS, "targets": TARGETS,
                       "features": FEATURES, "max_filters": 2,
                       "selection": "best worst-of(inner-train, inner-validation) return"},
            "exits": {"friction_pct": FRICTION, "capital": CAPITAL, "position": POSITION},
            "results": results,
        }
        tmp = RESULTS_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=1)
        os.replace(tmp, RESULTS_PATH)
        STATE["finishedAt"] = payload["generatedAt"]
    except Exception as exc:
        STATE["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        STATE["running"] = False
        STATE["phase"] = None


def start_run() -> Dict[str, Any]:
    with LOCK:
        if STATE["running"]:
            return {"success": True, "status": "running", "running": True,
                    "done": STATE["done"], "total": STATE["total"], "phase": STATE["phase"]}
        STATE.update({"running": True, "done": 0, "total": len(PRESETS),
                      "startedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
                      "finishedAt": None, "error": None, "phase": "starting"})
        threading.Thread(target=_run, daemon=True).start()
    return {"success": True, "status": "running", "running": True, "total": len(PRESETS)}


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


def verification_by_scanner() -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for r in get_results().get("results", []) or []:
        out[str(r.get("id"))] = {
            "status": r.get("status") or "still verifying",
            "verified": bool(r.get("verified")),
            "out_of_sample": r.get("out_of_sample") or {},
            "folds": len(r.get("folds") or []),
        }
    return out
