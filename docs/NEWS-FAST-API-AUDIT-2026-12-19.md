# Fast News API Audit — 2026-12-19

Scope: find which APIs/feeds give fast NSE news, measure them, and audit the news code and data.
Method: live probe from this machine at ~18:20 IST, Sat 2026-12-19 (`scratch/probe_fast_news_sources.py` → `scratch/fast_news_probe.json`), plus a full read of `news/`, `Server.js` news lanes, and the data files in `data/news/`.
Note: the probe ran after market close on a Saturday. Speeds during market hours must be re-measured.

---

## 1. Measured sources (live probe)

Age = seconds between the newest item's own timestamp and the probe time. Fetch = wall time of the HTTP request from this machine.

| # | Source | HTTP | Fetch ms | Items | Newest age | Verdict |
|---|--------|------|----------|-------|-----------|---------|
| 1 | NSE corporate announcements API (`/api/corporate-announcements?index=equities`, needs UA + Referer) | 200 | 243 | 20 | 83 s | **BEST exchange lane** |
| 2 | NSE announcements RSS (`Online_announcements.xml`) | 200 | 163 | 493 | 83 s | **BEST backup for NSE API** |
| 3 | BSE announcements RSS (`announcements.aspx`) | 200 | 195 | 825 | 92 s | **BEST BSE lane** |
| 4 | Google News `"NSE" OR "BSE" when:1h` | 200 | 852 | 11 | 11 s | Fastest headline, very noisy |
| 5 | NDTV Profit latest (feedburner) | 200 | 446 | 20 | 231 s | Good media lane |
| 6 | TradingView news-flow v2 | 200 | 51 | 25 | 324 s | Fastest HTTP, medium age |
| 7 | Google News corporate `when:1h` | 200 | 808 | 16 | 566 s | Slow ranking |
| 8 | Google News deals `when:2h` | 200 | 458 | 4 | 1317 s | Low value |
| 9 | LiveMint markets | 200 | 159 | 35 | 969 s | OK, ~16 min |
| 10 | BusinessLine markets | 200 | 149 | 60 | 1115 s | OK, ~19 min |
| 11 | CNBC-TV18 markets | 200 | 371 | 200 | 1207 s | OK, ~20 min |
| 12 | Pulse by Zerodha | 200 | 461 | 50 | 1311 s | OK, ~22 min |
| 13 | Investing.com India | 200 | 237 | 10 | 1852 s | ~31 min |
| 14 | ET Markets | 200 | 209 | 50 | 10754 s | ~3 h, stale |
| 15 | ET Markets stocks | 200 | 119 | 50 | 10754 s | ~3 h, stale |
| 16 | Business Standard markets | 200 | 178 | 35 | 18473 s | ~5.1 h, stale |
| 17 | Moneycontrol top news | 200 | 130 | 18 | 322,024,667 s | **Broken timestamps** |
| 18 | Moneycontrol markets | 200 | 113 | 4 | 83,817,030 s | **Broken timestamps** |
| 19 | BSE notices RSS | 200 | 104 | 34 | 72,700 s | Not a news lane |
| 20 | Google News `NSE stocks when:15m` | 200 | 426 | 0 | — | Empty |
| 21 | Financial Express markets | 200 | 445 | 0 | — | Empty feed |
| 22 | Yahoo Finance India | 200 | 603 | 16 | 546,283 s | ~6.3 days, stale |
| 23 | Zee Business markets | 403 | 93 | 0 | — | Blocked |
| 24 | GDELT India business | — | 8284 | 0 | — | SSL timeout |
| 25 | Alpha Vantage news demo | 200 | 560 | 0 | — | Demo key returns empty |
| 26 | Marketaux (no key) | 401 | 580 | — | — | Needs paid key |
| 27 | Finnhub (no key) | 401 | 853 | — | — | Needs paid key |
| 28 | EODHD demo | 403 | 753 | — | — | Needs key |
| 29 | Benzinga (no key) | 401 | 836 | — | — | Needs paid key |
| 30 | NewsAPI (no key) | 401 | 338 | — | — | Needs paid key |
| 31 | Upstox news (no token) | 401 | 97 | — | — | Needs token |

