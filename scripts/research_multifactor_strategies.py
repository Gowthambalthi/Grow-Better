"""Multi-Factor Strategy Research & Out-of-Sample Validation.

Connects:
  1. Fundamentals (data/fundamentals_universe.json: ROE, Earnings/Rev growth, D/E, PE, Score)
  2. News Catalysts (data/news/news_filings_event_study.csv: Material vs Routine)
  3. Sector Leadership (market_engine.sector_map: rolling 21D & 63D sector alpha & rank)
  4. Short-Term (5-15d) & Long-Term (30-60d) Technical Structures

Evaluates In-Sample (2024-01-01..2025-05-31) vs Out-of-Sample Holdout (2025-06-01..2026-11-23)
with 0.28% round-trip Zerodha delivery friction, 95% Wilson CI on Win Rate, and 95% CI on E(R).
"""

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
from backend_py.engine.market_engine import MarketEngine

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PANEL_PATH = os.path.join(BASE_DIR, "data", "scanner_backtest_panel.parquet")
FUND_PATH = os.path.join(BASE_DIR, "data", "fundamentals_universe.json")
NEWS_CSV = os.path.join(BASE_DIR, "data", "news", "news_filings_event_study.csv")
OUT_PATH = os.path.join(BASE_DIR, "data", "multifactor_research_results.json")

FRICTION_PCT = 0.28
TRAIN_END = 20250531
OOS_START = 20250601


def wilson_ci(wins: int, n: int, z: float = 1.96) -> Tuple[float, float]:
    if n <= 0:
        return (0.0, 0.0)
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / denom
    return (round(max(0.0, center - half) * 100.0, 2), round(min(1.0, center + half) * 100.0, 2))


def attach_multifactor_features(df: pd.DataFrame) -> pd.DataFrame:
    df = df.sort_values(["SYMBOL", "DATE_INT"]).reset_index(drop=True)
    if "vol_avg20" not in df.columns:
        df = sb._features(df)
    df = sr.enrich(df)

    # 1. Sector mapping & rolling Sector Relative Strength
    me = MarketEngine.get_instance()
    sec_map = dict(getattr(me, "sector_map", {}) or {})
    df["sector_name"] = df["SYMBOL"].map(sec_map).fillna("OTHER")

    # Universe daily benchmark return (21d & 63d)
    univ_21 = df.groupby("DATE_INT")["perf1m"].transform("median")
    univ_63 = df.groupby("DATE_INT")["perf3m"].transform("median")
    sec_21 = df.groupby(["DATE_INT", "sector_name"])["perf1m"].transform("median")
    sec_63 = df.groupby(["DATE_INT", "sector_name"])["perf3m"].transform("median")

    df["sector_ret_21d"] = sec_21.fillna(0.0)
    df["sector_ret_63d"] = sec_63.fillna(0.0)
    df["sector_alpha_21d"] = (df["sector_ret_21d"] - univ_21.fillna(0.0)).fillna(0.0)
    df["sector_alpha_63d"] = (df["sector_ret_63d"] - univ_63.fillna(0.0)).fillna(0.0)

    # Sector rank (1 = strongest sector on that date)
    sec_daily = (
        df[df["sector_name"] != "OTHER"]
        .groupby(["DATE_INT", "sector_name"], as_index=False)["sector_alpha_21d"]
        .first()
    )
    sec_daily["sector_rank"] = sec_daily.groupby("DATE_INT")["sector_alpha_21d"].rank(ascending=False, method="min")
    df = df.merge(sec_daily[["DATE_INT", "sector_name", "sector_rank"]], on=["DATE_INT", "sector_name"], how="left")
    df["sector_rank"] = df["sector_rank"].fillna(99.0)

    # 2. Fundamentals
    fund_data = (json.load(open(FUND_PATH, "r", encoding="utf-8")).get("bySymbol") or {}) if os.path.exists(FUND_PATH) else {}
    df["fund_score"] = df["SYMBOL"].map(lambda s: float((fund_data.get(s) or {}).get("fundamentalScore") or 40.0))
    df["roe_pct"] = df["SYMBOL"].map(lambda s: (fund_data.get(s) or {}).get("roePct")).astype("float64")
    df["earn_growth"] = df["SYMBOL"].map(lambda s: (fund_data.get(s) or {}).get("earningsGrowthPct")).astype("float64")
    df["rev_growth"] = df["SYMBOL"].map(lambda s: (fund_data.get(s) or {}).get("revenueGrowthPct")).astype("float64")
    df["debt_to_eq"] = df["SYMBOL"].map(lambda s: (fund_data.get(s) or {}).get("debtToEquity")).astype("float64")
    df["pe"] = df["SYMBOL"].map(lambda s: (fund_data.get(s) or {}).get("pe")).astype("float64")

    # 3. Material News Catalyst (point-in-time from news_filings_event_study.csv)
    df["has_material_news"] = 0
    if os.path.exists(NEWS_CSV):
        ndf = pd.read_csv(NEWS_CSV)
        mat = ndf[ndf["category"].astype(str).str.upper() != "ROUTINE"].copy()
        mat["DATE_INT"] = pd.to_datetime(mat["announcement_time"], errors="coerce").dt.strftime("%Y%m%d").astype("Int64")
        mat = mat.dropna(subset=["DATE_INT"])
        mat["SYMBOL"] = mat["symbol"].astype(str).str.strip().str.upper()
        mat_pairs = mat[["SYMBOL", "DATE_INT"]].drop_duplicates()
        mat_pairs["news_hit"] = 1
        df = df.merge(mat_pairs, on=["SYMBOL", "DATE_INT"], how="left")
        df["news_hit"] = df["news_hit"].fillna(0)
        # Active for 5 trading sessions post-catalyst (rolling max over 5d)
        df["has_material_news"] = (
            df.groupby("SYMBOL")["news_hit"]
            .rolling(5, min_periods=1)
            .max()
            .reset_index(level=0, drop=True)
            .sort_index()
            .fillna(0)
            .astype(int)
        )
        df.drop(columns=["news_hit"], inplace=True)

    # Extra technical helpers
    df["atr14"] = (df["HIGH_PRICE"] - df["LOW_PRICE"]).groupby(df["SYMBOL"]).rolling(14, min_periods=5).mean().reset_index(level=0, drop=True).sort_index()
    df["sma200_slope"] = df["sma200"] - df.groupby("SYMBOL")["sma200"].shift(20)
    df["deliv"] = df["DELIV_PER"].fillna(0.0)
    df["liq"] = sr._liquidity(df)
    return df


