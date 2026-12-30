"""
Complete backtest of Updated Liquidity Sweep V5 across the full 1,006 liquid NSE stock universe
using local 15m OHLCV data (data/ohlcv_15m/, 2026-03-27 .. 2026-10-01).

Compares 4 variants side-by-side:
  1. old_v5:       PDH (unfiltered) or ORB High
  2. v5_fresh:     Per-bar Fresh PDH (all prior 15m bars before t < PDH) or ORB High
  3. v5_cvd:       Old V5 + Session CVD < 0
  4. v5_updated:   Per-bar Fresh PDH + Session CVD < 0 (current live code)

Note: 15m OHLCV proxy is used for bar delta (close < open => sell vol) and cumulative
session CVD since multi-month bid/ask footprint ticks are not stored locally.
"""

import json
import math
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
UNI_PATH = ROOT / "data" / "universe_filtered.json"
DATA_DIR = ROOT / "data" / "ohlcv_15m"
OUT_PATH = ROOT / "data" / "backtest_v5_updated.json"

MIS_COST = 0.0006
CAP = 100000.0
OOS_SPLIT = "2026-07-01"


def wilson_ci(wins: int, n: int, z: float = 1.96) -> List[float]:
    if n <= 0:
        return [0.0, 0.0]
    p = wins / n
    denom = 1.0 + z * z / n
    center = (p + z * z / (2.0 * n)) / denom
    half = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / denom
    return [round(max(0.0, center - half) * 100.0, 1), round(min(1.0, center + half) * 100.0, 1)]


def stats(trades: List[Dict[str, Any]]) -> Dict[str, Any]:
    n = len(trades)
    if n == 0:
        return {"n": 0, "tgt": 0, "sl": 0, "time": 0, "wr": 0.0, "wr_ci": [0.0, 0.0],
                "pf": 0.0, "pf_no_t5": 0.0, "er": 0.0, "er_ci": [0.0, 0.0], "pnl": 0.0}
    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] < 0]
    tgt = sum(1 for t in trades if t["status"] == "TARGET")
    sl = sum(1 for t in trades if t["status"] == "SL")
    te = n - tgt - sl
    gw = sum(t["pnl"] for t in wins)
    gl = abs(sum(t["pnl"] for t in losses))
    pf = round(gw / gl, 2) if gl > 0 else (99.0 if gw > 0 else 0.0)
    top5 = sum(sorted((t["pnl"] for t in wins), reverse=True)[:5])
    pf_no_t5 = round((gw - top5) / gl, 2) if gl > 0 else 0.0
    rs = np.array([t["r"] for t in trades], dtype=float)
    er = float(rs.mean())
    se = float(rs.std(ddof=1) / math.sqrt(n)) if n > 1 else 0.0
    return {
        "n": n,
        "tgt": tgt,
        "sl": sl,
        "time": te,
        "wins": len(wins),
        "losses": len(losses),
        "wr": round(len(wins) / n * 100.0, 1),
        "wr_ci": wilson_ci(len(wins), n),
        "pf": pf,
        "pf_no_t5": pf_no_t5,
        "er": round(er, 3),
        "er_ci": [round(er - 1.96 * se, 3), round(er + 1.96 * se, 3)],
        "pnl": round(sum(t["pnl"] for t in trades), 2),
    }


