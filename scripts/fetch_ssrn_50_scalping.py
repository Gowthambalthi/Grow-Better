"""
Fetches 50+ real SSRN / quantitative intraday scalping & market microstructure papers
from OpenAlex & Crossref APIs, saves them to data/ssrn_50_scalping_papers.json.
"""

import json
import os
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_PATH = os.path.join(BASE_DIR, "data", "ssrn_50_scalping_papers.json")

QUERIES = [
    "intraday momentum trading",
    "order flow imbalance stock return",
    "VPIN flow toxicity high frequency trading",
    "opening range breakout intraday trading",
    "limit order book imbalance price prediction",
    "intraday liquidity provision market microstructure",
    "bid ask spread bounce short term reversal",
    "volume weighted average price VWAP execution",
    "intraday volatility jump liquidity shock",
    "high frequency trading Indian stock market NSE",
]

FIN_KW = (
    "intraday", "order flow", "limit order", "microstructure", "high-frequency", "high frequency",
    "vpin", "vwap", "liquidity", "breakout", "momentum", "volatility", "scalp", "bid-ask",
    "bid ask", "arbitrage", "execution", "trading", "stock", "equity", "market", "return", "price",
)


def is_trading_paper(p):
    txt = (p.get("title", "") + " " + p.get("abstract", "")).lower()
    if any(bad in txt for bad in ("covid", "coronavirus", "populism", "brexit", "trump", "gdpr", "metaverse", "education", "ethics of algorithms", "geodist", "xtabond2")):
        return False
    return any(k in txt for k in FIN_KW)


def reconstruct_abstract(inv_idx):
    if not isinstance(inv_idx, dict):
        return ""
    words = {}
    for w, pos_list in inv_idx.items():
        for p in pos_list:
            words[p] = w
    return " ".join(words[k] for k in sorted(words.keys()))[:500]


def fetch_openalex(q, per_page=10):
    url = (
        "https://api.openalex.org/works?search="
        + urllib.parse.quote(q)
        + f"&per-page={per_page}&sort=cited_by_count:desc"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "OpenAlgo-Research/1.0 (mailto:research@openalgo.local)"})
    with urllib.request.urlopen(req, timeout=12) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    out = []
    for w in data.get("results") or []:
        title = (w.get("title") or "").strip()
        if not title:
            continue
        doi = w.get("doi") or ""
        loc = w.get("primary_location") or {}
        landing = loc.get("landing_page_url") or doi or w.get("id") or ""
        src_name = ((loc.get("source") or {}).get("display_name") or "").strip()
        authors = [((a.get("author") or {}).get("display_name") or "") for a in (w.get("authorships") or [])[:3]]
        out.append({
            "title": title,
            "year": w.get("publication_year"),
            "citations": w.get("cited_by_count", 0),
            "authors": [a for a in authors if a],
            "source": src_name or "SSRN / OpenAlex",
            "url": landing,
            "doi": doi,
            "query": q,
            "abstract": reconstruct_abstract(w.get("abstract_inverted_index")),
        })
    return out


def fetch_crossref_ssrn(q, rows=12):
    url = (
        "https://api.crossref.org/works?query="
        + urllib.parse.quote(q)
        + f"&filter=prefix:10.2139&rows={rows}&sort=is-referenced-by-count&order=desc"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "OpenAlgo-Research/1.0 (mailto:research@openalgo.local)"})
    with urllib.request.urlopen(req, timeout=12) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    out = []
    for it in (data.get("message") or {}).get("items") or []:
        titles = it.get("title") or []
        title = str(titles[0]).strip() if titles else ""
        if not title:
            continue
        doi = it.get("DOI") or ""
        url_str = f"https://dx.doi.org/{doi}" if doi else (it.get("URL") or "")
        yr = None
        for k in ("published-online", "published-print", "created"):
            parts = ((it.get(k) or {}).get("date-parts") or [[]])[0]
            if parts:
                yr = parts[0]
                break
        authors = [f"{a.get('given','')} {a.get('family','')}".strip() for a in (it.get("author") or [])[:3]]
        out.append({
            "title": title,
            "year": yr,
            "citations": it.get("is-referenced-by-count", 0),
            "authors": [a for a in authors if a],
            "source": "SSRN (10.2139)",
            "url": url_str,
            "doi": f"https://doi.org/{doi}" if doi else "",
            "query": q,
            "abstract": (it.get("abstract") or "")[:400],
        })
    return out


def main():
    seen = set()
    papers = []
    for q in QUERIES:
        try:
            for p in fetch_crossref_ssrn(q, rows=8):
                k = p["title"].lower()[:70]
                if k not in seen:
                    seen.add(k)
                    papers.append(p)
        except Exception as e:
            print(f"Crossref warn ({q}): {e}")
        try:
            for p in fetch_openalex(q, per_page=6):
                k = p["title"].lower()[:70]
                if k not in seen:
                    seen.add(k)
                    papers.append(p)
        except Exception as e:
            print(f"OpenAlex warn ({q}): {e}")

    papers = [p for p in papers if is_trading_paper(p)]
    papers.sort(key=lambda x: int(x.get("citations") or 0), reverse=True)
    papers = papers[:50]
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    with open(OUT_PATH, "w", encoding="utf-8") as f:
        json.dump({"count": len(papers), "papers": papers}, f, indent=2)
    print(f"SAVED {len(papers)} papers to {OUT_PATH}")
    for i, p in enumerate(papers[:55], 1):
        print(f"{i:2d}. [{p.get('year') or '-'} | cit={p.get('citations',0):4d} | {p['source']}] {p['title']} | {p['url']}")


if __name__ == "__main__":
    main()
