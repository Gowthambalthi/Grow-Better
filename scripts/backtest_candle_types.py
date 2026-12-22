"""Empirical Candle-Type Comparison at PDH/PDL across 455 NSE Stocks (2024-2026).

Compares 6 distinct 15m candle shapes (net of 0.06% MIS friction, 60% IS / 40% OOS):
  1) LongWick70_Dir: Long rejection wick >= 70% + directional close (shooting star / hammer)
  2) MedWick50_70_Dir: Medium wick 50-70% + directional close
  3) Doji_Body20: Small-body Doji / Spinning Top (body <= 20%) closing inside PDH/PDL
  4) CounterColor_Wick60: Wick >= 60% closing inside PDH/PDL, but wrong candle color (green at PDH / red at PDL)
  5) StrongBody50_Inside: Strong reversal body >= 50% closing back inside PDH/PDL
  6) StrongBody50_Breakout: Strong trend candle body >= 50% closing OUTSIDE PDH/PDL (continuation)
"""
import json
import math
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BARS_5M_DIR = ROOT / "vendor" / "market-lab" / "data" / "bars" / "5m"
OUT_PATH = ROOT / "data" / "candle_types_backtest.json"
MIS_FRICTION = 0.0006


def wilson_ci(wins: int, n: int, z: float = 1.96) -> List[float]:
    if n <= 0:
        return [0.0, 0.0]
    p = wins / n
    denom = 1.0 + (z * z) / n
    center = (p + (z * z) / (2.0 * n)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + (z * z) / (4.0 * n)) / n)) / denom
    return [round(max(0.0, center - half) * 100.0, 2), round(min(1.0, center + half) * 100.0, 2)]


def summarize(r_vals: List[float], ret_vals: List[float]) -> Dict[str, Any]:
    n = len(r_vals)
    if n == 0:
        return {"trades": 0, "win_rate": 0.0, "wilson_95": [0.0, 0.0],
                "profit_factor": 0.0, "expectancy_r": 0.0, "er_ci95": [0.0, 0.0]}
    arr_r = np.array(r_vals, dtype=float)
    wins = int((arr_r > 0).sum())
    gp = float(arr_r[arr_r > 0].sum())
    gl = float(abs(arr_r[arr_r < 0].sum()))
    pf = round(gp / gl, 2) if gl > 0 else (99.0 if gp > 0 else 0.0)
    mean_r = float(arr_r.mean())
    std_r = float(arr_r.std(ddof=1)) if n > 1 else 0.0
    se_r = std_r / math.sqrt(n) if n > 0 else 0.0
    return {
        "trades": n,
        "win_rate": round(wins / n * 100.0, 2),
        "wilson_95": wilson_ci(wins, n),
        "profit_factor": pf,
        "expectancy_r": round(mean_r, 3),
        "er_ci95": [round(mean_r - 1.96 * se_r, 3), round(mean_r + 1.96 * se_r, 3)],
    }


def eval_trade(bars_after: pd.DataFrame, side: str, ep: float, sl: float, tgt: float) -> Dict[str, float]:
    risk = abs(ep - sl)
    if risk <= 0 or ep <= 0:
        return {"r": 0.0, "ret": 0.0}
    exit_px = float(bars_after["close"].iloc[-1]) if not bars_after.empty else ep
    for _, b in bars_after.iterrows():
        bh, bl = float(b["high"]), float(b["low"])
        if side == "SHORT":
            if bh >= sl:
                exit_px = sl
                break
            if bl <= tgt:
                exit_px = tgt
                break
        else:
            if bl <= sl:
                exit_px = sl
                break
            if bh >= tgt:
                exit_px = tgt
                break
    raw_ret = ((ep - exit_px) / ep) if side == "SHORT" else ((exit_px - ep) / ep)
    net_ret = raw_ret - MIS_FRICTION
    return {"r": (net_ret * ep) / risk, "ret": net_ret}


