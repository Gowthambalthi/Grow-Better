"""
Fetches exact SSRN (prefix 10.2139) papers on identifying FAKE market moves
using Crossref title-matching (relevance-sorted).
"""

import json
import os
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_PATH = os.path.join(BASE_DIR, "data", "ssrn_fake_moves_papers.json")

TITLE_QUERIES = [
    "spoofing",
    "quote stuffing",
    "wash trading",
    "pump and dump",
    "stop loss hunting",
    "predatory trading",
    "trade-based manipulation",
    "stock price manipulation",
    "fake news stock",
    "VPIN flow toxicity",
    "order book manipulation",
    "intraday reversal",
]


def fetch_json(url: str):
    req = urllib.request.Request(url, headers={"User-Agent": "OpenAlgoResearch/1.0 (mailto:research@openalgo.local)"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def main():
    seen = {}
    for q in TITLE_QUERIES:
        cr_url = f"https://api.crossref.org/works?filter=prefix:10.2139&query.title={urllib.parse.quote(q)}&rows=5"
        try:
            data = fetch_json(cr_url)
            for it in (data.get("message") or {}).get("items") or []:
                doi = (it.get("DOI") or "").strip()
                title = " ".join(it.get("title") or []).strip()
                if not doi or not title:
                    continue
                key = doi.lower()
                if key in seen:
                    continue
                year = None
                for k in ("published-print", "published-online", "created"):
                    parts = ((it.get(k) or {}).get("date-parts") or [[]])[0]
                    if parts:
                        year = parts[0]
                        break
                authors = [f"{a.get('given', '')} {a.get('family', '')}".strip() for a in (it.get("author") or [])[:3]]
                seen[key] = {
                    "topic": q,
                    "doi": doi,
                    "url": f"https://doi.org/{doi}",
                    "title": title,
                    "year": year,
                    "citations": it.get("is-referenced-by-count", 0),
                    "authors": authors,
                }
        except Exception as e:
            print(f"Crossref error for '{q}': {e}")

    papers = list(seen.values())
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"count": len(papers), "papers": papers}, f, indent=2)
    print(f"Saved {len(papers)} exact SSRN papers to {OUT_PATH}")
    for i, p in enumerate(papers, 1):
        print(f"{i:2d}. [{p['topic']}] ({p['year']}, cites={p['citations']}) {p['title']} | {p['doi']}")


if __name__ == "__main__":
    main()
