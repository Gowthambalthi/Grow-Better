"""Ingestion script for Angel One OHLCV data.

Fetches 3‑, 5‑ and 15‑minute candles via the Angel One REST/WebSocket API,
parses the JSON payload, and writes per‑symbol files under `data/ohlcv/`.

This stub illustrates the required interface; the production implementation
will handle authentication, rate‑limiting and incremental updates.
"""

import json, os, requests

def fetch_ohlcv(symbol: str, interval: str = "5m") -> list:
    """Placeholder for API call – returns list of candle dicts."""
    # Real implementation would call:
    #   GET /v1/quotes/instruments/{symbol}/candles?interval={interval}
    return []

def write_candles(symbol: str, candles: list) -> None:
    out_dir = os.path.join("data", "ohlcv", symbol)
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"candles_{interval}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(candles, f)

if __name__ == "__main__":
    # Example usage (replace with real symbol list)
    symbols = ["RELIANCE", "TCS"]
    for sym in symbols:
        for iv in ["3m", "5m", "15m"]:
            candles = fetch_ohlcv(sym, iv)
            write_candles(sym, candles)
