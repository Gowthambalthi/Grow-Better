"""
scripts/ablate_multitouch_ath_breakout.py
-----------------------------------------
Tests how many touches (2 vs 3 vs 4+ touches) at the same All-Time / 52W High (or 20D High)
before breaking out with volume (RVOL >= 1.5x / 2.0x) gives the best Win Rate & Profit Factor.
Uses full 1006-stock NSE universe from data/bhav_panel_250d.parquet (or scanner_backtest_panel.parquet).
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))

from backtest_scalping_5m_100stocks import calc_stats

DELIV_COST = 0.0028  # 0.28% Zerodha/NSE delivery friction
CAP_PER_TRADE = 100_000.0


def main():
    p_path = Path("data/scanner_backtest_panel.parquet")
    if not p_path.exists():
        p_path = Path("data/bhav_panel_250d.parquet")
    df = pd.read_parquet(p_path)
    df.columns = [str(c).upper() for c in df.columns]
    date_col = "DATE" if "DATE" in df.columns else ("DATE_INT" if "DATE_INT" in df.columns else "TIMESTAMP")
    if date_col == "DATE_INT":
        df["DT"] = pd.to_datetime(df["DATE_INT"].astype(str), format="%Y%m%d")
    else:
        df["DT"] = pd.to_datetime(df[date_col])
    df = df.sort_values(["SYMBOL", "DT"]).reset_index(drop=True)

    # Use 60/40 date split for Train vs OOS
    all_dates = sorted(df["DT"].dt.strftime("%Y-%m-%d").unique())
    split_date = all_dates[int(len(all_dates) * 0.60)]
    print(f"Loaded {len(df)} rows across {df['SYMBOL'].nunique()} stocks | {len(all_dates)} days (OOS >= {split_date})")

    buckets = {
        "ATH_52W_1Touch_Vol1.5x": [],
        "ATH_52W_2Touches_Vol1.5x": [],
        "ATH_52W_3Touches_Vol1.5x": [],
        "ATH_52W_4plusTouches_Vol1.5x": [],
        "ATH_52W_3plusTouches_Vol2.0x": [],
    }

    o_col = "OPEN_PRICE" if "OPEN_PRICE" in df.columns else "OPEN"
    h_col = "HIGH_PRICE" if "HIGH_PRICE" in df.columns else "HIGH"
    l_col = "LOW_PRICE" if "LOW_PRICE" in df.columns else "LOW"
    c_col = "CLOSE_PRICE" if "CLOSE_PRICE" in df.columns else "CLOSE"
    v_col = "TTL_TRD_QNTY" if "TTL_TRD_QNTY" in df.columns else "VOLUME"

    for sym, g in df.groupby("SYMBOL"):
        if len(g) < 120:
            continue
        dates = g["DT"].dt.strftime("%Y-%m-%d").to_numpy()
        opens = g[o_col].to_numpy(dtype=float)
        highs = g[h_col].to_numpy(dtype=float)
        lows = g[l_col].to_numpy(dtype=float)
        closes = g[c_col].to_numpy(dtype=float)
        vols = g[v_col].to_numpy(dtype=float)

        # Rolling 252d (or expanding) high & ATR14 & Vol20
        n = len(g)
        tr = np.zeros(n)
        for i in range(1, n):
            tr[i] = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        atr14 = pd.Series(tr).rolling(14).mean().to_numpy()
        vol20 = pd.Series(vols).rolling(20).mean().shift(1).to_numpy()

        last_exit_idx = -1
        for i in range(60, n - 1):
            if i <= last_exit_idx:
                continue
            atr = atr14[i]
            v20 = vol20[i]
            if not math.isfinite(atr) or atr <= 0 or not math.isfinite(v20) or v20 <= 0:
                continue
            vr = vols[i] / v20
            if vr < 1.5:
                continue

            # Prior 52W / All-Time High (up to yesterday i-1, min 60d lookback)
            look_start = max(0, i - 252)
            prior_ath = float(np.max(highs[look_start:i]))
            if prior_ath <= 0:
                continue

            # Breakout today: close > prior_ath with bullish close
            if not (closes[i] > prior_ath and closes[i] > opens[i]):
                continue

            # Count distinct touches within 1.5% of prior_ath in the last 60 days (separated by >= 2 bars)
            w_start = max(0, i - 60)
            touches = 0
            last_t = -10
            for k in range(w_start, i):
                if highs[k] >= prior_ath * 0.985:
                    if k - last_t >= 3:
                        touches += 1
                    last_t = k

            # Entry next open, SL = breakout low (or entry - 1.5*ATR), Target = 2.0R, max 20d hold
            ep = opens[i + 1]
            if ep <= 0:
                continue
            sl = min(lows[i], ep - 1.5 * atr)
            rp = (ep - sl) / ep
            if not (0.015 <= rp <= 0.12):
                continue
            tgt = ep + 2.0 * (ep - sl)

            ex = closes[min(n - 1, i + 20)]
            ex_i = min(n - 1, i + 20)
            for j in range(i + 1, min(n, i + 21)):
                if opens[j] <= sl: ex = opens[j]; ex_i = j; break
                if lows[j] <= sl: ex = sl; ex_i = j; break
                if opens[j] >= tgt: ex = opens[j]; ex_i = j; break
                if highs[j] >= tgt: ex = tgt; ex_i = j; break

            ret = ((ex - ep) / ep) - DELIV_COST
            rec = {"date": dates[i], "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp}

            if touches == 1:
                buckets["ATH_52W_1Touch_Vol1.5x"].append(rec)
            elif touches == 2:
                buckets["ATH_52W_2Touches_Vol1.5x"].append(rec)
            elif touches == 3:
                buckets["ATH_52W_3Touches_Vol1.5x"].append(rec)
            elif touches >= 4:
                buckets["ATH_52W_4plusTouches_Vol1.5x"].append(rec)

            if touches >= 3 and vr >= 2.0:
                buckets["ATH_52W_3plusTouches_Vol2.0x"].append(rec)

    trn_days = sum(1 for d in all_dates if d < split_date)
    oos_days = sum(1 for d in all_dates if d >= split_date)
    for name, tr in buckets.items():
        trn = [t for t in tr if t["date"] < split_date]
        oos = [t for t in tr if t["date"] >= split_date]
        st_tr = calc_stats(trn, trn_days, "TRAIN")
        st_os = calc_stats(oos, oos_days, "OOS")
        st_all = calc_stats(tr, len(all_dates), "ALL")
        print(f"\n=== {name} ===")
        print(f"  TRAIN: n={st_tr['trades']:<4} | WR={st_tr['wr']:>5.1f}% | PF={st_tr['pf']:>4.2f} | Net=₹{st_tr['total_pnl']:>+10,.0f}")
        print(f"  OOS  : n={st_os['trades']:<4} | WR={st_os['wr']:>5.1f}% | PF={st_os['pf']:>4.2f} | Net=₹{st_os['total_pnl']:>+10,.0f}")
        print(f"  ALL  : n={st_all['trades']:<4} | WR={st_all['wr']:>5.1f}% {st_all['wr_ci']} | PF={st_all['pf']:>4.2f} | E(R)={st_all['exp_r']:+.3f}")


if __name__ == "__main__":
    main()
