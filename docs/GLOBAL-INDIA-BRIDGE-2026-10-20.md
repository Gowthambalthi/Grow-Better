# Global → India bridge — measured, 2026-10-20

## The question

When America says AI is going down (or oil spikes, or war flares), **which Indian
stocks actually move?** Not opinions — measured on this corpus's own history.

## Method

- **Events:** global news headlines from `data/news/items.jsonl`, categorized
  (`ai`, `oil`, `war`, `fed`, `results`, …) and directioned (UP/DOWN by
  headline text), deduped per category+direction+day → **5,134 events** in the
  learning window (through 2026-05-29; the holdout June→Oct stays untouched).
- **Indian baskets:** built from **NIFTY sector constituents** (real industry
  logic, no survivorship cherry-picking):
  - `it-services`: TCS, INFY, HCLTECH, WIPRO, TECHM, PERSISTENT, LTIM, COFORGE, MPHASIS, KPITTECH
  - `oil-upstream`: ONGC, OIL, MRPL
  - `oil-downstream`: IOC, BPCL, HPCL
- **Measurement:** on each event day, each basket's equal-weight mean **excess
  return vs NIFTY 50** (raw price ratio, corpus OHLC). Reported: n days, mean
  excess, t-stat, and hit-rate **in the direction the headline implies**.

## Gate (what reaches the board / digest)

A basket is attached to a headline theme only if, in the learning window:
**n ≥ 40 event days · |t| ≥ 1.8 · hit-rate ≥ 60% in the headline's direction.**
`data/news/global_bridge.json` stores the per-theme stats; the market study
(`/api/market/story`) reads it back — the study, the board and the Telegram
digest share one measurement.

## Results (learning window, 5,134 events)

| theme | basket | days | mean excess | t | right rate |
|---|---|---|---|---|---|
| **ai_DOWN** | **it-services (8)** | 56 | **−0.51%** | **−2.68** | **68%** |
| **war_DOWN** | oil-upstream (**MRPL alone**) | 40 | **−1.21%** | **−2.79** | **65%** |
| **results_DOWN** | **it-services (8)** | 171 | **−0.20%** | −1.83 | **61%** |

The user's exact hypothesis measures true: **on days US/AI headlines run DOWN,
the Indian IT basket (TCS, INFY, HCLTECH, WIPRO, PERSISTENT, COFORGE, MPHASIS,
KPITTECH) lags NIFTY −0.51% and is right 68% of 56 such days (t = −2.68).**
Every other theme×basket pair fails the gate and stays backdrop-only.

Notably **reversed**: `ai_UP → oil-upstream` is −1.03% (t = −2.27, right 36%) —
when AI news is positive, Indian upstream oil *lags*; the gate's
headline-direction requirement correctly refuses to ship it as an "UP" lean.

## Basket membership is what the corpus actually contains

A basket is measured **only** on symbols with bars covering the learning window.
Several intuitive members are absent or too short:

| member | status |
|---|---|
| TECHM, LTIM | no learning-window bars → it-services = **8 of 10** names |
| ONGC, OIL | no learning-window bars → **oil-upstream is MRPL alone** |
| HPCL | absent → oil-downstream = IOC + BPCL |

The API marks baskets measured on <3 symbols (`nMembers`) and the board/digest
print **"measured on MRPL alone"** — a single-stock relationship is never
presented as a diversified basket.

## Where it surfaces

- **Board** (`final.html`, news tab): `🌍 GLOBAL → INDIA` section — today's
  global headlines mapped to Indian baskets with the measured base rates, or
  explicitly "no measured Indian move (backdrop only)".
- **Telegram digest** (`cronJobs.js`): same section after the per-stock leans,
  identical gate statistics.
- **API**: `GET /api/news/signals` → `global` (verified live on :4000,
  `ai DOWN → it-services, nMembers=8`).
- Future: `strategies/globalNews.js` (planned) — a news-reactive strategy may
  only trade a basket when `global_bridge.json` passes the gate.

## Reproducing

```bash
node docs/measurements/scratch/global_india_study.js   # rewrites data/news/global_bridge.json
node --test test/news.test.js test/researchGuard.test.js test/scanSummary.test.js
```
