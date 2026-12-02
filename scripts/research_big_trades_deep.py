"""Deep Study of TradingView 'Big Trades' Strategies on 1,006 NSE Stocks.

Studies 10 distinct Big Trades / Whale / Absorption / Intrabar Volume Cluster /
Delivery-Turnover Spike / Volume Profile VWAP / Footprint Bubble strategies:
  1. bt_whale_zscore_absorption    (Whale Vol Z >= 2.0 + IBS >= 0.55 + Deliv >= 50%)
  2. bt_whale_zscore_3sigma        (Extreme 3-Sigma Whale Print)
  3. bt_intrabar_cluster_imbalance (RVOL >= 1.8 + Aggressive Buy Cluster IBS >= 0.70)
  4. bt_absorption_lower_wick      (Passive Limit-Bid Absorption: RVOL >= 1.8 + Long Lower Wick + High Deliv)
  5. bt_auto_footprint_stacked     (3D Rising CVD + RVOL >= 1.6 + IBS >= 0.60 + Stage 2)
  6. bt_big_trade_pct_heatmap      (Delivery Turnover >= 2.2x 20D Avg + Deliv >= 55%)
  7. bt_big_trade_vp_poc_break     (Break above 20D Anchored VWAP + RVOL >= 1.8 + Deliv >= 50%)
  8. bt_big_trade_squeeze_release  (Volatility Squeeze + Whale Vol Z >= 1.8)
  9. bt_big_trade_pullback_dip     (Stage 2 20DMA Pullback + Big Trade Deliv >= 52%)
 10. bt_big_trade_52w_high_whale   (Near 52W High + Sector + Fund + Whale Vol Z >= 1.5)

Evaluated Train (2024-01-01..2025-05-31) vs OOS (2025-06-01..2026-11-23) with 0.28% friction.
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
    "big_trades_deep_study.json",
)


def main():
    print("Loading 1,006-stock panel for Big Trades Deep Study...")
    df = pd.read_parquet(PANEL_PATH)
    df = df.sort_values(["SYMBOL", "DATE_INT"]).reset_index(drop=True)
    df = sb._features(df)
    df = sr.enrich(df)

    sym = df["SYMBOL"]
    g = df.groupby("SYMBOL", group_keys=False)
    close = df["CLOSE_PRICE"]
    open_px = df["OPEN_PRICE"]
    high = df["HIGH_PRICE"]
    low = df["LOW_PRICE"]
    vol = df["TTL_TRD_QNTY"]
    df["deliv"] = df["DELIV_PER"].fillna(0.0)
    df["liq"] = sr._liquidity(df)

    rng = (high - low).replace(0, np.nan)
    ibs = ((close - low) / rng).fillna(0.5).clip(0.0, 1.0)
    lower_wick = (np.minimum(open_px, close) - low) / rng

    # Volume Z-score
    vol_m20 = vol.groupby(sym).rolling(20, min_periods=10).mean().reset_index(level=0, drop=True).sort_index()
    vol_s20 = vol.groupby(sym).rolling(20, min_periods=10).std().reset_index(level=0, drop=True).sort_index()
    vol_z = ((vol - vol_m20) / vol_s20.replace(0, np.nan)).fillna(0.0)

    # Delivery Volume / Turnover Ratio (purest NSE Big Trade institutional proxy)
    deliv_qty = vol * (df["deliv"] / 100.0)
    deliv_m20 = deliv_qty.groupby(sym).rolling(20, min_periods=10).mean().reset_index(level=0, drop=True).sort_index()
    deliv_rvol = (deliv_qty / deliv_m20.replace(0, np.nan)).fillna(0.0)

    # 3D CVD
    bar_delta = (2.0 * ibs - 1.0) * vol
    cvd_3d = bar_delta.groupby(sym).rolling(3, min_periods=2).sum().reset_index(level=0, drop=True).sort_index()
    cvd_rising = (cvd_3d > 0) & (cvd_3d > cvd_3d.groupby(sym).shift(2))

    # 20D Anchored VWAP proxy
    tp = (high + low + close) / 3.0
    tpv20 = (tp * vol).groupby(sym).rolling(20, min_periods=10).sum().reset_index(level=0, drop=True).sort_index()
    vol20 = vol.groupby(sym).rolling(20, min_periods=10).sum().reset_index(level=0, drop=True).sort_index()
    vwap20 = tpv20 / vol20.replace(0, np.nan)
    vwap_break = (close > vwap20) & (g["CLOSE_PRICE"].shift(1) <= vwap20.groupby(sym).shift(1))

    # Volatility Squeeze
    tr = np.maximum(high - low, np.maximum((high - df["prev_close"]).abs(), (low - df["prev_close"]).abs()))
    tr_pct = (tr / close.replace(0, np.nan)) * 100.0
    atr10_pct = tr_pct.groupby(sym).rolling(10, min_periods=5).mean().reset_index(level=0, drop=True).sort_index()
    atr30_pct = tr_pct.groupby(sym).rolling(30, min_periods=15).mean().reset_index(level=0, drop=True).sort_index()
    squeeze = atr10_pct < (atr30_pct * 0.80)

    trend_up = (close > df["sma50"]) & (df["sma50"] > df["sma200"]) & (df["sma200_slope"] > 0)

    strategies = [
        ("bt_whale_zscore_absorption", df["liq"] & trend_up & (vol_z >= 2.0) & (ibs >= 0.55) & (df["deliv"] >= 50.0) & (df["sector_alpha_21d"] > 0.0) & (df["fund_score"] >= 55.0), 12, 7.0, 10.0),
        ("bt_whale_zscore_3sigma", df["liq"] & (close > df["sma50"]) & (vol_z >= 3.0) & (ibs >= 0.50) & (df["deliv"] >= 48.0), 12, 7.0, 10.0),
        ("bt_intrabar_cluster_imbalance", df["liq"] & (close > df["sma50"]) & (df["rvol"] >= 1.8) & (ibs >= 0.70) & (df["deliv"] >= 50.0) & (df["sector_alpha_21d"] > 0.0), 12, 7.0, 10.0),
        ("bt_absorption_lower_wick", df["liq"] & (close > df["sma50"]) & (df["rvol"] >= 1.8) & (lower_wick >= 0.45) & (ibs >= 0.55) & (df["deliv"] >= 52.0), 12, 7.0, 10.0),
        ("bt_auto_footprint_stacked", df["liq"] & trend_up & cvd_rising & (df["rvol"] >= 1.6) & (ibs >= 0.60) & (df["deliv"] >= 50.0) & (df["fund_score"] >= 58.0), 15, 7.0, 12.0),
        ("bt_big_trade_pct_heatmap", df["liq"] & (close > df["sma50"]) & (deliv_rvol >= 2.2) & (df["deliv"] >= 55.0) & (ibs >= 0.55) & (df["sector_alpha_21d"] > 0.0) & (df["fund_score"] >= 58.0), 15, 7.0, 12.0),
        ("bt_big_trade_vp_poc_break", df["liq"] & (close > df["sma50"]) & vwap_break & (df["rvol"] >= 1.8) & (df["deliv"] >= 50.0) & (ibs >= 0.60) & (df["sector_alpha_21d"] > 0.0), 15, 7.0, 12.0),
        ("bt_big_trade_squeeze_release", df["liq"] & (close > df["sma50"]) & squeeze & (vol_z >= 1.8) & (ibs >= 0.60) & (df["deliv"] >= 48.0), 15, 7.0, 12.0),
        ("bt_big_trade_pullback_dip", df["liq"] & trend_up & (close <= df["sma20"] * 1.02) & (close >= df["sma20"] * 0.95) & (df["rvol"] >= 1.6) & (df["deliv"] >= 52.0) & (ibs >= 0.55) & (df["fund_score"] >= 58.0), 15, 7.0, 10.0),
        ("bt_big_trade_52w_high_whale", df["liq"] & trend_up & (close >= df["high252"] * 0.92) & (vol_z >= 1.5) & (df["deliv"] >= 48.0) & (ibs >= 0.55) & (df["sector_alpha_21d"] > 0.0) & (df["fund_score"] >= 60.0), 15, 7.0, 12.0),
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
    print(f"\nSaved {len(ranked)} Big Trades study results to {OUT_PATH}")


if __name__ == "__main__":
    main()
