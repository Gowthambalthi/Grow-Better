# OpenAlgo Unified News Engine

All news ingestion, processing, financial metric comparison, machine learning scoring, and catalyst alerting engines are consolidated directly in `openalgo/news/`.

> [!NOTE]
> `common/news/*.js` files are lightweight pass-through forwarders (`module.exports = require('../../news/<name>');`) to ensure backwards compatibility with legacy imports while eliminating any possibility of dual-copy mirror drift.

---

## 1. Architectural Overview & Modules

Every news service, harvester, parser, and classifier is modular, self-contained, and exported via [`index.js`](./index.js) (`const news = require('./news');`).

| Module Export | File | Description & Institutional Purpose |
| :--- | :--- | :--- |
| `flash` | [`flashNews.js`](./flashNews.js) | Hot-pool HTTP keep-alive connection to NSE/BSE corporate announcement feeds. Classifies filings into materiality buckets (`RESULTS`, `ORDER`, `RISK`, `CAPITAL`, `CORPORATE_ACTION`, `RATING`, `MANAGEMENT`, `BOARD`, `ROUTINE`). |
| `wire` | [`fastWire.js`](./fastWire.js) | Fast wire poller covering CNBC-TV18, NDTV Profit, Economic Times, and BusinessLine with numerical financial extraction. |
| `ingestion` | [`newsIngestion.js`](./newsIngestion.js) | High-concurrency parallel XML/RSS feed harvester and direction classifier. |
| `financials` | [`financialComparison.js`](./financialComparison.js) | Multi-metric comparative engine: extracts Sales, EBITDA, PAT, Operating Margins (bps), EPS, and Order Book size comparing YoY / QoQ / Old vs New disclosures. |
| `catalyst` | [`preMarketCatalysts.js`](./preMarketCatalysts.js) | Pre-market catalyst prediction, Target/SL calibration, 5-candle pre-run check (anti-chase), penny stock guards, and ML scoring. |
| `alerter` | [`catalystAlerter.js`](./catalystAlerter.js) | 2-burst real-time Telegram trade notification dispatcher with formatted financial bullet points. |
| `store` | [`newsStore.js`](./newsStore.js) | Symbol normalization and tagging across 8,656 NSE/BSE equities, deduplication, and atomic persistence. |
| `signals` | [`newsSignals.js`](./newsSignals.js) | Aggregated news leans, sentiment scoring, and market bridge classification. |
| `moves` | [`newsMoves.js`](./newsMoves.js) | Post-news actual price reaction tracker and intraday velocity measurement. |
| `reaction` | [`newsReaction.js`](./newsReaction.js) | Statistical 1-minute candle event study and probability measurement engine. |
| `google` | [`fastGoogleNews.js`](./fastGoogleNews.js) | Low-latency breaking news harvester via Google News RSS. |
| `watchlist` | [`tomorrowWatchlist.js`](./tomorrowWatchlist.js) | Strictly bounded post-close (15:30 IST to next session 09:15 IST) catalyst watchlist generator with holiday roll-forward and fail-closed gap-down exclusion. |
| `keyIdea` | [`keyIdeaCalls.js`](./keyIdeaCalls.js) | High-conviction news catalyst caller with empirical caveats. |
| `exclusion` | [`filingExclusion.js`](./filingExclusion.js) | Empirical filing exclusion filter; blocks BUY entries on overnight filing gap-downs $\le -1.0\%$ (moderate) and $\le -3.0\%$ (deep, measured delta $-1.29\%$, $t = -7.6$). |
| `capture` | [`filingCapture.js`](./filingCapture.js) | Filing capture, exchange stamp verification, and tape arming. |
| `clean` | [`cleanSubject.js`](./cleanSubject.js) | Normalizes raw exchange subject strings, strips circular SEBI boilerplate, and cleans rationale text. |
| `lean` | [`leanVerified.js`](./leanVerified.js) | Historical lean verification board tracking sample sizes and realized Profit Factors ($PF$). |
| `learner` | [`historicalReactionLearner.js`](./historicalReactionLearner.js) | Empirical drift learner: checks how category & stock historically moved post-news ($n=5,494$ 1m events, $n=8,232$ company events). Boosts runners, penalizes faders. |
| `ml` | [`newsMl.js`](./newsMl.js) | Evaluates a **23-feature vector** using Gradient Boosted Trees trained on 3,319 historical corporate events. See limitations below. |
| `worker` | [`newsWorker.js`](./newsWorker.js) | Dedicated background worker managing polling cycles and memory caches. |

