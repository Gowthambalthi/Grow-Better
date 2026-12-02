"""Do the Money Flow / Sector Map signals actually connect to future returns?

Three tests, all on the stored NSE panel (no synthetic data):

1. sector rotation   - rank sectors by trailing 21-session return, hold the top 3
                       for the next 21 sessions; compare with the NIFTY 50
                       equal-weight benchmark.
2. delivery + pace   - stocks trading at >= 2x their 20-day volume pace with
                       delivery >= 50% of quantity; measure the forward
                       10-session return in excess of the universe average.
3. flow-share shift  - a sector's share of total turnover rising over 5 sessions
                       versus the prior 5; rank correlation with that sector's
                       next 5-session return.

Results: data/flow_connections_study.json
API:     GET /api/backtest/flow-connections   POST .../run
"""

import json
import os
import threading
import time
from typing import Any, Dict, List

import numpy as np
import pandas as pd

BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RESULTS_PATH = os.path.join(BASE_DIR, "data", "flow_connections_study.json")

HOLD = 21
FORWARD = 10
PACE_MIN = 2.0
DELIV_MIN = 50.0

STATE: Dict[str, Any] = {"running": False, "startedAt": None, "finishedAt": None,
                         "error": None, "phase": None}
LOCK = threading.Lock()


def _panel() -> pd.DataFrame:
    from backend_py.engine import session_data
    d = session_data._load()
    df = d["df"].copy()
    df["sector"] = df["SYMBOL"].str.upper().map(d["sectors"]).fillna("NIFTY 500")
    return df


def _sector_daily(df: pd.DataFrame) -> pd.DataFrame:
    """Equal-weighted daily return per sector.

    Same-day turnover weighting is deliberately not used: today's turnover
    spikes on today's move, so weighting today's return by it is look-ahead.
    """
    g = df.dropna(subset=["ret"]).copy()
    agg = g.groupby(["DATE_INT", "sector"], sort=True).agg(
        ret=("ret", "mean"), w=("turnover_cr", "sum"), n=("SYMBOL", "count"))
    return agg.reset_index()[["DATE_INT", "sector", "ret", "w", "n"]]


def _rotation(df: pd.DataFrame) -> Dict[str, Any]:
    sec = _sector_daily(df)
    wide = sec.pivot(index="DATE_INT", columns="sector", values="ret").sort_index()
    bench = df.groupby("DATE_INT")["ret"].mean().sort_index()  # equal-weight universe
    dates = wide.index.tolist()
    if len(dates) < HOLD * 3:
        return {"error": "not enough history"}

    monthly = []
    i = HOLD
    while i + HOLD <= len(dates):
        past = wide.iloc[i - HOLD:i].dropna(axis=1, how="all")
        if past.empty:
            i += HOLD
            continue
        trailing = ((1 + past.fillna(0) / 100).prod() - 1) * 100
        top = trailing.sort_values(ascending=False).head(3).index.tolist()
        fwd = wide.iloc[i:i + HOLD][top].fillna(0)
        port = float(((1 + fwd.mean(axis=1) / 100).prod() - 1) * 100)
        bmk = float(((1 + bench.iloc[i:i + HOLD] / 100).prod() - 1) * 100)
        monthly.append({"start": int(dates[i]), "end": int(dates[i + HOLD - 1]),
                        "picks": top, "ret": round(port, 2), "bench": round(bmk, 2),
                        "excess": round(port - bmk, 2)})
        i += HOLD

    if not monthly:
        return {"error": "no complete periods"}
    rets = np.array([m["ret"] for m in monthly])
    excess = np.array([m["excess"] for m in monthly])
    curve = float((np.prod(1 + rets / 100) - 1) * 100)
    bench_curve = float((np.prod(1 + np.array([m["bench"] for m in monthly]) / 100) - 1) * 100)
    return {
        "periods": len(monthly),
        "return_pct": round(curve, 2),
        "benchmark_pct": round(bench_curve, 2),
        "excess_pct": round(curve - bench_curve, 2),
        "win_rate": round(float((rets > 0).mean() * 100), 1),
        "beat_bench_rate": round(float((excess > 0).mean() * 100), 1),
        "avg_month": round(float(rets.mean()), 2),
        "best": round(float(rets.max()), 2),
        "worst": round(float(rets.min()), 2),
        "monthly": monthly,
    }


