# OR1 — SHADOW VALIDATION SPEC (FROZEN)

**Mechanism:** OR1 — **O**pening-**R**ange imbalance → continuation (renamed from the earlier
handle "I1" to avoid collision with the older `research/i1Stages.js` = `I1_TREND_PULLBACK_CONTINUATION`).

**Status:** NOT historically validated. Promising enough for frozen unseen-session shadow
collection. Historical calibration (labels only; logic unchanged): 17 usable sessions, 79 trades,
net exp **+13.03 bp** @7 bp, but session-block CI **[−22.75, +34.24]** and tail-dependent
(top-10 = 57% of gross profit).

> **Rename is label-only.** `or1_frozen.py` reproduces the tested trade counts exactly
> (2026-09-15 → 11, 09-18 → 7, 09-29 → 3), proving the parameters are byte-identical.

## Frozen definition (must never be edited)

Implemented in [`or1_frozen.py`](or1_frozen.py); its sha256 is recorded in every journal row.
Current sha256: `d3941c1798407a35af694f6ab7c4b3f2923836ea572f7242d5da81e7351c5eed`.

| element | frozen value |
|---|---|
| opening range (OR) | 09:15–09:45 IST |
| OR quartile | close in top/bottom 25% (`frac >= 0.75` long / `<= 0.25` short) |
| volume imbalance | signed opening volume >= 60% one-sided |
| range threshold | `OR_range >= 0.35 × trailing median daily range` |
| turnover threshold | point-in-time mean daily turnover >= 25 Cr |
| pullback | no 5m close back inside OR |
| trigger | new 5m extreme beyond the breakout bar (>= 2 bars after breakout) |
| entry | next 1m bar open |
| target / stop | entry ± 1.0 × OR_range / OR midpoint |
| time exit | 15:00 |
| new-entry cutoff | no new entries after 14:50 |
| intrabar | STOP assumed first |
| independence | one signal per symbol per session |

**No OR1b. No tuning after any daily result.**

## UNSEEN-SESSION CHECKPOINTS (frozen)

| checkpoint | sessions | rule |
|---|---|---|
| FIRST | **40** complete unseen sessions | PASS → proceed toward 80 only if the pre-declared rule allows; INCONCLUSIVE → proceed toward the fixed 80 only; FAIL → **close OR1 immediately** |
| SECOND | **80** complete unseen sessions | **terminal.** Must resolve to **PASS** or **CLOSE**. No extension beyond 80 |

`PASS` requires all of: mean session net exp > 0, session-block bootstrap 95% CI lower > 0,
positive-session % >= 60, aggregate net exp @10 bp > 0.

## What counts as evidence

The statistical unit is the **trading session**, not the trade. Reported per session and in
aggregate: session-block bootstrap CI, positive-session %, mean/median session P&L, raw P&L,
NIFTY-beta-adjusted/residual P&L, net PF, net expectancy, max drawdown, symbol concentration,
top 1/5/10% contribution, cost sensitivity (3/7/10 bp), one-position-at-a-time and deduplicated
results. Raw trade count is **not** treated as independent evidence.

## Daily data ingestion ([`daily_shadow.py`](daily_shadow.py))

Run once after the close:

1. determine the latest **completed** trading session;
2. check freshness — if the corpus is **more than one trading day behind**:
   **`DATA STALE — SHADOW VALIDATION NOT CURRENT`** (never silent);
3. obtain the session's 1m data via `node scripts/fetchSessionOhlcv.js --day=…` (same source as
   the corpus), unless `--no-fetch`;
4. validate: the session must be over **and panel-comparable**;
5. update the point-in-time corpus and record OR1;
6. append the session row and print status.

**Completeness guard (FROZEN before any unseen session was recorded; never adjusted):** a session
is recorded only if **at least 90% of THAT SESSION'S point-in-time OR1-ELIGIBLE symbols** have
complete 1m bars reaching **15:00** (and >= 200 bars each). The denominator is the **PIT eligible
universe**, not the whole panel — e.g. eligible 580 → required `ceil(0.90 × 580) = 522`.
No mid-session evaluation.

> The earlier draft used `0.8 × median panel symbols ≈ 822`, which is the **wrong denominator**
> for OR1 (a small subset of the panel is ever eligible to trade). That rule is superseded by the
> 90%-of-PIT-eligible rule above, frozen now.

## Fetcher 400-symbol cap — INVESTIGATION (requirement 2)

| question | finding |
|---|---|
| source universe | filenames in `data/ohlcv_1m/*.json` (via `backtest/phase5Preflight.loadCorpus`) |
| ordering | **alphabetical** filename sort |
| why capped at 400 | `MAX_SYMBOLS = argv.includes('--all') ? 0 : (Number(arg('symbols',0)) || 400)` in `backtest/phase5Preflight.js`; `loadCorpus()` does `files.slice(0, MAX_SYMBOLS)` |
| uses the 2026-09-30 snapshot? | not directly — it lists corpus files. But the corpus itself was built from the snapshot symbol set |
| look-ahead? | yes, informally: an **arbitrary alphabetical slice** (360ONE…HINDZINC), i.e. a selection unrelated to the session and to tradability |
| matches the PIT OR1 eligible universe? | **NO** — it is neither PIT-scoped nor OR1-eligible; only 293/400 of the 10-01 attempts even returned data |

