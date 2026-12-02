"""Empirical Study: Chart Patterns + Volume Delta + Order Flow (3Y Daily + 1m Intraday Tape).

Compares every chart pattern ALONE vs WITH Order Flow & Delta confirmation
where price is moving UP, measuring:
  - Win Rate % + 95% Wilson Confidence Interval
  - Profit Factor & Expectancy E(R)
  - In-Sample (2024-01..2025-05) vs Out-of-Sample Holdout (2025-06..2026-11)
  - Real 1-minute intraday tape (data/ohlcv_1m_tape14/) 5m/15m pattern + TV 1m delta win rates.

Writes full JSON to: data/patterns_orderflow_delta_study.json
"""

import glob
import json
import math
import os
import sys
from typing import Any, Dict, List, Tuple

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from backend_py.engine import scanner_backtest as sb
from backend_py.engine import scanner_rules as sr
from scripts.research_multifactor_strategies import (
    PANEL_PATH, TRAIN_END, OOS_START, simulate_trades, wilson_ci
)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAPE_DIR = os.path.join(BASE_DIR, "data", "ohlcv_1m_tape14")
OUT_PATH = os.path.join(BASE_DIR, "data", "patterns_orderflow_delta_study.json")


def run_daily_pattern_study() -> List[Dict[str, Any]]:
    print("=== PART 1: 3-YEAR DAILY PATTERNS ALONE vs + ORDER FLOW / DELTA (1,005 NSE STOCKS) ===")
    df = pd.read_parquet(PANEL_PATH)
    df = df.sort_values(["SYMBOL", "DATE_INT"]).reset_index(drop=True)
    df = sb._features(df)
    df = sr.enrich(df)
    df["deliv"] = df["DELIV_PER"].fillna(0.0)
    df["liq"] = sr._liquidity(df)

    # Compute daily Order Flow & Delta proxies from OHLCV + Delivery
    rng = (df["HIGH_PRICE"] - df["LOW_PRICE"]).replace(0, np.nan)
    close_pos = ((df["CLOSE_PRICE"] - df["LOW_PRICE"]) / rng).fillna(0.5).clip(0.0, 1.0)
    # Bar delta = (2*close_pos - 1) * volume
    df["bar_delta"] = (2.0 * close_pos - 1.0) * df["TTL_TRD_QNTY"]
    df["delta_pct"] = (2.0 * close_pos - 1.0) * 100.0  # -100% to +100%

    # 5-day Cumulative Volume Delta (CVD) & slope
    df["cvd_5d"] = df.groupby("SYMBOL")["bar_delta"].rolling(5, min_periods=2).sum().reset_index(level=0, drop=True).sort_index()
    df["cvd_20d"] = df.groupby("SYMBOL")["bar_delta"].rolling(20, min_periods=5).sum().reset_index(level=0, drop=True).sort_index()
    df["cvd_rising"] = (df["cvd_5d"] > 0) & (df["cvd_5d"] > df.groupby("SYMBOL")["cvd_5d"].shift(3))

    # Order Flow Confirmations
    of_pos_delta = (df["delta_pct"] >= 30.0) & (df["CLOSE_PRICE"] > df["prev_close"])
    of_cvd_surge = of_pos_delta & df["cvd_rising"] & (df["rvol"] >= 1.3) & (df["deliv"] >= 42.0)
    of_full_confluence = of_cvd_surge & (df["sector_alpha_21d"] > 0.0) & (df["fund_score"] >= 55.0)

    patterns = [
        ("VCP", "pat_vcp"),
        ("Pocket Pivot", "pat_pocket"),
        ("Cup & Handle", "pat_cup"),
        ("Bull Flag", "pat_flag"),
        ("Flat Base", "pat_flat"),
        ("Triangle", "pat_triangle"),
        ("50D Breakout", "pat_breakout"),
        ("Stage 2 Pullback", "pat_pullback"),
        ("Reversal", "pat_reversal"),
    ]

    results = []
    # Compare on OOS Holdout (2025-06..2026-11) + Full 3Y
    for pname, col in patterns:
        pat_sig = df["liq"] & df[col].fillna(False)
        pat_of = pat_sig & of_cvd_surge
        pat_full = pat_sig & of_full_confluence

        # Hold=15d, SL=6%, TP=12% (1:2 R:R)
        base_oos = simulate_trades(df, pat_sig, 15, 6.0, 12.0, OOS_START, 20261123, max_per_day=2)
        of_oos = simulate_trades(df, pat_of, 15, 6.0, 12.0, OOS_START, 20261123, max_per_day=2)
        full_oos = simulate_trades(df, pat_full, 15, 6.0, 12.0, OOS_START, 20261123, max_per_day=2)
        full_tr = simulate_trades(df, pat_full, 15, 6.0, 12.0, 20240101, TRAIN_END, max_per_day=2)

        print(f"\n[{pname}] (15D, SL=6%, TP=12%)")
        print(f"  Pattern Alone (OOS):          N={base_oos['trades']:3d} | WR={base_oos['win_rate']:5.1f}% {base_oos['ci95']} | PF={base_oos['pf']:4.2f} | E(R)={base_oos['exp_r']:+.3f}")
        print(f"  + Delta & OrderFlow (OOS):    N={of_oos['trades']:3d} | WR={of_oos['win_rate']:5.1f}% {of_oos['ci95']} | PF={of_oos['pf']:4.2f} | E(R)={of_oos['exp_r']:+.3f}")
        print(f"  + Delta/OF + Sector/Fund OOS: N={full_oos['trades']:3d} | WR={full_oos['win_rate']:5.1f}% {full_oos['ci95']} | PF={full_oos['pf']:4.2f} | E(R)={full_oos['exp_r']:+.3f}")
        print(f"  + Delta/OF + Sector/Fund TRN: N={full_tr['trades']:3d} | WR={full_tr['win_rate']:5.1f}% {full_tr['ci95']} | PF={full_tr['pf']:4.2f} | E(R)={full_tr['exp_r']:+.3f}")

        results.append({
            "pattern": pname,
            "alone_oos": base_oos,
            "with_delta_of_oos": of_oos,
            "with_of_sector_fund_oos": full_oos,
            "with_of_sector_fund_train": full_tr,
        })
    return results


