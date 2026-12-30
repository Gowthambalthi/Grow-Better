"""
scripts/backtest_ssrn_halfhour_periodicity.py
---------------------------------------------
SSRN / JF test: Heston, Korajczyk & Sadka (2010, JF; SSRN 1509466)
"Intraday Patterns in the Cross-Section of Stock Returns".

Claim: a stock's return in a given half-hour bucket predicts its return in the
SAME half-hour bucket on later days (periodicity at daily multiples).

Rule tested here (NSE, 205 F&O stocks, 1-minute bars, 2024-06-05..2026-10-06):
  - Split each session (09:15-15:30) into 13 buckets: 12 x 30 min + last 15 min
    (09:15, 09:45, ..., 14:45, 15:15).
  - Signal: stock's return in the same bucket on the previous day (S1), or the
    average of the last 5 same-bucket returns (S5).
  - At the open of bucket b on day d: LONG the top decile of stocks by signal,
    SHORT the bottom decile, equal weight. Exit at the close of the same bucket.
  - Cost: 0.06% MIS round-trip on each leg -> 0.06% on the 50/50 portfolio.
  - Train < 2025-10-01, OOS >= 2025-10-01.
"""

import json
import math
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = ROOT / "data" / "ohlcv_1m_full"
OUT_PATH = ROOT / "data" / "ssrn_halfhour_periodicity_backtest.json"

MIS_COST = 0.0006          # 0.06% round-trip per leg (NSE MIS)
TRAIN_CUTOFF = "2025-10-01"
TOP_FRAC = 0.10
MIN_STOCKS = 30
MAX_ABS_RET = 0.25         # drop split/bad-print outliers in a single bucket

BUCKET_TIMES = [
    "09:15", "09:45", "10:15", "10:45", "11:15", "11:45",
    "12:15", "12:45", "13:15", "13:45", "14:15", "14:45", "15:15",
]


def wilson_ci(wins, n, z=1.96):
    if n <= 0:
        return 0.0, 0.0
    p = wins / n
    denom = 1.0 + z * z / n
    c = (p + z * z / (2.0 * n)) / denom
    h = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n) / denom
    return max(0.0, (c - h) * 100.0), min(100.0, (c + h) * 100.0)


def load_panels(syms):
    """Return bucket_idx -> DataFrame(index=date, columns=symbol, values=bucket return)."""
    recs = {b: defaultdict(dict) for b in range(13)}
    used = []
    for i, sym in enumerate(syms):
        if (i + 1) % 50 == 0:
            print(f"  loaded {i + 1}/{len(syms)}", flush=True)
        p = DATA_DIR / f"{sym}.json"
        if not p.exists():
            continue
        try:
            raw = json.loads(p.read_text(encoding="utf-8")).get("candles", [])
            if len(raw) < 10000:
                continue
            df = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"][: len(raw[0])])
            dt = pd.to_datetime(df["ts"])
            df["date"] = dt.dt.strftime("%Y-%m-%d")
            mins = dt.dt.hour * 60 + dt.dt.minute - (9 * 60 + 15)
            ok = (mins >= 0) & (mins < 375) & (df["open"] > 0) & (df["close"] > 0)
            df = df.loc[ok].copy()
            if df.empty:
                continue
            df["mins"] = mins[ok].to_numpy()
            df["bucket"] = df["mins"] // 30
            g = df.groupby(["date", "bucket"], sort=False)
            agg = g.agg(n=("close", "size"), o=("open", "first"), c=("close", "last"))
            used.append(sym)
            for (d, b), r in agg.iterrows():
                nb = 30 if b < 12 else 15
                if r["n"] < nb * 0.6:
                    continue
                ret = float(r["c"]) / float(r["o"]) - 1.0
                if not math.isfinite(ret) or abs(ret) > MAX_ABS_RET:
                    continue
                recs[int(b)][d][sym] = ret
        except Exception as exc:
            print(f"  skip {sym}: {exc}")
            continue
    panels = {}
    for b in range(13):
        if recs[b]:
            panels[b] = pd.DataFrame.from_dict(recs[b], orient="index").sort_index()
    return panels, used