Fastest measured delivery: **Google News `"NSE" OR "BSE" when:1h`** (newest 11 s).
Best signal-to-noise: **NSE corporate announcements API** (65–85 s after the exchange stamp; 243 ms fetch; every row is a real filing with a symbol).
**BSE announcements RSS** is the BSE backbone (195 ms, 825 items, 92 s).

---

## 2. Audit of the existing news pipeline

### 2.1 Running state
- Only the Python `uvicorn` app on `127.0.0.1:4000` and a static server on `127.0.0.1:8810` are running. **No `node.exe` process exists.**
- The Node `Server.js` owns `/api/news/flash`, `/api/news/wire/status`, `/api/news/stream`, and starts `fastWire`, `flashNews`, `newsIngestion`, `fastGoogleNews`. All of those lanes are **DOWN** now. Port 4000 answers `{"success":false,"error":"API endpoint ... not found"}` for the news paths.

### 2.2 `news/fastWire.js`
- 11 source entries, but two of them were the same `etmarkets` id and URL (`1977021501.cms`). The second entry overwrote the first in `stats.sources`. **Fixed**: removed the duplicate entry. Now 10 sources.
- The `fast` tier contains slow feeds: `etmarkets` (~3 h old) and `pulse-zerodha` (~22 min old). Polling them every `fastMs` wastes requests. Move `pulse-zerodha` to normal tier and drop/keep `etmarkets` as a slow fallback only.
- Defaults in code: `pollMs=2000`, `fastMs=1000`, `maxAgeMin=180`. `Server.js` starts it with `fastMs=15000, pollMs=30000`. The header comment says 5 s / 20 s. **Three different cadences are documented/used.** Pick one and write it in one place.
- Comment header claims 8 sources; list has 10. Update the doc block.
- `normalizeFeedItems` drops items older than 180 min and future stamps > now + 5 min. It marks rows published before lane start as `backlog: true`. Correct.

### 2.3 `news/flashNews.js` (exchange lane)
- Polls NSE corporate announcements API + BSE announcements RSS. This is the right lane: measured fastest clean source.
- `an_dt` is `DD-Mon-YYYY HH:MM:SS` IST. `parseIstStamp` converts it. Good.

### 2.4 `news/newsIngestion.js`
- Polls NSE API (through `flashNews.fetchNse`), BSE announcements RSS, BSE notices RSS every **10 s** in parallel. Same data as the flash lane → duplicate polling of NSE and BSE, two writes to different files.
- Fetches BSE notices every cycle; notices are ~20 h old. Waste.
- `fetchTwitter` calls X API but exits at once when `X_BEARER_TOKEN` is unset. Dead code in practice.
- Uses `keepAliveAgent`, good for latency.

### 2.5 `news/fastGoogleNews.js`
- 3 Google News queries with `when:2h`, slice 15 items, requires a known symbol in the title. Comment says "every 3 minutes", `Server.js` calls it every **15 s**.
- `seenGuids` is only in memory: a restart re-emits the same items (dedupe in store does catch them later).
- `h` query window of 2 h loses the fast `when:1h` edge.

### 2.6 `common/news/livePreMarketWire.js`
- In-memory ring, 4 keyless sources (3 Google News `when:1h` + Pulse), 20 s poll, 36 h age limit. Not persisted. Fine for pre-open display only.

