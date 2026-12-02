"""
scripts/backtest_scalping_5m_100stocks.py
----------------------------------------
2-Year Real 5-Minute Scalping Backtest (resampled from data/ohlcv_1m_full/*.json)
across Top-100 liquid NSE stocks (2024-06 to 2026-10):
  - Realistic NSE Intraday (MIS) Friction: 0.06% round-trip
  - Next-bar Open entry + gap-through Stop Loss
  - Strict Train (< 2025-10-01) vs Out-of-Sample (>= 2025-10-01)
  - Reports exact Calls/Day, Win Rate + 95% CI, Profit Factor, Expectancy E(R)
"""

import json
import math
import sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")

MIS_COST = 0.0006          # 0.06% round-trip NSE intraday friction
CAP_PER_TRADE = 100000.0   # ₹1,00,000 notional per scalp
TRAIN_CUTOFF = "2025-10-01"


def wilson_ci(wins: int, total: int):
    if total == 0:
        return 0.0, 0.0
    z = 1.96
    p = wins / total
    denom = 1.0 + z * z / total
    centre = (p + z * z / (2.0 * total)) / denom
    spread = (z * math.sqrt(p * (1.0 - p) / total + z * z / (4.0 * total * total))) / denom
    return max(0.0, (centre - spread) * 100.0), min(100.0, (centre + spread) * 100.0)


def rsi_series(close: pd.Series, period: int = 2) -> pd.Series:
    delta = close.diff()
    up = delta.clip(lower=0.0)
    dn = (-delta).clip(lower=0.0)
    ru = up.ewm(alpha=1.0 / period, adjust=False).mean()
    rd = dn.ewm(alpha=1.0 / period, adjust=False).mean()
    rs = ru / rd.replace(0.0, np.nan)
    return 100.0 - (100.0 / (1.0 + rs))


def calc_stats(trades, total_days, label=""):
    if not trades:
        return {"name": label, "trades": 0, "calls_per_day": 0.0, "wr": 0.0, "pf": 0.0, "total_pnl": 0.0}
    n = len(trades)
    pnls = np.array([t["net_pnl"] for t in trades], dtype=float)
    rs = np.array([t["r"] for t in trades], dtype=float)
    wins = pnls[pnls > 0]
    losses = pnls[pnls <= 0]
    wr = len(wins) / n * 100.0
    ci_lo, ci_hi = wilson_ci(len(wins), n)
    tot_w = float(np.sum(wins)) if len(wins) else 0.0
    tot_l = float(abs(np.sum(losses))) if len(losses) else 1e-9
    pf = tot_w / tot_l if tot_l > 0 else 999.0
    exp_r = float(np.mean(rs))
    se_r = float(np.std(rs, ddof=1) / math.sqrt(n)) if n > 1 else 0.0
    cum = np.cumsum(pnls)
    dd = float(np.max(np.maximum.accumulate(cum) - cum)) if len(cum) else 0.0
    return {
        "name": label,
        "trades": n,
        "calls_per_day": round(n / max(total_days, 1), 2),
        "wr": round(wr, 2),
        "wr_ci": [round(ci_lo, 2), round(ci_hi, 2)],
        "pf": round(pf, 2),
        "total_pnl": round(float(np.sum(pnls)), 2),
        "avg_pnl": round(float(np.mean(pnls)), 2),
        "max_dd": round(dd, 2),
        "exp_r": round(exp_r, 3),
        "exp_r_ci": [round(exp_r - 1.96 * se_r, 3), round(exp_r + 1.96 * se_r, 3)],
    }


