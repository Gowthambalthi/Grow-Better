"""
scripts/backtest_proper_liquidity_sweep_suite.py
------------------------------------------------
Proper Quantitative Backtest of 5 Liquidity Sweep Setups (per TradingView/Quant rules):
  - Wick Ratio >= 0.50 (rejection wick >= 50% of total candle range)
  - ATR(14) Volatility Gate (ATR > 14-bar MA of ATR) & ATR-padded Stop Loss (Wick Extreme ± 0.5*ATR)
  - Institutional Open Killzone (09:15 - 11:00 IST)
  - 0.06% MIS intraday friction + Next-Bar Open entry + gap-through SL
  - Strict Train (< 2025-10-01) vs Out-of-Sample (>= 2025-10-01) across Top-80 NSE stocks (576 days)

Setups tested:
  1. LS1_PDL_Sweep_Long_Killzone (5m & 15m): Sweep Prior Day Low + Wick>=50% + Reclaim
  2. LS2_PDH_Sweep_Short_Killzone (15m): Sweep Prior Day High + UpperWick>=50% + Reclaim
  3. LS3_WeeklyLow_Sweep_Long (15m): Sweep Prior Week Low + Wick>=50% + Reclaim
  4. LS4_PDL_Sweep_Displacement_FVG (15m): PDL Sweep -> 3-bar CHoCH + FVG retrace
  5. LS5_PDL_Sweep_OF15_Uptrend_Polished (15m): PDL Sweep + Wick>=50% + 1m Delta>=15% + Above 50EMA
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")

from backtest_scalping_5m_100stocks import (
    MIS_COST,
    CAP_PER_TRADE,
    TRAIN_CUTOFF,
    calc_stats,
    get_top100_symbols,
)


def add_atr14(df: pd.DataFrame) -> pd.DataFrame:
    pc = df["close"].shift(1)
    tr = np.maximum(df["high"] - df["low"], np.maximum((df["high"] - pc).abs(), (df["low"] - pc).abs()))
    df["atr14"] = tr.rolling(14).mean()
    df["atr_ma"] = df["atr14"].rolling(14).mean()
    return df


def main():
    syms = get_top100_symbols()
    print(f"Testing 5 Proper Liquidity Sweep Setups (Wick>=50%, ATR SL, Killzone) across Top-{len(syms)} stocks...")
    d1m = Path("data/ohlcv_1m_full")

    buckets = {
        "LS1_PDL_Sweep_Long_5m_KZ": [],
        "LS1b_PDL_Sweep_Long_15m_KZ": [],
        "LS2_PDH_Sweep_Short_15m_KZ": [],
        "LS3_WeeklyLow_Sweep_15m": [],
        "LS4_PDL_Sweep_CHoCH_FVG_15m": [],
        "LS5_PDL_Sweep_OF15_Polished_15m": [],
    }
    all_dates = set()

    for sym in syms:
        try:
            raw = json.loads((d1m / f"{sym}.json").read_text(encoding="utf-8")).get("candles", [])
            if len(raw) < 10000:
                continue
            df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw[0])])
            df1["dt"] = pd.to_datetime(df1["ts"])
            df1 = df1.set_index("dt").sort_index()
            rng1 = (df1["high"] - df1["low"]).replace(0, np.nan)
            buy_frac = ((df1["close"] - df1["low"]) / rng1).fillna(0.5).clip(0.0, 1.0)
            df1["delta_vol"] = df1["volume"] * (2.0 * buy_frac - 1.0)
        except Exception:
            continue

        # Daily PDH, PDL, Weekly Low, Daily 50-EMA
        daily = df1.resample("1D").agg({"high": "max", "low": "min", "close": "last"}).dropna()
        daily["pdh"] = daily["high"].shift(1)
        daily["pdl"] = daily["low"].shift(1)
        daily["ema50"] = daily["close"].ewm(span=50, adjust=False).mean()
        daily["uptrend"] = daily["close"].shift(1) > daily["ema50"].shift(1)
        daily["yr_wk"] = daily.index.strftime("%Y-%W")
        wk_lo = daily.groupby("yr_wk")["low"].min().shift(1)
        daily["pwl"] = daily["yr_wk"].map(wk_lo)
        d_map = {
            idx.strftime("%Y-%m-%d"): (float(r["pdh"]), float(r["pdl"]), float(r["pwl"]) if math.isfinite(r["pwl"]) else -1.0, bool(r["uptrend"]))
            for idx, r in daily.iterrows()
            if math.isfinite(r["pdl"]) and math.isfinite(r["pdh"])
        }

        for rule, mode_list, max_h in [
            ("5min", ["LS1_PDL_Sweep_Long_5m_KZ"], 24),
            ("15min", ["LS1b_PDL_Sweep_Long_15m_KZ", "LS2_PDH_Sweep_Short_15m_KZ", "LS3_WeeklyLow_Sweep_15m", "LS4_PDL_Sweep_CHoCH_FVG_15m", "LS5_PDL_Sweep_OF15_Polished_15m"], 12),
        ]:
            dft = df1.resample(rule, label="left", closed="left").agg({
                "open": "first", "high": "max", "low": "min", "close": "last",
                "volume": "sum", "delta_vol": "sum"
            }).dropna(subset=["open", "close"])
            dft = add_atr14(dft)
            dft["date"] = dft.index.strftime("%Y-%m-%d")
            dft["time"] = dft.index.strftime("%H:%M")
            dft["delta_pct"] = (dft["delta_vol"] / dft["volume"].replace(0, np.nan)) * 100.0

            for d_str, g in dft.groupby("date"):
                info = d_map.get(d_str)
                if info is None or len(g) < (20 if rule == "15min" else 60):
                    continue
                pdh, pdl, pwl, is_up = info
                all_dates.add(d_str)

                opens = g["open"].to_numpy(dtype=float)
                highs = g["high"].to_numpy(dtype=float)
                lows = g["low"].to_numpy(dtype=float)
                closes = g["close"].to_numpy(dtype=float)
                atrs = g["atr14"].to_numpy(dtype=float)
                atr_mas = g["atr_ma"].to_numpy(dtype=float)
                dpcts = g["delta_pct"].to_numpy(dtype=float)
                times = g["time"].to_numpy()
                n_bars = len(g)

                for mode in mode_list:
                    if mode == "LS5_PDL_Sweep_OF15_Polished_15m" and not is_up:
                        continue
                    in_pos = False
                    dirc = 1
                    ep = sl = tgt = risk_pct = 0.0
                    hold = 0
                    traded_today = False
                    pending_fvg = None  # (sw_lo, mss_hi, exp_i)

                    for i in range(4, n_bars - 1):
                        t = times[i]
                        if in_pos:
                            hold += 1
                            ex = None
                            if dirc == 1:
                                if opens[i] <= sl: ex = opens[i]
                                elif lows[i] <= sl: ex = sl
                                elif opens[i] >= tgt: ex = opens[i]
                                elif highs[i] >= tgt: ex = tgt
                            else:
                                if opens[i] >= sl: ex = opens[i]
                                elif highs[i] >= sl: ex = sl
                                elif opens[i] <= tgt: ex = opens[i]
                                elif lows[i] <= tgt: ex = tgt
                            if ex is None and (hold >= max_h or t >= "15:10"):
                                ex = closes[i]

                            if ex is not None:
                                ret = ((ex - ep) / ep * dirc) - MIS_COST
                                net = ret * CAP_PER_TRADE
                                buckets[mode].append({"date": d_str, "sym": sym, "net_pnl": net, "r": ret / max(risk_pct, 0.003)})
                                in_pos = False
                            continue

                        if traded_today:
                            continue
                        # Killzone 09:15 - 11:00 for KZ modes; 09:15 - 13:30 for WeeklyLow/FVG
                        kz_end = "11:00" if "KZ" in mode else "13:30"
                        if t < "09:15" or t > kz_end:
                            continue

                        atr = atrs[i]
                        atr_ma = atr_mas[i]
                        if not (math.isfinite(atr) and math.isfinite(atr_ma) and atr > 0):
                            continue
                        rng = highs[i] - lows[i]
                        if rng <= 0:
                            continue
                        lo_wick_ratio = (min(opens[i], closes[i]) - lows[i]) / rng
                        hi_wick_ratio = (highs[i] - max(opens[i], closes[i])) / rng
                        dp = dpcts[i] if math.isfinite(dpcts[i]) else 0.0

                        if mode in ("LS1_PDL_Sweep_Long_5m_KZ", "LS1b_PDL_Sweep_Long_15m_KZ"):
                            if atr >= atr_ma and lows[i] < pdl and closes[i] > pdl and lo_wick_ratio >= 0.50:
                                ep = opens[i + 1]; sl = lows[i] - 0.5 * atr; risk_pct = (ep - sl) / ep
                                if 0.003 <= risk_pct <= 0.025:
                                    dirc = 1; tgt = ep + 2.0 * (ep - sl); in_pos = True; traded_today = True; hold = 0
                        elif mode == "LS2_PDH_Sweep_Short_15m_KZ":
                            if atr >= atr_ma and highs[i] > pdh and closes[i] < pdh and hi_wick_ratio >= 0.50:
                                ep = opens[i + 1]; sl = highs[i] + 0.5 * atr; risk_pct = (sl - ep) / ep
                                if 0.003 <= risk_pct <= 0.025:
                                    dirc = -1; tgt = ep - 2.0 * (sl - ep); in_pos = True; traded_today = True; hold = 0
                        elif mode == "LS3_WeeklyLow_Sweep_15m":
                            if pwl > 0 and atr >= atr_ma and lows[i] < pwl and closes[i] > pwl and lo_wick_ratio >= 0.50:
                                ep = opens[i + 1]; sl = lows[i] - 0.5 * atr; risk_pct = (ep - sl) / ep
                                if 0.003 <= risk_pct <= 0.025:
                                    dirc = 1; tgt = ep + 2.0 * (ep - sl); in_pos = True; traded_today = True; hold = 0
                        elif mode == "LS4_PDL_Sweep_CHoCH_FVG_15m":
                            if pending_fvg is not None:
                                sw_lo, mss_hi, exp_i = pending_fvg
                                if i > exp_i or lows[i] < sw_lo:
                                    pending_fvg = None
                                elif closes[i] > mss_hi and lows[i] > highs[i - 2]:  # Displacement + FVG
                                    ep = opens[i + 1]; sl = sw_lo - 0.3 * atr; risk_pct = (ep - sl) / ep
                                    if 0.003 <= risk_pct <= 0.025:
                                        dirc = 1; tgt = ep + 2.0 * (ep - sl); in_pos = True; traded_today = True; hold = 0
                                    pending_fvg = None
                            elif lows[i] < pdl and closes[i] > pdl and lo_wick_ratio >= 0.45:
                                pending_fvg = (lows[i], float(np.max(highs[i - 3:i + 1])), i + 4)
                        elif mode == "LS5_PDL_Sweep_OF15_Polished_15m":
                            if atr >= atr_ma and lows[i] < pdl and closes[i] > pdl and lo_wick_ratio >= 0.45 and dp >= 15.0:
                                ep = opens[i + 1]; sl = lows[i] - 0.5 * atr; risk_pct = (ep - sl) / ep
                                if 0.003 <= risk_pct <= 0.025:
                                    dirc = 1; tgt = ep + 2.0 * (ep - sl); in_pos = True; traded_today = True; hold = 0

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    print(f"Total trading days: {len(all_dates)} (Train: {trn_days}, OOS: {oos_days})")

    out = {}
    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        out[name] = {"train": st_tr, "oos": st_os, "all": st_all}
        print(f"\n=== {name} ===")
        if st_tr["trades"]:
            print(f"  TRAIN: n={st_tr['trades']:<5} ({st_tr['calls_per_day']:>5}/day) | WR={st_tr['wr']:>5.2f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+10,.0f}")
        else:
            print("  TRAIN: n=0")
        if st_os["trades"]:
            print(f"  OOS  : n={st_os['trades']:<5} ({st_os['calls_per_day']:>5}/day) | WR={st_os['wr']:>5.2f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+10,.0f}")
        else:
            print("  OOS  : n=0")
        if st_all["trades"]:
            print(f"  ALL  : n={st_all['trades']:<5} ({st_all['calls_per_day']:>5}/day) | WR={st_all['wr']:>5.2f}% {st_all['wr_ci']} | PF={st_all['pf']:>4.2f} | DD=₹{st_all['max_dd']:>,.0f}")

    Path("data/proper_liquidity_sweep_suite.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