def run_study() -> Dict[str, Any]:
    names = [
        "1_LongWick70_Dir",
        "2_MedWick50_70_Dir",
        "3_Doji_Body20",
        "4_CounterColor_Wick60",
        "5_StrongBody50_Inside",
        "6_StrongBody50_Breakout",
    ]
    res_map = {n: {"is_r": [], "is_ret": [], "oos_r": [], "oos_ret": []} for n in names}
    files = sorted(BARS_5M_DIR.glob("*.pkl"))
    used = 0

    for fpath in files:
        try:
            df5 = pd.read_pickle(fpath)
            if df5 is None or df5.empty or len(df5) < 200:
                continue
            df5 = df5.copy()
            df5.columns = [str(c).lower() for c in df5.columns]
            df5.index = pd.to_datetime(df5.index, utc=True).tz_convert("Asia/Kolkata").tz_localize(None)
            df = df5.resample("15min", origin="start_day", offset="15min").agg({
                "open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"
            }).dropna()
            if len(df) < 60:
                continue
            df["date"] = df.index.strftime("%Y-%m-%d")
            df["time"] = df.index.strftime("%H:%M")
            pc = df["close"].shift(1)
            tr = np.maximum(df["high"] - df["low"], np.maximum((df["high"] - pc).abs(), (df["low"] - pc).abs()))
            df["atr14"] = tr.rolling(14).mean()
            dates = sorted(df["date"].unique())
            if len(dates) < 20:
                continue
            split_date = dates[int(len(dates) * 0.60)]
            used += 1

            for di in range(1, len(dates)):
                d_cur, d_prev = dates[di], dates[di - 1]
                prev_df = df[df["date"] == d_prev]
                cur_df = df[df["date"] == d_cur].reset_index(drop=True)
                if prev_df.empty or len(cur_df) < 5:
                    continue
                pdh = float(prev_df["high"].max())
                pdl = float(prev_df["low"].min())
                if pdh <= 0 or pdl <= 0:
                    continue
                bucket = "oos" if d_cur >= split_date else "is"
                fired = set()

                for i in range(1, len(cur_df)):
                    r = cur_df.iloc[i]
                    t = str(r["time"])
                    if not ("09:30" <= t <= "14:45"):
                        continue
                    o, h, l, c = float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])
                    atr = float(r["atr14"]) if math.isfinite(float(r["atr14"])) else 0.0
                    rng = h - l
                    if atr <= 0 or rng <= 0:
                        continue
                    hi_w = (h - max(o, c)) / rng
                    lo_w = (min(o, c) - l) / rng
                    body = abs(c - o) / rng
                    after = cur_df.iloc[i + 1:]
                    after = after[after["time"] <= "15:15"]

                    def _rec(k: str, side: str, sl: float) -> None:
                        if k in fired:
                            return
                        rp = abs(sl - c) / c if c > 0 else 0.0
                        if not (0.003 <= rp <= 0.025):
                            return
                        tgt = (c - 1.5 * abs(sl - c)) if side == "SHORT" else (c + 1.5 * abs(sl - c))
                        trd = eval_trade(after, side, c, sl, tgt)
                        fired.add(k)
                        res_map[k][f"{bucket}_r"].append(trd["r"])
                        res_map[k][f"{bucket}_ret"].append(trd["ret"])

                    if h > pdh and c < pdh:
                        sl_s = h + 0.5 * atr
                        if c < o and hi_w >= 0.70:
                            _rec("1_LongWick70_Dir", "SHORT", sl_s)
                        elif c < o and 0.50 <= hi_w < 0.70:
                            _rec("2_MedWick50_70_Dir", "SHORT", sl_s)
                        if body <= 0.20:
                            _rec("3_Doji_Body20", "SHORT", sl_s)
                        if c > o and hi_w >= 0.60:
                            _rec("4_CounterColor_Wick60", "SHORT", sl_s)
                        if c < o and body >= 0.50:
                            _rec("5_StrongBody50_Inside", "SHORT", sl_s)
                    elif l < pdl and c > pdl:
                        sl_l = l - 0.5 * atr
                        if c > o and lo_w >= 0.70:
                            _rec("1_LongWick70_Dir", "LONG", sl_l)
                        elif c > o and 0.50 <= lo_w < 0.70:
                            _rec("2_MedWick50_70_Dir", "LONG", sl_l)
                        if body <= 0.20:
                            _rec("3_Doji_Body20", "LONG", sl_l)
                        if c < o and lo_w >= 0.60:
                            _rec("4_CounterColor_Wick60", "LONG", sl_l)
                        if c > o and body >= 0.50:
                            _rec("5_StrongBody50_Inside", "LONG", sl_l)

                    if body >= 0.50:
                        if o <= pdh and c > pdh and c > o and hi_w < 0.25:
                            _rec("6_StrongBody50_Breakout", "LONG", l - 0.5 * atr)
                        elif o >= pdl and c < pdl and c < o and lo_w < 0.25:
                            _rec("6_StrongBody50_Breakout", "SHORT", h + 0.5 * atr)
        except Exception:
            continue

    out = {
        "universe_symbols": used,
        "mis_friction_pct": MIS_FRICTION * 100.0,
        "candles": {
            k: {"in_sample": summarize(v["is_r"], v["is_ret"]), "out_of_sample": summarize(v["oos_r"], v["oos_ret"])}
            for k, v in res_map.items()
        },
    }
    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    rep = run_study()
    print(f"Symbols: {rep['universe_symbols']} | MIS Friction: {rep['mis_friction_pct']:.2f}%")
    for k, d in rep["candles"].items():
        ins, oos = d["in_sample"], d["out_of_sample"]
        print(f"\n[{k}]")
        print(f"  IS : {ins['trades']} trades | WR {ins['win_rate']}% {ins['wilson_95']} | PF {ins['profit_factor']} | E(R) {ins['expectancy_r']} {ins['er_ci95']}")
        print(f"  OOS: {oos['trades']} trades | WR {oos['win_rate']}% {oos['wilson_95']} | PF {oos['profit_factor']} | E(R) {oos['expectancy_r']} {oos['er_ci95']}")