### 2.7 Data defects (measured in `data/news/`)
- `flash.jsonl`: 20,000 rows, all have `harvestedAt` (backfill). **No live-stream rows exist.** Lag numbers here are harvest lag, not wire lag: p50 = 295,999 ms (~4.9 min), p95 = 70,970,193 ms (harvest of months-old filings), 2,214 rows have lag ≤ 0, only 8,322 of 20,000 are ≤ 60 s. Do not report this p50 as "flash lane speed".
- `items.jsonl`: 31,390 rows. Wire lane: 14,127 rows; 6,959 (49%) are `backlog:true`. Wire lag (all wire rows): p50 = 691 s, p90 = 3,189 s, p95 = 3,529 s. By source p50: LiveMint 136 s, BusinessLine 243 s, CNBC-TV18 274 s, Google corp 696 s, Google NSE 866 s, ET 1,078 s, ET stocks 1,356 s, Google deals 1,623 s, NDTV 1,721 s, Pulse 2,607 s.
- Last wire rows were written 2026-12-19T09:46:33Z by a short `fastWire` run. Last non-backlog NDTV/ET rows are from Nov 27. The lane has been off since.
- Symbol linkage: only 6,508 of 14,127 wire rows (46.1%) have a symbol. 53.9% are unattributed and cannot join to bars.
- Duplicates: 11,504 unique title heads in 14,127 rows → 2,623 extra rows (18.6%) are near-duplicate headlines.
- `data/ohlcv_1m_news/`: only 192 symbol files; the bar fetch stopped at ~[180/400], with rate limits and aborts. 46% of symbols lack 1-minute news bars, so backtests can only cover half the symbols.

### 2.8 Confirmation re-run — Sunday 2026-12-20, 11:16 IST

Re-measured to test the ranking. Market was closed (Sunday).

| Source | Fetch ms | Newest item age | Note |
|--------|----------|-----------------|------|
| BSE announcements RSS | 150 | **11 s** | Sunday filing (Kairosoft AI) |
| TradingView | 121 | 257 s | first item is not Indian |
| Google News `"NSE" OR "BSE" when:1h` | 844 | 246 s | noisy: gold rate, silver rate, IPO pages |
| NSE announcements RSS | 187 | 1,349 s | no new filing since morning |
| NSE corporate announcements API | 450 | 1,349 s | same item as NSE RSS |
| NDTV Profit | 1,967 | **-31,396 s** | timestamp is ~8.7 h in the future — bad stamp |
| BusinessLine | 166 | 6,901 s | ~1.9 h |
| Pulse | 592 | 1,124 s | same items as NDTV |
| LiveMint | 299 | 3,755 s | ~1 h |
| CNBC-TV18 | 258 | 68,066 s | ~19 h |

Result: no single source is always fastest. On Saturday 18:20 IST, NSE API (83 s) and Google News (11 s) were fastest. On Sunday 11:16 IST, BSE RSS (11 s) was fastest and NSE had no new filing. Google News `when:1h` is the fastest media headline source on both days, but its top items are often not stock news. NDTV Profit's feed carries a future timestamp and must not be trusted without a clamp.

### 2.9 Round-2 probe — newer candidates, Sunday 2026-12-20, 11:21 IST

Script: `scratch/probe_fast_news_v2.py` → `scratch/fast_news_probe_v2.json`. 34 candidates tested.

