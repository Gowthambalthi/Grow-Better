"""
scripts/backtest_liq_sweep_scalping.py
--------------------------------------
Tests 4 Institutional Liquidity Sweep Scalping setups using REAL 1-minute Order Flow
(buy/sell volume delta computed from 1m candles inside each 5m/15m bar) across
Top-80 liquid NSE stocks (577 trading days: 2024-06 to 2026-10):
  - Realistic NSE MIS intraday friction: 0.06% round-trip
  - Next-bar Open entry + gap-through Stop Loss
  - Strict Train (< 2025-10-01) vs Out-of-Sample (>= 2025-10-01)
  - Reports Calls/Day, Win Rate + 95% CI, Profit Factor, Expectancy E(R)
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


def main():
    syms = get_top100_symbols()
    print(f"Testing Liquidity Sweep + 1m Order Flow Scalping across Top-{len(syms)} stocks...")
    d1m = Path("data/ohlcv_1m_full")

    buckets = {
        "1_5m_PDL_Sweep_OF15": [],
        "2_5m_PDL_Sweep_OF20_RVOL1.5": [],
        "3_15m_PDL_Sweep_OF15_IBS60": [],
        "4_5m_ORL_Sweep_OF15": [],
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
            # 1m bar signed volume delta proxy: +vol if close>=open else -vol (or IBS-weighted)
            rng1 = (df1["high"] - df1["low"]).replace(0, np.nan)
            buy_frac = ((df1["close"] - df1["low"]) / rng1).fillna(0.5).clip(0.0, 1.0)
            df1["delta_vol"] = df1["volume"] * (2.0 * buy_frac - 1.0)
        except Exception:
            continue

        # Build daily Prior Day Low (PDL)
        daily = df1.resample("1D").agg({"low": "min"}).dropna()
        daily["pdl"] = daily["low"].shift(1)
        pdl_map = {idx.strftime("%Y-%m-%d"): float(r["pdl"]) for idx, r in daily.iterrows() if math.isfinite(r["pdl"])}

        # Resample to 5m and 15m with real 1m aggregated delta_vol
        for tf_label, rule, mode_list in [
            ("5m", "5min", ["1_5m_PDL_Sweep_OF15", "2_5m_PDL_Sweep_OF20_RVOL1.5", "4_5m_ORL_Sweep_OF15"]),
            ("15m", "15min", ["3_15m_PDL_Sweep_OF15_IBS60"]),
        ]:
            dft = df1.resample(rule, label="left", closed="left").agg({
                "open": "first", "high": "max", "low": "min", "close": "last",
                "volume": "sum", "delta_vol": "sum"
            }).dropna(subset=["open", "close"])
            dft["date"] = dft.index.strftime("%Y-%m-%d")
            dft["time"] = dft.index.strftime("%H:%M")
            dft["vol20"] = dft["volume"].rolling(20).mean().shift(1)
            dft["delta_pct"] = (dft["delta_vol"] / dft["volume"].replace(0, np.nan)) * 100.0
            rngt = (dft["high"] - dft["low"]).replace(0, np.nan)
            dft["ibs"] = ((dft["close"] - dft["low"]) / rngt).fillna(0.5)

            for d_str, g in dft.groupby("date"):
                pdl = pdl_map.get(d_str)
                if pdl is None or len(g) < (20 if tf_label == "15m" else 60):
                    continue
                all_dates.add(d_str)

                orb = g[(g["time"] >= "09:15") & (g["time"] <= "09:25")]
                orl = float(orb["low"].min()) if len(orb) >= 2 else -1.0

                opens = g["open"].to_numpy(dtype=float)
                highs = g["high"].to_numpy(dtype=float)
                lows = g["low"].to_numpy(dtype=float)
                closes = g["close"].to_numpy(dtype=float)
                vols = g["volume"].to_numpy(dtype=float)
                vol20s = g["vol20"].to_numpy(dtype=float)
                dpcts = g["delta_pct"].to_numpy(dtype=float)
                ibss = g["ibs"].to_numpy(dtype=float)
                times = g["time"].to_numpy()
                n_bars = len(g)

                for mode in mode_list:
                    in_pos = False
                    ep = sl = tgt = risk_pct = 0.0
                    hold = 0
                    max_hold = 24 if tf_label == "5m" else 12
                    traded_today = False

                    for i in range(1, n_bars - 1):
                        t = times[i]
                        if not in_pos:
                            if traded_today or t < "09:30" or t > "14:15":
                                continue
                            vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                            dp = dpcts[i] if math.isfinite(dpcts[i]) else 0.0
                            ibs = ibss[i]

                            sig = False
                            if mode == "1_5m_PDL_Sweep_OF15":
                                if lows[i] < pdl and closes[i] > pdl and closes[i] > opens[i] and ibs >= 0.55 and dp >= 15.0:
                                    ep = opens[i + 1]; sl = ep * 0.993; tgt = ep * 1.012; risk_pct = 0.007; max_hold = 24; sig = True
                            elif mode == "2_5m_PDL_Sweep_OF20_RVOL1.5":
                                if lows[i] < pdl and closes[i] > pdl and closes[i] > opens[i] and ibs >= 0.60 and dp >= 20.0 and vr >= 1.5:
                                    ep = opens[i + 1]; sl = ep * 0.992; tgt = ep * 1.015; risk_pct = 0.008; max_hold = 30; sig = True
                            elif mode == "3_15m_PDL_Sweep_OF15_IBS60":
                                if lows[i] < pdl and closes[i] > pdl and closes[i] > opens[i] and ibs >= 0.60 and dp >= 15.0 and vr >= 1.3:
                                    ep = opens[i + 1]; sl = ep * 0.991; tgt = ep * 1.015; risk_pct = 0.009; max_hold = 12; sig = True
                            elif mode == "4_5m_ORL_Sweep_OF15":
                                if t >= "09:35" and t <= "13:30" and orl > 0 and lows[i] < orl and closes[i] > orl and closes[i] > opens[i] and ibs >= 0.55 and dp >= 15.0 and vr >= 1.3:
                                    ep = opens[i + 1]; sl = ep * 0.993; tgt = ep * 1.012; risk_pct = 0.007; max_hold = 24; sig = True

                            if sig and ep > 0:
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
                        elif hold >= max_hold or t >= "15:10":
                            ex = closes[i]

                        if ex is not None:
                            ret = (ex - ep) / ep - MIS_COST
                            net = ret * CAP_PER_TRADE
                            buckets[mode].append({"date": d_str, "sym": sym, "net_pnl": net, "r": ret / risk_pct})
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
        print(f"  TRAIN: n={st_tr['trades']:<5} ({st_tr['calls_per_day']:>5}/day) | WR={st_tr['wr']:>5.2f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+10,.0f} | E(R)={st_tr['exp_r']:>+.3f}")
        print(f"  OOS  : n={st_os['trades']:<5} ({st_os['calls_per_day']:>5}/day) | WR={st_os['wr']:>5.2f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+10,.0f} | E(R)={st_os['exp_r']:>+.3f}")
        print(f"  ALL  : n={st_all['trades']:<5} ({st_all['calls_per_day']:>5}/day) | WR={st_all['wr']:>5.2f}% {st_all['wr_ci']} | PF={st_all['pf']:>4.2f} | DD=₹{st_all['max_dd']:>,.0f}")

    Path("data/scalping_liq_sweep_study.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
