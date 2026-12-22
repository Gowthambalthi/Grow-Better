# Fast News — SSRN collection and playbook

What the research says about news speed, and what we measured on this machine.
Collected 2026-12-20.

## 1. Collected files

| File | What it holds |
|---|---|
| `data/news/ssrn_fast_news_papers.json` | 279 SSRN papers (DOI prefix `10.2139`) + 123 related papers with abstracts |
| `scripts/fetch_ssrn_fast_news.py` | Collector (Crossref SSRN + OpenAlex). Re-run: `python scripts/fetch_ssrn_fast_news.py` |
| `scratch/fast_news_probe*.json` | Live source probes (rounds 1–4) |
| `docs/NEWS-FAST-API-AUDIT-2026-12-19.md` | Full source audit, 20 lessons, latency-loss backtest |

The JSON has two arrays: `ssrnPapers` and `openalexPapers`. Each item has title, year,
citations, DOI, SSRN link, authors, and abstract when available.

## 2. Key papers and what they measure

| Paper | Finding | Link |
|---|---|---|
| Scholtus, van Dijk, Frijns (2012), "Speed, Algorithmic Trading, and Market Quality Around Macroeconomic News Announcements" | On S&P 500 ETF order data: a **300 ms delay cuts returns by 3.08%**, a **1 s delay by 7.33%** vs instant execution, across all macro announcements. Stronger on high-impact news. | SSRN 2174901 |
| Ersan, Simsir, Simsek, Hasan (2020), "The Speed of Stock Price Adjustment to Corporate Announcements: Insights from Turkey" | In an emerging market, reaction to corporate announcements is **slower than developed markets**. Positive news is absorbed faster than negative. More HFT before the announcement → slower adjustment. Event-driven profit exists. | SSRN 3733475 |
| Kargarzadeh et al. (2026), "Buy the Rumor, Sell the News: When is News Priced in?" | 4.57M news articles, 1.68M stock-day events. The price move **concentrates before and at publication**: the move by publication-day close is **2.8× its value 20 days later**. Markets underreact to numbers, overreact to stories. | SSRN 7673798 |
| Wójtowicz, Gurgul (2025), "How Quickly Do Stock Prices on Emerging Markets Adjust to Macroeconomic News?" (Warsaw) | 5-min returns with 10-s shift: the effect **peaks in the first 3 minutes**; information is mostly reflected in a few dozen seconds; after ~3 minutes there is no significant abnormal return. | SSRN 5340455 |
| Lyle, Stephan, Yohn (2021), "Processing Time and the Speed of the Market Response to Earnings Announcements" | Earnings come mostly outside market hours. Pre-open announcements get a **36% weaker response** than post-close over 24 h. Speed depends on processing time, order accumulation, and access to a liquid session. | SSRN 3064160 |
| Marshall, Stephan (2026), "What Moves Stock Prices Around Information Releases?" | Intraday variance around earnings and mergers: private information trading rises, and more of it → faster price discovery. | SSRN 5199584 |
| Ait-Sahalia, Li, Li (2024), "So Many Jumps, So Little News" | Most news is followed quickly by a price jump, but **82% of intraday jumps have no matching public news**. No-news jumps are 65% of jump variance. | SSRN 4897887 |
| Hirshleifer, Peng, Wang (2021/2024), "News Diffusion in Social Networks and Stock Market Reactions" | Faster social diffusion → stronger immediate reaction, weaker drift, faster volatility decay. | SSRN 3824022 |
| Glasserman, Li, Mamaysky (2023), "Time Variation in the News-Returns Relationship" | Speed of reaction varies with risk capacity, passive ownership, news type; a long-short news sentiment strategy earns high returns. | SSRN 3420981 |
| "First to 'Read' the News: News Analytics and High Frequency Trading" (2013) | Machine-readable news analytics gives HFT a head start on headlines. | SSRN 2356547 |
| "Need for Speed? Exchange Latency and Liquidity" (2014) | Exchange latency changes liquidity and who provides it. | SSRN 2442690 |
| "Underreaction to News in the US Stock Market" (2012) | Slow diffusion after news; drift lasts days, not minutes. | SSRN 1572614 |
| "Fast and Slow Informed Trading" (2012) | Two kinds of informed traders: fast (news-reactive) and slow (value). | SSRN 1859265 |
| "How Fast Does the Indian Stock Market Price News? A FinBERT Study of Five Years of Headlines and Exchange Filings" (2026) | 265,860 Google News headlines + 146,257 NSE filings, 254 stocks, 2021–2026. Checks that news is public **before** the price it is compared with. Headlines and filings correlate with same-day price. | DOI 10.48175/ijarsct-40881 |
| "When machines read the news" (2010, J. Empirical Finance) | Automated text analytics on high-frequency news-implied market reactions. | DOI 10.1016/j.jempfin.2010.11.009 |
| "The Media and the Diffusion of Information in Financial Markets" (2014, J. Finance) | Newspaper strikes: trading volume falls 12%, return dispersion and intraday volatility fall 7%. Media speed changes price formation. | DOI 10.1111/jofi.12179 |

## 3. What the research implies for NSE news

