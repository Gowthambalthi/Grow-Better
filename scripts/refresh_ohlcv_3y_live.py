"""
scripts/refresh_ohlcv_3y_live.py
--------------------------------
Fast batch refresh of data/ohlcv_3y/{SYM}.json for all liquid NSE stocks in
data/universe_filtered.json using yfinance (zero Angel One candle rate-limit impact).
"""
import json
import sys
from pathlib import Path
import pandas as pd
import yfinance as yf

sys.stdout.reconfigure(encoding="utf-8")
ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "ohlcv_3y"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def main():
    u_raw = json.loads((ROOT / "data" / "universe_filtered.json").read_text(encoding="utf-8"))
    u_list = u_raw.get("stocks", []) if isinstance(u_raw, dict) else u_raw
    syms = sorted({(x["symbol"].upper() if isinstance(x, dict) else str(x).upper()) for x in u_list})
    print(f"Refreshing {len(syms)} NSE symbols from 2026-09-01 -> today...")

    updated = 0
    latest_dt = ""
    chunk_size = 100
    for start_i in range(0, len(syms), chunk_size):
        chunk = syms[start_i:start_i + chunk_size]
        tickers = [f"{s}.NS" for s in chunk]
        try:
            df = yf.download(tickers, start="2026-09-01", interval="1d", group_by="ticker",
                             threads=True, progress=False, auto_adjust=False)
        except Exception as exc:
            print(f"  chunk {start_i}: download error: {exc}")
            continue
        if df is None or df.empty:
            continue

        for sym in chunk:
            tk = f"{sym}.NS"
            try:
                sub = df[tk] if isinstance(df.columns, pd.MultiIndex) and tk in df.columns.get_level_values(0) else None
                if sub is None or sub.empty:
                    continue
                sub = sub.dropna(subset=["Close"])
                if sub.empty:
                    continue
                new_rows = {}
                for ts, r in sub.iterrows():
                    ds = str(ts)[:10]
                    o, h, l, c = float(r["Open"]), float(r["High"]), float(r["Low"]), float(r["Close"])
                    v = int(float(r["Volume"]) if pd.notna(r["Volume"]) else 0)
                    if c > 0:
                        new_rows[ds] = [ds, round(o, 2), round(h, 2), round(l, 2), round(c, 2), v]
                        if ds > latest_dt:
                            latest_dt = ds
                if not new_rows:
                    continue
                fp = OUT_DIR / f"{sym}.json"
                merged = {}
                meta = {"symbol": sym, "interval": "1d"}
                if fp.exists():
                    try:
                        raw = json.loads(fp.read_text(encoding="utf-8"))
                        if isinstance(raw, dict):
                            meta.update({k: v for k, v in raw.items() if k != "candles"})
                            cands = raw.get("candles", [])
                        else:
                            cands = raw
                        for row in cands:
                            if isinstance(row, (list, tuple)) and len(row) >= 6:
                                merged[str(row[0])[:10]] = list(row[:6])
                    except Exception:
                        pass
                merged.update(new_rows)
                meta["candles"] = [merged[k] for k in sorted(merged.keys())]
                fp.write_text(json.dumps(meta), encoding="utf-8")
                updated += 1
            except Exception:
                continue
        print(f"  done {min(start_i + chunk_size, len(syms))}/{len(syms)} (updated={updated}, latest={latest_dt})")

    print(f"FINISHED: updated={updated}/{len(syms)} | latest_date={latest_dt}")


if __name__ == "__main__":
    main()
