# The news lane — why it looked dead, and what a flash feed is actually worth

> **CORRECTION (2026-10-24).** The fade this document describes is **not news-specific**
> and is **not tradeable**. It was re-measured against a gap-matched control with every
> filing session excluded: in the tradeable bands the filing delta is +0.05% (t=2.2) and
> +0.001% (t=0.00) — i.e. a filing stock fades exactly as much as an ordinary gap-up. The
> residual ORDER/BOARD fades that looked news-specific do not survive an out-of-sample split.
> The one thing that *is* news-specific is the opposite effect: **a deep gap-down after a
> filing does not bounce** (delta −1.29%, t=−7.6, 875 events over 431 symbols and 191 days,
> both halves of the sample negative). Read this document as a record of how the lane was
> built and how fast it delivers, not as evidence for a fade edge. The authoritative
> statement is `docs/NEWS-KEY-IDEA-AUDIT-2026-10-24.md`.

*Measured 2026-10-21 on this machine, against the live endpoints. Every number below
came from a script in this repo; none of it is an estimate.*

---

## 1. The complaint, restated as a measurement

"News is not working correctly and it's not getting flash news."

Both halves are true, and they are the same problem: the store was filled by an
**archive query wearing the clothes of a wire**.

`scripts/newsHarvest.js` asks Google News RSS `"Q2 results" after:2026-10-01 before:2026-11-01`.
That is a *relevance-ranked search over a month*, not a recency feed. Measured on the
current-month query:

| What was checked | Measured |
| --- | --- |
| Age of the NEWEST item in a current-month "Q2 results" query | **129 minutes** |
| Median age of that query's 100 items | **94 hours** |
| Items in a day's harvest that named an NSE stock at all | **17 of 146** |
| Items that were US earnings ("SS&C (SSNC)", "PulteGroup") in an India product | **present, repeatedly** |

No polling interval fixes this. Asking a search engine "what did the month say" every
30 seconds returns the same month, ranked the same way. That is why the panel could show
"nothing new since last close" while the market was moving — and why the table in the
screenshot reads like a museum rather than a wire.

The Google-News store is still useful, but it is an **archive**: it answers "what has been
written about this theme", which is the right input for a study and the wrong input for a
trade. It has been kept, and it is no longer the only lane.

---

## 2. Where an Indian flash feed actually lives

**NSE corporate announcements.** `https://www.nseindia.com/api/corporate-announcements`.

Each row carries the ticker, company name, the exchange's own filing subject, a link to
the PDF, and a timestamp **to the second** (`21-Oct-2026 13:27:25`, IST). Measured
behaviour of the endpoint on 2026-10-21:

| Property | Measured |
| --- | --- |
| Cold fetch, single poll | **282 ms** |
| Warm fetch (connection reused) | **44 ms** |
| Rows per poll | 20 (newest first) |
| `from_date`/`to_date` month request | **17,127 rows for Sep 2026**, 12,702 for Jan 2026 |
| Distinct tickers in one month | **2,359** |
| Rows for the whole 2025-06 → 2026-10 backfill | **254,386**, in 102 seconds |
| Cost | free, no key, no login |

This is the exchange's own dissemination feed — the same source the broker terminals
read. It is the only thing on this machine that can say *"a filing landed four seconds
ago"* and be telling the truth.

**What was NOT used, and why:**

- *Paid vendors* (Truedata, GlobalDataFeeds, Sensibull) — the free exchange feed already
  carries the full text and the timestamp, so a subscription buys speed in the
  sub-second range that this product cannot act on anyway.
- *Twitter/X, Telegram tip channels* — unverifiable provenance. A trade placed on a
  forwarded headline with no filing behind it is a rumour trade with extra steps.
- *Scraping broker news tabs* — same filings, one hop later, and tied to a session.

---

## 3. What was built

| File | What it does |
| --- | --- |
| [common/news/flashNews.js](../common/news/flashNews.js) | Polls NSE, normalises each row into the store's vocabulary, classifies **materiality**, records `firstSeenAt` next to the exchange stamp so **lag is measured, not claimed**. |
| [scripts/flashHarvest.js](../scripts/flashHarvest.js) | Backfills the archive month by month into `data/news/flash_history.jsonl`, resumable, deduped on the exchange's `seq_id`. |
| [docs/measurements/scratch/flash_study.js](measurements/scratch/flash_study.js) | The event study — what the stock did after the filing, against a time-of-day-matched baseline and against a no-news control. |
| [Server.js](../Server.js) — `/api/news/flash` | The endpoint. Public read-only, returns items, materiality counts, and the measured latency. |
| [public/news.html](../public/news.html) | A **Flash** card at the top of the page, polling every 25s, with the latency printed under it. |