1. **The reaction starts before and at publication.** By the time a headline is public, much of the move is done. Chasing it is a losing trade (our backtest: -0.27% per trade after 0.28% cost).
2. **Speed matters most for macro and scheduled releases.** A 300 ms delay costs 3%; 1 s costs 7% on US macro data. No free RSS lane can compete at that speed.
3. **For company filings, a few seconds to a few minutes matter.** Emerging markets react slower than the US. In Turkey the edge survived long enough for event-driven traders. Our measured filing lag is 11–92 s; the edge, if any, lives in the first 1–5 minutes.
4. **Event type decides the speed rule.** Numbers (results, orders) are under-reacted and drift for days (PEAD). Stories (rumors, "in talks") are over-reacted and fade. So:
   - Fast lane: detect in seconds, but do not buy the pop. Use it to avoid buying a pre-run stock.
   - Slow lane: after a material, unleaked result or order win, hold 3–5 days.
5. **Machines read news first.** HFT and news-analytics desks act on machine-readable feeds before RSS. A retail setup cannot win the first second; it can win on filtering and on the 5–30 minute window where slower media (4–10 min) has not yet priced the story.

## 4. How to get fast news — measured playbook

Use the publish→first-seen lag, not fetch time, as the score. Measured on this machine
(Sunday 2026-12-20 unless noted; audit doc has all numbers):

| Lane | Source | Filing/age lag | Fetch ms (warm keep-alive) |
|---|---|---|---|
| BSE filings | `bseindia.com/data/xml/announcements.aspx` | **11–92 s** | 60–122 |
| NSE filings | `nseindia.com/api/corporate-announcements?index=equities` | **65–90 s** (Sat) | 87–106 |
| NSE backup | `nsearchives.nseindia.com/content/RSS/Online_announcements.xml` | same as API | ~485 |
| Headline search | Google News `"NSE" OR "BSE" when:1h` | **11–246 s** (noisy) | 400–900 |
| Headline search | Google News `NSE when:1h` | 32–366 s | 371–684 |
| Media | BusinessLine companies | 3–10 min | 34–41 |
| Media | CNBC-TV18 `latest.xml` | 8–10 min | 45–149 |
| Media | TradingView news-flow | 4–11 min | **13–37** |
| Media | LiveMint companies | 12–25 min | 110–188 |
| Media | Investing.com India `news.rss` | 5–18 min | 188–254 |
| Wire stored rows (history) | `data/news/items.jsonl` | p50 691 s, p90 3,189 s | — |

Rules that cut latency:

1. **Reuse connections.** One warm HTTP session cuts fetch from 200–900 ms to 13–106 ms.
   Keep `keep-alive` on. Node: one `https.Agent({ keepAlive: true })` for all polls.
2. **Poll the right tier.** Fast tier: BSE feed, NSE API, Google News `when:1h`. Slow tier:
   media and ET/Pulse. Do not poll a 3-hour feed every second.
3. **Parallel fetch with separate guards.** One slow feed must not block the fast tick.
4. **Stamp every row.** Keep publisher time (`an_dt`/pubDate) and `firstSeenAt`. Score
   lag = firstSeenAt − publisher time. Exclude backlog (`ms < lane start`).
5. **Parse the right formats.** NSE `an_dt` is `DD-Mon-YYYY HH:MM:SS` IST. BSE feed
   `pubDate` is `DD-Mon-YYYY HH:MM:SS` IST (not RFC 822). NDTV feedburner has future
   stamps; clamp or drop.
6. **Use the archive RSS host for NSE.** `nseindia.com/content/RSS/...` is 404.
   `nsearchives.nseindia.com/content/RSS/...` works (announcements, board meetings, results).
7. **Host near the exchange.** Run from a Mumbai region VPS (AWS `ap-south-1`). This machine
   has a 37–79 ms handshake floor to the publishers; a Mumbai host cuts that.
8. **Do not chase 1 ms.** Local processing is already 4.8 µs (trade rule) and 41 ms (ML
   reader). Network handshake (37–79 ms) and publisher lag (11–92 s) are the real limits.
9. **Paid WebSocket options** (need account/trial, claims not verified): TrueData Corporate
   Announcements WebSocket (<200 ms claim), Drishti (REST + WebSocket, from ₹2,000/month),
   Global Datafeeds news webhook, Pipeworx NSE MCP, Apify actors ($3–5 per 1,000 rows),
   DalalOS. Ask for measured exchange→your-server latency on a weekday trial.
10. **Use the fast lane to avoid bad trades, not to chase.** The 30-min momentum backtest
    loses at every delay after 0.28% cost. Order-win long at 0 delay is +0.041%/trade at
    0.06% cost, and turns negative with 1 minute of delay. Filter routine filings, skip
    pre-run stocks (jump ≥ 1.5%), and test the 3–5 day hold.

## 5. Where to search for more research

- Crossref API, SSRN prefix: `https://api.crossref.org/works?filter=prefix:10.2139&query.bibliographic=<terms>`
- OpenAlex: `https://api.openalex.org/works?filter=title_and_abstract.search:<terms>`
- SSRN search page: `https://papers.ssrn.com/sol3/results.cfm` (bot check may apply)
- Good search terms: news latency, speed of price adjustment, information diffusion speed,
  machine-readable news, high-frequency trading news, corporate announcements reaction,
  price discovery announcements, newswire market reaction, India stock news reaction.
- Vendor docs: NSE RSS list (`nseindia.com/rss-feed`), BSE RSS list (`bseindia.com/rss-feed.html`),
  TrueData, Drishti, Global Datafeeds.
