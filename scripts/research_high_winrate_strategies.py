"""Research High-Win-Rate (60% - 75%+) Institutional Strategies (Train vs OOS Holdout).

Tests:
  1. Stage 2 Pullback + High Fundamentals + Sector Leader + RSI(2) Oversold Dip
  2. Institutional Delivery Absorption + Rising CVD + Stage 2
  3. Bull Flag / Pocket Pivot + Order Flow + Sector + Fundamentals
  4. Long-Term Quality Compounder (60D hold)
  5. Material News PEAD + Sector Alpha

Evaluates BOTH Train (2024-01-01..2025-05-31) and OOS Holdout (2025-06-01..2026-11-23)
with 0.28% Zerodha delivery friction, 95% Wilson CI, Profit Factor, and E(R).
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
    PANEL_PATH, TRAIN_END, OOS_START, simulate_trades, wilson_ci
)

OUT_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", "high_winrate_research.json")


def rsi_series(df: pd.DataFrame, period: int = 2) -> pd.Series:
    diff = df["CLOSE_PRICE"] - df.groupby("SYMBOL")["CLOSE_PRICE"].shift(1)
    gain = diff.clip(lower=0).groupby(df["SYMBOL"]).ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean().reset_index(level=0, drop=True).sort_index()
    loss = (-diff).clip(lower=0).groupby(df["SYMBOL"]).ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean().reset_index(level=0, drop=True).sort_index()
    return 100.0 - (100.0 / (1.0 + gain / loss.replace(0, np.nan)))


def main():
    df = pd.read_parquet(PANEL_PATH)
    df = df.sort_values(["SYMBOL", "DATE_INT"]).reset_index(drop=True)
    df = sb._features(df)
    df = sr.enrich(df)
    df["deliv"] = df["DELIV_PER"].fillna(0.0)
    df["liq"] = sr._liquidity(df)
    df["rsi2"] = rsi_series(df, 2)
    df["rsi5"] = rsi_series(df, 5)

    # Daily Order Flow & CVD
    rng = (df["HIGH_PRICE"] - df["LOW_PRICE"]).replace(0, np.nan)
    cpos = ((df["CLOSE_PRICE"] - df["LOW_PRICE"]) / rng).fillna(0.5).clip(0.0, 1.0)
    df["bar_delta"] = (2.0 * cpos - 1.0) * df["TTL_TRD_QNTY"]
    df["delta_pct"] = (2.0 * cpos - 1.0) * 100.0
    df["cvd_5d"] = df.groupby("SYMBOL")["bar_delta"].rolling(5, min_periods=2).sum().reset_index(level=0, drop=True).sort_index()
    df["cvd_rising"] = (df["cvd_5d"] > 0) & (df["cvd_5d"] > df.groupby("SYMBOL")["cvd_5d"].shift(3))

    # 1. Stage 2 + Sector + Fundamental Oversold Pullback (RSI2 < 25, close > sma50 > sma200)
    sig_rsi2_dip = (
        df["liq"]
        & (df["CLOSE_PRICE"] > df["sma50"]) & (df["sma50"] > df["sma200"]) & (df["sma200_slope"] > 0)
        & (df["sector_rank"] <= 6) & (df["sector_alpha_21d"] > 0.0)
        & (df["fund_score"] >= 60.0)
        & (df["rsi2"] <= 20.0)
        & (df["deliv"] >= 45.0)
    )

    # 2. High-Win-Rate Pullback + Positive Order Flow Reversal Bounce
    sig_pullback_bounce = (
        df["liq"] & df["is_stage2"]
        & (df["sector_rank"] <= 5) & (df["sector_alpha_21d"] > 0.5)
        & (df["fund_score"] >= 60.0)
        & (df["CLOSE_PRICE"] <= df["sma20"] * 1.01) & (df["CLOSE_PRICE"] >= df["sma20"] * 0.95)
        & (df["CLOSE_PRICE"] > df["prev_close"])
        & (df["delta_pct"] >= 20.0) & (df["deliv"] >= 50.0)
    )

    # 3. High-Delivery Institutional Accumulation + Rising CVD + Stage 2
    sig_deliv_cvd = (
        df["liq"] & df["is_stage2"]
        & (df["sector_alpha_21d"] > 0.0)
        & (df["fund_score"] >= 62.0)
        & (df["deliv"] >= 55.0)
        & df["cvd_rising"]
        & (df["delta_pct"] >= 25.0)
        & (df["rvol"] >= 1.2)
    )

    # 4. Long-Term Quality Compounder (60D hold, wide structural stop)
    sig_lt_comp = (
        df["liq"]
        & (df["CLOSE_PRICE"] > df["sma50"]) & (df["sma50"] > df["sma200"]) & (df["sma200_slope"] > 0)
        & (df["sector_alpha_63d"] > 0.0)
        & (df["perf3m"] > 5.0)
        & (df["CLOSE_PRICE"] >= df["high252"] * 0.88)
        & (df["fund_score"] >= 68.0)
        & (df["deliv"] >= 45.0)
    )

    # 5. Material News PEAD + Sector Alpha + High Delivery
    sig_news_pead = (
        df["liq"] & (df["has_material_news"] == 1)
        & (df["sector_alpha_21d"] > 0.0)
        & (df["CLOSE_PRICE"] > df["sma50"])
        & (df["deliv"] >= 42.0)
        & (df["fund_score"] >= 52.0)
    )

    # 6. Bull Flag / Pocket Pivot + Order Flow + Fundamentals
    sig_pattern_of = (
        df["liq"] & df["is_stage2"]
        & (df["pat_flag"] | df["pat_pocket"])
        & (df["sector_alpha_21d"] > 0.0)
        & (df["fund_score"] >= 60.0)
        & (df["deliv"] >= 45.0)
        & (df["delta_pct"] >= 25.0)
    )

    configs = [
        ("hw_stage2_rsi2_dip_fund",     sig_rsi2_dip,       12,  8.0,  7.0, 2),
        ("hw_stage2_rsi2_dip_1to1",     sig_rsi2_dip,       15,  9.0,  8.0, 2),
        ("hw_sector_pullback_of",       sig_pullback_bounce,15,  8.0,  8.0, 1),
        ("hw_deliv_cvd_accumulation",   sig_deliv_cvd,      15,  8.0,  8.0, 2),
        ("hw_lt_compounder_60d",        sig_lt_comp,        60, 15.0, 15.0, 1),
        ("hw_news_pead_sector",         sig_news_pead,      10,  7.0,  7.0, 2),
        ("hw_pattern_flag_pocket_of",   sig_pattern_of,     15,  8.0,  8.0, 2),
    ]

    results = []
    print("=== HIGH-WIN-RATE INSTITUTIONAL RESEARCH (TRAIN vs OOS HOLDOUT) ===")
    for cid, sig, hold, sl, tp, md in configs:
        tr = simulate_trades(df, sig, hold, sl, tp, 20240101, TRAIN_END, md)
        oos = simulate_trades(df, sig, hold, sl, tp, OOS_START, 20261123, md)
        print(f"\n[{cid}] (hold={hold}d, SL={sl}%, TP={tp}%)")
        print(f"  TRAIN: N={tr['trades']:3d} ({tr['calls_per_wk']:.2f}/wk) | WR={tr['win_rate']:5.1f}% {tr['ci95']} | PF={tr['pf']:4.2f} | E(R)={tr['exp_r']:+.3f}")
        print(f"  OOS  : N={oos['trades']:3d} ({oos['calls_per_wk']:.2f}/wk) | WR={oos['win_rate']:5.1f}% {oos['ci95']} | PF={oos['pf']:4.2f} | E(R)={oos['exp_r']:+.3f}")
        results.append({"id": cid, "hold": hold, "sl": sl, "tp": tp, "train": tr, "oos": oos})

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"\nSaved to {OUT_PATH}")


if __name__ == "__main__":
    main()
