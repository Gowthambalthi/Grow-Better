"""
Fetch ~83 trading sessions (2026-08-01 to 2026-12-02) of 1-minute OHLCV candles
from Angel One for eligible liquid NSE stocks + NIFTY 50 daily regime bars.
Caches per symbol in data/ohlcv_1m_90d/<SYMBOL>.json (resumable).
"""
import json
import os
import sys
import time

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from backend_py.engine.angel_engine import angel_engine

UNIVERSE_PATH = os.path.join(BASE_DIR, "data", "universe_filtered.json")
OUT_DIR = os.path.join(BASE_DIR, "data", "ohlcv_1m_90d")
os.makedirs(OUT_DIR, exist_ok=True)

CHUNKS = [
    ("2026-08-01 09:15", "2026-09-05 15:30"),
    ("2026-09-06 09:15", "2026-10-15 15:30"),
    ("2026-10-16 09:15", "2026-12-02 15:30"),
]


def fetch_nifty_daily():
    out_p = os.path.join(OUT_DIR, "_NIFTY_DAILY.json")
    if os.path.exists(out_p):
        return
    # Fetch NIFTY 50 daily bars via Yahoo/Angel for regime classification
    import urllib.request
    url = "https://query1.finance.yahoo.com/v8/finance/chart/%5ENSEI?range=1y&interval=1d"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    raw = json.loads(urllib.request.urlopen(req, timeout=15).read().decode())
    res = raw["chart"]["result"][0]
    ts = res["timestamp"]
    q = res["indicators"]["quote"][0]
    import datetime
    ist = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
    bars = []
    for i, t in enumerate(ts):
        c = q["close"][i]
        if c is None:
            continue
        d = datetime.datetime.fromtimestamp(t, ist).strftime("%Y-%m-%d")
        bars.append({
            "date": d,
            "open": float(q["open"][i] or c),
            "high": float(q["high"][i] or c),
            "low": float(q["low"][i] or c),
            "close": float(c),
        })
    with open(out_p, "w", encoding="utf-8") as f:
        json.dump(bars, f, indent=2)
    print(f"Saved NIFTY daily regime bars: {len(bars)}")


def main():
    if not angel_engine or not angel_engine.is_connected():
        raise RuntimeError("Angel One engine not connected")

    fetch_nifty_daily()

    u = json.load(open(UNIVERSE_PATH, encoding="utf-8"))
    stocks = u.get("stocks") or []
    # Broad pre-filter: keep stocks near the liquidity/price threshold so dynamic rolling filters
    # in the backtest itself decide day-by-day eligibility without lookahead.
    candidates = [
        s["symbol"].upper()
        for s in stocks
        if float(s.get("close") or 0) >= 80
        and float(s.get("avgVol20") or 0) >= 500000
        and float(s.get("avgTurnoverCr") or 0) >= 3.0
    ]
    print(f"Candidate symbols to fetch (90d 1m): {len(candidates)}")

    fetched = 0
    skipped = 0
    failed = 0
    for idx, sym in enumerate(candidates, 1):
        out_p = os.path.join(OUT_DIR, f"{sym}.json")
        if os.path.exists(out_p):
            skipped += 1
            continue
        all_bars = []
        seen_dt = set()
        for f_dt, t_dt in CHUNKS:
            try:
                chunk = angel_engine.get_historical_candles(sym, f_dt, t_dt, "ONE_MINUTE") or []
                for b in chunk:
                    dt_s = str(b.get("date") or "")[:16].replace("T", " ")
                    if dt_s and dt_s not in seen_dt:
                        seen_dt.add(dt_s)
                        all_bars.append([
                            dt_s,
                            float(b["open"]),
                            float(b["high"]),
                            float(b["low"]),
                            float(b["close"]),
                            int(b.get("volume") or 0),
                        ])
            except Exception:
                pass
            time.sleep(0.28)
        all_bars.sort(key=lambda x: x[0])
        if len(all_bars) >= 5000:
            with open(out_p, "w", encoding="utf-8") as f:
                json.dump({"symbol": sym, "candles": all_bars}, f)
            fetched += 1
        else:
            failed += 1
        if idx % 25 == 0:
            print(f"[{idx}/{len(candidates)}] fetched={fetched} skipped={skipped} failed={failed}", flush=True)

    print(f"DONE: fetched={fetched} skipped={skipped} failed={failed}")


if __name__ == "__main__":
    main()