**Repair (ingestion layer only; OR1 untouched):** a shadow-specific ingester
[`or1_ingest.js`](or1_ingest.js) fetches **1m data for an explicit symbol list** — the session's
PIT-eligible OR1 universe — from the same Angel `ONE_MINUTE` endpoint and IST normalisation as the
corpus, merging additively. `daily_shadow.py` passes `ps.eligible(day)` to it, so the daily fetcher
now retrieves exactly the PIT-eligible OR1 universe. Production `scripts/fetchSessionOhlcv.js` is
**not modified**.

## 2026-10-01 backfill — DECISION

- The tick tape contains 2026-10-01 but the 1m corpus ended 2026-09-30.
- **Investigated:** `scripts/fetchSessionOhlcv.js --day=2026-10-01` fetches from the **same**
  Angel ONE_MINUTE endpoint and the **same** IST normalisation as the rest of the corpus, so the
  data is provenance-consistent and safe.
- **Result:** partially backfilled. Pass 1 → 173 symbols; pass 2 → **293 symbols** (all reaching
  15:00). Beyond that, 403 token/throttle errors dominate and the fetcher's universe is capped at
  **400 symbols** — far below the dense panel (~1000).
- **Decision (documented before counting):** 2026-10-01 is **NOT counted** as an unseen OR1
  session. It is a **partial panel** (293 < required 822). It was not used in OR1 discovery, so it
  *may* count as unseen **only if** coverage can be raised to panel parity. The partial candles are
  retained (additive); the day remains **backfillable-pending**.

## 2026-10-05 (today)

Do **not** count today unless the complete 1m session is captured. After the close, run
`daily_shadow.py`; it will verify completeness and panel parity, and record only if both hold.
No mid-session evaluation.

## Tick tape

Today's tick tape stopped ~09:33 and is **incomplete** — it must **not** be used as a scalp
validation day. **AR1 remains DIAGNOSTIC ONLY**; not restarted, definition unchanged.

## Point-in-time universe ([`pit_universe.py`](pit_universe.py))

Standard research layer. Every day's OR1 eligibility uses **only information available before that
day**. No 2026-09-30 turnover snapshot backward. Each journal row records
`universe_version` (hash of the eligible set + the prior-session basis) and `universe_size`, so the
exact universe used is auditable per session.

## Quote logging ([`or1_quote_logger.py`](or1_quote_logger.py))

The live app exposes **best-5 bid/ask prices** via `GET /api/instruments/quote` (depth.buy/sell)
and the websocket feed parses `bestBids`/`bestAsks`. A lightweight, read-only logger samples
best bid/ask for the OR1 eligible universe during market hours into
[`or1_quotes.jsonl`](or1_quotes.jsonl), for later join to OR1 entry/exit timestamps.

**It cannot change OR1 and places no orders.** If the server is not running, no quotes are
captured and results remain on the **estimated** execution model (last price + Corwin–Schultz
half-spread) and are marked as such.

## Post-market pipeline (requirement 3)

`daily_shadow.py` performs, in order, after a complete NSE session:
1. resolve the latest **completed** trading session;
2. report freshness; print `DATA STALE — SHADOW VALIDATION NOT CURRENT` when > 1 trading day behind;
3. **obtain full 1m data** for the session's PIT-eligible OR1 universe via `or1_ingest.js`;
4. **validate completeness** — >= 90% of that session's PIT-eligible symbols through 15:00;
5. update the point-in-time corpus (trailing baselines recomputed from prior sessions only);
6. record OR1 and append the immutable session row (with coverage + universe version);
7. print status.

> Requirement 3 arrived **truncated** after "→ validate completeness"; steps 5–7 above are the
> natural completion of the pipeline already specified in the previous correction, and no further
> items were received. If more steps were intended, send the remainder and they will be added.

## Commands

```bash
python research/shadow/daily_shadow.py            # fetch + validate + record + status
python research/shadow/daily_shadow.py --no-fetch  # offline status
python research/shadow/or1_shadow_status.py        # checkpoint / decision
python research/shadow/or1_quote_logger.py --minutes=390 --interval=30
```

## Final status (infrastructure work)

```
OR1 SHADOW STATUS
  complete unseen sessions      : 0 / 40  (FIRST); 0 / 80 (TERMINAL)
  completeness rule             : >= 90% of the session's PIT-ELIGIBLE symbols through 15:00 (frozen)
  missing / backfillable        : 2026-10-01 (168/531 complete of 590 eligible -> NOT recorded;
                                  backfillable-pending via or1_ingest.js)
                                  2026-10-02, 2026-10-05, 2026-10-06 (pending, fetchable via PIT ingress)
  fetcher selection             : repaired -> PIT-eligible universe (no alphabetical 400 cap)
  latest recorded date          : none yet (calibration ends 2026-09-30)
  data freshness                : DATA STALE — SHADOW VALIDATION NOT CURRENT
                                  (corpus comparable-latest 2026-09-30, 4 trading days behind)
  quote availability            : endpoint + feed expose bid/ask PRICES, but no server running
                                  now -> no quotes captured -> ESTIMATED execution model
  point-in-time universe        : active; per-session version + basis recorded

AR1
  status                        : DIAGNOSTIC ONLY (4 tick days, estimated execution; not promoted)
  today's 09:33 tick tape       : incomplete -> excluded
```