def simulate_trades(df: pd.DataFrame, sig: pd.Series, hold_days: int, stop_pct: float, target_pct: float,
                    start_int: int, end_int: int, max_per_day: int = 3) -> Dict[str, Any]:
    """Next-session open entry, OHLC stop/target/time exit, 0.28% friction, R-multiples."""
    sub = df[(df["DATE_INT"] >= start_int) & (df["DATE_INT"] <= end_int)].copy()
    sub_sig = sig.loc[sub.index].fillna(False)

    # Group by symbol for fast forward lookup
    trades: List[Dict[str, Any]] = []
    # Build per-symbol arrays
    sym_groups = {}
    for sym, grp in df.groupby("SYMBOL", sort=False):
        sym_groups[sym] = {
            "dates": grp["DATE_INT"].to_numpy(),
            "open": grp["OPEN_PRICE"].to_numpy(),
            "high": grp["HIGH_PRICE"].to_numpy(),
            "low": grp["LOW_PRICE"].to_numpy(),
            "close": grp["CLOSE_PRICE"].to_numpy(),
        }

    # Rank signals per day by fund_score + rs_rating + sector_alpha_21d
    sig_rows = sub[sub_sig].copy()
    if sig_rows.empty:
        return {"trades": 0, "win_rate": 0.0, "ci95": [0.0, 0.0], "exp_r": 0.0, "pf": 0.0, "calls_per_wk": 0.0}

    sig_rows["rank_score"] = (
        sig_rows["fund_score"].fillna(40) * 0.4
        + sig_rows["rs_rating"].fillna(50) * 0.35
        + sig_rows["sector_alpha_21d"].fillna(0) * 1.5
        + sig_rows["has_material_news"] * 15.0
    )

    last_exit_by_sym: Dict[str, int] = {}
    for dt_int, day_df in sig_rows.groupby("DATE_INT", sort=True):
        picks = day_df.sort_values("rank_score", ascending=False).head(max_per_day)
        for _, row in picks.iterrows():
            sym = row["SYMBOL"]
            if last_exit_by_sym.get(sym, 0) >= dt_int:
                continue
            g = sym_groups.get(sym)
            if not g:
                continue
            pos = int(np.searchsorted(g["dates"], dt_int))
            entry_idx = pos + 1
            if entry_idx >= len(g["dates"]):
                continue
            entry_px = float(g["open"][entry_idx])
            if entry_px <= 0 or not np.isfinite(entry_px):
                continue

            stop_px = entry_px * (1.0 - stop_pct / 100.0)
            target_px = entry_px * (1.0 + target_pct / 100.0)
            exit_px = entry_px
            exit_idx = min(entry_idx + hold_days - 1, len(g["dates"]) - 1)

            for k in range(entry_idx, exit_idx + 1):
                lo_k = float(g["low"][k])
                hi_k = float(g["high"][k])
                if lo_k <= stop_px:
                    exit_px = stop_px
                    exit_idx = k
                    break
                if hi_k >= target_px:
                    exit_px = target_px
                    exit_idx = k
                    break
                if k == exit_idx:
                    exit_px = float(g["close"][k])

            gross_pct = (exit_px / entry_px - 1.0) * 100.0
            net_pct = gross_pct - FRICTION_PCT
            r_mult = net_pct / stop_pct
            trades.append({"sym": sym, "net_pct": net_pct, "r": r_mult, "date": int(g["dates"][entry_idx])})
            last_exit_by_sym[sym] = int(g["dates"][exit_idx])

    n = len(trades)
    if n == 0:
        return {"trades": 0, "win_rate": 0.0, "ci95": [0.0, 0.0], "exp_r": 0.0, "pf": 0.0, "calls_per_wk": 0.0}

    wins = sum(1 for t in trades if t["net_pct"] > 0)
    gw = sum(t["net_pct"] for t in trades if t["net_pct"] > 0)
    gl = abs(sum(t["net_pct"] for t in trades if t["net_pct"] <= 0))
    rs = np.array([t["r"] for t in trades], dtype=float)
    exp_r = float(np.mean(rs))
    se_r = float(np.std(rs, ddof=1) / math.sqrt(n)) if n > 1 else 0.0
    days_cnt = sub["DATE_INT"].nunique()
    weeks = max(1.0, days_cnt / 5.0)
    return {
        "trades": n,
        "wins": wins,
        "win_rate": round(wins / n * 100.0, 2),
        "ci95": list(wilson_ci(wins, n)),
        "exp_r": round(exp_r, 3),
        "exp_r_ci95": [round(exp_r - 1.96 * se_r, 3), round(exp_r + 1.96 * se_r, 3)],
        "pf": round(gw / gl, 2) if gl > 0 else 9.99,
        "avg_net_pct": round(float(np.mean([t["net_pct"] for t in trades])), 2),
        "calls_per_wk": round(n / weeks, 2),
    }


