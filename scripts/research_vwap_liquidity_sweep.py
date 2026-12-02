"""VWAP & Liquidity Sweep Strategy Research across 1,006 NSE Stocks.

Tests 10 distinct Liquidity Sweep (ICT Stop Hunt & Reclaim) and VWAP / Anchored
VWAP strategies across:
  - Universe: 1,006 liquid NSE stocks
  - Train: 2024-01-01 .. 2025-05-31
  - OOS Holdout: 2025-06-01 .. 2026-11-23
  - Friction: 0.28% round-trip Zerodha delivery cost
"""

import json
import os
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from backend_py.engine import scanner_backtest as sb
from backend_py.engine import scanner_rules as sr
from scripts.research_multifactor_strategies import (
    PANEL_PATH, TRAIN_END, OOS_START, simulate_trades
)

OUT_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "vwap_liquidity_sweep_study.json",
)


def main():
    print("Loading 1,006-stock panel for VWAP & Liquidity Sweep Study...")
    df = pd.read_parquet(PANEL_PATH)
    df = df.sort_values(["SYMBOL", "DATE_INT"]).reset_index(drop=True)
    df = sb._features(df)
    df = sr.enrich(df)

    sym = df["SYMBOL"]
    g = df.groupby("SYMBOL", group_keys=False)
    close = df["CLOSE_PRICE"]
    high = df["HIGH_PRICE"]
    low = df["LOW_PRICE"]
    vol = df["TTL_TRD_QNTY"]
    df["deliv"] = df["DELIV_PER"].fillna(0.0)
    df["liq"] = sr._liquidity(df)

    rng = (high - low).replace(0, np.nan)
    ibs = ((close - low) / rng).fillna(0.5).clip(0.0, 1.0)
    bar_delta = (2.0 * ibs - 1.0) * vol
    cvd_5d = bar_delta.groupby(sym).rolling(5, min_periods=2).sum().reset_index(level=0, drop=True).sort_index()
    cvd_rising = (cvd_5d > 0) & (cvd_5d > cvd_5d.groupby(sym).shift(3))

    # Prior swing lows (5D, 10D, 20D) for Liquidity Sweep detection
    low5_prev = low.groupby(sym).shift(1).groupby(sym).rolling(5, min_periods=3).min().reset_index(level=0, drop=True).sort_index()
    low10_prev = low.groupby(sym).shift(1).groupby(sym).rolling(10, min_periods=5).min().reset_index(level=0, drop=True).sort_index()
    low20_prev = low.groupby(sym).shift(1).groupby(sym).rolling(20, min_periods=10).min().reset_index(level=0, drop=True).sort_index()

    # 20D and 50D Rolling Anchored VWAP + 20D VWAP Standard Deviation Bands
    tp = (high + low + close) / 3.0
    tpv20 = (tp * vol).groupby(sym).rolling(20, min_periods=10).sum().reset_index(level=0, drop=True).sort_index()
    vol20 = vol.groupby(sym).rolling(20, min_periods=10).sum().reset_index(level=0, drop=True).sort_index()
    vwap20 = tpv20 / vol20.replace(0, np.nan)

    tpv50 = (tp * vol).groupby(sym).rolling(50, min_periods=25).sum().reset_index(level=0, drop=True).sort_index()
    vol50 = vol.groupby(sym).rolling(50, min_periods=25).sum().reset_index(level=0, drop=True).sort_index()
    vwap50 = tpv50 / vol50.replace(0, np.nan)

    vwap_sd20 = (tp - vwap20).groupby(sym).rolling(20, min_periods=10).std().reset_index(level=0, drop=True).sort_index()

    trend_up = (close > df["sma50"]) & (df["sma50"] > df["sma200"]) & (df["sma200_slope"] > 0)

    strategies = [
        # Liquidity Sweeps
        (
            "liq_sweep_20d_low_reclaim",
            df["liq"] & (close > df["sma200"]) & (low < low20_prev) & (close > low20_prev)
            & (ibs >= 0.55) & (df["deliv"] >= 45.0) & (df["fund_score"] >= 55.0),
            12, 7.0, 10.0,
        ),
        (
            "liq_sweep_10d_low_inst",
            df["liq"] & trend_up & (low < low10_prev) & (close > low10_prev)
            & (ibs >= 0.50) & (df["sector_alpha_21d"] > 0.0) & (df["fund_score"] >= 58.0) & (df["deliv"] >= 45.0),
            15, 7.0, 10.0,
        ),
        (
            "liq_sweep_avwap_reclaim",
            df["liq"] & (close > df["sma50"]) & (low < low10_prev) & (close > vwap20)
            & (ibs >= 0.55) & (df["deliv"] >= 48.0) & (df["fund_score"] >= 58.0),
            15, 7.0, 10.0,
        ),
        # VWAP Strategies
        (
            "vwap_20d_pullback_bounce",
            df["liq"] & trend_up & (low <= vwap20 * 1.005) & (close > vwap20)
            & (close > df["prev_close"]) & (ibs >= 0.55)
            & (df["sector_alpha_21d"] > 0.0) & (df["fund_score"] >= 60.0) & (df["deliv"] >= 45.0),
            15, 7.0, 10.0,
        ),
        (
            "vwap_sd_lower_band_reversion",
            df["liq"] & trend_up & (close <= vwap20 - 1.5 * vwap_sd20)
            & (ibs >= 0.45) & (df["fund_score"] >= 58.0) & (df["deliv"] >= 45.0),
            12, 7.0, 8.0,
        ),
        (
            "vwap_50d_institutional_reclaim",
            df["liq"] & (close > df["sma200"]) & (low <= vwap50 * 1.01) & (close > vwap50)
            & (df["rvol"] >= 1.4) & (df["deliv"] >= 50.0) & (df["sector_alpha_21d"] > 0.0) & (df["fund_score"] >= 58.0),
            15, 7.0, 12.0,
        ),
        (
            "vwap_breakout_whale_deliv",
            df["liq"] & (close > df["sma50"]) & (close > vwap20) & (g["CLOSE_PRICE"].shift(1) <= vwap20.groupby(sym).shift(1))
            & (df["rvol"] >= 1.6) & (df["deliv"] >= 50.0) & (ibs >= 0.60) & (df["sector_alpha_21d"] > 0.0) & (df["fund_score"] >= 60.0),
            15, 7.0, 12.0,
        ),
        (
            "vwap_52w_high_avwap_pullback",
            df["liq"] & trend_up & (close >= df["high252"] * 0.90)
            & (low <= vwap20 * 1.01) & (close >= vwap20 * 0.99)
            & (ibs >= 0.50) & (df["fund_score"] >= 60.0) & (df["deliv"] >= 45.0),
            15, 7.0, 12.0,
        ),
        (
            "vwap_cvd_delta_confluence",
            df["liq"] & trend_up & (close > vwap20) & (close <= vwap20 * 1.03)
            & cvd_rising & (df["sector_alpha_21d"] > 0.0) & (df["fund_score"] >= 60.0) & (df["deliv"] >= 48.0),
            15, 7.0, 10.0,
        ),
        (
            "vwap_sweep_combo_banger",
            df["liq"] & trend_up & (low < np.minimum(low5_prev, vwap20)) & (close > vwap20)
            & (ibs >= 0.50) & (df["sector_alpha_21d"] > 0.0) & (df["fund_score"] >= 58.0) & (df["deliv"] >= 45.0),
            15, 7.0, 10.0,
        ),
    ]

    results = []
    for name, mask, hold, sl, tp in strategies:
        tr = simulate_trades(df, mask, hold, sl, tp, 20240101, TRAIN_END)
        oos = simulate_trades(df, mask, hold, sl, tp, OOS_START, 20261123)
        row = {"id": name, "hold": hold, "sl": sl, "tp": tp, "train": tr, "oos": oos}
        results.append(row)
        print(
            f"{name:30s} | "
            f"TR: n={tr['trades']:3d} WR={tr['win_rate']:5.1f}% PF={tr['pf']:4.2f} E={tr['exp_r']:+.3f} | "
            f"OOS: n={oos['trades']:3d} ({oos['calls_per_wk']:4.1f}/wk) WR={oos['win_rate']:5.1f}% "
            f"CI={oos['ci95']} PF={oos['pf']:4.2f} E={oos['exp_r']:+.3f} Avg={oos.get('avg_net_pct', 0.0):+.2f}%",
            flush=True,
        )

    ranked = sorted(
        results,
        key=lambda r: (r["train"]["exp_r"] > 0 and r["oos"]["exp_r"] > 0 and r["oos"]["trades"] >= 30, r["oos"]["exp_r"], r["oos"]["pf"]),
        reverse=True,
    )
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(ranked, f, indent=2)
    print(f"\nSaved {len(ranked)} VWAP & Liquidity Sweep results to {OUT_PATH}")


if __name__ == "__main__":
    main()
