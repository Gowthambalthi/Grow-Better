# Collecting individual, sector and global news — what we do, and whether it is correct

**Research only. Nothing changed in the running system.**
Date: 2026-10-24 · Every number below was measured on the files in `data/news/` today.

---

## 1. Verdicts in one table

| Lane | What collects it today | Correct? | The number that decides it |
|---|---|---|---|
| **Individual (company)** — exchange filings | `common/news/flashNews.js` poll → `data/news/flash_history.jsonl` | **Correct** (best lane in the project) | 254,386 rows, exchange-stamped, symbol-tagged, industry on 40.7 %, measured latency 47–88 s |
| **Individual (company)** — news headlines | Google News RSS via `scripts/newsHarvest.js` → `items.jsonl` | **Not correct for calls** | only 12,906 of 87,931 items (14.7 %) link to a symbol; company categories link at 32–42 % |
| **Sector** | *nothing* | **Absent** | no sector taxonomy on news, no sector index series anywhere in `data/` |
| **Global** | `items.jsonl` categories `ai/oil/fed/war/results` + `global_bridge.json` baskets | **Half correct** | sound daily method, but **2 of 30** theme-basket cells pass the gate, and the input has no usable time of day |
| **Timestamps** across all headline news | Google `pubDate` | **Wrong for 88 % of the archive** | 77,499 of 87,931 items are stamped exactly `07:00Z` or `08:00Z` |

The one-line answer to "are they all correct": **the filings lane is correct; the headline lanes are a date-level research archive, not a news feed, and the sector lane does not exist.**

---

## 2. What is actually in the store

`data/news/items.jsonl` — 87,931 items, 2023-01-01 → 2026-10-23, from **328 (category, query) seeds × 46 monthly chunks**.

- Top sources: Business Standard 3,881 · Reuters 3,715 · Economic Times 3,664 · Livemint 3,043 · Moneycontrol 2,597 · Times of India 2,147 · scanx.trade 1,967 · CNBC 1,565 · Yahoo Finance 1,313 · TradingView 1,095.
- Categories: results 19,901 · war 14,033 · fed 12,351 · ai 12,039 · deals 9,942 · oil 9,408 · ceo 5,954 · promoter 2,357 · bulk 1,945.
- Symbol linkage: **12,906 linked (14.7 %), 75,025 unlinked**.

Linkage by category — this is the part that matters, because a headline with no symbol cannot become a call:

| category | linked | unlinked | linked % |
|---|---|---|---|
| results | 6,881 | 13,020 | **35 %** |
| deals | 2,729 | 7,213 | 27 % |
| promoter | 619 | 1,738 | 26 % |
| ceo | 654 | 5,300 | 11 % |
| bulk | 940 | 1,005 | 48 % |
| fed | 385 | 11,966 | 3 % |
| ai | 337 | 11,702 | 3 % |
| oil | 233 | 9,175 | 2 % |
| war | 128 | 13,905 | 1 % |

`data/news/flash_history.jsonl` — 254,386 filings, 2025-05-31 → 2026-10-21, every row exchange-stamped and symbol-tagged. **78,412 (30.8 %) were filed during market hours**, and **40,699** of those have 1-minute bars to measure against. Industry is present on 103,420 rows (40.7 %).

---

## 3. The timestamp defect — the single biggest problem

`newsStore.js` already warns that Google normalises old items to a fixed time. The measurement is sharper than the warning:

| period | items | stamped `07:00Z`/`08:00Z` | "in IST market hours" |
|---|---|---|---|
| before 2025 | 29,027 | **98 %** | 99 % |
| Aug–Sep 2026 | 7,015 | **85 %** | 89 % |
| Oct 2026 | 9,456 | **12 %** | 40 % |
| whole archive | 87,931 | **88 %** | — |

Two consequences that have already bitten the project:

