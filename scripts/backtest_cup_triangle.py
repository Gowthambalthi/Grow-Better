import json
import math
import os
import pandas as pd

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PANEL_NEW = os.path.join(BASE_DIR, "data", "scanner_backtest_panel.parquet")
PANEL_OLD = os.path.join(BASE_DIR, "data", "bhav_panel_250d.parquet")
PANEL_PATH = PANEL_NEW if os.path.exists(PANEL_NEW) else PANEL_OLD
UNIV_PATH = os.path.join(BASE_DIR, "data", "universe_filtered.json")

FRICTION = 0.0028  # 0.28% Zerodha/NSE delivery round-trip
SL_PCT = 0.05
TGT_PCT = 0.15
MAX_HOLD = 15


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n == 0:
        return (0.0, 0.0)
    p = wins / n
    denom = 1 + z * z / n
    center = (p + z * z / (2 * n)) / denom
    half = (z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n)) / denom
    return (round(max(0.0, center - half) * 100, 1), round(min(1.0, center + half) * 100, 1))


def _slope(vals):
    n = len(vals)
    if n < 2:
        return 0.0
    mx = (n - 1) / 2.0
    my = sum(vals) / n
    num = sum((i - mx) * (v - my) for i, v in enumerate(vals))
    den = sum((i - mx) ** 2 for i in range(n))
    return num / den if den > 0 else 0.0


def _range_pct(highs, lows, start, end):
    hs = highs[start:end]
    ls = lows[start:end]
    if not hs or not ls:
        return 0.0
    lo = min(ls)
    return ((max(hs) - lo) / lo * 100.0) if lo > 0 else 0.0


def run():
    with open(UNIV_PATH, "r", encoding="utf-8") as f:
        u_raw = json.load(f)
    if isinstance(u_raw, dict):
        u_list = u_raw.get("symbols") or u_raw.get("stocks") or u_raw.get("filtered") or []
    else:
        u_list = u_raw
    univ = set(x["symbol"] if isinstance(x, dict) else x for x in u_list)

    df = pd.read_parquet(PANEL_PATH)
    if univ:
        df = df[df["SYMBOL"].isin(univ)].copy()
    df = df.sort_values(["SYMBOL", "DATE_INT"])

    all_dates = sorted(df["DATE_INT"].unique())
    split_idx = int(len(all_dates) * 0.6)
    oos_start_date = all_dates[split_idx]

    trades = {"cup_handle": [], "triangle": []}

    for sym, grp in df.groupby("SYMBOL"):
        highs = grp["HIGH_PRICE"].tolist() if "HIGH_PRICE" in grp else grp["HIGH"].tolist()
        lows = grp["LOW_PRICE"].tolist() if "LOW_PRICE" in grp else grp["LOW"].tolist()
        closes = grp["CLOSE_PRICE"].tolist() if "CLOSE_PRICE" in grp else grp["CLOSE"].tolist()
        vols = grp["TTL_TRD_QNTY"].tolist() if "TTL_TRD_QNTY" in grp else grp["VOLUME"].tolist()
        dates = grp["DATE_INT"].tolist()
        n = len(closes)
        if n < 60:
            continue

        last_exit = {"cup_handle": -1, "triangle": -1}
        for i in range(45, n - 2):
            vol20 = sum(vols[i - 19 : i + 1]) / 20.0
            if vol20 <= 0:
                continue
            rvol = vols[i] / vol20
            if rvol < 1.2:
                continue

            last = closes[i]
            if last <= 0:
                continue

            # Cup & Handle (exact stock_scanner.py logic)
            base_high = max(highs[i - 44 : i + 1])
            trough = min(lows[i - 44 : i - 3])
            depth = ((base_high - trough) / trough * 100.0) if trough > 0 else 0.0
            cup = (
                8.0 <= depth <= 32.0
                and last >= base_high * 0.95
                and _range_pct(highs, lows, i - 4, i + 1) <= 4.5
            )

            # Symmetrical Triangle (exact stock_scanner.py logic)
            high20 = max(highs[i - 19 : i + 1])
            tri = (
                _slope(highs[i - 19 : i + 1]) < 0
                and _slope(lows[i - 19 : i + 1]) > 0
                and _range_pct(highs, lows, i - 5, i + 1) < _range_pct(highs, lows, i - 19, i - 7)
                and last >= high20 * 0.96
            )

            for key, sig in (("cup_handle", cup), ("triangle", tri)):
                if not sig or i <= last_exit[key]:
                    continue
                entry = last
                sl = entry * (1.0 - SL_PCT)
                tgt = entry * (1.0 + TGT_PCT)
                exit_p = closes[min(i + MAX_HOLD, n - 1)]
                exit_j = min(i + MAX_HOLD, n - 1)
                for j in range(i + 1, min(i + MAX_HOLD + 1, n)):
                    if lows[j] <= sl:
                        exit_p = sl
                        exit_j = j
                        break
                    if highs[j] >= tgt:
                        exit_p = tgt
                        exit_j = j
                        break
                last_exit[key] = exit_j
                net_ret = (exit_p - entry) / entry - FRICTION
                r_mult = net_ret / SL_PCT
                trades[key].append({
                    "symbol": sym,
                    "date": int(dates[i]),
                    "oos": dates[i] >= oos_start_date,
                    "net_ret_pct": round(net_ret * 100, 2),
                    "r_mult": round(r_mult, 3),
                    "win": net_ret > 0,
                })

    summary = {}
    for key, tlist in trades.items():
        for label, subset in (("ALL", tlist), ("OOS", [t for t in tlist if t["oos"]])):
            cnt = len(subset)
            wins = sum(1 for t in subset if t["win"])
            wr = round(wins / cnt * 100, 1) if cnt else 0.0
            ci_lo, ci_hi = wilson_ci(wins, cnt)
            gp = sum(t["net_ret_pct"] for t in subset if t["net_ret_pct"] > 0)
            gl = abs(sum(t["net_ret_pct"] for t in subset if t["net_ret_pct"] < 0))
            pf = round(gp / gl, 2) if gl > 0 else 0.0
            exp_r = round(sum(t["r_mult"] for t in subset) / cnt, 3) if cnt else 0.0
            avg_ret = round(sum(t["net_ret_pct"] for t in subset) / cnt, 2) if cnt else 0.0
            summary[f"{key}_{label}"] = {
                "trades": cnt,
                "wins": wins,
                "win_rate_pct": wr,
                "wilson_95_ci": [ci_lo, ci_hi],
                "profit_factor": pf,
                "expectancy_R": exp_r,
                "avg_ret_pct": avg_ret,
            }

    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    run()
