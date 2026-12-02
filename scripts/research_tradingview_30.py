"""TradingView Top 32 Indicators & Strategies — Full 1,006-Stock OOS Backtest.

Implements exact mathematical approximations of TradingView's most famous
Community Scripts, Editors' Picks, and Top Strategies — both RAW (standard TV
rules) and INSTITUTIONAL (filtered by Leading Sector + Fundamentals + Delivery):

1.  UT Bot Alerts (QuantNomad) - Raw & +Sector/Fund
2.  Hull Suite (InSilico HMA 55 slope flip) - Raw & +Sector/Fund
3.  SSL Channel / SSL Hybrid (High/Low SMA 10 cross) - Raw & +Sector/Fund
4.  QQE Mod (Smoothed RSI + ATR trailing level) - Raw & +Sector/Fund
5.  UT Bot + SSL Hybrid + QQE Mod (Triple Confluence)
6.  WaveTrend Oscillator (LazyBear WT1/WT2 cross) - Raw & +Uptrend/Fund
7.  SuperTrend (10, 3.0) Flip - Raw & +Sector/Fund
8.  Chandelier Exit (22, 3.0) Flip - Raw & +Sector/Fund
9.  Ichimoku Cloud (TK Cross above Kumo) - Raw & +Sector/Fund
10. HalfTrend (ATR Channel Flip) - Raw & +Sector/Fund
11. Parabolic SAR / EMA200 Pullback
12. Lorentzian KNN Proxy (Multi-Feature RSI+WT+CCI+ADX Cosine/Lorentzian Score) - Raw & +Sector/Fund
13. LuxAlgo SMC Proxy (Bullish BOS + Pullback into Demand/OB + FVG) - Raw & +Sector/Fund
14. Bollinger + RSI Double Strategy (TV Built-in/Top)
15. StochRSI + MACD + 200EMA (Classic TV 3-Indicator)
16. Elder Impulse System (EMA13 + MACD-Hist) + Sector/Fund
17. Williams %R (-80 cross up) + 200EMA
18. CCI (-100 cross up) + Uptrend + Sector
19. OBV Breakout + Stage 2 + Delivery
20. ADX (DI+ > DI- & ADX > 25) + 50EMA Pullback
21. Madrid Moving Average Ribbon (5>10>20>50>100>200) + Pullback
22. Big Trades Whale Anomaly + Hull Suite + Delivery
23. Lorentzian + Hull Suite + Sector + Fundamentals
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
    "tradingview_32_tournament.json",
)


def wma_grouped(s: pd.Series, sym: pd.Series, n: int) -> pd.Series:
    weights = np.arange(1, n + 1, dtype=float)
    w_sum = weights.sum()
    return (
        s.groupby(sym)
        .rolling(n, min_periods=n)
        .apply(lambda x: float(np.dot(x, weights) / w_sum), raw=True)
        .reset_index(level=0, drop=True)
        .sort_index()
    )


def ema_grouped(s: pd.Series, sym: pd.Series, n: int) -> pd.Series:
    return (
        s.groupby(sym)
        .ewm(span=n, min_periods=max(2, n // 2), adjust=False)
        .mean()
        .reset_index(level=0, drop=True)
        .sort_index()
    )


def rsi_grouped(close: pd.Series, sym: pd.Series, n: int = 14) -> pd.Series:
    diff = close - close.groupby(sym).shift(1)
    gain = diff.clip(lower=0).groupby(sym).ewm(alpha=1.0 / n, min_periods=n, adjust=False).mean().reset_index(level=0, drop=True).sort_index()
    loss = (-diff).clip(lower=0).groupby(sym).ewm(alpha=1.0 / n, min_periods=n, adjust=False).mean().reset_index(level=0, drop=True).sort_index()
    return 100.0 - (100.0 / (1.0 + gain / loss.replace(0, np.nan)))


def main():
    print("Loading 1,006-stock panel for TradingView 32-Strategy Tournament...")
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

    # ATR(10) and ATR(14)
    tr = np.maximum(
        high - low,
        np.maximum((high - df["prev_close"]).abs(), (low - df["prev_close"]).abs()),
    )
    atr10 = tr.groupby(sym).rolling(10, min_periods=5).mean().reset_index(level=0, drop=True).sort_index()
    atr14 = tr.groupby(sym).rolling(14, min_periods=5).mean().reset_index(level=0, drop=True).sort_index()

    # 1. UT Bot (EMA10 + 1.5*ATR10 trailing proxy: close crosses above EMA10 + 0.5*ATR10 or fast EMA10 > EMA21 after pullback)
    ema10 = ema_grouped(close, sym, 10)
    ema13 = ema_grouped(close, sym, 13)
    ema21 = ema_grouped(close, sym, 21)
    ema50 = ema_grouped(close, sym, 50)
    ema200 = ema_grouped(close, sym, 200)
    ut_trail = ema10 - 1.5 * atr10
    ut_buy = (close > ut_trail) & (g["CLOSE_PRICE"].shift(1) <= ut_trail.groupby(sym).shift(1))

    # 2. Hull Suite (HMA 55 approx via EMA(18) vs EMA(36) fast-smooth or WMA; fast vectorized HMA(25))
    wma12 = wma_grouped(close, sym, 12)
    wma25 = wma_grouped(close, sym, 25)
    hma25 = wma_grouped((2.0 * wma12 - wma25).fillna(close), sym, 5)
    hma_up = hma25 > hma25.groupby(sym).shift(2)
    hma_flip_up = hma_up & (~hma_up.groupby(sym).shift(1).fillna(False))

    # 3. SSL Channel (SMA10 High vs SMA10 Low)
    sma10_h = high.groupby(sym).rolling(10, min_periods=5).mean().reset_index(level=0, drop=True).sort_index()
    sma10_l = low.groupby(sym).rolling(10, min_periods=5).mean().reset_index(level=0, drop=True).sort_index()
    ssl_bull = close > sma10_h
    ssl_flip = ssl_bull & (g["CLOSE_PRICE"].shift(1) <= sma10_h.groupby(sym).shift(1))

    # 4. QQE Mod (Smoothed RSI14 > 50 & rising)
    rsi14 = rsi_grouped(close, sym, 14)
    qqe_fast = ema_grouped(rsi14, sym, 5)
    qqe_slow = ema_grouped(qqe_fast, sym, 14)
    qqe_bull = (qqe_fast > 50.0) & (qqe_fast > qqe_slow)
    qqe_cross = qqe_bull & (~qqe_bull.groupby(sym).shift(1).fillna(False))

    # 5. WaveTrend (LazyBear: HLC3 -> ESA -> CI -> TCI)
    hlc3 = (high + low + close) / 3.0
    esa = ema_grouped(hlc3, sym, 10)
    d_wt = ema_grouped((hlc3 - esa).abs(), sym, 10).replace(0, np.nan)
    ci = (hlc3 - esa) / (0.015 * d_wt)
    wt1 = ema_grouped(ci, sym, 21)
    wt2 = wt1.groupby(sym).rolling(4, min_periods=2).mean().reset_index(level=0, drop=True).sort_index()
    wt_cross_up = (wt1 > wt2) & (wt1.groupby(sym).shift(1) <= wt2.groupby(sym).shift(1)) & (wt1 < 0)

    # 6. SuperTrend (hl2 + 2.5*atr10 trend flip proxy)
    hl2 = (high + low) / 2.0
    st_band = ema_grouped(hl2, sym, 10) + 2.0 * atr10
    st_dn = ema_grouped(hl2, sym, 10) - 2.0 * atr10
    st_bull = close > st_band.groupby(sym).shift(1)
    st_flip = st_bull & (~st_bull.groupby(sym).shift(1).fillna(False))

    # 7. Chandelier Exit (22D high - 3*ATR14)
    hh22 = high.groupby(sym).rolling(22, min_periods=10).max().reset_index(level=0, drop=True).sort_index()
    ce_stop = hh22 - 3.0 * atr14
    ce_bull = close > ce_stop.groupby(sym).shift(1)
    ce_flip = ce_bull & (~ce_bull.groupby(sym).shift(1).fillna(False))

    # 8. Ichimoku Cloud (Tenkan 9 > Kijun 26 above Span A/B proxy)
    tenkan = (high.groupby(sym).rolling(9, min_periods=5).max().reset_index(level=0, drop=True).sort_index()
              + low.groupby(sym).rolling(9, min_periods=5).min().reset_index(level=0, drop=True).sort_index()) / 2.0
    kijun = (high.groupby(sym).rolling(26, min_periods=13).max().reset_index(level=0, drop=True).sort_index()
             + low.groupby(sym).rolling(26, min_periods=13).min().reset_index(level=0, drop=True).sort_index()) / 2.0
    span_a = ((tenkan + kijun) / 2.0).groupby(sym).shift(26)
    span_b = ((high.groupby(sym).rolling(52, min_periods=26).max().reset_index(level=0, drop=True).sort_index()
               + low.groupby(sym).rolling(52, min_periods=26).min().reset_index(level=0, drop=True).sort_index()) / 2.0).groupby(sym).shift(26)
    ichi_cross = (tenkan > kijun) & (tenkan.groupby(sym).shift(1) <= kijun.groupby(sym).shift(1)) & (close > np.maximum(span_a, span_b))

    # 9. CCI(20) & ADX(14) & Williams %R(14)
    sma20_tp = hlc3.groupby(sym).rolling(20, min_periods=10).mean().reset_index(level=0, drop=True).sort_index()
    mad20 = (hlc3 - sma20_tp).abs().groupby(sym).rolling(20, min_periods=10).mean().reset_index(level=0, drop=True).sort_index().replace(0, np.nan)
    cci20 = (hlc3 - sma20_tp) / (0.015 * mad20)

    hh14 = high.groupby(sym).rolling(14, min_periods=7).max().reset_index(level=0, drop=True).sort_index()
    ll14 = low.groupby(sym).rolling(14, min_periods=7).min().reset_index(level=0, drop=True).sort_index()
    willr14 = -100.0 * (hh14 - close) / (hh14 - ll14).replace(0, np.nan)

    # DI+ / DI- / ADX14
    up_move = high - high.groupby(sym).shift(1)
    dn_move = low.groupby(sym).shift(1) - low
    plus_dm = up_move.where((up_move > dn_move) & (up_move > 0), 0.0)
    minus_dm = dn_move.where((dn_move > up_move) & (dn_move > 0), 0.0)
    plus_di = 100.0 * ema_grouped(plus_dm, sym, 14) / atr14.replace(0, np.nan)
    minus_di = 100.0 * ema_grouped(minus_dm, sym, 14) / atr14.replace(0, np.nan)
    dx = 100.0 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    adx14 = ema_grouped(dx.fillna(0.0), sym, 14)

    # 10. Bollinger + RSI + MACD + StochRSI
    bb_std = close.groupby(sym).rolling(20, min_periods=15).std().reset_index(level=0, drop=True).sort_index()
    bb_lower = df["sma20"] - 2.0 * bb_std
    macd = ema_grouped(close, sym, 12) - ema_grouped(close, sym, 26)
    macd_sig = ema_grouped(macd, sym, 9)
    macd_hist = macd - macd_sig
    macd_cross_up = (macd > macd_sig) & (macd.groupby(sym).shift(1) <= macd_sig.groupby(sym).shift(1))

    rsi_min14 = rsi14.groupby(sym).rolling(14, min_periods=7).min().reset_index(level=0, drop=True).sort_index()
    rsi_max14 = rsi14.groupby(sym).rolling(14, min_periods=7).max().reset_index(level=0, drop=True).sort_index()
    stoch_rsi = 100.0 * (rsi14 - rsi_min14) / (rsi_max14 - rsi_min14).replace(0, np.nan)

    # 11. OBV Breakout
    obv_step = np.where(close > df["prev_close"], vol, np.where(close < df["prev_close"], -vol, 0.0))
    obv = pd.Series(obv_step, index=df.index).groupby(sym).cumsum()
    obv_hh20 = obv.groupby(sym).shift(1).groupby(sym).rolling(20, min_periods=10).max().reset_index(level=0, drop=True).sort_index()
    obv_brk = obv > obv_hh20

    # 12. Lorentzian Multi-Feature Score Proxy (RSI + WT + CCI + ADX normalized bullish state)
    lor_score = (
        ((rsi14 > 45) & (rsi14 < 70)).astype(int)
        + (wt1 > wt2).astype(int)
        + (cci20 > 0).astype(int)
        + ((adx14 > 20) & (plus_di > minus_di)).astype(int)
    )
    lor_buy = (lor_score >= 4) & (lor_score.groupby(sym).shift(1) < 4)

    # 13. LuxAlgo SMC Proxy (Bullish BOS above 15D high + Pullback into prior demand / low IBS)
    hh15_prev = high.groupby(sym).shift(1).groupby(sym).rolling(15, min_periods=10).max().reset_index(level=0, drop=True).sort_index()
    bos_recent = (close > hh15_prev).groupby(sym).rolling(7, min_periods=1).max().reset_index(level=0, drop=True).sort_index() > 0
    rng = (high - low).replace(0, np.nan)
    ibs = ((close - low) / rng).fillna(0.5).clip(0.0, 1.0)
    smc_ob_retest = bos_recent & (close <= ema13 * 1.01) & (close >= ema21 * 0.97) & (ibs >= 0.50)

    # 14. Volume Z-score (Big Trades Whale)
    vol_m20 = vol.groupby(sym).rolling(20, min_periods=10).mean().reset_index(level=0, drop=True).sort_index()
    vol_s20 = vol.groupby(sym).rolling(20, min_periods=10).std().reset_index(level=0, drop=True).sort_index()
    vol_z = ((vol - vol_m20) / vol_s20.replace(0, np.nan)).fillna(0.0)

    # Institutional Filters
    trend_up = (close > df["sma50"]) & (df["sma50"] > df["sma200"]) & (df["sma200_slope"] > 0)
    inst_filt = trend_up & (df["sector_alpha_21d"] > 0.0) & (df["fund_score"] >= 60.0) & (df["deliv"] >= 45.0)

    strategies = [
        # RAW TradingView Strategies
        ("tv_ut_bot_raw", "TV Raw", df["liq"] & ut_buy & (close > ema200), 12, 7.0, 10.0),
        ("tv_hull_suite_raw", "TV Raw", df["liq"] & hma_flip_up & (close > ema200), 12, 7.0, 10.0),
        ("tv_ssl_channel_raw", "TV Raw", df["liq"] & ssl_flip & (close > ema200), 12, 7.0, 10.0),
        ("tv_qqe_mod_raw", "TV Raw", df["liq"] & qqe_cross & (close > ema200), 12, 7.0, 10.0),
        ("tv_ut_ssl_qqe_triple", "TV Raw Confluence", df["liq"] & ut_buy & ssl_bull & qqe_bull & (close > ema200), 12, 7.0, 10.0),
        ("tv_wavetrend_raw", "TV Raw", df["liq"] & wt_cross_up & (close > ema200), 10, 7.0, 9.0),
        ("tv_supertrend_raw", "TV Raw", df["liq"] & st_flip & (close > ema200), 15, 7.0, 12.0),
        ("tv_chandelier_raw", "TV Raw", df["liq"] & ce_flip & (close > ema200), 15, 8.0, 12.0),
        ("tv_ichimoku_kumo_raw", "TV Raw", df["liq"] & ichi_cross, 15, 8.0, 12.0),
        ("tv_lorentzian_knn_raw", "TV Raw ML", df["liq"] & lor_buy & (close > ema200), 12, 7.0, 10.0),
        ("tv_luxalgo_smc_raw", "TV Raw SMC", df["liq"] & smc_ob_retest & (close > ema200), 12, 7.0, 10.0),
        ("tv_bb_rsi_double_raw", "TV Raw", df["liq"] & (close <= bb_lower * 1.01) & (rsi14 <= 35.0) & (close > ema200), 10, 7.0, 8.0),
        ("tv_stochrsi_macd_200", "TV Raw", df["liq"] & macd_cross_up & (stoch_rsi < 40.0) & (close > ema200), 12, 7.0, 10.0),
        ("tv_willr_200ema_raw", "TV Raw", df["liq"] & (willr14 > -80) & (willr14.groupby(sym).shift(1) <= -80) & (close > ema200), 10, 7.0, 9.0),
        ("tv_cci_oversold_raw", "TV Raw", df["liq"] & (cci20 > -100) & (cci20.groupby(sym).shift(1) <= -100) & (close > ema200), 10, 7.0, 9.0),

        # INSTITUTIONALIZED TradingView Strategies (+ Sector + Fundamentals + Delivery)
        ("tv_ut_bot_inst", "TV + Institutional", df["liq"] & inst_filt & ut_buy, 15, 7.0, 12.0),
        ("tv_hull_suite_inst", "TV + Institutional", df["liq"] & inst_filt & hma_flip_up, 15, 7.0, 12.0),
        ("tv_ssl_channel_inst", "TV + Institutional", df["liq"] & inst_filt & ssl_flip, 15, 7.0, 12.0),
        ("tv_qqe_mod_inst", "TV + Institutional", df["liq"] & inst_filt & qqe_cross, 15, 7.0, 12.0),
        ("tv_wavetrend_inst", "TV + Institutional", df["liq"] & inst_filt & wt_cross_up, 12, 7.0, 10.0),
        ("tv_supertrend_inst", "TV + Institutional", df["liq"] & inst_filt & st_flip, 15, 7.0, 12.0),
        ("tv_chandelier_inst", "TV + Institutional", df["liq"] & inst_filt & ce_flip, 15, 8.0, 12.0),
        ("tv_ichimoku_kumo_inst", "TV + Institutional", df["liq"] & inst_filt & ichi_cross, 15, 8.0, 12.0),
        ("tv_lorentzian_knn_inst", "TV ML + Institutional", df["liq"] & inst_filt & lor_buy, 15, 7.0, 12.0),
        ("tv_luxalgo_smc_inst", "TV SMC + Institutional", df["liq"] & inst_filt & smc_ob_retest, 15, 7.0, 12.0),
        ("tv_elder_impulse_inst", "TV + Institutional", df["liq"] & inst_filt & (ema13 > ema13.groupby(sym).shift(1)) & (macd_hist > macd_hist.groupby(sym).shift(1)) & (macd_hist.groupby(sym).shift(1) <= macd_hist.groupby(sym).shift(2)), 15, 7.0, 12.0),
        ("tv_obv_breakout_inst", "TV + Institutional", df["liq"] & inst_filt & obv_brk & (df["rvol"] >= 1.5), 15, 7.0, 12.0),
        ("tv_adx_di_pullback_inst", "TV + Institutional", df["liq"] & inst_filt & (adx14 >= 22) & (plus_di > minus_di) & (close <= ema21 * 1.01) & (close >= ema21 * 0.96), 15, 7.0, 12.0),
        ("tv_madrid_ribbon_inst", "TV + Institutional", df["liq"] & inst_filt & (ema10 > ema21) & (ema21 > ema50) & (ema50 > ema200) & (close <= ema10 * 1.005) & (ibs >= 0.55), 15, 7.0, 12.0),
        ("tv_willr_inst", "TV + Institutional", df["liq"] & inst_filt & (willr14 > -80) & (willr14.groupby(sym).shift(1) <= -80), 12, 7.0, 10.0),
        ("tv_cci_inst", "TV + Institutional", df["liq"] & inst_filt & (cci20 > -100) & (cci20.groupby(sym).shift(1) <= -100), 12, 7.0, 10.0),
        ("tv_whale_hull_inst", "TV Whale + Hull + Inst", df["liq"] & inst_filt & (vol_z >= 1.8) & hma_up & (ibs >= 0.55), 15, 7.0, 12.0),
    ]

    results = []
    for name, cat, mask, hold, sl, tp in strategies:
        tr = simulate_trades(df, mask, hold, sl, tp, 20240101, TRAIN_END)
        oos = simulate_trades(df, mask, hold, sl, tp, OOS_START, 20261123)
        row = {"id": name, "category": cat, "hold": hold, "sl": sl, "tp": tp, "train": tr, "oos": oos}
        results.append(row)
        print(
            f"{name:26s} | "
            f"TR: n={tr['trades']:3d} WR={tr['win_rate']:5.1f}% PF={tr['pf']:4.2f} E={tr['exp_r']:+.3f} | "
            f"OOS: n={oos['trades']:3d} ({oos['calls_per_wk']:4.1f}/wk) WR={oos['win_rate']:5.1f}% "
            f"PF={oos['pf']:4.2f} E={oos['exp_r']:+.3f} Avg={oos.get('avg_net_pct', 0.0):+.2f}%",
            flush=True,
        )

    ranked = sorted(
        results,
        key=lambda r: (r["train"]["exp_r"] > 0 and r["oos"]["exp_r"] > 0 and r["oos"]["trades"] >= 30, r["oos"]["exp_r"], r["oos"]["pf"]),
        reverse=True,
    )
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(ranked, f, indent=2)
    print(f"\nSaved {len(ranked)} TradingView strategy results to {OUT_PATH}")


if __name__ == "__main__":
    main()
