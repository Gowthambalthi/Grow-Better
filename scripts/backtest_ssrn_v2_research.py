"""SSRN & Market Microstructure Backtest for Liquidity Sweep V2 (455 NSE stocks).

Tests 5 academic microstructure hypotheses on 15m bars (resampled from 5m, 2024-2026)
with 60% In-Sample / 40% Out-of-Sample split and 0.06% Zerodha MIS friction:
  1) V2_Baseline_RedWick60: Red close (c<o) + Wick >= 60% (no small-body consolidation)
  2) V2_SSRN_VWAP_Extended: Red/Green close + Wick >= 65% + Extended >= 0.4% from VWAP
  3) V2_SSRN_LowVol_Probe: Red/Green close + Wick >= 65% + Low RVOL (< 1.0x) thin-LOB probe
  4) V2_SSRN_Exhaustion_RVOL: Red/Green close + Wick >= 65% + RVOL >= 2.0x + Extended >= 0.4% from VWAP
  5) V2_SSRN_DeltaFlip_Absorb: Red/Green close + Wick >= 65% + Prior bar positive delta & Current bar delta <= -25%
"""
import json
import math
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
BARS_5M_DIR = ROOT / "vendor" / "market-lab" / "data" / "bars" / "5m"
OUT_PATH = ROOT / "data" / "ssrn_v2_research_backtest.json"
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
    return {"r": (net_ret * ep) / risk, "ret": net_ret}


def run_study() -> Dict[str, Any]:
    names = [
        "1_RedWick60_NoBody",
        "2_SSRN_VWAP_Extended",
        "3_SSRN_LowVol_Probe",
        "4_SSRN_Exhaustion_RVOL2_VWAP",
        "5_SSRN_DeltaFlip_Absorb",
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
            rng_s = (df["high"] - df["low"]).replace(0, np.nan)
            df["bdelta"] = ((df["close"] - df["low"]) - (df["high"] - df["close"])) / rng_s * 100.0
            df["prev_bdelta"] = df["bdelta"].shift(1)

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
                    bd = float(r["bdelta"]) if math.isfinite(float(r["bdelta"])) else 0.0
                    pbd = float(r["prev_bdelta"]) if math.isfinite(float(r["prev_bdelta"])) else 0.0
                    vr = v / max(v20, 1.0) if v20 > 0 else 0.0
                    rng = h - l
                    if atr <= 0 or rng <= 0 or vw <= 0:
                        continue
                    hi_w = (h - max(o, c)) / rng
                    lo_w = (min(o, c) - l) / rng

                    side = None
                    wick = 0.0
                    if h > pdh and c < pdh and c < o and hi_w >= 0.60:
                        side, wick = "SHORT", hi_w
                    elif l < pdl and c > pdl and c > o and lo_w >= 0.60:
                        side, wick = "LONG", lo_w
                    if not side:
                        continue

                    sl = (h + 0.5 * atr) if side == "SHORT" else (l - 0.5 * atr)
                    rp = abs(sl - c) / c if c > 0 else 0.0
                    if not (0.003 <= rp <= 0.025):
                        continue
                    dist = max(2.0 * abs(sl - c), c * 0.010)
                    tgt = (c - dist) if side == "SHORT" else (c + dist)
                    after = cur_list.iloc[i + 1:]
                    after = after[after["time"] <= "15:15"]
                    trd = eval_trade(after, side, c, sl, tgt)

                    vw_ext = ((c - vw) / vw >= 0.004) if side == "SHORT" else ((vw - c) / vw >= 0.004)
                    delta_flip = (pbd > 10.0 and bd <= -25.0) if side == "SHORT" else (pbd < -10.0 and bd >= 25.0)

                    def _rec(k: str) -> None:
                        if k not in fired:
                            fired.add(k)
                            res_map[k][f"{bucket}_r"].append(trd["r"])
                            res_map[k][f"{bucket}_ret"].append(trd["ret"])

                    _rec("1_RedWick60_NoBody")
                    if wick >= 0.65 and vw_ext:
                        _rec("2_SSRN_VWAP_Extended")
                    if wick >= 0.65 and 0.0 < vr < 1.0:
                        _rec("3_SSRN_LowVol_Probe")
                    if wick >= 0.65 and vr >= 2.0 and vw_ext:
                        _rec("4_SSRN_Exhaustion_RVOL2_VWAP")
                    if wick >= 0.65 and delta_flip:
                        _rec("5_SSRN_DeltaFlip_Absorb")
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