1. **The "market hours" percentage is an artefact.** `07:00Z` = 12:30 IST, `08:00Z` = 13:30 IST — both inside the session. Any statistic that says "89 % of news lands during market hours" is measuring Google's normalisation, not the news. My own first pass in this session was misled by exactly this number.
2. **It is not one fixed hour, it is two.** 54,588 rows at `07:00Z` and 22,911 at `08:00Z` — consistent with a **UK 08:00** convention that shifts by an hour across British Summer Time. The code comment says "08:00 GMT"; it is 07:00Z in summer and 08:00Z in winter.

Only **10,432 items (11.9 %)** carry a real-looking time, and they are concentrated in the current month. So: **history is date-level, the present is minute-level.** A collector that only ever runs `after:/before:` monthly queries never gets a real timestamp; a live fetch of the current feed does.

---

## 4. Individual news — what is correct and what is not

**Correct:** the NSE filings lane. It is the only lane with (a) the exchange's own timestamp, (b) a symbol on every row, (c) measured end-to-end latency, and (d) a company-provided industry on 40 % of rows. All the intraday measurement in `docs/NEWS-KEY-IDEA-AUDIT-2026-10-24.md` was possible *because* of this lane.

**Not correct:** the Google News headline lane, for three independent reasons:

1. **Linkage.** 85 % of items have no symbol; even `results` — the most company-specific category — links only 35 %. A headline that cannot be attributed cannot produce a call.
2. **Timing.** 88 % have a synthetic time (above).
3. **Sampling.** The harvest is monthly Google searches, ~80–100 items per chunk. 3,762 items for `"Federal Reserve" rate` over 46 months ≈ 82/month. That is a sample of what Google ranked, not a record of what was published.

**How it should be collected:**

- Keep the filings lane as the backbone — it is exchange data, it is free, and it has a real clock.
- For each *filing*, resolve the symbol once (already done) and attach company/sector from a versioned master, not from headline text.
- If a second company-news source is wanted, use an **entity-tagged API** rather than an aggregator search: Marketaux documents symbol/exchange/industry/country filters and shows 12,584 Indian entities (free 100 req/day, 3 articles/req; paid from $29/mo); Upstox documents an instrument-key news endpoint (≤30 keys/request, 7-day history, authenticated). Both must be tested for NSE smallcap coverage before being trusted — neither publishes a coverage guarantee.
- Store `first_seen_at` and `published_at` separately, always. The filings lane already does this (`ts` vs `firstSeenAt` vs `lagMs`); the headline lane does not.

---

## 5. Sector news — the lane that does not exist

There is no sector concept in the news layer at all:

- The harvest categories are company or macro themes (`results`, `deals`, `promoter`, `ceo`, `bulk`, `fed`, `oil`, `ai`, `war`) — **none is a sector**.
- No sector taxonomy is stored on any item. The only sector-ish field in the whole store is NSE's `industry` on 40.7 % of filings, free text (Construction 7,584 · Pharmaceuticals 6,604 · Computers-Software 6,347 · Banks 5,637 · Finance 5,071 …).
- **There is no sector index price series.** `data/ohlcv_1m_full` (1,033 files) contains only `NIFTY` itself plus Nifty ETF proxies; `data/ohlcv` (2,933 files) has one `BANKNIFTY` series. There is **no** NIFTY IT, PHARMA, AUTO, FMCG, METAL, ENERGY, REALTY, MEDIA, PSU BANK or FINNIFTY series anywhere, and nothing at 1-minute resolution. So even if sector news existed, there is nothing to measure it against.

**What the correct collection looks like, with concrete access:**