| Source | HTTP | Fetch ms | Items | Newest age | Verdict |
|--------|------|----------|-------|------------|---------|
| Google News `"NSE" OR "BSE" when:1h` | 200 | 400–900 | 8–11 | 157–246 s | Fast media lane, noisy |
| Google News `NSE when:1h` | 200 | 371 | 6 | 32–238 s | **New: narrow query is faster and cleaner** |
| Google News `India stocks OR shares when:1h` | 200 | 402 | 25 | 215 s | **New: good breadth** |
| TradingView news-flow (lang:en) | 200 | 121–416 | 25 | 257 s | Fast fetch, global mix |
| Investing.com India `news.rss` | 200 | 257 | 10 | 300 s | **New: was 31 min on round 1, now 5 min — better than old pick** |
| BusinessLine companies feed | 200 | 97 | 60 | 389 s | **New: fastest media fetch, ~6.5 min** |
| CNBC-TV18 latest | 200 | 93 | 200 | 568 s | **New: beats CNBC markets (19 h) by far** |
| LiveMint companies | 200 | 110 | 35 | 743 s | 12 min |
| Business Today home | 200 | 183 | 115 | 1,759 s | ~29 min |
| Downstox `/api/announcements/` (free, merged NSE+BSE) | 200 | 1,047 | 16 | 1,616 s | Same age as NSE; slower fetch. No gain |
| NSE corporate announcements API | 200 | 199–523 | 6–20 | 1,616 s | Sunday: no new filing |
| NSE announcements RSS | 200 | 187 | 9 | 1,349–1,616 s | Same |
| BSE announcements RSS | 200 | 150 | 14–825 | 11–92 s | **Still the fastest filing feed** |
| Bing News RSS `NSE stock India` | 200 | 663 | 12 | 30,431 s | ~8.5 h stale. Reject |
| Bing News `"NSE" OR "BSE"`, order win | 200 | 373–591 | 0 | — | Empty. Reject |
| Google News `when:15m` / `when:30m` | 200 | 571–671 | 0 | — | Empty on Sunday |
| CNBC-TV18 stocks / business | 200 | 91–293 | 200 | 62,657 s / 2,615 s | Stale / ~43 min |
| ET top stories | 200 | 145 | 52 | 6,182 s | ~1.7 h |
| Moneycontrol latestnews / business | 200 | 142–294 | 15 | 83,886,009 s | Broken 1970 stamps. Reject |
| NDTV Profit alt feeds (`/rss/*`, feedburner market/stocks) | 403/404 | 73–1,769 | 0 | — | Blocked or missing. Reject |
| TradingView symbol / India filter | 200/400 | 319–336 | 25 / 0 | 70,813 s / — | Stale / bad filter |
| Yahoo ticker feed RELIANCE | 200 | 357 | 0 | — | Empty. Reject |
| StockTwits, Reddit r/IndianStockMarket | 403 | 115–1,565 | 0 | — | Blocked. Reject |
| SEBI RSS | 200 | 154 | 0 | — | Empty |
| Financial Express home | 410 | 585 | 0 | — | Gone. Reject |
| Zee Business business | 403 | 82 | 0 | — | Blocked. Reject |
| BSE AnnGetData JSON (`api.bseindia.com`) | 403 | 123 | 0 | — | Needs cookie chain. Reject key-less use |
| Paid/vendor options from research: TrueData (WebSocket <200 ms claim), Drishti, DalalOS, Tapetide, Upstox | — | — | — | — | Need account/key. Not measured |

**Round-2 conclusion:** best new key-less gains are Google News narrow queries (`NSE when:1h`, `stocks OR shares when:1h`), Investing.com India `news.rss`, BusinessLine companies feed, CNBC-TV18 `latest.xml`, and LiveMint companies. All are faster than the feeds in the current wire list for those publishers. BSE RSS stays the fastest filing source. NSE API stays the cleanest filing source.

### 2.10 Round-3 probe — faster candidates, Sunday 2026-12-20, 11:33 IST

Script: `scratch/probe_fast_news_v3.py` → `scratch/fast_news_probe_v3.json`. 30 candidates.

**Latency floor from this machine (DNS + TCP + TLS handshake only, ms):**

| Host | DNS | TCP | TLS | Total |
|------|-----|-----|-----|-------|
| news-mediator.tradingview.com | 9.6 | 20.6 | 36.9 | **37 ms** |
| www.thehindubusinessline.com | 14.8 | 32.3 | 56.9 | 57 ms |
| www.bseindia.com | 15.6 | 31.9 | 61.4 | 61 ms |
| in.investing.com | 7.0 | 35.6 | 64.1 | 64 ms |
| www.nseindia.com | 20.7 | 50.3 | 75.2 | 75 ms |
| news.google.com | 2.3 | 30.5 | 76.4 | 76 ms |
| www.cnbctv18.com | 18.3 | 50.3 | 78.6 | 79 ms |

**1 ms is not possible over the internet from this machine.** The network handshake alone costs 37–79 ms, and the fetch costs 88–900 ms. The only sub-millisecond part is local processing after the news arrives: the trade rule takes 4.8 µs and the ML reader p50 is 41 ms (`data/news/news_reader_latency.json`). The wait is the exchange/publisher (11 s to 90 s), not the computer.

