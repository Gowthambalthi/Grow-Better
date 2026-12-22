"""Backtest: PDH / PDL Consolidation + Wick Rejection across 455 NSE stocks (5m -> 15m).

Tests In-Sample (first 60% of dates) vs Out-of-Sample (last 40% of dates),
deducting Zerodha/NSE MIS intraday friction (0.06% round trip) and reporting
Win Rate with 95% Wilson CI, Profit Factor, and Expectancy E(R) with 95% CI.
"""
import json
import math
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BARS_5M_DIR = ROOT / "vendor" / "market-lab" / "data" / "bars" / "5m"
OUT_PATH = ROOT / "data" / "pdh_pdl_consolidation_backtest.json"
MIS_FRICTION = 0.0006  # 0.06% round-trip Zerodha MIS intraday friction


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
        return {"trades": 0, "wins": 0, "win_rate": 0.0, "wilson_95": [0.0, 0.0],
                "profit_factor": 0.0, "expectancy_r": 0.0, "er_ci95": [0.0, 0.0], "avg_ret_pct": 0.0}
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
        "wins": wins,
        "win_rate": round(wins / n * 100.0, 2),
        "wilson_95": wilson_ci(wins, n),
        "profit_factor": pf,
        "expectancy_r": round(mean_r, 3),
        "er_ci95": [round(mean_r - 1.96 * se_r, 3), round(mean_r + 1.96 * se_r, 3)],
        "avg_ret_pct": round(float(np.mean(ret_vals)) * 100.0, 3),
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
    net_r = (net_ret * ep) / risk
    return {"r": net_r, "ret": net_ret}


def run_backtest() -> Dict[str, Any]:
    files = sorted(BARS_5M_DIR.glob("*.pkl"))
    variants = {
        "A_consol_2bars_wick30": {"is_r": [], "is_ret": [], "oos_r": [], "oos_ret": []},
        "B_consol_3bars_wick30": {"is_r": [], "is_ret": [], "oos_r": [], "oos_ret": []},
        "C_consol_2bars_wick30_of": {"is_r": [], "is_ret": [], "oos_r": [], "oos_ret": []},
        "D_single_bar_wick30": {"is_r": [], "is_ret": [], "oos_r": [], "oos_ret": []},
    }
    used_syms = 0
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
            df["vol20"] = df["volume"].rolling(20).mean().shift(1)
            rng = (df["high"] - df["low"]).replace(0, np.nan)
            df["bdelta"] = ((df["close"] - df["low"]) - (df["high"] - df["close"])) / rng * 100.0
            dates = sorted(df["date"].unique())
            if len(dates) < 20:
                continue
            split_idx = int(len(dates) * 0.60)
            split_date = dates[split_idx]
            used_syms += 1

            for di in range(1, len(dates)):
                d_cur = dates[di]
                d_prev = dates[di - 1]
                prev_df = df[df["date"] == d_prev]
                cur_df = df[df["date"] == d_cur]
                if prev_df.empty or len(cur_df) < 5:
                    continue
                pdh = float(prev_df["high"].max())
                pdl = float(prev_df["low"].min())
                if pdh <= 0 or pdl <= 0:
                    continue
                bucket = "oos" if d_cur >= split_date else "is"
                fired = set()

                cur_list = cur_df.reset_index(drop=True)
                for i in range(len(cur_list)):
                    row = cur_list.iloc[i]
                    t_str = str(row["time"])
                    if not ("09:30" <= t_str <= "14:45"):
                        continue
                    o, h, l, c, v = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"]), float(row["volume"])
                    atr = float(row["atr14"]) if math.isfinite(float(row["atr14"])) else 0.0
                    v20 = float(row["vol20"]) if math.isfinite(float(row["vol20"])) else 0.0
                    bd = float(row["bdelta"]) if math.isfinite(float(row["bdelta"])) else 0.0
                    vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                    bar_rng = h - l
                    if atr <= 0 or bar_rng <= 0 or vr < 1.2:
                        continue
                    hi_w = (h - max(o, c)) / bar_rng
                    lo_w = (min(o, c) - l) / bar_rng

                    side = None
                    if h > pdh and c < pdh and c < o and hi_w >= 0.30:
                        side = "SHORT"
                    elif l < pdl and c > pdl and c > o and lo_w >= 0.30:
                        side = "LONG"
                    if not side:
                        continue

                    ep = c
                    sl = (h + 0.5 * atr) if side == "SHORT" else (l - 0.5 * atr)
                    rp = abs(sl - ep) / ep if ep > 0 else 0.0
                    if not (0.003 <= rp <= 0.025):
                        continue
                    tgt_dist = max(2.0 * abs(sl - ep), ep * 0.010)
                    tgt = (ep - tgt_dist) if side == "SHORT" else (ep + tgt_dist)
                    after = cur_list.iloc[i + 1:]
                    after = after[after["time"] <= "15:00"]
                    res = eval_trade(after, side, ep, sl, tgt)

                    lvl = pdh if side == "SHORT" else pdl
                    tol = lvl * 0.0035
                    near_1 = i >= 1 and abs(float(cur_list.iloc[i - 1]["close"]) - lvl) <= tol
                    near_2 = near_1 and i >= 2 and abs(float(cur_list.iloc[i - 2]["close"]) - lvl) <= tol

                    if "D" not in fired:
                        fired.add("D")
                        variants["D_single_bar_wick30"][f"{bucket}_r"].append(res["r"])
                        variants["D_single_bar_wick30"][f"{bucket}_ret"].append(res["ret"])
                    if near_1 and "A" not in fired:
                        fired.add("A")
                        variants["A_consol_2bars_wick30"][f"{bucket}_r"].append(res["r"])
                        variants["A_consol_2bars_wick30"][f"{bucket}_ret"].append(res["ret"])
                    if near_1 and "C" not in fired and ((side == "SHORT" and bd <= -10.0) or (side == "LONG" and bd >= 10.0)):
                        fired.add("C")
                        variants["C_consol_2bars_wick30_of"][f"{bucket}_r"].append(res["r"])
                        variants["C_consol_2bars_wick30_of"][f"{bucket}_ret"].append(res["ret"])
                    if near_2 and "B" not in fired:
                        fired.add("B")
                        variants["B_consol_3bars_wick30"][f"{bucket}_r"].append(res["r"])
                        variants["B_consol_3bars_wick30"][f"{bucket}_ret"].append(res["ret"])
        except Exception:
            continue

    report = {
        "universe_symbols": used_syms,
        "friction_pct": MIS_FRICTION * 100.0,
        "variants": {
            k: {
                "in_sample": summarize(v["is_r"], v["is_ret"]),
                "out_of_sample": summarize(v["oos_r"], v["oos_ret"]),
            }
            for k, v in variants.items()
        },
    }
    OUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    rep = run_backtest()
    print(f"Symbols: {rep['universe_symbols']} | MIS Friction: {rep['friction_pct']:.2f}%")
    for name, data in rep["variants"].items():
        ins = data["in_sample"]
        oos = data["out_of_sample"]
        print(f"\n[{name}]")
        print(f"  IS : {ins['trades']} trades | WR {ins['win_rate']}% {ins['wilson_95']} | PF {ins['profit_factor']} | E(R) {ins['expectancy_r']} {ins['er_ci95']}")
        print(f"  OOS: {oos['trades']} trades | WR {oos['win_rate']}% {oos['wilson_95']} | PF {oos['profit_factor']} | E(R) {oos['expectancy_r']} {oos['er_ci95']}")
