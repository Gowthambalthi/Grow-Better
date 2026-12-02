"""Intraday 5m & 15m Liquidity Sweep + Per-Candle Order Flow Study.

Uses real 1-minute NSE tapes (data/ohlcv_1m_tape14/*.json) across the 1,006
liquid NSE universe to test:
  - 5m Scalping Liquidity Sweep (with vs without Per-Candle 1m Volume Delta)
  - 15m Intraday Liquidity Sweep (with vs without Per-Candle 1m Volume Delta)
  - Optimal holding time (30m, 60m, 120m) & stop/target ratios
  - 0.05% intraday round-trip Zerodha friction, 95% Wilson CI, E(R)
"""

import glob
import json
import math
import os
import sys
import numpy as np
import pandas as pd

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TAPE_DIR = os.path.join(BASE_DIR, "data", "ohlcv_1m_tape14")
UNIV_PATH = os.path.join(BASE_DIR, "data", "universe_filtered.json")
OUT_PATH = os.path.join(BASE_DIR, "data", "intraday_sweep_orderflow_study.json")
FRICTION_PCT = 0.05  # Intraday Zerodha STT (0.025% sell) + brokerage + slippage


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n <= 0:
        return [0.0, 0.0]
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / denom
    return [round(max(0.0, center - half) * 100.0, 2), round(min(1.0, center + half) * 100.0, 2)]


def build_tf_bars(sym_list, tf_min: int):
    frames = []
    for sym in sym_list:
        p = os.path.join(TAPE_DIR, f"{sym}.json")
        if not os.path.exists(p):
            continue
        try:
            raw = json.load(open(p, "r", encoding="utf-8"))
            candles = raw.get("candles") or []
            if len(candles) < 200:
                continue
            df = pd.DataFrame(candles, columns=["dt", "open", "high", "low", "close", "volume"])
            df["dt"] = pd.to_datetime(df["dt"])
            df = df.sort_values("dt").reset_index(drop=True)

            # 1m TradingView Volume Delta polarity
            c = df["close"].to_numpy(dtype=float)
            o = df["open"].to_numpy(dtype=float)
            v = df["volume"].to_numpy(dtype=float)
            sign = np.where(c > o, 1.0, np.where(c < o, -1.0, 0.0))
            for i in range(len(sign)):
                if sign[i] == 0.0:
                    if i > 0 and c[i] > c[i - 1]:
                        sign[i] = 1.0
                    elif i > 0 and c[i] < c[i - 1]:
                        sign[i] = -1.0
                    else:
                        sign[i] = sign[i - 1] if i > 0 else 1.0
            df["m1_delta"] = sign * v
            df["date"] = df["dt"].dt.date
            df["bucket"] = df["dt"].dt.floor(f"{tf_min}min")

            agg = df.groupby(["date", "bucket"], as_index=False).agg(
                open=("open", "first"),
                high=("high", "max"),
                low=("low", "min"),
                close=("close", "last"),
                volume=("volume", "sum"),
                bar_delta=("m1_delta", "sum"),
            )
            agg = agg[agg["volume"] > 0].reset_index(drop=True)
            if len(agg) < 30:
                continue
            agg["symbol"] = sym
            agg["delta_pct"] = (agg["bar_delta"] / agg["volume"]).clip(-1.0, 1.0)
            rng = (agg["high"] - agg["low"]).replace(0, np.nan)
            agg["ibs"] = ((agg["close"] - agg["low"]) / rng).fillna(0.5).clip(0.0, 1.0)
            agg["rvol"] = agg["volume"] / agg["volume"].rolling(20, min_periods=10).mean().replace(0, np.nan)
            agg["low10_prev"] = agg["low"].shift(1).rolling(10, min_periods=5).min()
            agg["low20_prev"] = agg["low"].shift(1).rolling(20, min_periods=10).min()
            agg["ema20"] = agg["close"].ewm(span=20, min_periods=10, adjust=False).mean()
            agg["ema50"] = agg["close"].ewm(span=50, min_periods=20, adjust=False).mean()

            # Prior Day Low (PDL)
            daily_low = agg.groupby("date")["low"].min().shift(1)
            agg["pdl"] = agg["date"].map(daily_low)
            agg["cvd_3"] = agg.groupby("date")["bar_delta"].rolling(3, min_periods=1).sum().reset_index(level=0, drop=True).sort_index()
            frames.append(agg)
        except Exception:
            continue
    return frames