| Source | HTTP | Fetch ms | Items | Newest age | Verdict |
|--------|------|----------|-------|------------|---------|
| BSE announcements feed `data/xml/announcements.aspx` | 200 | **88–150** | 16 | **11 s** (at 11:33) | **Best BSE lane**; has IST pubDate, scripcode, description. Already used in `flashNews.js` |
| BusinessLine companies | 200 | 99 | 60 | 319 s | Fast media lane |
| CNBC-TV18 `latest.xml` | 200 | 93–255 | 200 | 469 s | Fast media lane |
| TradingView news-flow | 200 | 223–357 | 25 | 223 s | Fastest handshake (37 ms) |
| NSE corporate announcements API | 200 | 233 | 20 | 2,368 s (Sun) | Cleanest filing lane |
| NSE date-range API (`from_date`/`to_date`) | 200 | 1,761 | 193 | 2,878 s (Sun) | Works, but slower fetch |
| NSE archives RSS (`nsearchives.nseindia.com/.../Online_announcements.xml`) | 200 | 485 | 9 | 3,372 s (Sun) | **Fixed path**: old `nseindia.com/content/RSS/...` is 404 |
| NSE archives board meetings / results / corp actions | 200 | 171–255 | 0–4 | empty/stale | Low value |
| Google News `NSE when:1h` | 200 | 684 | 6 | 366 s | Fast but noisy |
| Google News `stocks when:1h` | 200 | 902 | 29 | 640 s | OK breadth |
| Google News `Nifty when:1h` | 200 | 683 | 7 | 586 s | OK |
| LiveMint companies | 200 | 188 | 35 | 1,495 s | ~25 min |
| Investing.com India `news.rss` | 200 | 254 | 10 | 1,052 s | ~18 min |
| Zerodha Pulse | 200 | 477 | 50 | 2,143 s | ~36 min |
| BSE corp actions feed | 200 | 102 | 25 | no pubDate | Not a wire |
| BSE insider feed | 200 | 205 | 2 | no pubDate | Not a wire |
| BSE board meetings / results feeds | 200 | 124–520 | 0 | — | Empty |
| Trendlyne / TickerTape / Screener / Groww news | 404 | 104–205 | 0 | — | No such endpoint. Reject |
| Upstox `/v2/news` | 401 | 124 | 0 | — | Needs token |
| Moneycontrol jsonapi topstories | 200 | 154 | 0 | — | Empty |
| Moneycontrol RSS latest | 200 | 139 | 15 | 83,886,761 s | 1970 stamps. Reject |
| NDTV Profit API latest | 403 | 124 | 0 | — | Blocked |
| NDTV Profit feedburner | 200 | 431 | 20 | **-30,377 s** | Future stamp. Clamp or reject |
| ET Now latest | 404 | 145 | 0 | — | Gone |
| NewsData.io demo / GNews demo / Currents free | 401/400/401 | 641–971 | 0 | — | Keys required |
| Reddit r/IndiaInvestments / RSSHub Telegram | 403 | 547–1,507 | 0 | — | Blocked |

**Vendor (WebSocket) options, not measured (need account):**
- TrueData Corporate Announcements API — advertises REST + WebSocket, latency < 200 ms.
- Drishti — REST + WebSocket news/announcements, paid plans from ₹2,000/month.
- Global Datafeeds News API — REST + webhook (push on publish).

These claims are server-side latency. Ask each vendor for measured exchange-to-your-server latency under a trial before paying.

**Round-3 conclusion:** the best key-less speed is already in the repo: BSE announcements feed (88–150 ms fetch, 11 s filing delay) and NSE announcements API (233 ms fetch). The fastest media are BusinessLine companies (99 ms), CNBC-TV18 latest (93 ms), TradingView (37 ms handshake, ~223 s age). Nothing key-less is 1 ms; 37–79 ms is the network floor from this machine.

### 2.11 News latency and loss backtest — 2026-12-20

Script: `scratch/backtest_news_latency_loss.py` → `scratch/news_latency_loss.json`.
Data: `scratch/news30m_events.csv` — 13,941 NSE non-routine filings (2025-06-02 → 2026-10-15, 911 symbols) joined to 1-minute bars.
Method: enter at bar close after filing + delay, exit 30 min later (cap 15:15). Cost 0.06% round trip (intraday) and 0.28% round trip (delivery). `delay 0` = instant; `delay 12` = median measured wire lag (691 s).

