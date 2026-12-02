"""
scripts/fetch_strangle_bt_data.py
---------------------------------
One-off cache fetcher for scripts/strangle_engine_backtest.py.

Yahoo intermittently stalls a yfinance call with no timeout, which makes the backtest
appear to hang. This script pulls each series once, with retries, and writes it to
data/strangle_bt_cache/ so the backtest can run offline and reproducibly.

    python scripts/fetch_strangle_bt_data.py
"""

import json
import os
import sys
import time

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

CACHE_DIR = "data/strangle_bt_cache"


def fetch(symbol: str, tag: str, **kwargs) -> int:
    import yfinance as yf

    path = os.path.join(CACHE_DIR, f"{tag}.json")
    for attempt in range(1, 4):
        try:
            print(f"  {tag}: downloading (attempt {attempt})...", flush=True)
            df = yf.download(symbol, progress=False, auto_adjust=False, threads=False, **kwargs)
            if df is None or len(df) == 0:
                raise RuntimeError("empty dataframe")
            if getattr(df.columns, "nlevels", 1) > 1:
                df.columns = [c[0] for c in df.columns]
            rows = []
            for dt, row in df.iterrows():
                try:
                    rows.append({
                        "ts": str(dt),
                        "o": float(row["Open"]), "h": float(row["High"]),
                        "l": float(row["Low"]), "c": float(row["Close"]),
                    })
                except Exception:
                    continue
            if not rows:
                raise RuntimeError("no usable rows")
            with open(path, "w", encoding="utf-8") as f:
                json.dump({"symbol": symbol, "tag": tag, "rows": rows}, f)
            print(f"  {tag}: {len(rows)} bars -> {path}", flush=True)
            return len(rows)
        except Exception as exc:
            print(f"  {tag}: attempt {attempt} failed: {exc}", flush=True)
            time.sleep(3)
    return 0


def main() -> int:
    os.makedirs(CACHE_DIR, exist_ok=True)
    ok = 0
    for sym, tag in (("^NSEI", "NSEI_1d"), ("^NSEBANK", "NSEBANK_1d")):
        ok += 1 if fetch(sym, tag, start="2015-01-01", interval="1d") else 0
    for sym, tag in (("^NSEI", "NSEI_5m"), ("^NSEBANK", "NSEBANK_5m")):
        ok += 1 if fetch(sym, tag, period="60d", interval="5m") else 0
    print(f"cached {ok}/4 series")
    return 0 if ok == 4 else 1


if __name__ == "__main__":
    raise SystemExit(main())