1. **Taxonomy.** NSE Indices publishes a four-level classification — 12 macro sectors, 22 sectors, 59 industries, 197 basic industries. Store the code *and* the taxonomy version and effective date, not a free-text label. NSE's industry field on filings is a usable starting map but should be reconciled against the current securities list, and unmapped names tracked rather than silently labelled.
2. **Sector prices.** SmartAPI carries 120 indices and free historical candles for them. Published NSE index tokens include `BANKNIFTY` 99926009, `NIFTY IT` 99926008, `NIFTY REALTY` 99926018, `NIFTY ENERGY` 99926020, `NIFTY FMCG` 99926021, `NIFTY PHARMA` 99926023, `NIFTY PSU BANK` 99926025, `NIFTY AUTO` 99926029, `NIFTY METAL` 99926030, `NIFTY MEDIA` 99926031, `FINNIFTY` 99926037 (Nifty 50 itself is 99926000). Historical limits: 30 days/request for one-minute, 2000 days for daily. Not every catalogue member is exposed — Nifty Healthcare and Oil & Gas were reported missing from one account's token list, so verify each token against the current scrip master before relying on it.
3. **Sector news, three options ranked by effort:**
   - **Aggregate the filings you already have by `industry`** — costs nothing, is exchange-timed, and answers "is this sector filing more than usual today".
   - **Sector baskets from constituents** — build the sector return from the members you already have 1-minute bars for, and measure basket abnormal return after a sector-relevant headline.
   - **A sector-tagged news API** — Marketaux is the only self-serve source found that documents an `industry` filter.
4. **What to measure.** Sector news only becomes useful as *relative* information: sector return minus Nifty, and stock return minus its sector. A sector headline that lifts the whole sector is not a stock call.

---

## 6. Global news — half correct

What exists: five categories (`ai`, `oil`, `fed`, `war`, `results`) feeding `global_bridge.json`, which measures, on each day a global headline appeared, "basket member return minus equal-weighted Indian corpus return", across baskets such as `it-services`, `oil-upstream`, refiners. That method is sound — it compares the affected basket against the whole market, which is the right control.

The result is thin but honest:

| theme | basket | n | t | rightRate | market-adjusted move |
|---|---|---|---|---|---|
| ai_DOWN | it-services | 56 | −2.68 | 0.68 | −0.51 % |
| war_DOWN | oil-upstream | 40 | −2.79 | 0.65 | −1.21 % |

**2 of 30 theme-basket cells pass the gate** (`minDays` 40, `minT` 1.8, `minRight` 0.60). Everything else — `ai_UP` lifting IT, `oil_UP` helping producers, refiners on anything — does not replicate.

Three defects and one design question:

- **Time resolution.** The input is 88 % date-only, so the bridge can *never* be more than a daily signal. It is not a broken measurement; it is measuring at the only resolution the source allows.
- **`results` is in `GLOBAL_CATS`.** The comment says this is deliberate (Accenture/Apple earnings transmission), but `results` is harvested with Indian queries (`"Q1 results"`, `"profit rises"`). An Indian headline with no linked symbol is then treated as a global theme. That should be tested, not assumed.
- **No macro calendar.** Nothing in the store knows when the Fed, US CPI, or the RBI MPC is *scheduled* to speak. Scheduled surprise is a far cleaner variable than headline tone.
- **"Global news" as one scalar is not supported by the evidence.** The published work is on US monetary-policy surprises and broad spillover, not on headline sentiment predicting Nifty at intraday resolution. The most defensible global inputs are: (a) scheduled releases with actual-vs-consensus, (b) overnight price signals available before the Indian open (US indices/futures, US yields, crude, USD/INR), and (c) the basket bridge already built.

**Machine-readable macro sources that exist:** US BLS Data API + RSS + release calendar; BEA API + JSON release schedule + ICS calendar; Federal Reserve RSS feeds + FOMC calendar (8 scheduled meetings/year); RBI RSS + MPC calendar; MoSPI eSankhyiki API catalogue for CPI/IIP. NSE and BSE both publish RSS directories for announcements and notices. None of these is currently consumed.

---

## 7. Licensing — a real constraint, not a footnote

The store holds headlines and descriptions from Reuters, Economic Times, Livemint, CNBC, Moneycontrol, NDTV Profit and others, and `public/news.html` displays them. What the publishers' terms say, as found:

| Publisher | Stated position |
|---|---|
| Economic Times | personal, noncommercial only; prohibits aggregating, scraping, systematic storage, redistribution; syndication via Times Syndication Services |
| CNBC-TV18 | prohibits copying, storing, reselling, redistributing or use in a machine-readable database without written authorisation |
| Livemint | RSS for individuals in newsreaders, personal noncommercial; licensing via HT Digital |
| NDTV | RSS personal noncommercial with attribution |
| BusinessLine | RSS personal noncommercial |
| Moneycontrol | reproduction requires express written permission (RSS page itself returned 403 to the researcher) |
| Trendlyne / Tijori / Screener | explicit prohibition on storing, redistributing or machine-readable databases |
| NSE / BSE | free access is not a redistribution licence; corporate-announcement data is a paid product with its own contract |

