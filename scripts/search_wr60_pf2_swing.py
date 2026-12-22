"""
scripts/search_wr60_pf2_swing.py
----------------------------------
Tests high-Win-Rate (target >=60%) & PF >= 2.0 Swing Mean-Reversion setups
across the full NSE universe (data/scanner_backtest_panel.parquet, 731 days, 0.28% delivery cost).
"""

import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, str(Path(__file__).parent))
from backtest_scalping_5m_100stocks import calc_stats

DELIV_COST = 0.0028
CAP_PER_TRADE = 100_000.0


def rsi_wilder(close: np.ndarray, period: int = 2) -> np.ndarray:
    n = len(close)
    out = np.full(n, np.nan)
    if n <= period:
        return out
    diff = np.diff(close)
    up = np.maximum(diff, 0.0)
    dn = np.maximum(-diff, 0.0)
    au = np.mean(up[:period])
    ad = np.mean(dn[:period])
    out[period] = 100.0 if ad == 0 else 100.0 - 100.0 / (1.0 + au / ad)
    for i in range(period, len(diff)):
        au = (au * (period - 1) + up[i]) / period
        ad = (ad * (period - 1) + dn[i]) / period
        out[i + 1] = 100.0 if ad == 0 else 100.0 - 100.0 / (1.0 + au / ad)
    return out


def main():
    u_raw = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    univ = {x["symbol"] if isinstance(x, dict) else str(x) for x in u_list}

    df = pd.read_parquet("data/scanner_backtest_panel.parquet")
    df.columns = [str(c).upper() for c in df.columns]
    df = df[df["SYMBOL"].isin(univ)].copy()
    df["DT"] = pd.to_datetime(df["DATE_INT"].astype(str), format="%Y%m%d")
    df = df.sort_values(["SYMBOL", "DT"]).reset_index(drop=True)

    all_dates = sorted(df["DT"].dt.strftime("%Y-%m-%d").unique())
    split_date = all_dates[int(len(all_dates) * 0.60)]
    print(f"Testing Swing WR>=60% & PF>=2.0 across {df['SYMBOL'].nunique()} liquid NSE stocks ({len(all_dates)} days, OOS >= {split_date})...")

    buckets = {
        "1_Stage2_RSI2lt5_ExitEMA5": [],
        "2_Stage2_3Red_RSI2lt10_ExitEMA5": [],
        "3_Stage2_RSI2lt5_LowVolPullback_ExitEMA5": [],
        "4_Stage2_IBSlt0.15_RSI2lt10_ExitEMA5": [],
    }

    for sym, g in df.groupby("SYMBOL"):
        if len(g) < 220:
            continue
        dates = g["DT"].dt.strftime("%Y-%m-%d").to_numpy()
        opens = g["OPEN_PRICE"].to_numpy(dtype=float)
        highs = g["HIGH_PRICE"].to_numpy(dtype=float)
        lows = g["LOW_PRICE"].to_numpy(dtype=float)
        closes = g["CLOSE_PRICE"].to_numpy(dtype=float)
        vols = g["TTL_TRD_QNTY"].to_numpy(dtype=float)

        s_c = pd.Series(closes)
        sma200 = s_c.rolling(200).mean().to_numpy()
        sma50 = s_c.rolling(50).mean().to_numpy()
        ema5 = s_c.ewm(span=5, adjust=False).mean().to_numpy()
        vol20 = pd.Series(vols).rolling(20).mean().shift(1).to_numpy()
        rsi2 = rsi_wilder(closes, 2)
        tr = np.zeros(len(g))
        for i in range(1, len(g)):
            tr[i] = max(highs[i] - lows[i], abs(highs[i] - closes[i - 1]), abs(lows[i] - closes[i - 1]))
        atr14 = pd.Series(tr).rolling(14).mean().to_numpy()

        last_ex = {k: -1 for k in buckets}
        for i in range(205, len(g) - 1):
            if not (math.isfinite(sma200[i]) and math.isfinite(sma50[i]) and math.isfinite(rsi2[i]) and math.isfinite(atr14[i]) and atr14[i] > 0):
                continue
            if not (closes[i] > sma200[i] and sma50[i] > sma200[i] and sma200[i] > sma200[i - 10]):
                continue
            rng = highs[i] - lows[i]
            ibs = (closes[i] - lows[i]) / rng if rng > 0 else 0.5
            three_red = (closes[i] < closes[i - 1] < closes[i - 2] < closes[i - 3])
            low_vol = math.isfinite(vol20[i]) and vol20[i] > 0 and vols[i] < 0.9 * vol20[i]

            def _sim(bname):
                if i <= last_ex[bname]:
                    return
                ep = opens[i + 1]
                if ep <= 0:
                    return
                sl = ep - 2.0 * atr14[i]
                rp = (ep - sl) / ep
                if rp <= 0:
                    return
                ex = closes[min(len(g) - 1, i + 10)]
                ex_j = min(len(g) - 1, i + 10)
                for j in range(i + 1, min(len(g), i + 11)):
                    if opens[j] <= sl: ex = opens[j]; ex_j = j; break
                    if lows[j] <= sl: ex = sl; ex_j = j; break
                    if closes[j] > ema5[j]: ex = closes[j]; ex_j = j; break
                last_ex[bname] = ex_j
                ret = ((ex - ep) / ep) - DELIV_COST
                buckets[bname].append({"date": dates[i], "sym": sym, "net_pnl": ret * CAP_PER_TRADE, "r": ret / rp})

            if rsi2[i] < 5.0:
                _sim("1_Stage2_RSI2lt5_ExitEMA5")
                if low_vol:
                    _sim("3_Stage2_RSI2lt5_LowVolPullback_ExitEMA5")
            if three_red and rsi2[i] < 10.0:
                _sim("2_Stage2_3Red_RSI2lt10_ExitEMA5")
            if ibs < 0.15 and rsi2[i] < 10.0:
                _sim("4_Stage2_IBSlt0.15_RSI2lt10_ExitEMA5")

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
    import json
    main()