def summarize(rows):
    """rows: list of (date, net, gross, nlong, nshort)."""
    n = len(rows)
    if n == 0:
        return {"n": 0}
    net = np.array([r[1] for r in rows], dtype=float)
    gross = np.array([r[2] for r in rows], dtype=float)
    wins = int((net > 0).sum())
    gp = float(net[net > 0].sum())
    gl = float(abs(net[net < 0].sum()))
    pf = gp / gl if gl > 0 else (99.0 if gp > 0 else 0.0)
    mean = float(net.mean())
    se = float(net.std(ddof=1) / math.sqrt(n)) if n > 1 else 0.0
    wl, wh = wilson_ci(wins, n)
    tr = [r for r in rows if r[0] < TRAIN_CUTOFF]
    oo = [r for r in rows if r[0] >= TRAIN_CUTOFF]

    def _pf(xs):
        if not xs:
            return 0.0
        a = np.array([r[1] for r in xs], dtype=float)
        gp2 = float(a[a > 0].sum())
        gl2 = float(abs(a[a < 0].sum()))
        return round(gp2 / gl2, 2) if gl2 > 0 else (99.0 if gp2 > 0 else 0.0)

    return {
        "n": n,
        "trades_per_day": round(n / max(1, len({r[0] for r in rows})), 2),
        "win_rate": round(wins / n * 100.0, 2),
        "wilson_95": [round(wl, 2), round(wh, 2)],
        "profit_factor": round(pf, 2),
        "gross_pf": round(float(gross[gross > 0].sum()) / max(1e-12, float(abs(gross[gross < 0].sum()))), 2),
        "mean_net_bps": round(mean * 10000.0, 2),
        "t_stat": round(mean / se, 2) if se > 0 else 0.0,
        "mean_gross_bps": round(float(gross.mean()) * 10000.0, 2),
        "net_pnl_per_1L_per_day": round(mean * 100000.0, 0),
        "total_net_pnl_per_1L": round(float(net.sum()) * 100000.0, 0),
        "train_pf": _pf(tr),
        "train_n": len(tr),
        "oos_pf": _pf(oo),
        "oos_n": len(oo),
    }


def run_signal(panels, lag_mode="lag1", buckets=range(13), decile=TOP_FRAC):
    """Cross-sectional decile long-short on the same bucket's prior return."""
    rows = []
    for b in buckets:
        if b not in panels:
            continue
        P = panels[b]
        if lag_mode == "lag1":
            S = P.shift(1)
        elif lag_mode == "avg5":
            S = P.shift(1).rolling(5, min_periods=3).mean()
        elif lag_mode == "avg20":
            S = P.shift(1).rolling(20, min_periods=10).mean()
        else:
            raise ValueError(lag_mode)
        Pv = P.to_numpy(dtype=float)
        Sv = S.to_numpy(dtype=float)
        dates = P.index.to_numpy()
        for di in range(len(dates)):
            s = Sv[di]
            r = Pv[di]
            m = np.isfinite(s) & np.isfinite(r)
            cnt = int(m.sum())
            if cnt < MIN_STOCKS:
                continue
            s_idx = np.where(m)[0]
            k = max(1, int(cnt * decile))
            order = s_idx[np.argsort(s[s_idx])]
            short_leg = r[order[:k]]
            long_leg = r[order[-k:]]
            lr = float(np.mean(long_leg))
            sr = float(np.mean(short_leg))
            gross = 0.5 * (lr - sr)
            net = gross - MIS_COST
            rows.append((str(dates[di]), net, gross, k, k))
    return rows


def ic_by_bucket(panels, lag_mode="lag1", buckets=range(13)):
    out = {}
    for b in buckets:
        if b not in panels:
            continue
        P = panels[b]
        S = P.shift(1) if lag_mode == "lag1" else P.shift(1).rolling(5, min_periods=3).mean()
        pairs = []
        for di in range(1, len(P)):
            s = S.iloc[di].to_numpy(dtype=float)
            r = P.iloc[di].to_numpy(dtype=float)
            m = np.isfinite(s) & np.isfinite(r)
            if int(m.sum()) < MIN_STOCKS:
                continue
            pairs.append((str(P.index[di])[:10], float(pd.Series(s[m]).rank().corr(pd.Series(r[m]).rank()))))
        if not pairs:
            out[b] = {"n": 0}
            continue
        ics = [ic for _, ic in pairs]
        a = np.array(ics)
        tr = [ic for d, ic in pairs if d < TRAIN_CUTOFF]
        oo = [ic for d, ic in pairs if d >= TRAIN_CUTOFF]
        se = float(a.std(ddof=1) / math.sqrt(len(a))) if len(a) > 1 else 0.0
        out[b] = {
            "n": len(a),
            "mean_ic": round(float(a.mean()), 4),
            "t_stat": round(float(a.mean()) / se, 2) if se > 0 else 0.0,
            "train_ic": round(float(np.mean(tr)), 4) if tr else None,
            "oos_ic": round(float(np.mean(oo)), 4) if oo else None,
        }
    return out