| Rule | Delay (min) | Trades | Gross avg % | Net 0.06% avg | Sum 0.06% | Net 0.28% avg | Sum 0.28% | Win rate 0.28% |
|------|-------------|--------|-------------|---------------|-----------|---------------|-----------|----------------|
| Long all non-routine | 0 | 13,935 | +0.003 | -0.057 | -794.4 | -0.277 | -3,860.1 | 26.1% |
| Long all non-routine | 1 | 13,748 | -0.018 | -0.078 | -1,067.7 | -0.298 | -4,092.2 | 25.6% |
| Long all non-routine | 12 | 13,062 | -0.015 | -0.075 | -982.2 | -0.295 | -3,855.8 | 23.7% |
| Momentum (`|jump5| ≥ 0.5%`) | 0 | 2,872 | +0.006 | -0.054 | -154.7 | -0.274 | -786.6 | 36.9% |
| Momentum | 1 | 2,847 | -0.035 | -0.095 | -270.3 | -0.315 | -896.6 | 36.9% |
| Momentum | 2 | 2,835 | -0.051 | -0.111 | -313.2 | -0.331 | -936.9 | 36.7% |
| Momentum | 5 | 2,795 | -0.070 | -0.130 | -363.9 | -0.350 | -978.8 | 36.6% |
| Momentum | 10 | 2,722 | -0.102 | -0.162 | -440.2 | -0.382 | -1,039.1 | 33.5% |
| Momentum | 12 | 2,695 | -0.096 | -0.156 | -419.3 | -0.376 | -1,012.2 | 33.6% |
| Momentum + 1% stop | 0 | 2,872 | +0.051 | -0.009 | -25.5 | -0.229 | -657.3 | 27.7% |
| Momentum + 1% stop | 12 | 2,695 | -0.038 | -0.098 | -265.0 | -0.318 | -857.9 | 27.5% |
| Order-win long | 0 | 476 | +0.101 | +0.041 | +19.7 | -0.179 | -85.0 | 26.1% |
| Order-win long | 1 | 474 | +0.021 | -0.039 | -18.7 | -0.259 | -123.0 | 25.3% |
| Order-win long | 5 | 464 | -0.046 | -0.106 | -49.1 | -0.326 | -151.2 | 20.0% |
| Order-win long | 12 | 456 | -0.088 | -0.148 | -67.5 | -0.368 | -167.8 | 18.0% |

**Findings:**
- After 0.28% delivery cost, every rule loses at every delay. Long-all loses -0.277% per trade (win rate 26%). Momentum loses -0.274% per trade at 0 delay and -0.376% at 12 min delay.
- Latency alone removes about 0.04 percentage points of gross return per trade in the first minute (momentum +0.006% → -0.035%) and about 0.10 points by 10 minutes. Order-win long falls from +0.101% gross at 0 delay to +0.021% at 1 minute and -0.088% at 12 minutes.
- Only order-win long at zero delay and 0.06% intraday cost is positive (+0.041%/trade, +19.7% over 476 trades). One minute of delay turns it negative (-0.039%). So the edge, if any, dies within 60 seconds.
- Previous event-study backtest (`scripts/backtest_news_research_strategy.py`, 2,976 filings) gives the same picture: routine -0.244%/trade, all filings -0.268%/trade, filtered material catalysts +0.131%/trade. That +0.131% does not include news latency; with 12 min delay it is gone.
- This matches the earlier analysis: buying the news after it is public loses money. Fast detection is necessary, but not sufficient. The profitable rule must filter routine filings and avoid pre-run stocks.

### 2.12 Round-4 probe — symbol-level, broker, vendor demo, keep-alive, Sunday 2026-12-20, 12:06 IST

Script: `scratch/probe_fast_news_v4.py` → `scratch/fast_news_probe_v4.json`. 31 candidates, plus keep-alive timing.

**Best result: persistent connection (keep-alive) cuts fetch time by 3–10×.** First call pays DNS + TCP + TLS (2–6 s in this probe). Calls 2–5 on the same session:

