"""SSRN V2 Exit & Trend-Regime Optimization on 455 NSE Stocks (2024-2026).

Tests why 2.0R reversal targets underperformed (PF 0.69-0.86) and evaluates:
  1) Exhaustion_RVOL25_Wick70_1R: RVOL >= 2.5x + Red/Green + Wick >= 70% + 1.0R target
  2) Exhaustion_RVOL25_Wick70_VWAP: RVOL >= 2.5x + Red/Green + Wick >= 70% + VWAP target
  3) TrendAligned_Wick65_15R: SHORT only when c < day_open (failed gap-up/open), LONG when c > day_open
  4) Morning_0930_1130_RVOL2_Wick70_15R: 09:30-11:30 window + RVOL >= 2.0x + Wick >= 70% + 1.5R target
  5) Reverse_Continuation_Breakout: Instead of fading, trade WITH the breakout when body >= 50% & RVOL >= 2.0x
"""
import json
import math
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BARS_5M_DIR = ROOT / "vendor" / "market-lab" / "data" / "bars" / "5m"
OUT_PATH = ROOT / "data" / "ssrn_v2_exit_regime_backtest.json"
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
        return {"trades": 0, "wins": 0, "win_rate": 0.0, "wilson_95": [0.0, 0.0],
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
        "wins": wins,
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
            if tgt > 0 and bl <= tgt:
                exit_px = tgt
                break
        else:
            if bl <= sl:
                exit_px = sl
                break
            if tgt > 0 and bh >= tgt:
                exit_px = tgt
                break
    raw_ret = ((ep - exit_px) / ep) if side == "SHORT" else ((exit_px - ep) / ep)
    net_ret = raw_ret - MIS_FRICTION
    return {"r": (net_ret * ep) / risk, "ret": net_ret}


def run_study() -> Dict[str, Any]:
    names = [
        "A_Exhaustion_RVOL25_Wick70_1R",
        "B_Exhaustion_RVOL25_Wick70_VWAP",
        "C_TrendAligned_Open_Wick65_15R",
        "D_Morning_RVOL2_Wick70_15R",
        "E_TrendBreakout_Body50_RVOL2_15R",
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
            df["vol20"] = df["volume"].rolling(20).median().shift(1)
            dates = sorted(df["date"].unique())
            if len(dates) < 20:
                continue
            split_date = dates[int(len(dates) * 0.60)]
            used += 1

            for di in range(1, len(dates)):
                d_cur, d_prev = dates[di], dates[di - 1]
                prev_df = df[df["date"] == d_prev]
                cur_df = df[df["date"] == d_cur].copy()
                if prev_df.empty or len(cur_df) < 5:
                    continue
                pdh = float(prev_df["high"].max())
                pdl = float(prev_df["low"].min())
                if pdh <= 0 or pdl <= 0:
                    continue
                tp = (cur_df["high"] + cur_df["low"] + cur_df["close"]) / 3.0
                cur_df["vwap"] = (tp * cur_df["volume"]).cumsum() / cur_df["volume"].replace(0, np.nan).cumsum()
                day_open = float(cur_df["open"].iloc[0])
                cur_list = cur_df.reset_index(drop=True)
                bucket = "oos" if d_cur >= split_date else "is"
                fired = set()

                for i in range(1, len(cur_list)):
                    r = cur_list.iloc[i]
                    t = str(r["time"])
                    if not ("09:30" <= t <= "14:45"):
                        continue
                    o, h, l, c, v = float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]), float(r["volume"])
                    atr = float(r["atr14"]) if math.isfinite(float(r["atr14"])) else 0.0
                    v20 = float(r["vol20"]) if math.isfinite(float(r["vol20"])) else 0.0
                    vw = float(r["vwap"]) if math.isfinite(float(r["vwap"])) else 0.0
                    vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                    rng = h - l
                    if atr <= 0 or rng <= 0 or vw <= 0:
                        continue
                    hi_w = (h - max(o, c)) / rng
                    lo_w = (min(o, c) - l) / rng
                    body = abs(c - o) / rng
                    after = cur_list.iloc[i + 1:]
                    after = after[after["time"] <= "15:15"]

                    def _rec(k: str, side: str, sl: float, tgt: float) -> None:
                        if k in fired:
                            return
                        rp = abs(sl - c) / c if c > 0 else 0.0
                        if not (0.003 <= rp <= 0.025):
                            return
                        trd = eval_trade(after, side, c, sl, tgt)
                        fired.add(k)
                        res_map[k][f"{bucket}_r"].append(trd["r"])
                        res_map[k][f"{bucket}_ret"].append(trd["ret"])

                    # Reversal sweep check
                    rev_side, rev_wick = None, 0.0
                    if h > pdh and c < pdh and c < o and hi_w >= 0.65:
                        rev_side, rev_wick = "SHORT", hi_w
                    elif l < pdl and c > pdl and c > o and lo_w >= 0.65:
                        rev_side, rev_wick = "LONG", lo_w

                    if rev_side:
                        sl_r = (h + 0.5 * atr) if rev_side == "SHORT" else (l - 0.5 * atr)
                        risk_r = abs(sl_r - c)
                        if vr >= 2.5 and rev_wick >= 0.70:
                            tgt_1r = (c - risk_r) if rev_side == "SHORT" else (c + risk_r)
                            _rec("A_Exhaustion_RVOL25_Wick70_1R", rev_side, sl_r, tgt_1r)
                            if (rev_side == "SHORT" and vw < c) or (rev_side == "LONG" and vw > c):
                                _rec("B_Exhaustion_RVOL25_Wick70_VWAP", rev_side, sl_r, vw)
                        if (rev_side == "SHORT" and c < day_open) or (rev_side == "LONG" and c > day_open):
                            tgt_15r = (c - 1.5 * risk_r) if rev_side == "SHORT" else (c + 1.5 * risk_r)
                            _rec("C_TrendAligned_Open_Wick65_15R", rev_side, sl_r, tgt_15r)
                        if t <= "11:30" and vr >= 2.0 and rev_wick >= 0.70:
                            tgt_15r = (c - 1.5 * risk_r) if rev_side == "SHORT" else (c + 1.5 * risk_r)
                            _rec("D_Morning_RVOL2_Wick70_15R", rev_side, sl_r, tgt_15r)

                    # Breakout continuation check
                    if vr >= 2.0 and body >= 0.50:
                        if o <= pdh and c > pdh and c > o and hi_w < 0.25:
                            sl_b = l - 0.5 * atr
                            _rec("E_TrendBreakout_Body50_RVOL2_15R", "LONG", sl_b, c + 1.5 * abs(c - sl_b))
                        elif o >= pdl and c < pdl and c < o and lo_w < 0.25:
                            sl_b = h + 0.5 * atr
                            _rec("E_TrendBreakout_Body50_RVOL2_15R", "SHORT", sl_b, c - 1.5 * abs(sl_b - c))
        except Exception:
            continue

    out = {
        "universe_symbols": used,
        "mis_friction_pct": MIS_FRICTION * 100.0,
        "variants": {
            k: {"in_sample": summarize(v["is_r"], v["is_ret"]), "out_of_sample": summarize(v["oos_r"], v["oos_ret"])}
            for k, v in res_map.items()
        },
    }
    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    return out


if __name__ == "__main__":
    rep = run_study()
    print(f"Symbols: {rep['universe_symbols']} | MIS Friction: {rep['mis_friction_pct']:.2f}%")
    for k, d in rep["variants"].items():
        ins, oos = d["in_sample"], d["out_of_sample"]
        print(f"\n[{k}]")
        print(f"  IS : {ins['trades']} trades | WR {ins['win_rate']}% {ins['wilson_95']} | PF {ins['profit_factor']} | E(R) {ins['expectancy_r']} {ins['er_ci95']}")
        print(f"  OOS: {oos['trades']} trades | WR {oos['win_rate']}% {oos['wilson_95']} | PF {oos['profit_factor']} | E(R) {oos['expectancy_r']} {oos['er_ci95']}")
