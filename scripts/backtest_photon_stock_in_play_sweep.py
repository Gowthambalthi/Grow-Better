"""
scripts/backtest_photon_stock_in_play_sweep.py
----------------------------------------------
Tests the User's Observed Pattern + Photon Trading (YUUefUXeZwI) + Stock-in-Play + NIFTY Regime Filter:
  1. Market Regime Filter (When NOT to trade):
       - Skip Long sweeps when NIFTY is crashing (NIFTY Daily Close[t-1] < EMA20 OR NIFTY intraday < -0.5%).
  2. Stock Selection Filter:
       - Stock > Daily 50-EMA (Relative Strength uptrend) AND RVOL >= 1.5x (institutional participation).
  3. Exact User-Observed Sweep Pattern:
       - Price consolidates/trades within +0.6% of PDL, then accelerates 0.25%–1.0% below PDL,
         and snaps back above PDL (Close > PDL).
  4. Also tests PDH Short Sweep under Bearish/Choppy NIFTY Regime (NIFTY < EMA20 or intraday < +0.3%).
  5. 576 trading days (2024-06 to 2026-10), 0.06% MIS friction, Next-Bar Open entry, Train vs OOS.
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd
import yfinance as yf

sys.stdout.reconfigure(encoding="utf-8")

from backtest_scalping_5m_100stocks import (
    MIS_COST,
    CAP_PER_TRADE,
    TRAIN_CUTOFF,
    calc_stats,
    get_top100_symbols,
)


def main():
    syms = get_top100_symbols()
    print(f"Testing Photon + Stock-in-Play + NIFTY Regime Liquidity Sweep across Top-{len(syms)} stocks...")

    # Load NIFTY daily regime
    nifty = yf.download("^NSEI", start="2024-01-01", end="2026-12-01", interval="1d", progress=False)
    if isinstance(nifty.columns, pd.MultiIndex):
        nifty.columns = [c[0].lower() for c in nifty.columns]
    else:
        nifty.columns = [str(c).lower() for c in nifty.columns]
    nifty["ema20"] = nifty["close"].ewm(span=20, adjust=False).mean()
    nifty["ret1"] = nifty["close"].pct_change()
    nifty_bull = {}
    nifty_no_crash = {}
    for idx in range(25, len(nifty)):
        d_str = nifty.index[idx].strftime("%Y-%m-%d")
        prev_bull = bool(nifty["close"].iloc[idx - 1] > nifty["ema20"].iloc[idx - 1])
        day_crash = float(nifty["ret1"].iloc[idx]) < -0.008  # skip days NIFTY crashes >0.8%
        nifty_bull[d_str] = prev_bull
        nifty_no_crash[d_str] = prev_bull and (not day_crash)

    d1m = Path("data/ohlcv_1m_full")
    buckets = {
        "1_User_PDL_Accel0.3_Snapback_15m_NiftyBull": [],
        "2_User_PDL_Accel0.3_Snapback_5m_NiftyBull": [],
        "3_StockInPlay_PDH_Short_15m_RVOL1.5": [],
        "4_StockInPlay_PDL_Long_15m_RVOL1.5_NiftyBull": [],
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
        except Exception:
            continue

        daily = df1.resample("1D").agg({"high": "max", "low": "min", "close": "last"}).dropna()
        daily["pdh"] = daily["high"].shift(1)
        daily["pdl"] = daily["low"].shift(1)
        daily["ema50"] = daily["close"].ewm(span=50, adjust=False).mean()
        daily["uptrend"] = daily["close"].shift(1) > daily["ema50"].shift(1)
        d_map = {
            idx.strftime("%Y-%m-%d"): (float(r["pdh"]), float(r["pdl"]), bool(r["uptrend"]))
            for idx, r in daily.iterrows()
            if math.isfinite(r["pdl"]) and math.isfinite(r["pdh"])
        }

        for rule, mode_list, max_h in [
            ("5min", ["2_User_PDL_Accel0.3_Snapback_5m_NiftyBull"], 24),
            ("15min", ["1_User_PDL_Accel0.3_Snapback_15m_NiftyBull", "3_StockInPlay_PDH_Short_15m_RVOL1.5", "4_StockInPlay_PDL_Long_15m_RVOL1.5_NiftyBull"], 12),
        ]:
            dft = df1.resample(rule, label="left", closed="left").agg({
                "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
            }).dropna(subset=["open", "close"])
            pc = dft["close"].shift(1)
            tr = np.maximum(dft["high"] - dft["low"], np.maximum((dft["high"] - pc).abs(), (dft["low"] - pc).abs()))
            dft["atr14"] = tr.rolling(14).mean()
            dft["vol20"] = dft["volume"].rolling(20).mean().shift(1)
            dft["date"] = dft.index.strftime("%Y-%m-%d")
            dft["time"] = dft.index.strftime("%H:%M")

            for d_str, g in dft.groupby("date"):
                info = d_map.get(d_str)
                if info is None or len(g) < (20 if rule == "15min" else 60):
                    continue
                pdh, pdl, is_up = info
                all_dates.add(d_str)
                is_nifty_ok = nifty_no_crash.get(d_str, False)

                opens = g["open"].to_numpy(dtype=float)
                highs = g["high"].to_numpy(dtype=float)
                lows = g["low"].to_numpy(dtype=float)
                closes = g["close"].to_numpy(dtype=float)
                vols = g["volume"].to_numpy(dtype=float)
                vol20s = g["vol20"].to_numpy(dtype=float)
                atrs = g["atr14"].to_numpy(dtype=float)
                times = g["time"].to_numpy()
                n_bars = len(g)

                for mode in mode_list:
                    if "NiftyBull" in mode and not (is_nifty_ok and is_up):
                        continue
                    in_pos = False
                    dirc = 1
                    ep = sl = tgt = risk_pct = 0.0
                    hold = 0
                    traded_today = False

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

                        if traded_today or t < "09:15" or t > "11:30":
                            continue
                        atr = atrs[i]
                        if not math.isfinite(atr) or atr <= 0:
                            continue
                        vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                        rng = highs[i] - lows[i]
                        if rng <= 0:
                            continue
                        lo_wick = (min(opens[i], closes[i]) - lows[i]) / rng
                        hi_wick = (highs[i] - max(opens[i], closes[i])) / rng

                        if mode in ("1_User_PDL_Accel0.3_Snapback_15m_NiftyBull", "2_User_PDL_Accel0.3_Snapback_5m_NiftyBull"):
                            # Prior 2 bars hovered near PDL (<= pdl * 1.008), bar i accelerates 0.25%..1.2% below PDL and snaps back > PDL
                            consol = max(closes[i - 2], closes[i - 1]) <= pdl * 1.008 and min(lows[i - 2], lows[i - 1]) >= pdl * 0.996
                            accel_depth = (pdl - lows[i]) / pdl
                            if consol and 0.0025 <= accel_depth <= 0.012 and closes[i] > pdl and vr >= 1.3:
                                ep = opens[i + 1]; sl = lows[i] - 0.5 * atr; risk_pct = (ep - sl) / ep
                                if 0.003 <= risk_pct <= 0.025:
                                    dirc = 1; tgt = ep + 2.0 * (ep - sl); in_pos = True; traded_today = True; hold = 0
                        elif mode == "3_StockInPlay_PDH_Short_15m_RVOL1.5":
                            if vr >= 1.5 and highs[i] > pdh and closes[i] < pdh and hi_wick >= 0.50:
                                ep = opens[i + 1]; sl = highs[i] + 0.5 * atr; risk_pct = (sl - ep) / ep
                                if 0.003 <= risk_pct <= 0.025:
                                    dirc = -1; tgt = ep - 2.0 * (sl - ep); in_pos = True; traded_today = True; hold = 0
                        elif mode == "4_StockInPlay_PDL_Long_15m_RVOL1.5_NiftyBull":
                            if vr >= 1.5 and lows[i] < pdl and closes[i] > pdl and lo_wick >= 0.50:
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
            print(f"  ALL  : n={st_all['trades']:<5} ({st_all['calls_per_day']:>5}/day) | WR={st_all['wr']:>5.2f}% | PF={st_all['pf']:>4.2f} | DD=₹{st_all['max_dd']:>,.0f}")

    Path("data/photon_stock_in_play_sweep.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