Polling cadence: **20 s while the session is open, 5 min outside it**. The exchange
publishes continuously through the day; a minute of lag is the difference between trading
a filing and reading about one.

### Classification is not decoration

Two bugs were caught by looking at the first live poll rather than by testing:

1. A routine *"Certificate under SEBI (Depositories and Participants) Regulations"* was
   stamped **RISK**, because the pattern matched the word `SEBI`. The regulator's name is
   context; only its *actions* are risk. Fixed: `RISK` now needs penalty / show-cause /
   investigation / insolvency / NCLT language.
2. An *"Analysts/Institutional Investor Meet"* was stamped **RESULTS**, because the free
   text says "…to discuss the financial results". Fixed: **the exchange's own subject line
   outranks its free text** — a routine subject is final, and the text only votes when the
   subject is generic ("Press Release", "General Updates").

After the fix, over the full 254,386-row archive: 40% ROUTINE, 33% OTHER (generic
subjects like "General Updates" that were never reclassified), 7.1% RESULTS, 5.2%
MANAGEMENT, 4.6% CORPORATE_ACTION, 3.7% BOARD, 2.7% CAPITAL, 1.5% RATING, 1.2% ORDER,
0.6% RISK. Run `flashNews.reclassify()` after any pattern change — it rewrites the stored
buckets and prints before/after counts, so the fix is checkable (`test/flashNews.test.js`
pins each of the three bugs above).

---

## 4. The measurement that decides whether any of this is tradeable

109,631 filings on 995 tickers that have 1-minute bars (of 138,552 in scope). Entry is
the **close of the first 1-minute bar that ends at or after the filing** — the first price
someone reading the feed could actually have traded. Never the bar the filing landed
inside.

### 4a. Intraday filings — the reaction fades