def main():
    print("[Research] Loading 3-year panel and attaching Fundamental + News + Sector features...")
    df = pd.read_parquet(PANEL_PATH)
    df = attach_multifactor_features(df)

    # Define candidate Short-Term and Long-Term multi-factor strategies
    # Short-Term (ST): 10-15d hold, tighter stops
    # Long-Term (LT): 40-50d hold, trend + fundamental compounders
    strategies = [
        # --- SHORT-TERM ---
        {
            "id": "st_catalyst_sector_swing",
            "horizon": "short_term",
            "hold": 12, "stop": 6.0, "target": 14.0, "max_day": 2,
            "sig": (
                df["liq"] & (df["has_material_news"] == 1)
                & (df["sector_alpha_21d"] > 0.0)
                & (df["CLOSE_PRICE"] > df["sma50"])
                & (df["deliv"] >= 40.0)
                & (df["fund_score"] >= 50.0)
            ),
        },
        {
            "id": "st_sector_pullback_quality",
            "horizon": "short_term",
            "hold": 15, "stop": 6.0, "target": 12.0, "max_day": 1,
            "sig": (
                df["liq"] & df["is_stage2"]
                & (df["sector_rank"] <= 5) & (df["sector_alpha_21d"] > 0.5)
                & (df["CLOSE_PRICE"] <= df["sma20"] * 1.01) & (df["CLOSE_PRICE"] >= df["sma20"] * 0.96)
                & (df["CLOSE_PRICE"] > df["prev_close"])
                & (df["deliv"] >= 50.0)
                & (df["fund_score"] >= 60.0)
            ),
        },
        {
            "id": "st_pocket_pivot_fund",
            "horizon": "short_term",
            "hold": 15, "stop": 6.0, "target": 12.0, "max_day": 1,
            "sig": (
                df["liq"] & df["is_stage2"] & df["pat_pocket"]
                & (df["range10"] <= 8.5)
                & (df["sector_alpha_21d"] > 0.0)
                & (df["deliv"] >= 45.0)
                & (df["fund_score"] >= 60.0)
            ),
        },
        # --- LONG-TERM ---
        {
            "id": "lt_quality_compounder",
            "horizon": "long_term",
            "hold": 45, "stop": 10.0, "target": 25.0, "max_day": 1,
            "sig": (
                df["liq"]
                & (df["CLOSE_PRICE"] > df["sma50"]) & (df["sma50"] > df["sma200"]) & (df["sma200_slope"] > 0)
                & (df["sector_alpha_63d"] > 0.0)
                & (df["perf3m"] > 5.0)
                & (df["CLOSE_PRICE"] >= df["high252"] * 0.88)
                & (df["fund_score"] >= 68.0)
                & (df["deliv"] >= 45.0)
            ),
        },
        {
            "id": "lt_stage2_breakout_fund",
            "horizon": "long_term",
            "hold": 45, "stop": 10.0, "target": 24.0, "max_day": 1,
            "sig": (
                df["liq"] & df["is_stage2"] & df["pat_breakout"]
                & (df["sector_rank"] <= 6)
                & (df["deliv"] >= 45.0)
                & (df["fund_score"] >= 62.0)
            ),
        },
        {
            "id": "all_factor_confluence_alpha",
            "horizon": "all_factor",
            "hold": 20, "stop": 7.0, "target": 16.0, "max_day": 1,
            "sig": (
                df["liq"] & df["is_stage2"]
                & (df["sector_alpha_21d"] > 0.0)
                & (df["fund_score"] >= 65.0)
                & ((df["has_material_news"] == 1) | ((df["deliv"] >= 52.0) & (df["rvol"] >= 1.35)))
            ),
        },
    ]

    report = []
    print("\n=== IN-SAMPLE (2024-01..2025-05) vs OUT-OF-SAMPLE HOLDOUT (2025-06..2026-11) ===")
    for st in strategies:
        tr = simulate_trades(df, st["sig"], st["hold"], st["stop"], st["target"], 20240101, TRAIN_END, st["max_day"])
        oos = simulate_trades(df, st["sig"], st["hold"], st["stop"], st["target"], OOS_START, 20261123, st["max_day"])
        print(f"\n[{st['id']}] ({st['horizon']}, hold={st['hold']}d, SL={st['stop']}%, TP={st['target']}%)")
        print(f"  TRAIN: N={tr['trades']:3d} ({tr['calls_per_wk']:.2f}/wk) | WR={tr['win_rate']:5.1f}% {tr['ci95']} | PF={tr['pf']:4.2f} | E(R)={tr['exp_r']:+.3f}")
        print(f"  OOS  : N={oos['trades']:3d} ({oos['calls_per_wk']:.2f}/wk) | WR={oos['win_rate']:5.1f}% {oos['ci95']} | PF={oos['pf']:4.2f} | E(R)={oos['exp_r']:+.3f}")
        report.append({"id": st["id"], "horizon": st["horizon"], "hold": st["hold"], "stop": st["stop"], "target": st["target"], "train": tr, "oos": oos})

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)
    print(f"\nSaved research report to {OUT_PATH}")


if __name__ == "__main__":
    main()