| Source | First call ms | Steady-state ms (calls 2–5) | Newest age |
|--------|---------------|------------------------------|------------|
| TradingView news | 2,857 | **13–37** | 638 s |
| BusinessLine companies | 3,121 | **34–41** | 1,974 s (223 s earlier) |
| CNBC-TV18 `latest.xml` | 3,350 | **45–149** | 2,348 s |
| BSE announcements feed | 2,011 | **60–122** | 538 s (11 s at filing) |
| NSE announcements API | 6,442 | **87–106** | 480 s (Sunday filing) |

This is the real speed gain left on the key-less side: keep one HTTP session open (`requests.Session` in Python, `keepAliveAgent` in Node — `newsIngestion.js` already has one; `fastWire.js` creates a fresh axios call each time).

| New candidate | Status | Fetch ms | Items | Newest age | Verdict |
|---------------|--------|----------|-------|------------|---------|
| NSE API `symbol=RELIANCE` | 200 | 5,444 | 3,393 | 132,602 s | Works, returns history; first call slow |
| NSE API `fno=true` | 200 | 5,242 | — | 668 s | Works; no speed gain |
| Investing.com stocks `news_25.rss` | 200 | 2,762 | 10 | 893 s | Same age as news.rss; not faster |
| BusinessLine markets | 200 | 3,310 (warm ~150) | 60 | 223 s | Good media lane |
| BSE JSON `AnnGetData/w` (with cookie chain) | 403 | 1,559 | 0 | — | Access Denied. Reject |
| Groww news v1/v2 | 502 | 36–2,755 | 0 | — | Bad gateway. Reject |
| 5paisa news | DNS fail | 58 | 0 | — | Reject |
| Angel One news (no auth) | 200 | 2,650 | 0 | — | Empty. Reject |
| Trendlyne / TickerTape / Screener news | 404 | 1,580–3,834 | 0 | — | No such endpoint. Reject |
| EODHD / FMP / TwelveData / StockData / Polygon / Alpaca demos | 401/403/404 | 2,827–4,439 | 0 | — | Need paid key |
| Telegram `t.me/s/nseindia`, `nse`, `IndianStockMarket` | 200 | 306–4,238 | 0–14 | 145,066,901 s | Empty or stale. Reject |
| NDTV Profit JSON/HTML latest | 403 | 2,686–4,717 | 0 | — | Blocked |
| CNBC-TV18 stocks/market xml | 200 | 42–3,104 | 200 | 65,288 s | Stale (~18 h). Use `latest.xml` |
| Moneycontrol latestnews | 200 | 2,416 | 15 | 83,888,640 s | 1970 stamps. Reject |
| Google News `when:30m` / `when:15m` / `site:nseindia.com` / corporate announcement | 200 | 256–3,139 | 0 | — | Empty on Sunday. Reject |
| Google News order win `when:1h` | 200 | 342 | 2 | 2,106 s | Low value |
| Downstox `/api/announcements/?limit=200` | 200 | 3,000 | — | 20,444 s | Slower and older. Reject |
| Downstox symbol RELIANCE | 200 | 342 | 0 | — | Empty (BSE source failed). Reject |

Paid options from research (not measured): Pipeworx NSE MCP pack, Apify actors ($3–5 per 1,000 rows), DalalOS, Drishti WebSocket, TrueData WebSocket, Global Datafeeds webhook. All need an account or paid key.

**Round-4 conclusion:** no new key-less source beats the current top picks. The best improvement is connection reuse: warm keep-alive sessions give 13–106 ms fetch across all five top lanes. Filing delay (11–92 s) and media age (3–10 min) dominate; only a paid WebSocket vendor can cut that, and that must be measured on a weekday trial.

---

## 3. Which API is fastest

| Need | Pick | Measured |
|------|------|----------|
| Exchange filings, fast and clean | NSE corporate announcements API | 243 ms fetch, newest 83 s |
| NSE filings backup | NSE announcements RSS | 163 ms, newest 83 s |
| BSE filings | BSE announcements RSS | 195 ms, newest 92 s |
| Headlines in seconds | Google News `"NSE" OR "BSE" when:1h` | 852 ms fetch, newest 11 s, noisy |
| Headlines, low latency HTTP | TradingView news-flow v2 | 51 ms, newest 324 s |
| Media wire | NDTV Profit, CNBC-TV18, BusinessLine, LiveMint | 149–446 ms, 231–1,207 s |
| Paid (not verified) | Marketaux, Finnhub, EODHD, Benzinga, NewsAPI, Upstox | 401 without key |

