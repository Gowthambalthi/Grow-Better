"""1-Hour (60m) Big Trades & Volume Delta Strategy Research across NSE 1m Tapes.

Resamples real 1-minute NSE tapes (data/ohlcv_1m_tape14/*.json) into 60-minute
(1H) bars with authentic 1m Volume Delta, Big Trades Volume Z-score, Absorption,
and CVD, and tests 5 distinct 1H Big Trades + Delta strategies with 0.05% friction.
"""

import glob
import json
import os
import sys
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.research_intraday_sweep_orderflow import TAPE_DIR, eval_intraday

OUT_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "data",
    "1h_big_trades_delta_study.json",
)


def build_1h_bars(sym_list):
    frames = []
    for sym in sym_list:
        p = os.path.join(TAPE_DIR, f"{sym}.json")
        if not os.path.exists(p):
            continue
        try:
            raw = json.load(open(p, "r", encoding="utf-8"))
            candles = raw.get("candles") or []
            if len(candles) < 300:
                continue
            df = pd.DataFrame(candles, columns=["dt", "open", "high", "low", "close", "volume"])
            df["dt"] = pd.to_datetime(df["dt"])
            df = df.sort_values("dt").reset_index(drop=True)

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
            df["bucket"] = df["dt"].dt.floor("60min")

            agg = df.groupby(["date", "bucket"], as_index=False).agg(
                open=("open", "first"),
                high=("high", "max"),
                low=("low", "min"),
                close=("close", "last"),
                volume=("volume", "sum"),
                bar_delta=("m1_delta", "sum"),
            )
            agg = agg[agg["volume"] > 0].reset_index(drop=True)
            if len(agg) < 25:
                continue
            agg["symbol"] = sym
            agg["delta_pct"] = (agg["bar_delta"] / agg["volume"]).clip(-1.0, 1.0)
            rng = (agg["high"] - agg["low"]).replace(0, np.nan)
            agg["ibs"] = ((agg["close"] - agg["low"]) / rng).fillna(0.5).clip(0.0, 1.0)
            vol_m20 = agg["volume"].rolling(20, min_periods=10).mean()
            vol_s20 = agg["volume"].rolling(20, min_periods=10).std()
            agg["rvol"] = agg["volume"] / vol_m20.replace(0, np.nan)
            agg["vol_z"] = ((agg["volume"] - vol_m20) / vol_s20.replace(0, np.nan)).fillna(0.0)
            agg["ema20"] = agg["close"].ewm(span=20, min_periods=10, adjust=False).mean()
            agg["ema50"] = agg["close"].ewm(span=50, min_periods=20, adjust=False).mean()
            agg["high10_prev"] = agg["high"].shift(1).rolling(10, min_periods=5).max()
            agg["low10_prev"] = agg["low"].shift(1).rolling(10, min_periods=5).min()
            agg["cvd_3"] = agg["bar_delta"].rolling(3, min_periods=2).sum()
            frames.append(agg)
        except Exception:
            continue
    return frames


def main():
    syms = [os.path.splitext(os.path.basename(p))[0] for p in sorted(glob.glob(os.path.join(TAPE_DIR, "*.json")))][:450]
    print(f"Building 1H (60m) Big Trades + Delta bars across {len(syms)} NSE stocks...")
    f1h = build_1h_bars(syms)
    print(f"Loaded {len(f1h)} stocks (1H bars).", flush=True)

    results = [
        eval_intraday(f1h, "1h_big_trades_whale_delta", lambda a: (a["vol_z"] >= 1.8) & (a["delta_pct"] >= 0.15) & (a["ibs"] >= 0.55) & (a["close"] > a["ema50"]), 4, 1.2, 2.0),
        eval_intraday(f1h, "1h_big_trades_breakout_delta", lambda a: (a["close"] > a["high10_prev"]) & (a["rvol"] >= 1.6) & (a["delta_pct"] >= 0.15) & (a["close"] > a["ema20"]), 4, 1.2, 2.2),
        eval_intraday(f1h, "1h_big_trades_sweep_absorption", lambda a: (a["low"] < a["low10_prev"]) & (a["close"] > a["low10_prev"]) & (a["rvol"] >= 1.5) & (a["bar_delta"] > 0) & (a["ibs"] >= 0.55), 4, 1.0, 1.8),
        eval_intraday(f1h, "1h_cvd_delta_trend_pullback", lambda a: (a["close"] > a["ema50"]) & (a["low"] <= a["ema20"] * 1.005) & (a["close"] > a["ema20"]) & (a["cvd_3"] > 0) & (a["delta_pct"] >= 0.12), 4, 1.2, 2.0),
        eval_intraday(f1h, "1h_big_trades_raw_no_delta", lambda a: (a["vol_z"] >= 1.8) & (a["close"] > a["ema50"]), 4, 1.2, 2.0),
    ]
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)
    print(f"Saved 1H Big Trades & Delta results to {OUT_PATH}")


if __name__ == "__main__":
    main()