def eval_intraday(frames, name: str, cond_fn, hold_bars: int, sl_pct: float, tp_pct: float):
    r_mults = []
    wins = 0
    gross_win = 0.0
    gross_loss = 0.0
    for agg in frames:
        sig = cond_fn(agg).fillna(False).to_numpy()
        o = agg["open"].to_numpy(dtype=float)
        h = agg["high"].to_numpy(dtype=float)
        l = agg["low"].to_numpy(dtype=float)
        c = agg["close"].to_numpy(dtype=float)
        dates = agg["date"].to_numpy()
        n = len(agg)
        last_exit = -1
        for i in range(20, n - 2):
            if i <= last_exit or not sig[i]:
                continue
            # Enter at next bar open, only within same trading day
            ei = i + 1
            if dates[ei] != dates[i]:
                continue
            entry = o[ei]
            if entry <= 0:
                continue
            stop_px = entry * (1.0 - sl_pct / 100.0)
            tp_px = entry * (1.0 + tp_pct / 100.0)
            exit_px = c[ei]
            exit_idx = ei
            for j in range(ei, min(n, ei + hold_bars)):
                if dates[j] != dates[ei]:
                    break
                exit_idx = j
                if l[j] <= stop_px:
                    exit_px = stop_px
                    break
                if h[j] >= tp_px:
                    exit_px = tp_px
                    break
                exit_px = c[j]
            last_exit = exit_idx
            net_pct = ((exit_px - entry) / entry) * 100.0 - FRICTION_PCT
            r = net_pct / sl_pct
            r_mults.append(r)
            if net_pct > 0:
                wins += 1
                gross_win += net_pct
            else:
                gross_loss += abs(net_pct)

    n_tr = len(r_mults)
    wr = round((wins / n_tr) * 100.0, 2) if n_tr else 0.0
    pf = round(gross_win / gross_loss, 2) if gross_loss > 0 else (99.0 if gross_win > 0 else 0.0)
    exp_r = round(float(np.mean(r_mults)), 3) if n_tr else 0.0
    avg_net = round(float(np.mean(r_mults) * sl_pct), 3) if n_tr else 0.0
    res = {
        "id": name,
        "hold_bars": hold_bars,
        "sl_pct": sl_pct,
        "tp_pct": tp_pct,
        "trades": n_tr,
        "wins": wins,
        "win_rate": wr,
        "ci95": wilson_ci(wins, n_tr),
        "pf": pf,
        "exp_r": exp_r,
        "avg_net_pct": avg_net,
    }
    print(f"{name:34s} | n={n_tr:5d} | WR={wr:5.1f}% CI={res['ci95']} | PF={pf:4.2f} | E(R)={exp_r:+.3f} | Avg={avg_net:+.3f}%", flush=True)
    return res


def main():
    syms = [os.path.splitext(os.path.basename(p))[0] for p in sorted(glob.glob(os.path.join(TAPE_DIR, "*.json")))][:500]
    print(f"Building 5m and 15m Order-Flow-enriched bars across {len(syms)} liquid NSE stocks...")
    f5 = build_tf_bars(syms, 5)
    f15 = build_tf_bars(syms, 15)
    print(f"Loaded {len(f5)} stocks (5m) and {len(f15)} stocks (15m).", flush=True)

    results = []
    # 5m Scalping Tests
    results.append(eval_intraday(f5, "5m_sweep10_raw_30m", lambda a: (a["low"] < a["low10_prev"]) & (a["close"] > a["low10_prev"]), 6, 0.6, 0.9))
    results.append(eval_intraday(f5, "5m_sweep10_orderflow_30m", lambda a: (a["low"] < a["low10_prev"]) & (a["close"] > a["low10_prev"]) & (a["bar_delta"] > 0) & (a["ibs"] >= 0.55) & (a["rvol"] >= 1.5), 6, 0.6, 0.9))
    results.append(eval_intraday(f5, "5m_sweep10_orderflow_60m", lambda a: (a["low"] < a["low10_prev"]) & (a["close"] > a["low10_prev"]) & (a["delta_pct"] >= 0.15) & (a["ibs"] >= 0.55) & (a["rvol"] >= 1.5) & (a["close"] > a["ema50"]), 12, 0.7, 1.1))
    results.append(eval_intraday(f5, "5m_pdl_sweep_orderflow_30m", lambda a: a["pdl"].notna() & (a["low"] < a["pdl"]) & (a["close"] > a["pdl"]) & (a["delta_pct"] >= 0.15) & (a["ibs"] >= 0.55) & (a["rvol"] >= 1.5), 6, 0.6, 1.0))

    # 15m Intraday Tests
    results.append(eval_intraday(f15, "15m_sweep10_raw_2hr", lambda a: (a["low"] < a["low10_prev"]) & (a["close"] > a["low10_prev"]), 8, 0.9, 1.4))
    results.append(eval_intraday(f15, "15m_sweep10_orderflow_1hr", lambda a: (a["low"] < a["low10_prev"]) & (a["close"] > a["low10_prev"]) & (a["bar_delta"] > 0) & (a["ibs"] >= 0.55) & (a["rvol"] >= 1.4), 4, 0.8, 1.2))
    results.append(eval_intraday(f15, "15m_sweep10_orderflow_2hr", lambda a: (a["low"] < a["low10_prev"]) & (a["close"] > a["low10_prev"]) & (a["delta_pct"] >= 0.12) & (a["ibs"] >= 0.55) & (a["rvol"] >= 1.4) & (a["close"] > a["ema50"]), 8, 0.9, 1.5))
    results.append(eval_intraday(f15, "15m_pdl_sweep_orderflow_2hr", lambda a: a["pdl"].notna() & (a["low"] < a["pdl"]) & (a["close"] > a["pdl"]) & (a["delta_pct"] >= 0.10) & (a["ibs"] >= 0.55) & (a["rvol"] >= 1.3), 8, 0.9, 1.5))

    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"\nSaved {len(results)} intraday sweep results to {OUT_PATH}")


if __name__ == "__main__":
    main()