Also: **Google News RSS is undocumented.** Technical analyses report ~100 items per query with no pagination, Google-hosted redirect URLs whose encoding has changed without notice, and `pubDate` that is not guaranteed accurate. Google publishes no RSS specification and no commercial-use grant.

The filings lane is in a different position: NSE announcement data is still exchange data with terms attached, so the licence question does not disappear — but at least it is one counterparty with a known subscription product.

**Practical consequence:** for a private, single-user tool the risk is contained; the moment headlines are displayed to other users, or the archive is redistributed, the current design is outside what these terms allow. The safe path is licensed/entity-tagged APIs (Marketaux, EODHD, Benzinga, LSEG) for anything displayed, and the exchange filings lane for anything measured.

---

## 8. What correct collection looks like, lane by lane

| | source | cadence | key fields | what must be measured |
|---|---|---|---|---|
| Individual filings | NSE announcements (current) | 20 s poll in session | `ts`, `firstSeenAt`, `lagMs`, symbol, kind, industry | already measured: 47–88 s median |
| Individual headline | entity-tagged API or per-symbol search | 1–5 min | symbol from the API, not from text | linkage precision on a hand-checked set; publication→ingest latency |
| Sector | filings grouped by `industry` + sector index candles (SmartAPI tokens above) | daily + intraday index bars | taxonomy code + version + effective date | sector return minus Nifty; member return minus sector |
| Global | macro calendars + overnight prices + the existing basket bridge | daily, with release-time events | scheduled time, actual vs consensus, basket | basket minus market, with a holdout split |

Non-negotiables, from the methodology research:

- Keep **event time** and **receipt time** as separate fields on every row.
- Keep an **entity master** (issuer → security → symbol → ISIN) with effective dates; never link by ticker string alone. "Bank of India" vs "Reserve Bank of India" is the canonical hard negative.
- Treat **article count ≠ event count**: cluster syndicated copies, keep every outlet's row, report one event.
- **Backfill is not point-in-time.** A retroactive Google pull cannot claim "available to the market at time T".
- Publish **coverage and precision per lane**, not one aggregate accuracy number.

---

## 9. Tests worth running before any of this is trusted

1. **Linkage test set.** 200 headlines, hand-labelled, drawn evenly from `results`, `deals`, `promoter`, `ceo`, `bulk`, with hard negatives (Bank of India/RBI, group companies, ADR names). Report precision and recall per category. Today's number is 35 % linked on `results`; the question is how many of those are *right*.
2. **Timestamp audit.** For 30 days of live capture, compare `first_seen_at` against the publisher's own `datePublished` where available. Anything stamped `07:00Z`/`08:00Z` should be flagged as date-only at ingest, not silently stored as a time.
3. **Coverage audit.** For 20 known events, check whether they appear in `items.jsonl` at all. The monthly-chunk sampling design cannot promise this.
4. **Sector-map audit.** How many of the 1,033 symbols with 1-minute bars have a sector code? Today: zero until a mapping is built.
5. **Global holdout.** The bridge was fitted on data ≤ 2026-05-29. Re-run the two passing cells on the months after that date before any of them informs a call.

---

## 10. Reproduce the numbers here

```bash
# lane inventory, linkage, categories
node -e "…"   # see §2/§3 measurements in this session's transcript

# filings lane coverage vs 1-minute bars
node docs/measurements/scratch/news_intraday_study.js --symbols=250

# global bridge: which cells pass the gate
node -e "const g=require('./data/news/global_bridge.json'); …"
```

Artifacts read: `data/news/items.jsonl` (87,931), `data/news/flash_history.jsonl` (254,386), `data/news/global_bridge.json` (10 themes, 30 cells), `data/news/state.json`, `data/ohlcv_1m_full/` (1,033 symbols), `data/ohlcv/` (2,933 symbols).