def main() -> None:
    uni_raw = json.loads(UNI_PATH.read_text(encoding="utf-8"))
    syms = [x["symbol"] if isinstance(x, dict) else str(x) for x in (uni_raw if isinstance(uni_raw, list) else uni_raw.get("stocks", uni_raw.get("symbols", [])))]
    variants = {"old_v5": [], "v5_fresh": [], "v5_cvd": [], "v5_updated": []}

    scanned = 0
    for sym in syms:
        fp = DATA_DIR / f"{sym}.json"
        if not fp.exists():
            continue
        try:
            cands = json.loads(fp.read_text(encoding="utf-8")).get("candles") or []
        except Exception:
            continue
        if len(cands) < 100:
            continue
        scanned += 1

        # Group by date
        days_map: Dict[str, List[List[Any]]] = {}
        for row in cands:
            if len(row) < 6:
                continue
            d_s = str(row[0])[:10]
            days_map.setdefault(d_s, []).append(row)
        dates = sorted(days_map.keys())
        if len(dates) < 3:
            continue

        # Build continuous rolling TR & Vol20 across all bars
        all_bars = [row for d in dates for row in days_map[d]]
        trs = []
        vols = []
        bar_idx_map: Dict[str, int] = {}
        for i, row in enumerate(all_bars):
            hi, lo = float(row[2]), float(row[3])
            pc = float(all_bars[i - 1][4]) if i > 0 else lo
            trs.append(max(hi - lo, abs(hi - pc), abs(lo - pc)))
            vols.append(float(row[5] or 0.0))
            bar_idx_map[str(row[0])] = i

        for di in range(1, len(dates)):
            prev_d, d = dates[di - 1], dates[di]
            p_bars = days_map[prev_d]
            t_bars = days_map[d]
            if len(t_bars) < 10 or len(p_bars) < 5:
                continue
            pdh = max(float(b[2]) for b in p_bars)
            orb_hi = float(t_bars[0][2])
            if pdh <= 0 or orb_hi <= 0:
                continue

            # Running session CVD (OHLC proxy) and prior high
            sess_cvd = 0.0
            prior_max_hi = 0.0
            fired = {k: False for k in variants}

            for bi, b in enumerate(t_bars):
                ts = str(b[0])
                hhmm = ts[11:16]
                o, h, l, c, v = float(b[1]), float(b[2]), float(b[3]), float(b[4]), float(b[5] or 0.0)
                # Update session CVD including current bar
                if c > o:
                    sess_cvd += v
                elif c < o:
                    sess_cvd -= v

                if bi > 0 and hhmm >= "09:30" and hhmm <= "14:45":
                    gi = bar_idx_map.get(ts, -1)
                    if gi >= 20:
                        atr = float(np.mean(trs[gi - 14:gi]))
                        v20 = float(np.median([x for x in vols[gi - 20:gi] if x > 0] or [0.0]))
                        rng = h - l
                        if atr > 0 and v20 > 0 and rng > 0:
                            hi_w = (h - max(o, c)) / rng
                            vr = v / v20
                            # 15m bar directional proxy for delta <= -10%
                            bar_bear = (c < o) or (hi_w >= 0.70 and c <= o + 0.15 * rng)
                            if vr >= 2.0 and hi_w >= 0.70 and bar_bear:
                                sl = h + 0.5 * atr
                                ep = c
                                risk = sl - ep
                                rp = risk / ep if ep > 0 else 0.0
                                if rp >= 0.010 and risk > 0:
                                    tgt = ep - 2.0 * risk
                                    pdh_fresh = (prior_max_hi < pdh)

                                    def simulate() -> Dict[str, Any]:
                                        ex_p = ep
                                        status = "TIME_1515"
                                        for fb in t_bars[bi + 1:]:
                                            fh = fb[0][11:16]
                                            f_hi, f_lo, f_cl = float(fb[2]), float(fb[3]), float(fb[4])
                                            if f_hi >= sl:
                                                ex_p, status = sl, "SL"
                                                break
                                            if f_lo <= tgt:
                                                ex_p, status = tgt, "TARGET"
                                                break
                                            if fh >= "15:15":
                                                ex_p, status = f_cl, "TIME_1515"
                                                break
                                        else:
                                            if bi + 1 < len(t_bars):
                                                ex_p = float(t_bars[-1][4])
                                        raw_ret = (ep - ex_p) / ep
                                        net_ret = raw_ret - MIS_COST
                                        net_pnl = CAP * net_ret
                                        init_cash_risk = CAP * (risk / ep)
                                        return {
                                            "date": d, "time": hhmm, "sym": sym,
                                            "status": status, "pnl": round(net_pnl, 2),
                                            "r": round(net_pnl / init_cash_risk, 4),
                                        }

                                    # Old V5
                                    lvl_old = pdh if (h > pdh and c < pdh) else (orb_hi if (hhmm >= "09:45" and h > orb_hi and c < orb_hi) else 0.0)
                                    ok_old = lvl_old > 0 and (h - lvl_old) >= 0.15 * atr

                                    # Fresh V5 (per-bar prior_max_hi < pdh)
                                    lvl_fr = pdh if (pdh_fresh and h > pdh and c < pdh) else (orb_hi if (hhmm >= "09:45" and h > orb_hi and c < orb_hi) else 0.0)
                                    ok_fr = lvl_fr > 0 and (h - lvl_fr) >= 0.15 * atr

                                    tr_res = None
                                    for name, cond in (
                                        ("old_v5", ok_old),
                                        ("v5_fresh", ok_fr),
                                        ("v5_cvd", ok_old and sess_cvd < 0),
                                        ("v5_updated", ok_fr and sess_cvd < 0),
                                    ):
                                        if not fired[name] and cond:
                                            if tr_res is None:
                                                tr_res = simulate()
                                            variants[name].append(tr_res)
                                            fired[name] = True

                # Advance prior_max_hi AFTER evaluating bar t
                if h > prior_max_hi:
                    prior_max_hi = h

    report = {"universe_scanned": scanned, "date_range": "2026-03-27 .. 2026-10-01", "oos_split": OOS_SPLIT, "variants": {}}
    print(f"=== COMPLETE V5 BACKTEST ({scanned} NSE stocks, 2026-03-27 .. 2026-10-01, 0.06% MIS cost) ===")
    for k, trs_list in variants.items():
        tr_all = stats(trs_list)
        tr_is = stats([t for t in trs_list if t["date"] < OOS_SPLIT])
        tr_oos = stats([t for t in trs_list if t["date"] >= OOS_SPLIT])
        report["variants"][k] = {"all": tr_all, "train": tr_is, "oos": tr_oos}
        print(f"\n[{k}]")
        print(f"  ALL   : n={tr_all['n']:4d} | TGT={tr_all['tgt']:3d} SL={tr_all['sl']:3d} Time={tr_all['time']:4d} | WR={tr_all['wr']:5.1f}% {tr_all['wr_ci']} | PF={tr_all['pf']:.2f} (noT5={tr_all['pf_no_t5']:.2f}) | E(R)={tr_all['er']:+.3f} {tr_all['er_ci']} | PnL={tr_all['pnl']:+,.2f}")
        print(f"  TRAIN : n={tr_is['n']:4d} | WR={tr_is['wr']:5.1f}% {tr_is['wr_ci']} | PF={tr_is['pf']:.2f} | E(R)={tr_is['er']:+.3f} {tr_is['er_ci']} | PnL={tr_is['pnl']:+,.2f}")
        print(f"  OOS   : n={tr_oos['n']:4d} | WR={tr_oos['wr']:5.1f}% {tr_oos['wr_ci']} | PF={tr_oos['pf']:.2f} | E(R)={tr_oos['er']:+.3f} {tr_oos['er_ci']} | PnL={tr_oos['pnl']:+,.2f}")

    OUT_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
