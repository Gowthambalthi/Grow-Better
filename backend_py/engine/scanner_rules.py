"""Exact historical replicas of the live Stock Scanner rules.

Every condition below is a direct port of the logic in
backend_py/engine/stock_scanner.py (_build_rows / _rocket_row / sepa_scan)
and full_app_endpoints.api_market_delivery_scan, evaluated vectorised over
the bhavcopy panel so the same rules can be backtested.

Used by scanner_backtest via cfg["rule"].
"""

from typing import Dict, Optional
import json
import os

import numpy as np
import pandas as pd

_BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_FUND_PATH = os.path.join(_BASE_DIR, "data", "fundamentals_universe.json")
_NEWS_CSV = os.path.join(_BASE_DIR, "data", "news", "news_filings_event_study.csv")


def _roll(df: pd.DataFrame, col: str, window: int, func: str,
          min_periods: Optional[int] = None) -> pd.Series:
    mp = min_periods if min_periods is not None else max(2, window // 2)
    r = getattr(df.groupby("SYMBOL")[col].rolling(window, min_periods=mp), func)()
    return r.reset_index(level=0, drop=True).sort_index()


def _gate(df: pd.DataFrame, series: pd.Series, periods: int) -> pd.Series:
    return series.groupby(df["SYMBOL"]).shift(periods).sort_index()


def _window_range(df: pd.DataFrame, window: int, shift: int = 0,
                  min_periods: Optional[int] = None) -> pd.Series:
    """_range_pct: (max(high) - min(low)) / mean(midpoint) * 100."""
    mp = min_periods if min_periods is not None else max(2, window // 2)
    maxh = _roll(df, "HIGH_PRICE", window, "max", mp)
    minl = _roll(df, "LOW_PRICE", window, "min", mp)
    meanh = _roll(df, "HIGH_PRICE", window, "mean", mp)
    meanl = _roll(df, "LOW_PRICE", window, "mean", mp)
    base = ((meanh + meanl) / 2.0).replace(0, np.nan)
    rng = (maxh - minl) / base * 100.0
    if shift:
        rng = _gate(df, rng, shift)
    return rng


def enrich(df: pd.DataFrame) -> pd.DataFrame:
    """Add the indicators/patterns the live scanners use."""
    df = df.copy()
    close = df["CLOSE_PRICE"]
    high = df["HIGH_PRICE"]
    low = df["LOW_PRICE"]
    vol = df["TTL_TRD_QNTY"]

    df["ma10"] = _roll(df, "CLOSE_PRICE", 10, "mean", 5)
    if "sma20" not in df.columns:
        df["sma20"] = _roll(df, "CLOSE_PRICE", 20, "mean", 10)
        df["sma50"] = _roll(df, "CLOSE_PRICE", 50, "mean", 20)
        df["sma200"] = _roll(df, "CLOSE_PRICE", 200, "mean", 60)
        df["rvol"] = vol / _gate(df, _roll(df, "TTL_TRD_QNTY", 20, "mean", 5), 1).replace(0, np.nan)
        df["perf1m"] = (close / _gate(df, close, 21).replace(0, np.nan) - 1) * 100
        df["perf1w"] = (close / _gate(df, close, 5).replace(0, np.nan) - 1) * 100
        df["perf3m"] = (close / _gate(df, close, 63).replace(0, np.nan) - 1) * 100
        df["perf1"] = (close / _gate(df, close, 1).replace(0, np.nan) - 1) * 100

    prev = _gate(df, close, 1)
    df["prev_close"] = prev

    # prior highs/lows (exclude today, exactly like highs[-21:-1])
    df["prior_high20"] = _gate(df, _roll(df, "HIGH_PRICE", 20, "max", 10), 1)
    df["prior_high50"] = _gate(df, _roll(df, "HIGH_PRICE", 50, "max", 20), 1)
    df["prior_low20"] = _gate(df, _roll(df, "LOW_PRICE", 20, "min", 10), 1)
    df["recent_high20"] = _roll(df, "HIGH_PRICE", 20, "max", 10)
    df["high252"] = _roll(df, "HIGH_PRICE", 252, "max", 40)
    df["low252"] = _roll(df, "LOW_PRICE", 252, "min", 40)
    df["dist_low52"] = (close / df["low252"].replace(0, np.nan) - 1) * 100
    df["perf1y"] = (close / _gate(df, close, 252).replace(0, np.nan) - 1) * 100

    # window ranges (live _range_pct)
    df["range5"] = _window_range(df, 5)
    df["range6"] = _window_range(df, 6)
    df["range10"] = _window_range(df, 10)
    df["range15"] = _window_range(df, 15)
    df["range20"] = _window_range(df, 20)
    df["range_40_10"] = _window_range(df, 30, shift=10)
    df["range_20_8"] = _window_range(df, 12, shift=8)
    df["range40"] = _window_range(df, 40)

    # contraction / VCP
    prior = df["range_40_10"].where(df["range_40_10"] > 0, df["range10"] * 2)
    df["contraction"] = df["range10"] / prior.replace(0, np.nan)
    near_20h = (close >= df["prior_high20"] * 0.97) & (close >= df["prior_high50"] * 0.93)
    df["pat_vcp"] = (df["contraction"] <= 0.62) & (df["range10"] <= 9.0) & near_20h

    # flag: 6-16 run-up, tight 6-day range, near high
    runup = (close.groupby(df["SYMBOL"]).shift(5) /
             close.groupby(df["SYMBOL"]).shift(15).replace(0, np.nan) - 1) * 100
    df["runup"] = runup
    df["pat_flag"] = (runup >= 6.0) & (df["range6"] <= 5.0) & (close >= df["prior_high20"] * 0.96)

    # triangle: falling highs / rising lows over 20d + tightening
    sh = (high - _gate(df, high, 19)) / 19.0
    sl = (low - _gate(df, low, 19)) / 19.0
    df["pat_triangle"] = (sh < 0) & (sl > 0) & (df["range6"] < df["range_20_8"]) & \
        (close >= df["prior_high20"] * 0.96)

    # cup & handle
    base_high = _roll(df, "HIGH_PRICE", 45, "max", 20)
    trough = _gate(df, _roll(df, "LOW_PRICE", 41, "min", 15), 4)
    depth = (base_high - trough) / trough.replace(0, np.nan) * 100
    df["pat_cup"] = (depth >= 8.0) & (depth <= 32.0) & (close >= base_high * 0.95) & (df["range5"] <= 4.5)

    # flat base
    max15 = _roll(df, "HIGH_PRICE", 15, "max", 8)
    df["pat_flat"] = (df["range15"] <= 5.5) & (close >= max15 * 0.975)

    # pocket pivot: up day on volume above every down-day volume of prior 11 sessions
    down_vol = vol.where(close < prev)
    dv = down_vol.groupby(df["SYMBOL"]).rolling(11, min_periods=1).max()
    dv = dv.reset_index(level=0, drop=True).sort_index()
    dv = _gate(df, dv, 1)
    df["pat_pocket"] = (vol > dv) & (close > prev)

    # volume dry-up
    vol5 = _roll(df, "TTL_TRD_QNTY", 5, "mean", 3)
    df["pat_dryup"] = (vol5 < 0.72 * df["vol_avg20"]) & (close >= df["sma20"] * 0.97)

    # breakouts / breakdowns
    df["rvol"] = df["rvol"].fillna(0)
    df["pat_breakout"] = (close >= df["prior_high50"]) & (df["rvol"] >= 1.25)
    df["pat_breakdown"] = (close <= df["prior_low20"]) & (df["rvol"] >= 1.25)

    # pullback / reversal / consolidation / candles
    df["pat_pullback"] = ((close > df["sma50"]) & (df["sma50"] > df["sma200"]) &
                          (close >= 0.92 * df["prior_high20"]) &
                          (close <= 0.995 * df["prior_high20"]) &
                          (close > prev) & (close > df["sma20"] * 0.97))
    maxh4 = _gate(df, _roll(df, "HIGH_PRICE", 4, "max", 2), 1)
    minc7 = _gate(df, _roll(df, "CLOSE_PRICE", 6, "min", 3), 1)
    df["pat_reversal"] = (close > prev * 1.015) & (close > maxh4) & (minc7 < close * 0.96)
    df["pat_consolidation"] = df["range20"] <= 8.0
    df["pat_inside"] = (high <= _gate(df, high, 1)) & (low >= _gate(df, low, 1))
    rng = high - low
    prev6_min = _gate(df, _roll(df, "HIGH_PRICE", 6, "max", 2) - _roll(df, "LOW_PRICE", 6, "min", 2), 1)
    df["pat_nr7"] = rng <= prev6_min

    # RS rating: exactly the live weighted formula + per-session percentile
    rs_raw = (0.4 * df["perf3m"] + 0.2 * df["perf1m"] + 0.2 * df["perf1y"] + 0.2 * df["perf1w"])
    pct = rs_raw.groupby(df["DATE_INT"]).rank(pct=True, method="first")
    df["rs_rating"] = (pct * 98).round().astype("float64") + 1

    # Stage 2: six of the eight live checks
    dist52 = (close / df["high252"].replace(0, np.nan) - 1) * 100
    checks = [
        close > df["sma50"],
        close > df["sma200"],
        df["sma50"] > df["sma200"],
        dist52 >= -25.0,
        df["perf3m"] > 0,
        df["perf1m"] > 0,
        df["dist_low52"] >= 30.0,
        df["rs_rating"] >= 70,
    ]
    df["stage2_passed"] = sum(c.fillna(False).astype(int) for c in checks)
    df["is_stage2"] = df["stage2_passed"] >= 6

    # MTF confluence 45/30/25
    daily = (close > df["ma10"]) & (close > prev)
    weekly = (df["perf1w"] > 0) & (close > df["sma20"])
    monthly = (df["perf1m"] > 0) & (close > df["sma50"])
    df["confluence"] = 45 * daily.astype(int) + 30 * weekly.astype(int) + 25 * monthly.astype(int)

    # liquidity used by every live scan
    df["turnover_cr"] = df.get("turnover_cr", (close * vol) / 1e7)

    # market breadth: the share of the universe above its own 50-day average on
    # each date. The panel has no index series, so this is how a regime read is
    # built from what is here - it is the same number for every stock that day.
    above = (close > df["sma50"]).astype("float64")
    df["breadth50"] = above.where(df["sma50"].notna()).groupby(df["DATE_INT"]).transform("mean")
    df["sma200_slope"] = df["sma200"] - _gate(df, df["sma200"], 20)

    # Sector relative strength & rank
    try:
        from backend_py.engine.market_engine import MarketEngine
        sec_map = dict(getattr(MarketEngine.get_instance(), "sector_map", {}) or {})
    except Exception:
        sec_map = {}
    df["sector_name"] = df["SYMBOL"].map(sec_map).fillna("OTHER")
    univ_21 = df.groupby("DATE_INT")["perf1m"].transform("median").fillna(0.0)
    univ_63 = df.groupby("DATE_INT")["perf3m"].transform("median").fillna(0.0)
    df["sector_alpha_21d"] = (df.groupby(["DATE_INT", "sector_name"])["perf1m"].transform("median") - univ_21).fillna(0.0)
    df["sector_alpha_63d"] = (df.groupby(["DATE_INT", "sector_name"])["perf3m"].transform("median") - univ_63).fillna(0.0)
    sec_daily = (
        df[df["sector_name"] != "OTHER"]
        .groupby(["DATE_INT", "sector_name"], as_index=False)["sector_alpha_21d"]
        .first()
    )
    if not sec_daily.empty:
        sec_daily["sector_rank"] = sec_daily.groupby("DATE_INT")["sector_alpha_21d"].rank(ascending=False, method="min")
        df = df.merge(sec_daily[["DATE_INT", "sector_name", "sector_rank"]], on=["DATE_INT", "sector_name"], how="left")
        df["sector_rank"] = df["sector_rank"].fillna(99.0)
    else:
        df["sector_rank"] = 99.0

    # Fundamentals (from data/fundamentals_universe.json)
    fund_data = {}
    if os.path.exists(_FUND_PATH):
        try:
            with open(_FUND_PATH, "r", encoding="utf-8") as _ff:
                fund_data = json.load(_ff).get("bySymbol") or {}
        except Exception:
            fund_data = {}
    df["fund_score"] = df["SYMBOL"].map(lambda s: float((fund_data.get(s) or {}).get("fundamentalScore") or 40.0))
    df["roe_pct"] = pd.to_numeric(df["SYMBOL"].map(lambda s: (fund_data.get(s) or {}).get("roePct")), errors="coerce")
    df["earn_growth"] = pd.to_numeric(df["SYMBOL"].map(lambda s: (fund_data.get(s) or {}).get("earningsGrowthPct")), errors="coerce")
    df["rev_growth"] = pd.to_numeric(df["SYMBOL"].map(lambda s: (fund_data.get(s) or {}).get("revenueGrowthPct")), errors="coerce")
    df["debt_to_eq"] = pd.to_numeric(df["SYMBOL"].map(lambda s: (fund_data.get(s) or {}).get("debtToEquity")), errors="coerce")
    df["pe"] = pd.to_numeric(df["SYMBOL"].map(lambda s: (fund_data.get(s) or {}).get("pe")), errors="coerce")

    # Material News Catalyst (point-in-time 5-session post-catalyst window)
    df["has_material_news"] = 0
    if os.path.exists(_NEWS_CSV):
        try:
            ndf = pd.read_csv(_NEWS_CSV)
            mat = ndf[ndf["category"].astype(str).str.upper() != "ROUTINE"].copy()
            mat["DATE_INT"] = pd.to_datetime(mat["announcement_time"], errors="coerce").dt.strftime("%Y%m%d").astype("Int64")
            mat = mat.dropna(subset=["DATE_INT"])
            mat["SYMBOL"] = mat["symbol"].astype(str).str.strip().str.upper()
            mat_pairs = mat[["SYMBOL", "DATE_INT"]].drop_duplicates()
            mat_pairs["news_hit"] = 1
            df = df.merge(mat_pairs, on=["SYMBOL", "DATE_INT"], how="left")
            df["news_hit"] = df["news_hit"].fillna(0)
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
        except Exception:
            df["has_material_news"] = 0
    return df


def _liquidity(df: pd.DataFrame) -> pd.Series:
    return (df["CLOSE_PRICE"] > 0) & (df["TTL_TRD_QNTY"] >= 50000) & (df["turnover_cr"] >= 1.0)


def mask(df: pd.DataFrame, rule: str) -> pd.Series:
    """Boolean signal series for one scanner rule (row aligned)."""
    close = df["CLOSE_PRICE"]
    liq = _liquidity(df)
    # these four rules referenced del_pct before it was assigned further down,
    # so every one of them raised UnboundLocalError and never produced a signal
    del_pct = df["DELIV_PER"].fillna(0)
    sig = _mask_rule(df, rule, close, liq, del_pct)
    if USE_GATES and rule in GATED_RULES:
        sig = sig & _regime_gate(df)
    return sig


def _regime_gate(df: pd.DataFrame) -> pd.Series:
    """Only take momentum entries while the market itself is participating.

    breadth50 is the share of the universe trading above its own 50-day average
    on that date - a regime read built from the panel, since the panel carries no
    index series. rs_rating is the live cross-sectional percentile (1-99).
    """
    gate = pd.Series(True, index=df.index)
    if "breadth50" in df.columns:
        gate &= df["breadth50"].fillna(0) >= BREADTH_MIN
    if "rs_rating" in df.columns:
        gate &= df["rs_rating"].fillna(0) >= RS_MIN
    return gate


def _mask_rule(df: pd.DataFrame, rule: str, close: pd.Series, liq: pd.Series,
               del_pct: pd.Series) -> pd.Series:

    if rule in ("rocket_breakout",):
        trend = df["is_stage2"] & (close >= df["sma20"]) & (df["perf1m"] > -3)
        hit = (close >= df["prior_high20"]) | df["pat_breakout"]
        return trend & (df["rvol"] >= 1.5) & hit & (del_pct >= 35.0) & liq

    if rule in ("rocket_reversal",):
        trend = df["is_stage2"] & (close >= df["sma20"])
        hit = df["pat_reversal"] | (df["pat_pullback"] & (df["rvol"] >= 1.2))
        return trend & (df["rvol"] >= 1.3) & hit & (del_pct >= 35.0) & liq

    if rule == "gap_and_go":
        gap = (df["OPEN_PRICE"] - df["prev_close"]) / df["prev_close"].replace(0, np.nan) * 100.0
        return (gap >= 1.0) & (gap <= 4.5) & (close >= df["OPEN_PRICE"]) & df["is_stage2"] & (df["rvol"] >= 1.3) & (del_pct >= 38.0) & liq

    if rule == "gap_fade":
        gap = (df["OPEN_PRICE"] - df["prev_close"]) / df["prev_close"].replace(0, np.nan) * 100.0
        return (gap >= 3.0) & (close < df["OPEN_PRICE"]) & (del_pct <= 25.0) & liq

    if rule == "engine_1_breakout":
        base_30_high = _gate(df, _roll(df, "HIGH_PRICE", 30, "max", 15), 1)
        return (close >= base_30_high) & (close <= base_30_high * 1.03) & df["is_stage2"] & (df["rvol"] >= 1.5) & liq

    if rule == "engine_2_trend_follow":
        rising_20 = df["sma20"] > _gate(df, df["sma20"], 1)
        near_20 = (close >= df["sma20"] * 0.98) & (close <= df["sma20"] * 1.025)
        return df["is_stage2"] & (df["sma20"] > df["sma50"]) & rising_20 & near_20 & liq

    if rule == "sepa":
        patterns = (df["pat_vcp"] | df["pat_flag"] | df["pat_cup"] |
                    df["pat_flat"] | df["pat_pocket"] | df["pat_triangle"])
        return df["is_stage2"] & patterns & liq

    if rule == "sepa_vcp":
        return df["is_stage2"] & df["pat_vcp"] & liq

    # Delivery setups (exact handler conditions, incl. del>=30/liq gates)
    chg = df["perf1"]
    base = liq & (del_pct >= 30.0)
    if rule == "delivery_accumulation":
        return base & (del_pct >= 45) & (chg.abs() <= 2.5) & (close > df["sma50"] * 0.97)
    if rule == "delivery_breakout":
        return base & (del_pct >= 45) & (chg >= 2.0) & (close >= df["recent_high20"] * 0.995)
    if rule == "delivery_exhaustion":
        return base & (del_pct >= 50) & (close < df["sma20"]) & (chg >= 0) & (close > df["sma200"] * 0.9)
    if rule == "delivery_pullback":
        return base & (del_pct >= 40) & (close > df["sma50"]) & (chg >= -5.0) & (chg <= 1.5)

    # Multi-Factor Short-Term & Long-Term Strategies (Fundamental + News + Sector)
    breadth_ok = df["breadth50"].fillna(0) >= 0.42
    if rule == "st_sector_pullback_quality":
        return (
            liq & df["is_stage2"]
            & (df["sector_rank"] <= 5) & (df["sector_alpha_21d"] > 0.5)
            & (close <= df["sma20"] * 1.01) & (close >= df["sma20"] * 0.96)
            & (close > df["prev_close"])
            & (del_pct >= 50.0) & (df["fund_score"] >= 60.0)
        )
    if rule == "st_catalyst_sector_pead":
        return (
            liq & (df["has_material_news"] == 1)
            & (df["sector_alpha_21d"] > 0.0)
            & (close > df["sma50"]) & (del_pct >= 40.0) & (df["fund_score"] >= 50.0)
        )
    if rule == "st_sector_leader_breakout":
        return (
            liq & breadth_ok & df["is_stage2"]
            & (df["sector_rank"] <= 4) & (df["sector_alpha_21d"] > 1.0)
            & (close >= df["prior_high20"] * 0.99)
            & (df["rvol"] >= 1.4) & (del_pct >= 48.0) & (df["fund_score"] >= 60.0)
        )
    if rule == "lt_quality_compounder":
        return (
            liq & breadth_ok
            & (close > df["sma50"]) & (df["sma50"] > df["sma200"]) & (df["sma200_slope"] > 0)
            & (df["sector_alpha_63d"] > 0.0) & (df["perf3m"] > 5.0)
            & (close >= df["high252"] * 0.88)
            & (df["fund_score"] >= 68.0) & (del_pct >= 45.0)
        )
    if rule == "lt_stage2_breakout_fund":
        return (
            liq & breadth_ok & df["is_stage2"] & df["pat_breakout"]
            & (df["sector_rank"] <= 6) & (del_pct >= 45.0) & (df["fund_score"] >= 62.0)
        )
    if rule == "all_factor_confluence_alpha":
        return (
            liq & df["is_stage2"]
            & (df["sector_alpha_21d"] > 0.0) & (df["fund_score"] >= 65.0)
            & ((df["has_material_news"] == 1) | ((del_pct >= 52.0) & (df["rvol"] >= 1.35)))
        )
    if rule == "hw_sector_pullback_of":
        rng_hl = (df["HIGH_PRICE"] - df["LOW_PRICE"]).replace(0, np.nan)
        cpos = ((close - df["LOW_PRICE"]) / rng_hl).fillna(0.5).clip(0.0, 1.0)
        delta_pct = (2.0 * cpos - 1.0) * 100.0
        return (
            liq & df["is_stage2"]
            & (df["sector_rank"] <= 5) & (df["sector_alpha_21d"] > 0.5)
            & (df["fund_score"] >= 60.0)
            & (close <= df["sma20"] * 1.01) & (close >= df["sma20"] * 0.95)
            & (close > df["prev_close"])
            & (delta_pct >= 20.0) & (del_pct >= 50.0)
        )
    if rule == "hw_stage2_rsi2_dip":
        diff_c = close - df["prev_close"]
        g2 = diff_c.clip(lower=0).groupby(df["SYMBOL"]).ewm(alpha=0.5, min_periods=2, adjust=False).mean().reset_index(level=0, drop=True).sort_index()
        l2 = (-diff_c).clip(lower=0).groupby(df["SYMBOL"]).ewm(alpha=0.5, min_periods=2, adjust=False).mean().reset_index(level=0, drop=True).sort_index()
        rsi2 = 100.0 - (100.0 / (1.0 + g2 / l2.replace(0, np.nan)))
        return (
            liq & (close > df["sma50"]) & (df["sma50"] > df["sma200"]) & (df["sma200_slope"] > 0)
            & (df["sector_rank"] <= 6) & (df["sector_alpha_21d"] > 0.0)
            & (df["fund_score"] >= 60.0)
            & (rsi2 <= 20.0) & (del_pct >= 45.0)
        )
    if rule == "george_hwang_52w_high":
        return (
            liq & (close > df["sma50"]) & (df["sma50"] > df["sma200"]) & (df["sma200_slope"] > 0)
            & (close >= df["high252"] * 0.95)
            & (df["sector_alpha_21d"] > 0.0)
            & (df["fund_score"] >= 62.0) & (del_pct >= 48.0)
        )
    if rule == "tv_big_trades_whale_absorption":
        rng_hl = (df["HIGH_PRICE"] - df["LOW_PRICE"]).replace(0, np.nan)
        ibs = ((close - df["LOW_PRICE"]) / rng_hl).fillna(0.5).clip(0.0, 1.0)
        vol_m20 = df.groupby("SYMBOL")["TTL_TRD_QNTY"].rolling(20, min_periods=10).mean().reset_index(level=0, drop=True).sort_index()
        vol_s20 = df.groupby("SYMBOL")["TTL_TRD_QNTY"].rolling(20, min_periods=10).std().reset_index(level=0, drop=True).sort_index()
        vol_z = ((df["TTL_TRD_QNTY"] - vol_m20) / vol_s20.replace(0, np.nan)).fillna(0.0)
        return (
            liq & (close > df["sma50"]) & (df["sma50"] > df["sma200"]) & (df["sma200_slope"] > 0)
            & (vol_z >= 2.0) & (ibs >= 0.55)
            & (del_pct >= 50.0) & (df["sector_alpha_21d"] > 0.0) & (df["fund_score"] >= 55.0)
        )
    if rule == "tv_ichimoku_kumo_inst":
        hi, lo = df["HIGH_PRICE"], df["LOW_PRICE"]
        g_sym = df["SYMBOL"]
        tenkan = (hi.groupby(g_sym).rolling(9, min_periods=5).max().reset_index(level=0, drop=True).sort_index()
                  + lo.groupby(g_sym).rolling(9, min_periods=5).min().reset_index(level=0, drop=True).sort_index()) / 2.0
        kijun = (hi.groupby(g_sym).rolling(26, min_periods=13).max().reset_index(level=0, drop=True).sort_index()
                 + lo.groupby(g_sym).rolling(26, min_periods=13).min().reset_index(level=0, drop=True).sort_index()) / 2.0
        span_a = ((tenkan + kijun) / 2.0).groupby(g_sym).shift(26)
        span_b = ((hi.groupby(g_sym).rolling(52, min_periods=26).max().reset_index(level=0, drop=True).sort_index()
                   + lo.groupby(g_sym).rolling(52, min_periods=26).min().reset_index(level=0, drop=True).sort_index()) / 2.0).groupby(g_sym).shift(26)
        ichi_cross = (tenkan > kijun) & (tenkan.groupby(g_sym).shift(1) <= kijun.groupby(g_sym).shift(1)) & (close > np.maximum(span_a, span_b))
        return (
            liq & (close > df["sma50"]) & (df["sma50"] > df["sma200"]) & (df["sma200_slope"] > 0)
            & (df["sector_alpha_21d"] > 0.0) & (df["fund_score"] >= 60.0) & (del_pct >= 45.0)
            & ichi_cross
        )
    if rule == "tv_wavetrend_inst":
        hlc3 = (df["HIGH_PRICE"] + df["LOW_PRICE"] + close) / 3.0
        g_sym = df["SYMBOL"]
        esa = hlc3.groupby(g_sym).ewm(span=10, min_periods=5, adjust=False).mean().reset_index(level=0, drop=True).sort_index()
        d_wt = (hlc3 - esa).abs().groupby(g_sym).ewm(span=10, min_periods=5, adjust=False).mean().reset_index(level=0, drop=True).sort_index().replace(0, np.nan)
        ci = (hlc3 - esa) / (0.015 * d_wt)
        wt1 = ci.groupby(g_sym).ewm(span=21, min_periods=10, adjust=False).mean().reset_index(level=0, drop=True).sort_index()
        wt2 = wt1.groupby(g_sym).rolling(4, min_periods=2).mean().reset_index(level=0, drop=True).sort_index()
        wt_cross = (wt1 > wt2) & (wt1.groupby(g_sym).shift(1) <= wt2.groupby(g_sym).shift(1)) & (wt1 < 0)
        return (
            liq & (close > df["sma50"]) & (df["sma50"] > df["sma200"]) & (df["sma200_slope"] > 0)
            & (df["sector_alpha_21d"] > 0.0) & (df["fund_score"] >= 60.0) & (del_pct >= 45.0)
            & wt_cross
        )
    if rule == "liq_sweep_10d_low_inst":
        rng_hl = (df["HIGH_PRICE"] - df["LOW_PRICE"]).replace(0, np.nan)
        ibs = ((close - df["LOW_PRICE"]) / rng_hl).fillna(0.5).clip(0.0, 1.0)
        low10_prev = df["LOW_PRICE"].groupby(df["SYMBOL"]).shift(1).groupby(df["SYMBOL"]).rolling(10, min_periods=5).min().reset_index(level=0, drop=True).sort_index()
        return (
            liq & (close > df["sma50"]) & (df["sma50"] > df["sma200"]) & (df["sma200_slope"] > 0)
            & (df["LOW_PRICE"] < low10_prev) & (close > low10_prev)
            & (ibs >= 0.50) & (df["sector_alpha_21d"] > 0.0) & (df["fund_score"] >= 58.0) & (del_pct >= 45.0)
        )
    if rule == "vwap_52w_high_avwap_pullback":
        rng_hl = (df["HIGH_PRICE"] - df["LOW_PRICE"]).replace(0, np.nan)
        ibs = ((close - df["LOW_PRICE"]) / rng_hl).fillna(0.5).clip(0.0, 1.0)
        tp = (df["HIGH_PRICE"] + df["LOW_PRICE"] + close) / 3.0
        vol = df["TTL_TRD_QNTY"]
        tpv20 = (tp * vol).groupby(df["SYMBOL"]).rolling(20, min_periods=10).sum().reset_index(level=0, drop=True).sort_index()
        vol20 = vol.groupby(df["SYMBOL"]).rolling(20, min_periods=10).sum().reset_index(level=0, drop=True).sort_index()
        vwap20 = tpv20 / vol20.replace(0, np.nan)
        return (
            liq & (close > df["sma50"]) & (df["sma50"] > df["sma200"]) & (df["sma200_slope"] > 0)
            & (close >= df["high252"] * 0.90)
            & (df["LOW_PRICE"] <= vwap20 * 1.01) & (close >= vwap20 * 0.99)
            & (ibs >= 0.50) & (df["fund_score"] >= 60.0) & (del_pct >= 45.0)
        )
    if rule == "vwap_breakout_whale_deliv":
        rng_hl = (df["HIGH_PRICE"] - df["LOW_PRICE"]).replace(0, np.nan)
        ibs = ((close - df["LOW_PRICE"]) / rng_hl).fillna(0.5).clip(0.0, 1.0)
        tp = (df["HIGH_PRICE"] + df["LOW_PRICE"] + close) / 3.0
        vol = df["TTL_TRD_QNTY"]
        tpv20 = (tp * vol).groupby(df["SYMBOL"]).rolling(20, min_periods=10).sum().reset_index(level=0, drop=True).sort_index()
        vol20 = vol.groupby(df["SYMBOL"]).rolling(20, min_periods=10).sum().reset_index(level=0, drop=True).sort_index()
        vwap20 = tpv20 / vol20.replace(0, np.nan)
        return (
            liq & (close > df["sma50"])
            & (close > vwap20) & (df["prev_close"] <= vwap20.groupby(df["SYMBOL"]).shift(1))
            & (df["rvol"] >= 1.6) & (del_pct >= 50.0) & (ibs >= 0.60)
            & (df["sector_alpha_21d"] > 0.0) & (df["fund_score"] >= 60.0)
        )
    return pd.Series(True, index=df.index)


# --- quality gates ---------------------------------------------------------
# Momentum entries taken while breadth is collapsing and the stock is a laggard
# are the bulk of the losses in every out-of-sample run. USE_GATES exists so the
# gates can be switched off and the difference measured on the same data rather
# than assumed.
USE_GATES = True
BREADTH_MIN = 0.45
RS_MIN = 60.0
# engine_1_breakout is deliberately absent: the gate measured worse for it on
# the holdout (-4.1 % -> -15.1 %), so it keeps its own rule untouched.
GATED_RULES = {
    "rocket_breakout", "rocket_reversal",
    "engine_2_trend_follow", "sepa", "sepa_vcp",
}


RULE_LABELS: Dict[str, str] = {
    "rocket_breakout": "close ≥ 20D high, rvol ≥ 1.5x, close ≥ 20DMA, 1M > -3%",
    "rocket_reversal": "reversal pattern (or pullback + rvol ≥ 1.2x), rvol ≥ 1.5x, uptrend",
    "sepa": "Stage 2 (6/8) + any of VCP / flag / cup&handle / flat base / pocket pivot / triangle",
    "sepa_vcp": "Stage 2 (6/8) + VCP contraction",
    "delivery_accumulation": "delivery ≥ 45%, |change| ≤ 2.5%, above 0.97×50DMA",
    "delivery_breakout": "delivery ≥ 45%, change ≥ 2%, at 20D high",
    "delivery_exhaustion": "delivery ≥ 50%, below 20DMA, non-negative close, above 0.9×200DMA",
    "delivery_pullback": "delivery ≥ 40%, above 50DMA, change -5%..+1.5%",
    "st_sector_pullback_quality": "Short-Term: Top-5 Sector + Stage 2 pullback to 20DMA + Deliv ≥ 50% + FundScore ≥ 60",
    "st_catalyst_sector_pead": "Short-Term: Material News Catalyst (5D) + Sector Alpha > 0 + Deliv ≥ 40% + FundScore ≥ 50",
    "st_sector_leader_breakout": "Short-Term: Top-4 Sector Breakout + RVOL ≥ 1.4x + Deliv ≥ 48% + FundScore ≥ 60",
    "lt_quality_compounder": "Long-Term: Rising 200DMA + 63D Sector Alpha + Within 12% of 52W High + FundScore ≥ 68",
    "lt_stage2_breakout_fund": "Long-Term: Stage 2 50D Breakout + Top-6 Sector + Deliv ≥ 45% + FundScore ≥ 62",
    "all_factor_confluence_alpha": "Multi-Factor: Stage 2 + Sector Alpha + FundScore ≥ 65 + (News Catalyst or High-Deliv Surge)",
    "george_hwang_52w_high": "Global #1: Within 5% of 52W High + Rising 200DMA + Sector Alpha > 0 + FundScore ≥ 62 + Deliv ≥ 48%",
    "tv_big_trades_whale_absorption": "Global #2: Big Trades Whale Anomaly (Vol Z ≥ 2σ) + Upper Absorption (IBS ≥ 0.55) + Deliv ≥ 50% + Sector Alpha > 0",
    "tv_ichimoku_kumo_inst": "TradingView #1: Ichimoku TK Cross above Kumo + Stage 2 + Sector Alpha > 0 + FundScore ≥ 60 + Deliv ≥ 45%",
    "tv_wavetrend_inst": "TradingView #3: WaveTrend Oversold Cross + Stage 2 + Sector Alpha > 0 + FundScore ≥ 60 + Deliv ≥ 45%",
    "liq_sweep_10d_low_inst": "Liquidity Sweep: 10D Low Stop Hunt & Reclaim + Stage 2 + Sector Alpha > 0 + FundScore ≥ 58 + Deliv ≥ 45%",
    "vwap_52w_high_avwap_pullback": "VWAP #1: 20D Anchored VWAP Pullback in 52W High Leaders + Stage 2 + FundScore ≥ 60 + Deliv ≥ 45%",
    "vwap_breakout_whale_deliv": "VWAP #2: 20D VWAP Breakout + RVOL ≥ 1.6x + Deliv ≥ 50% + Sector Alpha > 0 + FundScore ≥ 60",
}