---

## 11. Sources

**Sector indices and tokens:** [Nifty sectoral catalogue](https://www.niftyindices.com/indices/equity/sectoral-indices) · [SmartAPI 120 indices](https://smartapi.angelone.in/smartapi/forum/topic/3986/smartapi-now-provides-real-time-market-data-for-120-indices-across-nse-bse-and-mcx) · [SmartAPI free index history](https://smartapi.angelone.in/smartapi/forum/topic/4012/release-note-free-historical-data-access-for-indices-nse-nfo-bse-bfo-mcx-and-cds-with-smartapi) · [sector token list](https://smartapi.angelone.in/smartapi/forum/topic/5402/sectoral-token-and-symbols) · [NSE industry classification](https://www.nseindia.com/static/products-services/industry-classification) · [classification structure PDF](https://nsearchives.nseindia.com/web/sites/default/files/inline-files/nse-indices_industry-classification-structure-2023-07.pdf)

**News APIs:** [Marketaux docs](https://www.marketaux.com/documentation) / [India coverage](https://www.marketaux.com/news/country/in) / [pricing](https://www.marketaux.com/pricing) · [EODHD news](https://eodhd.com/financial-apis/stock-market-financial-news-api) · [Upstox news endpoint](https://upstox.com/developer/api-documentation/get-news) · [NewsAPI pricing](https://newsapi.org/pricing) · [Alpha Vantage](https://www.alphavantage.co/documentation/) · [GDELT data](https://gdeltproject.org/data.html) / [terms](https://gdeltproject.org/about.html) · [LSEG news](https://developers.lseg.com/en/product/news) · [Benzinga stock news API](https://www.benzinga.com/apis/in/cloud-product/stock-news-api/)

**Publisher terms:** [ET terms](https://economictimes.indiatimes.com/terms-conditions) · [CNBC-TV18 terms](https://www.cnbctv18.com/termsofuse/) · [Livemint RSS](https://www.livemint.com/rss) · [NDTV RSS](https://www.ndtv.com/rss) · [BusinessLine RSS](https://www.thehindubusinessline.com/rssfeeds/) · [Trendlyne terms](https://trendlyne.com/terms/) · [Tijori terms](https://www.tijorifinance.com/terms-of-use) · [Screener terms](https://www.screener.in/guides/terms/) · [NSE data policy](https://www.nseindia.com/static/market-data/nse-data-policy) · [BSE information products tariff](https://www.bseindia.com/downloads1/Information_Products_Pricing_Sheet.pdf)

**Macro sources:** [BLS API](https://www.bls.gov/bls/api_features.htm) · [BEA developers](https://www.bea.gov/resources/for-developers) · [Fed RSS](https://www.federalreserve.gov/feeds/feeds.htm) · [FOMC calendar](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm) · [RBI RSS](https://www.rbi.org.in/Scripts/rss.aspx) · [MoSPI eSankhyiki](https://esankhyiki.mospi.gov.in/) · [NSE RSS](https://www.nseindia.com/static/rss-feed) · [BSE RSS](https://www.bseindia.com/rss-feed)

**Methodology:** [Google News RSS parameters (reverse-engineered)](https://www.newscatcherapi.com/blog-posts/google-news-rss-search-parameters-the-missing-documentaiton) · [Cloro on Google News RSS](https://cloro.dev/blog/google-news-rss/) · [FiveFilters](https://www.fivefilters.org/2021/google-news-rss-feeds/) · [FiNER-ORD benchmark](https://arxiv.org/html/2302.11157v2) · [FinNLP 2025 NER](https://aclanthology.org/2025.finnlp-1.15/) · [near-duplicate news clustering](https://aclanthology.org/2025.naacl-industry.73/) · [event time vs processing time](https://developer.confluent.io/patterns/stream-processing/event-time-processing/) · [Google Article structured data](https://developers.google.com/search/docs/appearance/structured-data/article) · [AMFI group companies (sector source)](https://www.amfiindia.com/research-information/list-of-group-companies)