Excess return over the *same stock at the same 15-minute slot* (so the open's violence
and the afternoon's drift are removed):

| Bucket | n | +5m | +15m | +30m | +60m | t(60m) |
| --- | --- | --- | --- | --- | --- | --- |
| ROUTINE | 18,240 | −0.00% | −0.04% | −0.13% | **−0.14%** | −12.6 |
| OTHER | 12,225 | +0.03% | −0.00% | −0.08% | −0.09% | −6.1 |
| RESULTS | 2,148 | +0.02% | −0.09% | −0.17% | **−0.19%** | −2.9 |
| CORPORATE_ACTION | 1,752 | +0.02% | +0.00% | −0.09% | −0.10% | −3.0 |
| BOARD | 1,105 | −0.04% | −0.14% | −0.32% | **−0.36%** | −5.0 |
| MANAGEMENT | 1,065 | +0.04% | −0.06% | −0.17% | −0.19% | −3.3 |
| ORDER | 684 | +0.15% | +0.10% | −0.05% | −0.16% | −2.4 |

The `t` column is large only because `n` is large. **The magnitude is 12–35 basis
points, and a round trip in these names costs more than that.** The direction is
unambiguous, though: an intraday filing is followed by *underperformance*, not strength.

### 4b. Chasing the pop loses — the first five minutes predict the reverse

| Bucket | after a +5m move: rest of the hour | still up | after a −5m move: rest | still down |
| --- | --- | --- | --- | --- |
| ROUTINE | −0.15% | 38% | −0.05% | 56% |
| RESULTS | −0.26% | 40% | −0.10% | 55% |
| MANAGEMENT | −0.34% | 35% | −0.06% | 51% |
| ORDER | −0.22% | 31% | −0.39% | 70% |
| BOARD | −0.24% | 40% | −0.31% | 61% |

In **every** bucket, a filing pop gives back part of itself within the hour, and only
31–41% of pops are still up at the end of it. Buying the reaction is a losing trade.
(This is also the shape of plain midcap intraday mean-reversion, which is why §4c exists.)

### 4c. The only place the filing itself adds anything

After-hours filings (the large majority — most companies file between 17:00 and 23:59),
next session's open-to-close, by the size of the overnight gap, **against the same bands
over all 400,000+ sessions in the same tickers with no filing required**:

| Overnight gap | filing n | filing O2C | control n | control O2C | delta | t |
| --- | --- | --- | --- | --- | --- | --- |
| ≤ −3% | 614 | +2.18% | 2,347 | +1.62% | **+0.56%** | 3.2 |
| −3% … −1% | 4,440 | +0.38% | 16,234 | +0.27% | +0.11% | 2.6 |
| −1% … −0.3% | 12,625 | −0.05% | 39,041 | +0.02% | −0.07% | −3.3 |
| flat (\|gap\| < 0.3%) | 28,084 | −0.14% | 100,130 | −0.14% | −0.00% | −0.1 |
| +0.3% … +1% | 17,852 | −0.23% | 69,304 | −0.25% | +0.01% | 0.7 |
| +1% … +3% | 6,243 | −0.29% | 26,944 | −0.29% | −0.00% | −0.1 |
| **≥ +3%** | 843 | **+0.35%** | 4,028 | **−0.42%** | **+0.77%** | 5.0 |

**Read the `delta` column, not the return column.** It says:

- Ordinary gaps — the +0.3% to +3% band that is most of the tape — behave **identically**
  with and without a filing (delta ≈ 0.00, t ≈ 0). The fade is a property of *gaps*, not
  of *news*. Any strategy built on "sell the news pop" is really a gap strategy that would
  fire on days with no news at all.
- The tail is different. A filing that gaps a stock **≥ +3%** sees the next session hold
  **+0.35%** open-to-close where a comparable no-news gap *loses* 0.42%. A filing that
  gaps it **≤ −3%** bounces 0.56% more than a comparable no-news gap-down.

That is the whole edge: **it is not in the news, it is in the news plus a violent gap.**
And it is small — 35–78 bps — so it only survives if the execution is clean.

---

## 5. So how do you trade it

**As a trigger: no.** The feed does not tell you to buy. Intraday reactions fade, pops
get sold, and the median filing is routine paperwork.

**As a filter and a clock: yes**, and this is what it is wired up for:

1. **Never enter on the filing.** The entry is the next bar's close at the earliest.
   §4b is the measurement that forbids chasing.
2. **Order by materiality, not by arrival.** RESULTS / ORDER / RISK first — the card
   does this, and it is why those buckets exist.
3. **The actionable window is after the close.** Most filings land at night, so the
   decision is a *next-morning* decision: at 09:15, a stock with a qualifying filing and
   a **≥ 3% overnight gap** is the setup with a measured, positive delta. Everything in the
   ±1% zone is noise with a story attached.
4. **Do not treat "the news moved it" as information.** §4c says the same move happens
   without news. The filing narrows *which* gapped names to look at, it does not create the
   move.
5. **Do not attach this to a live order path yet.** The tail bands are the only positive
   deltas and they carry the most slippage. The next step is a paper-traded forward test of
   rule (3) over the next few weeks of live flash rows — not a bigger backtest.

---

## 6. Honest limits

- **The tail result is untested forward.** 843 + 4,028 events over 16 months is one
  regime. Upper-circuit names and thin midcaps dominate ≥3% gaps, and that is exactly
  where fills are worst.
- **115,834 of 254,386 filings (46%) were dropped** because the ticker has no 1-minute
  bar file. The study covers 995 of 2,359 tickers. The bias is toward liquid names, so
  the measured effects are, if anything, *easier* to trade than the truth.
- **Latency is measured, not asserted.** `latencyStats()` reports median and p95 of
  *exchange stamp → first seen by this process*, and it **excludes backlog rows** filed
  before polling began — otherwise a cold start reports the age of a backlog as dispatch
  lag. On the first run of a fresh process it honestly says "only backlog so far".
- **A filing is not a signal.** This lane classifies and measures; it does not place
  orders, and it is not in any strategy's entry path.
- **The archive lane is unchanged.** Google News still feeds `/api/news`, and it is still
  date-only for historical items. It is a research input. It was never a wire, and now it
  is not presented as one.

---

## 7. Reproduce

```bash
# 1. Backfill ~16 months of filings (102s)
node scripts/flashHarvest.js --from=2025-06 --to=2026-10

# 2. Run the event study (~4 min, needs the 1m corpus)
node --max-old-space-size=4096 docs/measurements/scratch/flash_study.js --json=data/news/flash_study.json

# 3. Look at the live lane (server polls it 20s during the session)
curl -s 'http://127.0.0.1:4000/api/news/flash?minutes=360'
```