---

## 2. Polling Cadence, Warm Latency & Cold-Start Benchmark

- **Network Polling Cadence**: Dual-exchange and wire endpoints poll at a steady 2-second wire interval with persistent HTTP keep-alive sockets to avoid rate limits while ensuring freshness.
- **Warm In-Memory Latency (Benchmarked)**:
  Measured via [`scripts/benchmark_news_latency.js`](../scripts/benchmark_news_latency.js) across 1,000 warm iterations covering full catalyst prediction, YoY/QoQ financial comparison, 23-feature ML vector scoring, and watchlist grading:
  - **Median ($p50$)**: $0.064\text{ ms}$
  - **$p90$**: $0.086\text{ ms}$
  - **$p95$**: $0.105\text{ ms}$
  - **$p99$**: $0.274\text{ ms}$
  - **Mean**: $0.070\text{ ms}$ (maximum single spike $0.558\text{ ms}$)
- **Cold-Start Latency**:
  On an uninitialized process reading disk caches, initial V8 module compilation takes $\sim 139\text{ ms}$ and first disk I/O reads of daily bars / corpus files take $\sim 50\text{ ms}$ ($\sim 189\text{ ms}$ total cold start). "Sub-millisecond" execution applies strictly to warm in-memory calls.

---

## 3. Empirical Rigor & Statistical Gating

> [!IMPORTANT]
> **No Bare News Edge ($PF = 0.89$, n=19,241)**:
> Across an empirical walk-forward study of **19,241 corporate announcement events** across 88 trading sessions (documented in [`docs/NEWS-KEY-IDEA-AUDIT-2026-10-24.md`](../docs/NEWS-KEY-IDEA-AUDIT-2026-10-24.md) and persisted in [`data/news/lean_walkforward.json`](../data/news/lean_walkforward.json)), entering trades unguided at 09:15 open based purely on news sentiment produced an expectancy of $-0.081\%$ per trade and a sub-1.0 Profit Factor ($PF = 0.8866 \approx 0.89$).
>
> Because `leanVerified.summary().tradeable` is `false` ($PF < 1.20$), watchlist items are labeled as non-tradeable watch candidates:
> - `WATCH_LONG_UNVALIDATED` (Tier A: Results/Order beats)
> - `WATCH_SHORT_UNVALIDATED` (Tier A: Results miss/Risk)
> - `WATCH_MODERATE_LONG` / `WATCH_MODERATE_SHORT` (Tier B)
> - `C_WATCH` (Neutral / Low conviction)
> All entries carry `tradeable: false`.

### Precedence Rules
1. **Risk Veto Rule**: Any severe `RISK` filing (penalties, loan defaults, NCLT, insolvency, regulatory notices) in the overnight window vetoes concurrent or subsequent bullish filings for that symbol, neutralizing the grade to `C_WATCH`.
2. **Precedence Hierarchy**: `Risk Veto Rule > Chronological Recency > Base Catalyst Bias`.

### Fail-Closed Execution Rules
1. **Mandatory 09:30 Pricing**: `getSymbolGrade()` requires `openPrice` and `prevClose` for any LONG setup. If omitted, the engine fails closed to `grade: 'REFUSE_BUY'` (`MISSING_OPEN_PRICE`). There is no bypass.
2. **Gap-Down Exclusion Rule (`filingExclusion.js`)**: If a stock filed post-close and gaps down $\le -1.0\%$ (moderate) or $\le -3.0\%$ (deep), long entries are refused (`REFUSE_BUY`). Empirical research measured a $-1.29\%$ post-open underperformance ($t = -7.6$) for deep gap-downs.
3. **Stale Session Guard**: If the watchlist file on disk is from a prior trading session, `getSymbolGrade()` returns `stale: true`, `tradeable: false`, and **omits `grade` entirely** (`grade: undefined`) to prevent stale calls from being executed.