def get_top100_symbols():
    u_raw = json.loads(Path("data/universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    # Sort by turnover if available, else take first 100 that have 1m_full
    if u_list and isinstance(u_list[0], dict):
        u_list = sorted(u_list, key=lambda x: float(x.get("turnoverCr") or x.get("marketCapCr") or 0), reverse=True)
        syms = [x["symbol"] for x in u_list]
    else:
        syms = [str(x) for x in u_list]
    d1m = Path("data/ohlcv_1m_full")
    out = [s for s in syms if (d1m / f"{s}.json").exists()]
    return out[:80]  # Top 80 liquid stocks (~15M 1m bars)


def main():
    syms = get_top100_symbols()
    print(f"Testing 5m Scalping across Top-{len(syms)} liquid NSE stocks (data/ohlcv_1m_full/)...")
    d1m = Path("data/ohlcv_1m_full")

    buckets = {
        "1_Scalp_5m_VWAP_Reclaim_Vol2x": [],
        "2_Scalp_5m_ORB15_VWAP_Vol1.8x": [],
        "3_Scalp_5m_EMA50_RSI2_lt5": [],
        "4_Scalp_5m_LiqSweep_12b_Low": [],
        "5_Scalp_5m_TightSqueeze_Vol2.5x": [],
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
            df5 = df1.resample("5min", label="left", closed="left").agg({
                "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
            }).dropna(subset=["open", "close"])
        except Exception:
            continue

        df5["date"] = df5.index.strftime("%Y-%m-%d")
        df5["time"] = df5.index.strftime("%H:%M")
        df5["ema5"] = df5["close"].ewm(span=5, adjust=False).mean()
        df5["ema50"] = df5["close"].ewm(span=50, adjust=False).mean()
        df5["rsi2"] = rsi_series(df5["close"], 2)
        df5["vol20"] = df5["volume"].rolling(20).mean().shift(1)
        df5["hi12"] = df5["high"].rolling(12).max().shift(1)
        df5["lo12"] = df5["low"].rolling(12).min().shift(1)
        df5["rng12_pct"] = (df5["hi12"] - df5["lo12"]) / df5["lo12"].replace(0, np.nan)

        # Session VWAP
        tp = (df5["high"] + df5["low"] + df5["close"]) / 3.0
        df5["tp_v"] = tp * df5["volume"]
        df5["cum_tpv"] = df5.groupby("date")["tp_v"].cumsum()
        df5["cum_v"] = df5.groupby("date")["volume"].cumsum().replace(0, np.nan)
        df5["vwap"] = df5["cum_tpv"] / df5["cum_v"]

        for d_str, g in df5.groupby("date"):
            if len(g) < 60:
                continue
            all_dates.add(d_str)
            orb = g[(g["time"] >= "09:15") & (g["time"] <= "09:25")]
            orb_hi = float(orb["high"].max()) if len(orb) >= 2 else 1e9

            opens = g["open"].to_numpy(dtype=float)
            highs = g["high"].to_numpy(dtype=float)
            lows = g["low"].to_numpy(dtype=float)
            closes = g["close"].to_numpy(dtype=float)
            vols = g["volume"].to_numpy(dtype=float)
            vol20s = g["vol20"].to_numpy(dtype=float)
            vwaps = g["vwap"].to_numpy(dtype=float)
            ema5s = g["ema5"].to_numpy(dtype=float)
            ema50s = g["ema50"].to_numpy(dtype=float)
            rsi2s = g["rsi2"].to_numpy(dtype=float)
            hi12s = g["hi12"].to_numpy(dtype=float)
            lo12s = g["lo12"].to_numpy(dtype=float)
            rng12s = g["rng12_pct"].to_numpy(dtype=float)
            times = g["time"].to_numpy()
            n_bars = len(g)

            for mode in buckets.keys():
                in_pos = False
                ep = sl = tgt = risk_pct = 0.0
                hold = 0
                max_hold = 12
                traded_today = False

                for i in range(2, n_bars - 1):
                    t = times[i]
                    if not in_pos:
                        if traded_today or t < "09:30" or t > "14:30":
                            continue
                        vr = vols[i] / max(vol20s[i], 1.0) if math.isfinite(vol20s[i]) else 0.0
                        vw = vwaps[i]
                        if not math.isfinite(vw):
                            continue

                        sig = False
                        if mode == "1_Scalp_5m_VWAP_Reclaim_Vol2x":
                            if closes[i - 1] <= vwaps[i - 1] and closes[i] > vw and closes[i] > opens[i] and vr >= 2.0:
                                ep = opens[i + 1]; sl = ep * 0.994; tgt = ep * 1.010; risk_pct = 0.006; max_hold = 12; sig = True
                        elif mode == "2_Scalp_5m_ORB15_VWAP_Vol1.8x":
                            if t <= "11:30" and closes[i - 1] <= orb_hi and closes[i] > orb_hi and closes[i] > vw and vr >= 1.8:
                                ep = opens[i + 1]; sl = ep * 0.993; tgt = ep * 1.012; risk_pct = 0.007; max_hold = 18; sig = True
                        elif mode == "3_Scalp_5m_EMA50_RSI2_lt5":
                            if t >= "09:45" and closes[i] > ema50s[i] and rsi2s[i] < 5.0:
                                ep = opens[i + 1]; sl = ep * 0.992; tgt = 0.0; risk_pct = 0.008; max_hold = 8; sig = True
                        elif mode == "4_Scalp_5m_LiqSweep_12b_Low":
                            if t >= "09:45" and lows[i] < lo12s[i] and closes[i] > lo12s[i] and closes[i] > opens[i] and vr >= 1.5:
                                ep = opens[i + 1]; sl = min(lows[i], ep * 0.994); risk_pct = max((ep - sl) / ep, 0.004); tgt = ep * (1.0 + 1.8 * risk_pct); max_hold = 12; sig = True
                        elif mode == "5_Scalp_5m_TightSqueeze_Vol2.5x":
                            if t >= "09:45" and rng12s[i] < 0.004 and closes[i] > hi12s[i] and vr >= 2.5:
                                ep = opens[i + 1]; sl = ep * 0.995; tgt = ep * 1.009; risk_pct = 0.005; max_hold = 12; sig = True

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
                    elif tgt > 0 and opens[i] >= tgt:
                        ex = opens[i]
                    elif tgt > 0 and highs[i] >= tgt:
                        ex = tgt
                    elif mode == "3_Scalp_5m_EMA50_RSI2_lt5" and closes[i] > ema5s[i]:
                        ex = closes[i]
                    elif hold >= max_hold or t >= "15:10":
                        ex = closes[i]

                    if ex is not None:
                        ret = (ex - ep) / ep - MIS_COST
                        net = ret * CAP_PER_TRADE
                        buckets[mode].append({"date": d_str, "sym": sym, "net_pnl": net, "r": ret / max(risk_pct, 0.003)})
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

    Path("data/scalping_5m_study.json").write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