def main():
    t0 = time.time()
    fo = json.loads((ROOT / "data" / "fno_underlyings.json").read_text(encoding="utf-8"))
    fno = sorted({str(s).upper() for s in fo.get("symbols", [])})
    syms = [s for s in fno if (DATA_DIR / f"{s}.json").exists()]
    print(f"Half-hour periodicity test | F&O files: {len(syms)}")
    panels, used = load_panels(syms)
    all_dates = sorted({d for P in panels.values() for d in P.index})
    n_train = sum(1 for d in all_dates if d < TRAIN_CUTOFF)
    n_oos = len(all_dates) - n_train
    print(f"Stocks used: {len(used)} | Sessions: {len(all_dates)} (train {n_train}, OOS {n_oos}) | load {time.time()-t0:.0f}s\n")

    first_last = [0, 12]
    out = {
        "paper": "Heston, Korajczyk & Sadka (2010), Intraday Patterns in the Cross-Section of Stock Returns (SSRN 1509466)",
        "stocks": len(used),
        "sessions": len(all_dates),
        "train_sessions": n_train,
        "oos_sessions": n_oos,
        "train_cutoff": TRAIN_CUTOFF,
        "cost_round_trip_per_leg": MIS_COST,
        "top_decile_frac": TOP_FRAC,
        "signals": {},
        "ic": {},
        "by_bucket": {},
    }

    for mode in ("lag1", "avg5", "avg20"):
        all_rows = run_signal(panels, mode, range(13))
        # first + last buckets need bucket identity, so tag rows by bucket
        rows_tagged = []
        for b in range(13):
            if b in panels:
                for r in run_signal(panels, mode, [b]):
                    rows_tagged.append((b, r))
        fl = [r for b, r in rows_tagged if b in first_last]
        out["signals"][mode] = {
            "all_buckets": summarize(all_rows),
            "first_and_last_bucket": summarize(fl),
        }
        print(f"=== {mode} ===")
        print("  all 13 buckets :", json.dumps(out["signals"][mode]["all_buckets"]))
        print("  first+last only:", json.dumps(out["signals"][mode]["first_and_last_bucket"]))
        if mode == "lag1":
            for b in range(13):
                rb = [r for bb, r in rows_tagged if bb == b]
                s = summarize(rb)
                out["by_bucket"][BUCKET_TIMES[b]] = s
                print(f"    bucket {BUCKET_TIMES[b]}: n={s['n']:4d} WR={s['win_rate']:5.1f}% PF={s['profit_factor']:.2f} "
                      f"mean={s['mean_net_bps']:+.2f}bps t={s['t_stat']:+.1f} trainPF={s['train_pf']:.2f} oosPF={s['oos_pf']:.2f}")
        print()

    out["ic"]["lag1"] = {BUCKET_TIMES[b]: v for b, v in ic_by_bucket(panels, "lag1").items()}
    out["ic"]["avg5"] = {BUCKET_TIMES[b]: v for b, v in ic_by_bucket(panels, "avg5").items()}
    print("=== IC (Spearman, lag1) ===")
    for t, v in out["ic"]["lag1"].items():
        print(f"  {t}: meanIC={v.get('mean_ic')} t={v.get('t_stat')} train={v.get('train_ic')} oos={v.get('oos_ic')}")
    ic_all = [v["mean_ic"] for v in out["ic"]["lag1"].values() if v.get("n")]
    if ic_all:
        print(f"  average IC across buckets: {np.mean(ic_all):.4f}")

    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")
    print(f"\nSaved {OUT_PATH} | total {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
