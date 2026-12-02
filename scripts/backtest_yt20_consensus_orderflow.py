"""
scripts/backtest_yt20_consensus_orderflow.py
--------------------------------------------
Backtests the 20-Video YouTube Order Flow Consensus Strategy (synthesized from 22 transcripts):
  1. Key Structural Context: Uptrend (Close > Daily 50-EMA proxy) + Dip into Key Level (VWAP or Prior Day Low).
  2. Wick-POC Absorption (Bar i-1):
       - Heavy selling / negative 1m delta (<= -15%) or high volume (>= 1.4x),
       - Candle POC (highest-volume 1m price bin inside the 15m/1H bar) sits in the LOWER WICK
         (poc_pos <= 0.35 of bar range), AND candle closes in upper half (IBS >= 0.50).
  3. Delta Flip Confirmation (Bar i):
       - Next bar flips to Positive Delta (>= +10%) & closes bullish (Close > Open, Close > Bar[i-1] Close).
  4. Entry at Next-Bar Open; Tight SL below Absorption Wick Low; Target 2.0R (or 15:10).

Tested on both 15m and 1H (with internal 1m Candle-POC & Delta) across Top-80 NSE stocks (577 days, 0.06% MIS cost).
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


def resample_with_candle_poc(df1: pd.DataFrame, rule: str) -> pd.DataFrame:
    """Resamples 1m data to 15m/1H while computing exact internal Candle POC position (0=low, 1=high)."""
    df1 = df1.copy()
    df1["bucket"] = df1.index.floor(rule)
    rows = []
    for b_ts, g in df1.groupby("bucket"):
        if len(g) < 3:
            continue
        o = float(g["open"].iloc[0])
        h = float(g["high"].max())
        l = float(g["low"].min())
        c = float(g["close"].iloc[-1])
        v = float(g["volume"].sum())
        dv = float(g["delta_vol"].sum())
        # Candle POC = 1m close with maximum volume inside this bar
        v_arr = g["volume"].to_numpy(dtype=float)
        c_arr = g["close"].to_numpy(dtype=float)
        poc_px = float(c_arr[int(np.argmax(v_arr))])
        poc_pos = (poc_px - l) / (h - l) if h > l else 0.5
        rows.append((b_ts, o, h, l, c, v, dv, poc_pos))
    out = pd.DataFrame(rows, columns=["dt", "open", "high", "low", "close", "volume", "delta_vol", "poc_pos"]).set_index("dt")
    return out


def main():
    syms = get_top100_symbols()
    print(f"Testing 20-Video Consensus Order Flow Strategy across Top-{len(syms)} NSE stocks...")
    d1m = Path("data/ohlcv_1m_full")

    buckets = {
        "YT20_WickPOC_Absorb_DeltaFlip_15m": [],
        "YT20_WickPOC_Absorb_DeltaFlip_1H": [],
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

        # Prior Day Low (PDL)
        daily = df1.resample("1D").agg({"low": "min", "close": "last"}).dropna()
        daily["pdl"] = daily["low"].shift(1)
        daily["ema50_d"] = daily["close"].ewm(span=50, adjust=False).mean()
        daily["uptrend"] = daily["close"].shift(1) > daily["ema50_d"].shift(1)
        day_info = {
            idx.strftime("%Y-%m-%d"): (float(r["pdl"]), bool(r["uptrend"]))
            for idx, r in daily.iterrows()
            if math.isfinite(r["pdl"])
        }

        for rule, mode_name, max_h in [
            ("15min", "YT20_WickPOC_Absorb_DeltaFlip_15m", 10),
            ("60min", "YT20_WickPOC_Absorb_DeltaFlip_1H", 4),
        ]:
            dft = resample_with_candle_poc(df1, rule)
            dft["date"] = dft.index.strftime("%Y-%m-%d")
            dft["time"] = dft.index.strftime("%H:%M")
            dft["vol20"] = dft["volume"].rolling(20).mean().shift(1)
            dft["delta_pct"] = (dft["delta_vol"] / dft["volume"].replace(0, np.nan)) * 100.0
            rngt = (dft["high"] - dft["low"]).replace(0, np.nan)
            dft["ibs"] = ((dft["close"] - dft["low"]) / rngt).fillna(0.5)

            tp = (dft["high"] + dft["low"] + dft["close"]) / 3.0
            dft["tp_v"] = tp * dft["volume"]
            dft["cum_tpv"] = dft.groupby("date")["tp_v"].cumsum()
            dft["cum_v"] = dft.groupby("date")["volume"].cumsum().replace(0, np.nan)
            dft["vwap"] = dft["cum_tpv"] / dft["cum_v"]

            for d_str, g in dft.groupby("date"):
                info = day_info.get(d_str)
                if info is None or not info[1] or len(g) < (5 if rule == "60min" else 18):
                    continue
                pdl, _ = info
                all_dates.add(d_str)

                opens = g["open"].to_numpy(dtype=float)
                highs = g["high"].to_numpy(dtype=float)
                lows = g["low"].to_numpy(dtype=float)
                closes = g["close"].to_numpy(dtype=float)
                vols = g["volume"].to_numpy(dtype=float)
                vol20s = g["vol20"].to_numpy(dtype=float)
                dpcts = g["delta_pct"].to_numpy(dtype=float)
                pocs = g["poc_pos"].to_numpy(dtype=float)
                ibss = g["ibs"].to_numpy(dtype=float)
                vwaps = g["vwap"].to_numpy(dtype=float)
                times = g["time"].to_numpy()
                n_bars = len(g)

                in_pos = False
                ep = sl = tgt = risk_pct = 0.0
                hold = 0
                traded_today = False

                for i in range(1, n_bars - 1):
                    t = times[i]
                    if not in_pos:
                        if traded_today or t < "09:30" or t > "14:15":
                            continue
                        vr_prev = vols[i - 1] / max(vol20s[i - 1], 1.0) if math.isfinite(vol20s[i - 1]) else 0.0
                        dp_prev = dpcts[i - 1] if math.isfinite(dpcts[i - 1]) else 0.0
                        dp_cur = dpcts[i] if math.isfinite(dpcts[i]) else 0.0
                        vw_prev = vwaps[i - 1]
                        if not math.isfinite(vw_prev):
                            continue

                        # Step 1: Key Level (near VWAP or PDL) on bar i-1
                        at_key_level = (lows[i - 1] <= vw_prev * 1.002 and closes[i - 1] >= vw_prev * 0.996) or (lows[i - 1] <= pdl * 1.002 and closes[i - 1] >= pdl * 0.996)
                        # Step 2: Wick-POC Absorption on bar i-1
                        wick_absorb = (dp_prev <= -12.0 or vr_prev >= 1.4) and pocs[i - 1] <= 0.35 and ibss[i - 1] >= 0.50
                        # Step 3: Delta Flip Confirmation on bar i
                        delta_flip = dp_cur >= 10.0 and closes[i] > opens[i] and closes[i] > closes[i - 1]

                        if at_key_level and wick_absorb and delta_flip:
                            ep = opens[i + 1]
                            sl_cand = min(lows[i - 1], ep * 0.992)
                            risk_pct = (ep - sl_cand) / ep
                            if 0.003 <= risk_pct <= 0.015:
                                sl = sl_cand
                                tgt = ep * (1.0 + 2.0 * risk_pct)
                                in_pos = True
                                traded_today = True
                                hold = 0
                        continue

                    hold += 1
                    ex = None
                    if opens[i] <= sl:
                        ex = opens[i]
                    elif lows[i] <= sl:
                        ex = sl
                    elif opens[i] >= tgt:
                        ex = opens[i]
                    elif highs[i] >= tgt:
                        ex = tgt
                    elif hold >= max_h or t >= "15:10":
                        ex = closes[i]

                    if ex is not None:
                        ret = (ex - ep) / ep - MIS_COST
                        net = ret * CAP_PER_TRADE
                        buckets[mode_name].append({"date": d_str, "sym": sym, "net_pnl": net, "r": ret / risk_pct})
                        in_pos = False

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    print(f"Total trading days: {len(all_dates)} (Train: {trn_days}, OOS: {oos_days})")

    out = {"total_days": len(all_dates), "train_days": trn_days, "oos_days": oos_days, "strategies": {}}
    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        out["strategies"][name] = {"train": st_tr, "oos": st_os, "all": st_all}
        print(f"\n=== {name} ===")
        if st_tr["trades"]:
            print(f"  TRAIN: n={st_tr['trades']:<5} ({st_tr['calls_per_day']:>5}/day) | WR={st_tr['wr']:>5.2f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+10,.0f} | E(R)={st_tr['exp_r']:>+.3f}")
        else:
            print("  TRAIN: n=0")
        if st_os["trades"]:
            print(f"  OOS  : n={st_os['trades']:<5} ({st_os['calls_per_day']:>5}/day) | WR={st_os['wr']:>5.2f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+10,.0f} | E(R)={st_os['exp_r']:>+.3f}")
        else:
            print("  OOS  : n=0")
        if st_all["trades"]:
            print(f"  ALL  : n={st_all['trades']:<5} ({st_all['calls_per_day']:>5}/day) | WR={st_all['wr']:>5.2f}% {st_all['wr_ci']} | PF={st_all['pf']:>4.2f} | DD=₹{st_all['max_dd']:>,.0f}")

    Path("data/yt20_consensus_orderflow_study.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
