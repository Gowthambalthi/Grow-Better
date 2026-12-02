"""Global Strategy Tournament — Out-of-Sample Validation across 1,006 NSE Stocks.

Tests 16 famous TradingView Community, Institutional Order Flow (Big Trades /
Whale Anomaly / Absorption), Academic Quant (PEAD, 52W High, Dual Momentum),
Mean-Reversion (Connors RSI-2, IBS), and Volatility Contraction (VCP, Squeeze)
strategies on:
  - Universe: 1,006 liquid NSE stocks (data/scanner_backtest_panel.parquet)
  - Train: 2024-01-01 .. 2025-05-31
  - Out-of-Sample (OOS) Holdout: 2025-06-01 .. 2026-11-23
  - Friction: 0.28% round-trip Zerodha delivery cost
  - Metrics: Win Rate + 95% Wilson CI, Profit Factor, Expectancy E(R) + 95% CI,
             Avg Net %, Calls/Week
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
    "world_strategies_tournament.json",
)


def rsi_series(df: pd.DataFrame, period: int = 2) -> pd.Series:
    diff = df["CLOSE_PRICE"] - df.groupby("SYMBOL")["CLOSE_PRICE"].shift(1)
    gain = (
        diff.clip(lower=0)
        .groupby(df["SYMBOL"])
        .ewm(alpha=1.0 / period, min_periods=period, adjust=False)
        .mean()
        .reset_index(level=0, drop=True)
        .sort_index()
    )
    loss = (
        (-diff)
        .clip(lower=0)
        .groupby(df["SYMBOL"])
        .ewm(alpha=1.0 / period, min_periods=period, adjust=False)
        .mean()
        .reset_index(level=0, drop=True)
        .sort_index()
    )
    return 100.0 - (100.0 / (1.0 + gain / loss.replace(0, np.nan)))


def main():
    print("Loading 1,006-stock panel...")
    df = pd.read_parquet(PANEL_PATH)
    df = df.sort_values(["SYMBOL", "DATE_INT"]).reset_index(drop=True)
    df = sb._features(df)
    df = sr.enrich(df)

    g = df.groupby("SYMBOL", group_keys=False)
    df["deliv"] = df["DELIV_PER"].fillna(0.0)
    df["liq"] = sr._liquidity(df)

    # Core indicators
    df["rsi2"] = rsi_series(df, 2)
    rng = (df["HIGH_PRICE"] - df["LOW_PRICE"]).replace(0, np.nan)
    df["ibs"] = ((df["CLOSE_PRICE"] - df["LOW_PRICE"]) / rng).fillna(0.5).clip(0.0, 1.0)
    df["bar_delta"] = (2.0 * df["ibs"] - 1.0) * df["TTL_TRD_QNTY"]
    df["delta_pct"] = (2.0 * df["ibs"] - 1.0) * 100.0
    df["cvd_5d"] = g["bar_delta"].rolling(5, min_periods=2).sum().reset_index(level=0, drop=True).sort_index()
    df["cvd_rising"] = (df["cvd_5d"] > 0) & (df["cvd_5d"] > g["cvd_5d"].shift(3))

    # Volume Z-score (Big Trades Whale Detector proxy)
    vol_mean20 = g["TTL_TRD_QNTY"].rolling(20, min_periods=10).mean().reset_index(level=0, drop=True).sort_index()
    vol_std20 = g["TTL_TRD_QNTY"].rolling(20, min_periods=10).std().reset_index(level=0, drop=True).sort_index()
    df["vol_z"] = ((df["TTL_TRD_QNTY"] - vol_mean20) / vol_std20.replace(0, np.nan)).fillna(0.0)

    # Volatility Contraction (VCP) & Squeeze
    tr = np.maximum(
        df["HIGH_PRICE"] - df["LOW_PRICE"],
        np.maximum(
            (df["HIGH_PRICE"] - df["prev_close"]).abs(),
            (df["LOW_PRICE"] - df["prev_close"]).abs(),
        ),
    )
    df["tr_pct"] = (tr / df["CLOSE_PRICE"].replace(0, np.nan)) * 100.0
    df["atr10_pct"] = g["tr_pct"].rolling(10, min_periods=5).mean().reset_index(level=0, drop=True).sort_index()
    df["atr30_pct"] = g["tr_pct"].rolling(30, min_periods=15).mean().reset_index(level=0, drop=True).sort_index()
    df["vcp_tight"] = df["atr10_pct"] < (df["atr30_pct"] * 0.78)

    # Bollinger Band vs Keltner (Squeeze Momentum)
    bb_std20 = g["CLOSE_PRICE"].rolling(20, min_periods=15).std().reset_index(level=0, drop=True).sort_index()
    df["bb_upper"] = df["sma20"] + 2.0 * bb_std20
    df["bb_width"] = (4.0 * bb_std20) / df["sma20"].replace(0, np.nan)
    df["bb_width_min60"] = g["bb_width"].rolling(60, min_periods=30).min().reset_index(level=0, drop=True).sort_index()
    df["squeeze_on"] = g["bb_width"].shift(1) <= (g["bb_width_min60"].shift(1) * 1.15)

    # Chaikin Money Flow (20D)
    mfv = ((2.0 * df["CLOSE_PRICE"] - df["LOW_PRICE"] - df["HIGH_PRICE"]) / rng).fillna(0.0) * df["TTL_TRD_QNTY"]
    df["cmf20"] = (
        mfv.groupby(df["SYMBOL"]).rolling(20, min_periods=10).sum().reset_index(level=0, drop=True).sort_index()
        / vol_mean20.mul(20).replace(0, np.nan)
    ).fillna(0.0)

    # Pocket Pivot (up day, vol > max down-day vol of prior 10 days)
    down_vol = df["TTL_TRD_QNTY"].where(df["CLOSE_PRICE"] < df["prev_close"], 0.0)
    max_down_vol10 = (
        down_vol.groupby(df["SYMBOL"])
        .rolling(10, min_periods=5)
        .max()
        .shift(1)
        .reset_index(level=0, drop=True)
        .sort_index()
    )
    df["pocket_pivot"] = (df["CLOSE_PRICE"] > df["prev_close"]) & (df["TTL_TRD_QNTY"] > max_down_vol10)

    # 20D High breakout
    df["high20_prev"] = g["HIGH_PRICE"].shift(1).groupby(df["SYMBOL"]).rolling(20, min_periods=10).max().reset_index(level=0, drop=True).sort_index()

    trend_up = (df["CLOSE_PRICE"] > df["sma50"]) & (df["sma50"] > df["sma200"]) & (df["sma200_slope"] > 0)

    # Define 16 Global Strategies: (name, category, signal_mask, hold_days, sl_pct, tp_pct)
    strategies = [
        (
            "tv_big_trades_whale_absorption",
            "TradingView Big Trades / Whale",
            df["liq"] & trend_up & (df["vol_z"] >= 2.0) & (df["ibs"] >= 0.55)
            & (df["deliv"] >= 50.0) & (df["sector_alpha_21d"] > 0.0) & (df["fund_score"] >= 55.0),
            12, 7.0, 10.0,
        ),
        (
            "tv_big_trades_cluster_cvd",
            "TradingView Big Trades / Whale",
            df["liq"] & (df["CLOSE_PRICE"] > df["sma200"]) & (df["rvol"] >= 2.0)
            & df["cvd_rising"] & (df["deliv"] >= 50.0) & (df["fund_score"] >= 58.0),
            12, 7.0, 10.0,
        ),
        (
            "connors_rsi2_extreme",
            "Mean Reversion (Connors)",
            df["liq"] & (df["CLOSE_PRICE"] > df["sma200"]) & (df["rsi2"] <= 10.0)
            & (df["ibs"] <= 0.25) & (df["fund_score"] >= 55.0),
            7, 7.0, 6.0,
        ),
        (
            "connors_rsi2_sector_of",
            "Mean Reversion (Connors + Sector)",
            df["liq"] & trend_up & (df["rsi2"] <= 18.0)
            & (df["sector_rank"] <= 5) & (df["fund_score"] >= 60.0) & (df["deliv"] >= 45.0),
            12, 8.0, 8.0,
        ),
        (
            "ibs_52w_high_dip",
            "IBS + 52W High Leader",
            df["liq"] & trend_up & (df["CLOSE_PRICE"] >= df["high252"] * 0.88)
            & (df["ibs"] <= 0.20) & (df["fund_score"] >= 58.0),
            8, 6.0, 6.0,
        ),
        (
            "minervini_vcp_breakout",
            "Volatility Contraction (VCP)",
            df["liq"] & trend_up & df["vcp_tight"] & (df["CLOSE_PRICE"] > df["high20_prev"])
            & (df["rvol"] >= 1.5) & (df["deliv"] >= 45.0) & (df["fund_score"] >= 55.0),
            15, 7.0, 12.0,
        ),
        (
            "george_hwang_52w_high",
            "Academic 52W High Anchoring",
            df["liq"] & trend_up & (df["CLOSE_PRICE"] >= df["high252"] * 0.95)
            & (df["sector_alpha_21d"] > 0.0) & (df["fund_score"] >= 62.0) & (df["deliv"] >= 48.0),
            20, 8.0, 14.0,
        ),
        (
            "turtle_donchian_20",
            "Turtle 20D Breakout",
            df["liq"] & (df["CLOSE_PRICE"] > df["sma50"]) & (df["sma50"] > df["sma200"])
            & (df["CLOSE_PRICE"] > df["high20_prev"]) & (df["rvol"] >= 1.5) & (df["deliv"] >= 45.0),
            15, 8.0, 14.0,
        ),
        (
            "tv_squeeze_momentum",
            "TradingView Squeeze Momentum",
            df["liq"] & (df["CLOSE_PRICE"] > df["sma50"]) & df["squeeze_on"]
            & (df["CLOSE_PRICE"] > df["bb_upper"]) & (df["rvol"] >= 1.4) & (df["deliv"] >= 45.0),
            15, 7.0, 12.0,
        ),
        (
            "tv_supertrend_pullback",
            "Trend Pullback + Reversal",
            df["liq"] & trend_up & (df["sector_rank"] <= 6)
            & (df["CLOSE_PRICE"] <= df["sma20"] * 1.01) & (df["CLOSE_PRICE"] >= df["sma20"] * 0.95)
            & (df["CLOSE_PRICE"] > df["prev_close"]) & (df["ibs"] >= 0.60) & (df["deliv"] >= 48.0),
            15, 8.0, 10.0,
        ),
        (
            "pead_news_sector",
            "Academic PEAD (News + Sector)",
            df["liq"] & (df["has_material_news"] == 1) & (df["sector_alpha_21d"] > 0.0)
            & (df["CLOSE_PRICE"] > df["sma50"]) & (df["deliv"] >= 45.0),
            10, 6.0, 10.0,
        ),
        (
            "oner_pocket_pivot",
            "Institutional Pocket Pivot",
            df["liq"] & trend_up & df["pocket_pivot"]
            & (df["deliv"] >= 50.0) & (df["fund_score"] >= 58.0) & (df["sector_alpha_21d"] > 0.0),
            15, 7.0, 12.0,
        ),
        (
            "cmf_institutional_accum",
            "Chaikin Money Flow Accumulation",
            df["liq"] & trend_up & (df["cmf20"] >= 0.14)
            & (df["deliv"] >= 52.0) & (df["fund_score"] >= 60.0) & (df["ibs"] <= 0.45),
            15, 8.0, 10.0,
        ),
        (
            "dual_momentum_quality",
            "Dual Momentum + Quality",
            df["liq"] & trend_up & (df["perf3m"] >= 12.0)
            & (df["sector_rank"] <= 5) & (df["fund_score"] >= 65.0) & (df["ibs"] <= 0.40),
            20, 9.0, 15.0,
        ),
        (
            "world_alpha_confluence",
            "Multi-Factor Grand Confluence",
            df["liq"] & trend_up & (df["sector_rank"] <= 5) & (df["fund_score"] >= 60.0)
            & (df["deliv"] >= 48.0) & ((df["rsi2"] <= 20.0) | (df["ibs"] <= 0.25)) & df["cvd_rising"],
            12, 7.0, 8.0,
        ),
        (
            "baseline_raw_breakout",
            "Baseline (Naive Breakout)",
            df["liq"] & (df["CLOSE_PRICE"] > df["high20_prev"]) & (df["rvol"] >= 1.5),
            15, 8.0, 12.0,
        ),
    ]

    results = []
    for name, cat, mask, hold, sl, tp in strategies:
        tr = simulate_trades(df, mask, hold, sl, tp, 20240101, TRAIN_END)
        oos = simulate_trades(df, mask, hold, sl, tp, OOS_START, 20261123)
        row = {
            "id": name,
            "category": cat,
            "hold": hold,
            "sl": sl,
            "tp": tp,
            "train": tr,
            "oos": oos,
        }
        results.append(row)
        print(
            f"{name:32s} | "
            f"TR: n={tr['trades']:4d} WR={tr['win_rate']:5.1f}% PF={tr['pf']:4.2f} E(R)={tr['exp_r']:+.3f} | "
            f"OOS: n={oos['trades']:4d} ({oos['calls_per_wk']:4.1f}/wk) WR={oos['win_rate']:5.1f}% "
            f"CI={oos['ci95']} PF={oos['pf']:4.2f} E(R)={oos['exp_r']:+.3f} Avg={oos['avg_net_pct']:+.2f}%"
        )

    # Sort by OOS Profit Factor * sqrt(min(n, 200)) or OOS Expectancy (with n >= 30)
    ranked = sorted(
        results,
        key=lambda r: (r["oos"]["trades"] >= 30, r["oos"]["exp_r"], r["oos"]["pf"]),
        reverse=True,
    )
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(ranked, f, indent=2)
    print(f"\nSaved {len(ranked)} strategy results to {OUT_PATH}")


if __name__ == "__main__":
    main()
