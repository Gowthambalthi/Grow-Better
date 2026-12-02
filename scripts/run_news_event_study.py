import json
import os
import pandas as pd
from math import sqrt
from datetime import datetime

def wilson(k, n, z=1.96):
    if n == 0:
        return (0.0, 0.0, 0.0)
    p = k / n
    d = 1 + z*z/n
    c = (p + z*z/(2*n)) / d
    h = z * sqrt(p*(1-p)/n + z*z/(4*n*n)) / d
    return c - h, c, c + h

def news_edge(events, baseline_up_rate, min_n=30):
    """events: DataFrame with columns ['category', 'ret_fwd']"""
    rows = []
    for cat, g in events.groupby("category"):
        n = len(g)
        if n < min_n:
            rows.append((cat, n, None, None, None, None, None))
            continue
        k = int((g["ret_fwd"] > 0).sum())
        k_neg = int((g["ret_fwd"] < 0).sum())
        lo, p, hi = wilson(k, n)
        lift = p - baseline_up_rate
        rows.append((cat, n, k, round(p * 100, 1), round(lift * 100, 1), round(lo * 100, 1), round(hi * 100, 1)))
    return pd.DataFrame(rows, columns=["category", "n", "k_up", "p_up_pct", "lift_vs_base_pct", "ci_95_lo", "ci_95_hi"])

# 1. Load JSON study rows
with open("data/news/intraday_study_rows.json", "r", encoding="utf-8") as f:
    raw_data = json.load(f)

# 2. Convert to DataFrame
records = []
for r in raw_data:
    entry = r.get("entry")
    f30 = r.get("f30")
    if entry is None or f30 is None:
        continue
    price_30m = round(entry * (1 + f30 / 100), 2)
    dt_str = datetime.fromtimestamp(r["ts"] / 1000).strftime("%Y-%m-%d %H:%M:%S")
    records.append({
        "symbol": r.get("symbol"),
        "category": r.get("materiality", "OTHER"),
        "kind": r.get("kind", ""),
        "announcement_time": dt_str,
        "price_pre": r.get("pre"),
        "price_announcement": entry,
        "price_30m_later": price_30m,
        "jump_pct": round(r.get("jumpPct", 0), 2),
        "ret_fwd_30m_pct": round(f30, 2),
        "ret_fwd_5m_pct": round(r.get("f5", 0), 2),
        "ret_fwd_15m_pct": round(r.get("f15", 0), 2),
        "ret_fwd_60m_pct": round(r.get("f60", 0), 2),
        "ret_fwd": f30
    })

df = pd.DataFrame(records)

# 3. Export CSV for the user
csv_path = "data/news/news_filings_event_study.csv"
export_cols = [
    "symbol", "category", "kind", "announcement_time",
    "price_pre", "price_announcement", "price_30m_later",
    "jump_pct", "ret_fwd_30m_pct", "ret_fwd_5m_pct", "ret_fwd_15m_pct", "ret_fwd_60m_pct"
]
df[export_cols].to_csv(csv_path, index=False)
print(f"Exported {len(df)} rows to {csv_path}")

# 4. Load baseline control from data/news/intraday_study.json
baseline_up_rate = 0.453
if os.path.exists("data/news/intraday_study.json"):
    with open("data/news/intraday_study.json", "r", encoding="utf-8") as f:
        meta = json.load(f)
        if "control" in meta and "f30" in meta["control"]:
            baseline_up_rate = meta["control"]["f30"]["win"] / 100.0
            print(f"Loaded control baseline: n={meta['control']['n']}, baseline_up_rate={baseline_up_rate:.3f}")

# 5. Run unconditional event study
res = news_edge(df, baseline_up_rate, min_n=30)
res = res.sort_values(by="n", ascending=False)
print("\n--- UNCONDITIONAL 30M EVENT STUDY (ALL FILINGS) ---")
print(res.to_string(index=False))

# 6. Condition on pre-move gap (Step 4: Control for the gap)
print("\n--- CONDITIONED ON PRE-MOVE JUMP (BUY THE RUMOR VS UNPRICED) ---")
# Split: Pre-run up >= +1.0% vs Flat/Negative <= +0.2%
df_runup = df[df["jump_pct"] >= 1.0].copy()
res_runup = news_edge(df_runup, baseline_up_rate, min_n=15)
print("\n[PRE-RUNUP >= +1.0% (Risk of Priced-In / Fade)]")
print(res_runup.to_string(index=False))

df_flat = df[df["jump_pct"].abs() <= 0.3].copy()
res_flat = news_edge(df_flat, baseline_up_rate, min_n=15)
print("\n[FLAT BASE / UNPRICED (|jump| <= 0.3%)]")
print(res_flat.to_string(index=False))
