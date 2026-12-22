#!/usr/bin/env python3
"""Collect SSRN papers and related research on fast news / news speed.

Sources:
  1. Crossref, filter prefix:10.2139 (SSRN DOI prefix), title/bibliographic queries.
  2. OpenAlex, searches for news speed / latency / information diffusion papers,
     with abstracts reconstructed from the inverted index.

Output: data/news/ssrn_fast_news_papers.json
Run: python scripts/fetch_ssrn_fast_news.py
"""
import json
import os
import time
import urllib.parse
import urllib.request

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, "data", "news", "ssrn_fast_news_papers.json")
UA = "OpenAlgoResearch/1.0 (mailto:research@openalgo.local)"

SSRN_QUERIES = [
    "speed of stock price adjustment to news",
    "news latency stock market",
    "how fast do stock prices react to news",
    "information diffusion stock market speed",
    "machine readable news high frequency trading",
    "news analytics algorithmic trading",
    "high frequency trading news announcements",
    "corporate announcements market reaction speed",
    "earnings announcement price discovery speed",
    "press release speed stock market",
    "media coverage stock returns speed",
    "newswire stock market reaction",
    "news sentiment intraday returns",
    "India stock market news reaction",
    "India corporate announcements price reaction",
    "algorithmic trading news latency",
    "event driven trading news",
    "information acquisition news speed",
    "slow diffusion news prices drift",
    "fast news trading profit",
    "disclosure speed market reaction",
    "real time news market efficiency",
    "news arrival stock price jumps",
    "social media news speed stock",
    "new information incorporation stock prices",
    "buy the rumor sell the news when is news priced in",
    "processing time speed of the market response to earnings announcements",
    "how fast does the Indian stock market price news",
    "what moves stock prices around information releases",
    "need for speed exchange latency and liquidity",
    "so many jumps so little news",
    "news diffusion in social networks and stock market reactions",
    "first to read the news news analytics and high frequency trading",
    "market reaction to news and investor attention in real time",
    "time variation in the news-returns relationship",
    "how quickly do stock prices on emerging markets adjust to macroeconomic news",
]

OPENALEX_QUERIES = [
    "fast news stock market",
    "news latency stock",
    "speed price adjustment corporate announcements",
    "machine readable news high frequency trading",
    "information diffusion news returns",
    "media coverage stock returns",
    "earnings announcements price discovery intraday",
    "news sentiment high frequency trading",
    "India stock market news reaction",
    "disclosure speed market reaction",
    "news arrival stock price jumps",
    "newswire stock market speed",
    "corporate announcements market reaction speed",
    "price discovery news intraday",
    "high frequency trading earnings announcements",
]
# OpenAlex count per query (default relevance order)
OPENALEX_PER_PAGE = 15