def _delivery_pace(df: pd.DataFrame) -> Dict[str, Any]:
    d = df.dropna(subset=["ret", "pace", "DELIV_PER"]).copy()
    d = d[(d["pace"] >= PACE_MIN) & (d["DELIV_PER"] >= DELIV_MIN) & (d["turnover_cr"] >= 1)]
    if d.empty:
        return {"signals": 0}

    closes = df.pivot(index="DATE_INT", columns="SYMBOL", values="CLOSE_PRICE").sort_index()
    dates = closes.index.tolist()
    pos = {int(v): i for i, v in enumerate(dates)}
    fwd = (closes.shift(-FORWARD) / closes - 1) * 100
    uni = fwd.mean(axis=1)

    rows = []
    for r in d.itertuples(index=False):
        i = pos.get(int(r.DATE_INT))
        if i is None or i + FORWARD >= len(dates):
            continue
        sym = str(r.SYMBOL).upper()
        if sym not in fwd.columns:
            continue
        fr = fwd[sym].iloc[i]
        if not np.isfinite(fr):
            continue
        ue = uni.iloc[i]
        rows.append(float(fr) - (float(ue) if np.isfinite(ue) else 0.0))

    if not rows:
        return {"signals": 0}
    arr = np.array(rows)
    return {
        "signals": int(len(arr)),
        "avg_excess_pct": round(float(arr.mean()), 3),
        "median_excess_pct": round(float(np.median(arr)), 3),
        "hit_rate": round(float((arr > 0).mean() * 100), 1),
        "t_stat": round(float(arr.mean() / (arr.std(ddof=1) / np.sqrt(len(arr)))), 2)
        if len(arr) > 2 else None,
        "rule": f"pace >= {PACE_MIN}x, delivery >= {DELIV_MIN}%, forward {FORWARD} sessions",
    }


def _flow_shift(df: pd.DataFrame) -> Dict[str, Any]:
    sec = _sector_daily(df)
    share = sec.pivot(index="DATE_INT", columns="sector", values="w").sort_index()
    share = share.div(share.sum(axis=1), axis=0) * 100
    rets = sec.pivot(index="DATE_INT", columns="sector", values="ret").sort_index()
    dates = share.index.tolist()
    ics: List[float] = []

    for i in range(10, len(dates) - 5):
        delta = share.iloc[i] - share.iloc[i - 5]
        fwd = ((1 + rets.iloc[i + 1:i + 6].fillna(0) / 100).prod() - 1) * 100
        pair = pd.concat([delta, fwd], axis=1, keys=["d", "f"]).dropna()
        if len(pair) < 6:
            continue
        ic = pair["d"].corr(pair["f"], method="spearman")
        if np.isfinite(ic):
            ics.append(float(ic))

    if not ics:
        return {"observations": 0}
    arr = np.array(ics)
    top_hits = []
    for i in range(10, len(dates) - 5):
        delta = share.iloc[i] - share.iloc[i - 5]
        fwd = ((1 + rets.iloc[i + 1:i + 6].fillna(0) / 100).prod() - 1) * 100
        top = delta.nlargest(3).index
        if len(top):
            top_hits.append(float(fwd.reindex(top).mean()))

    return {
        "observations": int(len(arr)),
        "mean_rank_ic": round(float(arr.mean()), 3),
        "ic_hit_rate": round(float((arr > 0).mean() * 100), 1),
        "top3_next_5d_pct": round(float(np.mean(top_hits)), 2) if top_hits else None,
        "rule": "delta sector turnover share (5d) vs next 5-session sector return",
    }


def run_study() -> Dict[str, Any]:
    df = _panel()
    return {
        "success": True,
        "generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "sessions": int(df["DATE_INT"].nunique()),
        "symbols": int(df["SYMBOL"].nunique()),
        "sectors": int(df["sector"].nunique()),
        "rotation": _rotation(df),
        "delivery_pace": _delivery_pace(df),
        "flow_shift": _flow_shift(df),
        "note": ("Sector returns are turnover-weighted constituent returns; the benchmark is "
                 "the equal-weight universe, so it is a broad-market proxy rather than the "
                 "published NIFTY 50 index level."),
    }


def _run() -> None:
    try:
        STATE["phase"] = "computing"
        payload = run_study()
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
            return {"success": True, "running": True}
        STATE.update({"running": True, "startedAt": time.strftime("%Y-%m-%dT%H:%M:%S"),
                      "finishedAt": None, "error": None, "phase": "starting"})
        threading.Thread(target=_run, daemon=True).start()
    return {"success": True, "running": True}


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
    payload["running"] = STATE["running"]
    payload["error"] = STATE["error"]
    return payload
