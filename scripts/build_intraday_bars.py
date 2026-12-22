"""Turn the 1-minute corpus into the 5-minute bars the intraday engine reads.

`data/ohlcv_1m_full/<SYM>.json` holds real NSE 1-minute candles (one array per bar:
["YYYY-MM-DD HH:MM", open, high, low, close, volume]). The Market Lab intraday engine
(`lab.engine`) reads pickles from `vendor/market-lab/data/bars/<tf>/<SYM>.pkl` with an
IST DatetimeIndex and open/high/low/close/volume columns. This script is the bridge:
same bars, aggregated - no fetching, no synthesis.

    python scripts/build_intraday_bars.py [--tf=5] [--symbols=N]

Only symbols that already have DAILY bars are converted, because the engine builds its
context from daily + intraday together and a symbol with no daily history cannot be run.
"""
import json
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "ohlcv_1m_full"
DAILY = ROOT / "vendor" / "market-lab" / "data" / "bars" / "1d"

argv = sys.argv[1:]
arg = lambda name, dflt: next((a.split("=", 1)[1] for a in argv if a.startswith("--" + name + "=")), dflt)
TF = int(arg("tf", "5"))
LIMIT = int(arg("symbols", "0"))
OUT = ROOT / "vendor" / "market-lab" / "data" / "bars" / f"{TF}m"


def convert(sym):
    with open(SRC / f"{sym}.json", "r", encoding="utf-8") as fh:
        j = json.load(fh)
    rows = j.get("candles") or []
    if len(rows) < 500:
        return 0
    df = pd.DataFrame(rows, columns=["ts", "open", "high", "low", "close", "volume"])
    df["ts"] = pd.to_datetime(df["ts"], format="%Y-%m-%d %H:%M")
    df = df.set_index(pd.DatetimeIndex(df.pop("ts")).tz_localize("Asia/Kolkata"))
    df = df.astype(float)
    # Session bars only (09:15..15:29); the corpus already carries that, but a stray
    # pre-open print would otherwise become a bar of its own session.
    t = df.index.hour * 60 + df.index.minute
    df = df[(t >= 555) & (t < 930)]
    agg = {"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum"}
    out = df.resample(f"{TF}min", label="left", closed="left").agg(agg).dropna()
    out = out[(out.index.hour * 60 + out.index.minute) >= 555]
    out = out[(out.index.hour * 60 + out.index.minute) < 930]
    # Index candles carry no volume, so a blanket `volume > 0` deletes every NIFTY bar and the
    # engine then has no index context at all. Drop empty bars only where volume exists.
    if (out.volume > 0).any():
        out = out[out.volume > 0]
    if len(out) < 300:
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    out.to_pickle(OUT / f"{sym}.pkl")
    return len(out)


def main():
    daily = {p.stem for p in DAILY.glob("*.pkl")}
    srcs = sorted(p.stem for p in SRC.glob("*.json"))
    syms = [s for s in srcs if s in daily]
    if LIMIT:
        syms = syms[:LIMIT]
    print(f"{len(syms)} symbols with both daily bars and a 1-minute corpus "
          f"({len(srcs)} in the corpus, {len(daily)} with daily)", flush=True)
    if "NIFTY" in srcs and "NIFTY" not in syms:
        syms = ["NIFTY"] + syms          # the engine's index context
    t0, done, bars = time.time(), 0, 0
    for i, s in enumerate(syms, 1):
        try:
            n = convert(s)
        except Exception as e:
            print(f"skip {s}: {str(e)[:90]}", flush=True)
            continue
        if n:
            done += 1
            bars += n
        if i % 50 == 0:
            print(f"  {i}/{len(syms)} symbols, {done} written, {bars:,} bars, "
                  f"{round(time.time() - t0)}s", flush=True)
    print(f"done: {done} symbols, {bars:,} {TF}-minute bars, {round(time.time() - t0)}s", flush=True)


if __name__ == "__main__":
    main()