---

## 4. Machine Learning Limitations & Out-of-Distribution Caveats

The 23-feature gradient boosted tree model ([`newsMl.js`](./newsMl.js)) has specific production discrepancies compared to training:

1. **Constant Zero Factors**: `mkt5` and `mktVol20` are set to `0` in production because index-level historical series are not queried on the real-time path.
2. **Pre-Open Zero Gap**: `gapMove` was one of the model's highest-gain features during training. Before 09:15 open, realized gap does not exist, so `gapMove` is passed as `0`. Pre-open scores are strictly **out-of-distribution approximations** (`isOutOfDistribution: true`).
3. **Out-of-Sample Performance**: In the production walk-forward replay (`data/news/lean_walkforward.json`), ML high-conviction predictions performed **worse** than the unguided base rate:
   - Base lean win rate: $40.3\%$ ($PF = 0.89, n=19,241$)
   - ML high-conviction win rate: $36.4\%$ ($PF = 0.79, n=3,787$)
   ML scores are informational only and never override risk exclusions or price confirmation rules.

---

## 5. Empirical Historical Reaction Learner ("Learn from Old: Moved More vs Faded")

Rather than relying on naive sentiment or uncalibrated ML predictions, the system directly queries empirical post-news drift distributions across multi-year NSE data:

1. **Category Post-News Reaction Table** ([`data/news/reaction_stats.json`](../data/news/reaction_stats.json), $n=5,494$ 1-minute events):
   - Measures median % price move over 30m, 60m, 120m horizons and exact $t$-statistic.
   - Identifies whether the market follows or mean-reverts the headline:
     - `results | UP`: $n=2,559$, 60m move is $-0.185\%$ ($t = -6.83$, $39.3\%$ up) $\rightarrow$ **Fades intraday**.
     - `deals | UP`: $n=647$, 60m move is $-0.288\%$ ($t = -6.53$, $34.0\%$ up) $\rightarrow$ **Fades intraday**.
     - `oil | UP`: $n=73$, 120m move is $+0.435\%$ ($t = +5.71$, $82.2\%$ up) $\rightarrow$ **Positive expansion runner**.
     - `ceo | DOWN`: $n=361$, 60m move is $-0.236\%$ ($t = -4.65$) $\rightarrow$ **Downside drift holds**.

2. **Per-Company Empirical Move History** ([`data/news/company_moves.json`](../data/news/company_moves.json), $n=8,232$ events across 722 NSE stocks):
   - Measures exact historical win rate, mean move, and market-adjusted abnormal return for each ticker:
     - **Proven Runners**: e.g., `VBL` ($n=21$, $61.9\%$ positive, mean $+1.140\%$, abnormal $+0.437\%$), `ADANIPORTS` ($n=27$, $66.7\%$ positive, mean $+0.686\%$, abnormal $+0.690\%$), `HINDZINC` ($n=25$, $64.0\%$ positive, mean $+0.858\%$, abnormal $+0.969\%$).
     - **Proven Faders / Dumps**: e.g., `COCHINSHIP` ($n=24$, $33.3\%$ positive, mean $-1.002\%$, abnormal $-0.990\%$), `SKFINDIA` ($n=24$, $45.8\%$ positive, mean $-1.686\%$, abnormal $-1.533\%$), `BHEL` ($n=21$, $42.9\%$ positive, mean $-0.992\%$).

3. **Dynamic Conviction Calibration**:
   - **Moved More (Runners)**: Boosts buy conviction ($+5$ to $+15$ confidence points), tags `🚀 HISTORICAL RUNNER`, and reports exact empirical evidence.
   - **Moved Less / Faded (Faders)**: Penalizes conviction ($-10$ to $-25$ points), tags `⚠️ HISTORICAL FADE (DO NOT CHASE)`, refuses unguided execution (`tradeStatus: 'HISTORICAL_FADE'`), and protects traders from bull traps.
   - **Active Tape Discovery Override**: Confirmed live tape thrust ($\ge 0.15\%$ 1m or $\ge 0.30\%$ 5m) overrides category fade, preserving execution with strict trailing stop guidance.