Recommendation: keep NSE API + BSE RSS as the backbone (fact, symbol, 65–92 s). Add Google News `when:1h` + TradingView + NDTV/CNBC/BL/LiveMint as the second lane for speed. Drop or demote ET, Business Standard, Moneycontrol, Yahoo, Zee, Financial Express, GDELT.

---

## 4. 20 lessons

1. Measure the age of the newest item, not just HTTP status. A 200 with a 3-hour-old item is not fast.
2. Measure from the machine that will poll. CDN latency from here is what matters.
3. A live probe on a Saturday after close does not prove market-hours speed. Re-run at 09:20 IST on a weekday.
4. Exchange APIs beat media RSS for accuracy. NSE API rows always carry a symbol and a filing.
5. NSE API needs a browser User-Agent and `Referer: https://www.nseindia.com/`. Without them it refuses.
6. NSE API and NSE RSS publish the same item at the same age. Keep one as backup, do not poll both as separate lanes.
7. BSE RSS is fast (195 ms, 92 s). BSE notices RSS is not news (~20 h old). Do not poll notices every 10 s.
8. Google News `when:1h` is the fastest headline source (11 s) but the noisiest. It needs a symbol filter, not a keyword filter.
9. Narrow Google queries work; broad ones return ranking noise. `NSE stocks when:15m` returned 0 items.
10. Check feed timestamps, not feed presence. Moneycontrol returns 200 with dates in 1970; Yahoo is 6 days old; ET is 3 hours old.
11. A source blocked by 403 or SSL timeout (Zee, GDELT) should be removed from the list, not left to fail silently.
12. Store the harvest flag. `flash.jsonl` has 0 live rows and 20,000 harvest rows; mixing them made median lag look like ~5 min when it was archive lag.
13. Backlog rows are not latency. Half of wire rows are `backlog:true`; exclude them from any latency number.
14. Measure end-to-end lag: publish time → first seen. Fetch ms alone hides a slow feed.
15. Symbol linkage is part of speed. 54% of wire rows have no symbol, so they cannot trigger a trade or a bar join.
16. Dedupe by title head. 18.6% of wire rows are near-duplicates from Google queries and syndication.
17. Do not run three pollers over the same NSE/BSE data. `flashNews`, `newsIngestion`, and `fastWire` overlap.
18. Keep polling cadence in one place. Code, `Server.js`, and comments currently show 1 s, 2 s, 5 s, 10 s, 15 s, 20 s, 30 s.
19. Fast tier should hold only fast feeds. Polling a 3-hour ET feed every second buys nothing.
20. A lane that is not running produces no data. The Node server was down; the news endpoints answered "not found" on port 4000. Check the process before trusting the dashboard.

---

## 5. Fixes done in this audit

- `news/fastWire.js`: removed the duplicate `etmarkets` source entry (same id, same URL as `etmarkets-stocks` sibling). Source count 11 → 10.

## 6. Follow-ups (not done)

- News trading loss: do not trade 30-min news momentum after 0.28% cost; it loses at every delay (see 2.11). If you want a trade, test the 3–5 day PEAD hold with latency included.
- Fix `news/newsIngestion.js` / `news/newsWorker.js`: the working NSE RSS path is `nsearchives.nseindia.com`; the old `nseindia.com/content/RSS` path returns 404.

- Start Node `Server.js` and confirm `/api/news/wire/status` and `/api/news/flash` answer.
- Move `pulse-zerodha` out of the fast tier and set one cadence in code and docs.
- Stop `newsIngestion` polling BSE notices and duplicating `flashNews`.
- Exclude `backlog` rows and `harvestedAt` rows from latency reports.
- Finish the 1-minute bar fetch: `python -u scratch/fetch_news_bars.py --mode missing --limit 400`.
- Re-run the probe on a weekday open. Buy one paid key (Finnhub or Marketaux) only after a keyed measurement shows it beats the free lanes.
