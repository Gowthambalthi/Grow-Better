"""Ingestion script for Angel One news data.

Fetches real‑time news feed for a symbol via the Angel One API, filters
relevant fields, and appends JSONL records to `data/news/flash_history.jsonl`.

Stub version – real implementation will handle authentication, websocket
subscription and deduplication.
"""

import json, os, requests

def fetch_news(symbol: str) -> list:
    """Placeholder for API call – returns list of news dicts."""
    # Real implementation would call:
    #   GET /v1/news?instrument={symbol}
    return []

def append_news(symbol: str, news_items: list) -> None:
    out_path = os.path.join("data", "news", "flash_history.jsonl")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "a", encoding="utf-8") as f:
        for item in news_items:
            json.dump(item, f)
            f.write("\n")

if __name__ == "__main__":
    symbols = ["RELIANCE", "TCS"]
    for sym in symbols:
        news = fetch_news(sym)
        append_news(sym, news)