def fetch_json(url, tries=3):
    last = None
    for _ in range(tries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.loads(r.read().decode("utf-8", "ignore"))
        except Exception as e:
            last = e
            time.sleep(1.5)
    raise last


def abstract_from_inverted(inv):
    if not isinstance(inv, dict) or not inv:
        return ""
    pos = []
    for word, idxs in inv.items():
        for i in idxs:
            pos.append((i, word))
    pos.sort()
    return " ".join(w for _, w in pos)


def collect_crossref():
    seen = {}
    for q in SSRN_QUERIES:
        url = ("https://api.crossref.org/works?filter=prefix:10.2139&query.bibliographic="
               + urllib.parse.quote(q) + "&rows=8")
        try:
            data = fetch_json(url)
        except Exception as e:
            print(f"  crossref fail '{q}': {e}")
            continue
        for it in (data.get("message") or {}).get("items") or []:
            doi = (it.get("DOI") or "").strip()
            title = " ".join(it.get("title") or []).replace("\n", " ").strip()
            if not doi or not title or doi.lower() in seen:
                continue
            year = None
            for k in ("published-print", "published-online", "created"):
                parts = ((it.get(k) or {}).get("date-parts") or [[]])[0]
                if parts:
                    year = parts[0]
                    break
            authors = [f"{a.get('given', '')} {a.get('family', '')}".strip()
                       for a in (it.get("author") or [])[:4]]
            seen[doi.lower()] = {
                "query": q,
                "doi": doi,
                "ssrnId": doi.split("ssrn.", 1)[-1] if "ssrn." in doi else None,
                "url": f"https://papers.ssrn.com/sol3/papers.cfm?abstract_id={doi.split('ssrn.')[-1]}"
                       if "ssrn." in doi else f"https://doi.org/{doi}",
                "title": title,
                "year": year,
                "citations": it.get("is-referenced-by-count", 0),
                "authors": authors,
                "abstract": "",
                "source": "crossref-ssrn",
            }
        time.sleep(0.3)
    papers = list(seen.values())
    # enrich abstracts via OpenAlex by DOI
    for i in range(0, len(papers), 40):
        chunk = papers[i:i + 40]
        flt = "doi:" + "|".join(f"{p['doi']}" for p in chunk)
        url = "https://api.openalex.org/works?filter=" + urllib.parse.quote(flt, safe="") + "&per-page=50"
        try:
            d = fetch_json(url)
        except Exception as e:
            print("  openalex enrich fail:", e)
            continue
        by_doi = {}
        for w in d.get("results") or []:
            doi = (w.get("doi") or "").replace("https://doi.org/", "").lower()
            by_doi[doi] = w
        for p in chunk:
            w = by_doi.get(p["doi"].lower())
            if not w:
                continue
            p["abstract"] = abstract_from_inverted(w.get("abstract_inverted_index"))[:4000]
            p["citedByOpenAlex"] = w.get("cited_by_count", 0)
            if w.get("publication_year"):
                p["year"] = p["year"] or w["publication_year"]
        time.sleep(0.2)
    return papers


def collect_openalex():
    seen = {}
    for q in OPENALEX_QUERIES:
        flt = "title_and_abstract.search:" + q
        url = ("https://api.openalex.org/works?filter=" + urllib.parse.quote(flt, safe="")
               + f"&per-page={OPENALEX_PER_PAGE}")
        try:
            d = fetch_json(url)
        except Exception as e:
            print(f"  openalex fail '{q}': {e}")
            continue
        for w in d.get("results") or []:
            doi = (w.get("doi") or "").replace("https://doi.org/", "").lower()
            if not doi or doi in seen:
                continue
            seen[doi] = {
                "query": q,
                "doi": doi,
                "url": f"https://doi.org/{doi}",
                "title": w.get("title") or "",
                "year": w.get("publication_year"),
                "citations": w.get("cited_by_count", 0),
                "authors": [a.get("author", {}).get("display_name", "")
                            for a in (w.get("authorships") or [])[:4]],
                "abstract": abstract_from_inverted(w.get("abstract_inverted_index"))[:4000],
                "source": "openalex",
                "isSsrn": doi.startswith("10.2139/"),
                "openAccessUrl": (w.get("open_access") or {}).get("oa_url"),
            }
        time.sleep(0.2)
    return list(seen.values())


def main():
    print("Collecting SSRN papers via Crossref (prefix 10.2139)...")
    ssrn = collect_crossref()
    print(f"  SSRN papers via Crossref: {len(ssrn)}")
    print("Collecting related papers via OpenAlex...")
    oa = collect_openalex()
    print(f"  OpenAlex papers: {len(oa)}")
    ssrn.sort(key=lambda p: (-int(p.get("citations") or 0), -(int(p.get("year") or 0))))
    oa.sort(key=lambda p: (-int(p.get("citations") or 0), -(int(p.get("year") or 0))))
    # SSRN works found via OpenAlex too (title search hits)
    ssrn_extra = [p for p in oa if p.get("isSsrn")]
    for p in ssrn_extra:
        p["ssrnId"] = p["doi"].split("ssrn.", 1)[-1]
        p["url"] = f"https://papers.ssrn.com/sol3/papers.cfm?abstract_id={p['ssrnId']}"
    oa = [p for p in oa if not p.get("isSsrn")]
    out = {
        "collectedAt": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "ssrnCount": len(ssrn) + len(ssrn_extra),
        "openalexCount": len(oa),
        "ssrnQueries": SSRN_QUERIES,
        "openalexQueries": OPENALEX_QUERIES,
        "ssrnPapers": ssrn + ssrn_extra,
        "openalexPapers": oa,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    print(f"Saved {OUT}")
    print("\nTop SSRN papers:")
    for p in ssrn[:25]:
        print(f"  [{p.get('year')}] cites={p.get('citations')} {p['title'][:95]} | {p['doi']}")
    print("\nTop OpenAlex papers:")
    for p in oa[:20]:
        print(f"  [{p.get('year')}] cites={p.get('citations')} {p['title'][:95]} | {p['doi']}")


if __name__ == "__main__":
    main()
