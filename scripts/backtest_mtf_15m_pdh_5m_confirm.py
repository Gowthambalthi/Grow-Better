"""
scripts/backtest_mtf_15m_pdh_5m_confirm.py
------------------------------------------
Tests Multi-Timeframe (MTF) Liquidity Sweep:
  - Higher Timeframe: Prior Day High (PDH) & 15m Sweep Zone
  - Lower Timeframe (5m) Confirmation:
      1. 5m_Sweep_plus_5m_BearishBreak (All, RVOL>=2.0): 5m sweeps PDH (UpperWick>=50%),
         then within 3 bars a 5m bar closes RED below the sweep bar's low -> Short Next 5m Open.
      2. 5m_Sweep_plus_5m_BearishBreak (F&O, RVOL>=1.5): Same on 224 F&O stocks.
      3. 15m_Sweep_then_5m_Confirm (All, RVOL>=2.0): 15m sweeps PDH (UpperWick>=50%),
         then enter on first 5m bearish close below 5m swing low -> Short Next 5m Open.
  - SL = Sweep High + 0.5 * 5m ATR(14), Target = 2.0R or 15:15 EOD, 0.06% MIS friction.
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
)


def main():
    u_raw = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    universe = [x["symbol"] if isinstance(x, dict) else str(x) for x in u_list]
    fno_set = {str(s).upper() for s in json.loads(Path("data/fno_underlyings.json").read_text(encoding="utf-8")).get("symbols", [])}
    d1m = Path("data/ohlcv_1m_full")
    syms = [s for s in universe if (d1m / f"{s}.json").exists()]
    print(f"Testing MTF (PDH + 5m Confirmation) across {len(syms)} NSE stocks...")

    buckets = {
        "1_5m_PDH_Sweep_5mConfirm_All_RVOL2.0": [],
        "2_5m_PDH_Sweep_5mConfirm_FnO_RVOL1.5": [],
        "3_5m_PDH_Sweep_NoConfirm_All_RVOL2.0": [],
    }
    all_dates = set()

    for sym in syms:
        is_fno = sym.upper() in fno_set
        try:
            raw = json.loads((d1m / f"{sym}.json").read_text(encoding="utf-8")).get("candles", [])
            if len(raw) < 10000:
                continue
            df1 = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][:len(raw[0])])
            df1["dt"] = pd.to_datetime(df1["ts"])
            df1 = df1.set_index("dt").sort_index()
        except Exception:
            continue

        df5 = df1.resample("5min", label="left", closed="left").agg({
            "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
        }).dropna(subset=["open", "close"])

        daily = df5.resample("1D").agg({"high": "max"}).dropna()
        daily["pdh"] = daily["high"].shift(1)
        pdh_map = {idx.strftime("%Y-%m-%d"): float(r["pdh"]) for idx, r in daily.iterrows() if math.isfinite(r["pdh"])}

        pc = df5["close"].shift(1)
        tr = np.maximum(df5["high"] - df5["low"], np.maximum((df5["high"] - pc).abs(), (df5["low"] - pc).abs()))
        df5["atr14"] = tr.rolling(14).mean()
        df5["vol20"] = df5["volume"].rolling(20).mean().shift(1)
        df5["date"] = df5.index.strftime("%Y-%m-%d")
        df5["time"] = df5.index.strftime("%H:%M")

        for d_str, g in df5.groupby("date"):
            pdh = pdh_map.get(d_str)
            if pdh is None or len(g) < 60:
                continue
            all_dates.add(d_str)

            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            atrs = g["atr14"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            n_bars = len(g)

            # Mode 3: baseline 5m sweep (no 5m confirm) vs Mode 1 & 2: 5m sweep + 5m bearish close < sweep low
            pending = None  # (sweep_hi, sweep_lo, atr, vr, exp_i)
            done_confirm = False
            done_noconf = False

            for i in range(1, n_bars - 1):
                t = times[i]
                if t < "09:15" or t > "11:45":
                    break

                # Check pending 5m confirmation
                if pending is not None and not done_confirm:
                    sw_hi, sw_lo, sw_atr, sw_vr, exp_i = pending
                    if i > exp_i or highs[i] > sw_hi:
                        pending = None
                    elif closes[i] < opens[i] and closes[i] < sw_lo:
                        # 5m Confirmation triggered! Enter Next 5m Open
                        ep = opens[i + 1]
                        sl = sw_hi + 0.5 * sw_atr
                        risk_pct = (sl - ep) / ep
                        if 0.003 <= risk_pct <= 0.025:
                            tgt = ep - 2.0 * (sl - ep)
                            ex = None
                            for j in range(i + 1, n_bars):
                                if opens[j] >= sl: ex = opens[j]; break
                                if highs[j] >= sl: ex = sl; break
                                if opens[j] <= tgt: ex = opens[j]; break
                                if lows[j] <= tgt: ex = tgt; break
                                if times[j] >= "15:15": ex = closes[j]; break
                            if ex is None:
                                ex = closes[-1]
                            ret = ((ep - ex) / ep) - MIS_COST
                            rec = {"date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / risk_pct}
                            if sw_vr >= 2.0:
                                buckets["1_5m_PDH_Sweep_5mConfirm_All_RVOL2.0"].append(rec)
                            if is_fno:
                                buckets["2_5m_PDH_Sweep_5mConfirm_FnO_RVOL1.5"].append(rec)
                        done_confirm = True
                        pending = None

                # Detect 5m PDH Sweep
                if t <= "11:30":
                    atr = atrs[i]
                    vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                    rng = highs[i] - lows[i]
                    if math.isfinite(atr) and atr > 0 and vr >= 1.5 and rng > 0:
                        hi_wick = (highs[i] - max(opens[i], closes[i])) / rng
                        if highs[i] > pdh and closes[i] < pdh and hi_wick >= 0.50:
                            if not done_confirm and pending is None:
                                pending = (highs[i], lows[i], atr, vr, i + 3)
                            if not done_noconf and vr >= 2.0:
                                ep = opens[i + 1]
                                sl = highs[i] + 0.5 * atr
                                risk_pct = (sl - ep) / ep
                                if 0.003 <= risk_pct <= 0.025:
                                    tgt = ep - 2.0 * (sl - ep)
                                    ex = None
                                    for j in range(i + 1, n_bars):
                                        if opens[j] >= sl: ex = opens[j]; break
                                        if highs[j] >= sl: ex = sl; break
                                        if opens[j] <= tgt: ex = opens[j]; break
                                        if lows[j] <= tgt: ex = tgt; break
                                        if times[j] >= "15:15": ex = closes[j]; break
                                    if ex is None:
                                        ex = closes[-1]
                                    ret = ((ep - ex) / ep) - MIS_COST
                                    buckets["3_5m_PDH_Sweep_NoConfirm_All_RVOL2.0"].append({
                                        "date": d_str, "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / risk_pct
                                    })
                                    done_noconf = True

    trn_days = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    oos_days = sum(1 for d in all_dates if d >= TRAIN_CUTOFF)
    print(f"Total days: {len(all_dates)} (Train: {trn_days}, OOS: {oos_days})")

    out = {}
    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < TRAIN_CUTOFF]
        oos = [t for t in tr if t["date"] >= TRAIN_CUTOFF]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        out[name] = {"train": st_tr, "oos": st_os, "all": st_all}
        print(f"\n=== {name} ===")
        print(f"  TRAIN: n={st_tr['trades']:<5} ({st_tr['calls_per_day']:>5}/day) | WR={st_tr['wr']:>5.2f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+10,.0f}")
        print(f"  OOS  : n={st_os['trades']:<5} ({st_os['calls_per_day']:>5}/day) | WR={st_os['wr']:>5.2f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+10,.0f}")
        print(f"  ALL  : n={st_all['trades']:<5} ({st_all['calls_per_day']:>5}/day) | WR={st_all['wr']:>5.2f}% {st_all['wr_ci']} | PF={st_all['pf']:>4.2f} | Net=₹{st_all['total_pnl']:>+10,.0f} | DD=₹{st_all['max_dd']:>,.0f}")

    Path("data/mtf_15m_pdh_5m_confirm_study.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
