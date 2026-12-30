"""Zero-Bias Backtest of Strict Connors RSI-2 Variants on Full NSE Universe.

Tests strict Connors RSI-2 mean-reversion filters (Close > SMA200, next-day OPEN entry,
exit Close > SMA5 or 10d time stop, 0.28% Zerodha/NSE delivery round-trip friction):
- `le2`       : RSI(2) <= 2
- `le3`       : RSI(2) <= 3
- `le5`       : RSI(2) <= 5 (baseline winner)
- `le5_3dn`   : RSI(2) <= 5 + 3 consecutive down closes
- `le5_sma50` : RSI(2) <= 5 + Close > SMA50 (extra trend strength)
- `le10`      : RSI(2) <= 10 (wider baseline)

Split: Train < 2025-10-01 (329d) vs OOS >= 2025-10-01 (250d).
"""
import json
import math
import os
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import orjson

ROOT = Path(__file__).resolve().parent.parent
DIR_1M = ROOT / "data" / "ohlcv_1m_full"
UNI_PATH = ROOT / "data" / "universe_filtered.json"
OUT_PATH = ROOT / "data" / "backtest_connors_rsi2_strict.json"
SPLIT = "2025-10-01"
COST = 0.0028
KEYS = ("le2", "le3", "le5", "le5_3dn", "le5_sma50", "le10")


def wilson_ci(wins: int, n: int, z: float = 1.96):
    if n == 0:
        return [0.0, 0.0]
    p = wins / n
    d = 1.0 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt((p * (1 - p) + z * z / (4 * n)) / n) / d
    return [round(max(0.0, c - h) * 100.0, 1), round(min(1.0, c + h) * 100.0, 1)]


def rsi2_series(closes):
    n = len(closes)
    out = [50.0] * n
    ag = al = 0.0
    for i in range(1, n):
        d = closes[i] - closes[i - 1]
        g = d if d > 0 else 0.0
        l = -d if d < 0 else 0.0
        if i <= 2:
            ag += g / 2.0
            al += l / 2.0
            if i == 2:
                out[i] = 100.0 if al == 0 else 100.0 - 100.0 / (1.0 + ag / al)
        else:
            ag = (ag + g) / 2.0
            al = (al + l) / 2.0
            out[i] = 100.0 if al == 0 else 100.0 - 100.0 / (1.0 + ag / al)
    return out


def worker(chunk):
    res = {k: [] for k in KEYS}
    for sym in chunk:
        fp = DIR_1M / f"{sym}.json"
        if not fp.exists():
            continue
        try:
            raw = orjson.loads(fp.read_bytes())
            candles = raw.get("candles") or raw
        except Exception:
            continue
        if len(candles) < 1000:
            continue
        day = {}
        for c in candles:
            ts = str(c[0])
            if len(ts) < 16:
                continue
            d, tm = ts[:10], ts[11:16]
            if not ("09:15" <= tm <= "15:29"):
                continue
            o, cl = float(c[1]), float(c[4])
            if d not in day:
                day[d] = [o, cl, 1]
            else:
                day[d][1] = cl
                day[d][2] += 1
        ds = sorted(d for d, v in day.items() if v[2] >= 20)
        if len(ds) < 220:
            continue
        opens = [day[d][0] for d in ds]
        closes = [day[d][1] for d in ds]
        r2 = rsi2_series(closes)
        last = {k: -1 for k in KEYS}
        for i in range(205, len(ds) - 1):
            c = closes[i]
            sma200 = sum(closes[i - 199:i + 1]) / 200.0
            if c <= sma200:
                continue
            sma50 = sum(closes[i - 49:i + 1]) / 50.0
            dn3 = (closes[i] < closes[i - 1] < closes[i - 2] < closes[i - 3])
            checks = {
                "le2": r2[i] <= 2.0,
                "le3": r2[i] <= 3.0,
                "le5": r2[i] <= 5.0,
                "le5_3dn": r2[i] <= 5.0 and dn3,
                "le5_sma50": r2[i] <= 5.0 and c > sma50,
                "le10": r2[i] <= 10.0,
            }
            for k, ok in checks.items():
                if not ok or i <= last[k]:
                    continue
                ep = opens[i + 1]
                if ep <= 0:
                    continue
                ex_i = min(i + 10, len(ds) - 1)
                for j in range(i + 1, min(i + 11, len(ds))):
                    if closes[j] > sum(closes[j - 4:j + 1]) / 5.0:
                        ex_i = j
                        break
                ret = (closes[ex_i] - ep) / ep - COST
                res[k].append((ds[i], ds[i] >= SPLIT, ret))
                last[k] = ex_i
    return res


def stats(rows):
    n = len(rows)
    if not n:
        return {"n": 0, "wr": 0.0, "wr_ci": [0, 0], "pf": 0.0, "avg_pct": 0.0}
    w = sum(1 for _, _, r in rows if r > 0)
    gp = sum(r for _, _, r in rows if r > 0)
    gl = abs(sum(r for _, _, r in rows if r <= 0))
    return {
        "n": n,
        "wr": round(w / n * 100.0, 1),
        "wr_ci": wilson_ci(w, n),
        "pf": round(gp / gl, 2) if gl > 0 else 99.0,
        "avg_pct": round(sum(r for _, _, r in rows) / n * 100.0, 3),
    }


def main():
    uni = orjson.loads(UNI_PATH.read_bytes())
    syms = [u["symbol"] if isinstance(u, dict) else str(u) for u in (uni.get("stocks") or uni if isinstance(uni, dict) else uni)]
    items = [s for s in syms if (DIR_1M / f"{s}.json").exists()]
    nw = max(2, min(8, os.cpu_count() or 4))
    chunks = [items[i::nw] for i in range(nw)]
    merged = {k: [] for k in KEYS}
    with ProcessPoolExecutor(max_workers=nw) as ex:
        for part in ex.map(worker, chunks):
            for k, v in part.items():
                merged[k].extend(v)
    out = {}
    for k in KEYS:
        rows = merged[k]
        a = stats(rows)
        t = stats([x for x in rows if not x[1]])
        o = stats([x for x in rows if x[1]])
        out[k] = {"all": a, "train": t, "oos": o}
        print(f"{k:12s} | N={a['n']:4d} | WR={a['wr']:5.1f}% {a['wr_ci']} | PF={a['pf']:4.2f} (TR {t['pf']:4.2f} / OOS {o['pf']:4.2f}) | Avg={a['avg_pct']:+.3f}%")
    OUT_PATH.write_text(json.dumps(out, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