def run_intraday_1m_orderflow_study(max_files: int = 300) -> Dict[str, Any]:
    print(f"\n=== PART 2: REAL 1-MINUTE INTRADAY TAPE ORDER FLOW PATTERNS ({max_files} NSE STOCKS) ===")
    files = sorted(glob.glob(os.path.join(TAPE_DIR, "*.json")))[:max_files]
    setups: Dict[str, List[float]] = {
        "5m_breakout_pos_delta": [],
        "5m_poc_absorption_up": [],
        "5m_cvd_surge_pullback": [],
        "5m_big_trade_breakout": [],
    }
    friction = 0.08  # Intraday Zerodha friction (~0.07-0.08% round trip)

    for fp in files:
        try:
            raw = json.load(open(fp, "r", encoding="utf-8")).get("candles") or []
            if len(raw) < 150:
                continue
            # Build 1m df
            df1 = pd.DataFrame(raw, columns=["dt", "o", "h", "l", "c", "v"])
            df1["dt"] = pd.to_datetime(df1["dt"])
            df1 = df1.sort_values("dt").reset_index(drop=True)
            # TradingView Volume delta Time 1 polarity on 1m bars
            prev_c = df1["c"].shift(1)
            sign = np.where(df1["c"] > df1["o"], 1, np.where(df1["c"] < df1["o"], -1, np.where(df1["c"] > prev_c, 1, -1)))
            df1["delta"] = sign * df1["v"]
            df1["buy_v"] = np.where(sign > 0, df1["v"], 0)
            df1["sell_v"] = np.where(sign < 0, df1["v"], 0)

            # Resample to 5m bars
            df1 = df1.set_index("dt")
            b5 = df1.resample("5min").agg({
                "o": "first", "h": "max", "l": "min", "c": "last",
                "v": "sum", "delta": "sum", "buy_v": "sum", "sell_v": "sum"
            }).dropna()
            b5 = b5[b5["v"] > 0].copy()
            if len(b5) < 40:
                continue

            b5["date"] = b5.index.date
            b5["cvd"] = b5.groupby("date")["delta"].cumsum()
            b5["vwap"] = (b5["c"] * b5["v"]).groupby(b5["date"]).cumsum() / b5["v"].groupby(b5["date"]).cumsum()
            b5["vol20"] = b5["v"].shift(1).rolling(20, min_periods=5).mean()
            b5["rvol"] = b5["v"] / b5["vol20"].replace(0, np.nan)
            b5["hi10"] = b5["h"].shift(1).rolling(10, min_periods=5).max()
            b5["lo10"] = b5["l"].shift(1).rolling(10, min_periods=5).min()
            b5["delta_ratio"] = b5["delta"] / b5["v"].replace(0, np.nan)
            b5["cvd_prev3"] = b5.groupby("date")["cvd"].shift(3)

            # Evaluate next-bar open -> 6 bars (30 min) hold, SL=0.6%, TP=1.2%
            o_arr = b5["o"].to_numpy()
            h_arr = b5["h"].to_numpy()
            l_arr = b5["l"].to_numpy()
            c_arr = b5["c"].to_numpy()
            d_arr = b5["date"].to_numpy()

            sigs = {
                "5m_breakout_pos_delta": (b5["c"] > b5["hi10"]) & (b5["delta_ratio"] >= 0.35) & (b5["rvol"] >= 1.5) & (b5["c"] > b5["vwap"]),
                "5m_poc_absorption_up": (b5["l"] <= b5["vwap"] * 1.001) & (b5["c"] > b5["vwap"]) & (b5["c"] > b5["o"]) & (b5["delta_ratio"] >= 0.25) & (b5["rvol"] >= 1.3),
                "5m_cvd_surge_pullback": (b5["cvd"] > b5["cvd_prev3"]) & (b5["c"] > b5["vwap"]) & (b5["c"].shift(1) < b5["o"].shift(1)) & (b5["c"] > b5["o"]) & (b5["delta"] > 0),
                "5m_big_trade_breakout": (b5["rvol"] >= 2.2) & (b5["delta_ratio"] >= 0.45) & (b5["c"] > b5["o"]) & (b5["c"] >= b5["hi10"] * 0.998),
            }

            for sname, sseries in sigs.items():
                idxs = np.where(sseries.fillna(False).to_numpy())[0]
                last_exit = -1
                for i in idxs:
                    if i <= last_exit or i + 7 >= len(o_arr):
                        continue
                    if d_arr[i + 1] != d_arr[i]:
                        continue
                    entry = float(o_arr[i + 1])
                    if entry <= 0:
                        continue
                    sl = entry * (1.0 - 0.006)
                    tp = entry * (1.0 + 0.012)
                    ex = float(c_arr[min(i + 6, len(c_arr) - 1)])
                    ex_i = min(i + 6, len(c_arr) - 1)
                    for k in range(i + 1, ex_i + 1):
                        if d_arr[k] != d_arr[i]:
                            ex = float(c_arr[k - 1])
                            ex_i = k - 1
                            break
                        if l_arr[k] <= sl:
                            ex = sl
                            ex_i = k
                            break
                        if h_arr[k] >= tp:
                            ex = tp
                            ex_i = k
                            break
                    net = (ex / entry - 1.0) * 100.0 - friction
                    setups[sname].append(net)
                    last_exit = ex_i
        except Exception:
            continue

    summary = {}
    for sname, rets in setups.items():
        n = len(rets)
        if n == 0:
            summary[sname] = {"trades": 0, "win_rate": 0.0}
            continue
        wins = sum(1 for r in rets if r > 0)
        gw = sum(r for r in rets if r > 0)
        gl = abs(sum(r for r in rets if r <= 0))
        exp_r = float(np.mean(rets) / 0.6)
        summary[sname] = {
            "trades": n,
            "wins": wins,
            "win_rate": round(wins / n * 100.0, 2),
            "ci95": list(wilson_ci(wins, n)),
            "pf": round(gw / gl, 2) if gl > 0 else 9.99,
            "exp_r": round(exp_r, 3),
            "avg_net_pct": round(float(np.mean(rets)), 3),
        }
        print(f"  [{sname:24s}] N={n:4d} | WR={summary[sname]['win_rate']:5.1f}% {summary[sname]['ci95']} | PF={summary[sname]['pf']:4.2f} | E(R)={summary[sname]['exp_r']:+.3f}")
    return summary


def main():
    daily_res = run_daily_pattern_study()
    intraday_res = run_intraday_1m_orderflow_study(max_files=300)
    payload = {
        "daily_patterns_study": daily_res,
        "intraday_1m_orderflow_study": intraday_res,
    }
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    print(f"\nSaved full study to {OUT_PATH}")


if __name__ == "__main__":
    main()
