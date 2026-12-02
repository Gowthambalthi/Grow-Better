# LIQUIDITY SWEEPS on the scalping page — 2026-10-29

**What it answers:** which *liquid* stocks are sitting on — or have just swept — a level the market
has actually tested, and how loud the move through it was.

It is a **view over the tape**. It places nothing, arms nothing, and is not fed into any entry rule.
Nothing here claims an edge; the numbers below are counts and latencies, not returns.

---

## The two states, kept separate

| state | meaning |
|---|---|
| `SWEPT` | a bar **pierced** the level and **closed back** through it — a stop-run that already happened |
| `AT_LEVEL` | price is **within 15 bps** of a tested level and the current bar is doing real volume |

An approach is not a sweep. Collapsing them would report anticipation as confirmation.

## What counts as a level (the correction that mattered)

The first version used the range's own high/low as the level. On one day of real tape that flagged
**78 of 358 liquid names** — 21% of the market — because a trending stock is *always* at its own
recent high, and that high was never a level anyone defended.

A price is liquidity only if the market has **already reacted** there, so a level now requires
`MIN_TOUCHES = 2` bars within `TOUCH_TOL_BPS` of it. The tolerance was measured, not guessed:

| touch tolerance | 11:30 tape | 15:30 close |
|---|---|---|
| 10 bps | 26 of 358 | 78 |
| 5 bps (**chosen**) | 21 | 78 |
| 3 bps | 18 | 76 |

The close inflates every tolerance (closing prints pile onto the extremes) — which is one more reason
the panel is a session tool.

## The volume gate — the part the owner asked for

| rule | value | why |
|---|---|---|
| day turnover | ≥ **₹1 crore** | below this a "sweep" is thin-book noise, not a defended level |
| sweep bar volume | ≥ **1.5×** the median of the bars that formed the level | otherwise the same level is "swept" dozens of times by 100-share prints |
| price floor | ≥ ₹30 | matches the rest of the scalping board |
| lookback | 30 bars | visible on the chart, still today's liquidity |
| freshness | sweep within the last 3 bars | a stop-run from twenty minutes ago is history |
| tape freshness | newest bar ≤ **10 min** old | see below |

## A stopped tape is not a signal

Measured on the running engine after the 17:40 close: with the last bars carrying no trades, the
lookback's median volume collapsed towards zero and RVOL printed **1529×, 802×, 325×** while every
price sat exactly on its own range high (0 bps, 30 touches). Those rows were arithmetic on an empty
tape.

Two floors stop it, both tested:
- the lookback's median volume must be ≥ `MIN_MED_VOL` (50 shares/bar);
- the newest bar must be ≤ `MAX_BAR_AGE_MIN` (10 min) old — enforced only when `nowMs` is supplied,
  so a replay can still test any historical slice.

## Where it runs

| piece | file |
|---|---|
| detector + gates (pure) | `strategies/orderflow/liquiditySweep.js` |
| attached to the board payload | `liveMinuteEngine.getScalpingBoard()` → `liquiditySweeps` |
| light endpoint (panel polls this, 6 s) | `GET /api/scalping/sweeps` in `Server.js` |
| the panel | `public/scalping.html` → `#sweepBar` |
| tests | `test/liquiditySweep.test.js` — **11/11** |

`/api/scalping/sweeps` answers in ~54 ms and returns a `funnel` so a zero is explained rather than
assumed: `{symbols, withBars, liquid, maxBars, emptyBars}`. A zero with `withBars: 0` means the
engine has fewer than 31 bars (it just booted, or the tape is stopped); a zero with `liquid: 0`
means the volume gate excluded everything.

## Verified / not verified

**Verified**
- 11/11 unit tests: pierce-and-reject both sides, breakout rejected, quiet name rejected, illiquid
  name rejected, trending high rejected, stopped tape rejected, ranking + cap.
- Live endpoint after the close: **0 rows**, funnel `{symbols: 936, withBars: 0, maxBars: 1}` — the
  staleness guard doing its job.
- Panel renders on `public/scalping.html` (147 px, empty state explains itself, universe 1090).

**Not verified**
- The **intraday population size**. Today's tick file only retains a tail from 14:56 IST, so there
  was no ≥31-bar slice ending mid-session to replay; the 11:30 and 14:00 replays returned 0 simply
  because no bars existed that early. Watch it tomorrow morning — after 09:46 the lookback is full.
- **Any edge.** Whether a sweep here precedes a move worth 12.5 bps round-trip is unmeasured. If it
  is ever traded, it needs the same protocol as everything else: pre-registered rule, date-split
  out-of-sample, ≥100 gated trades, costed at the measured toll.

## Related repair

`public/js/scalping-app.js` declared `isPennyOrLowVolume` inside one `useMemo` and called it from the
next, so the dashboard went **blank** whenever the board returned fewer than five movers. Hoisted to
module scope; cache-buster `?v=20261029_1742b`. Without this the sweep panel had no page to sit on.

---

# Does it pay? — measured on four sessions

`scripts/sweepStudy.js` replays the **same detector** over the raw tick files, enters at the **next
bar's open** (never the sweeping bar's close), exits at a fixed horizon with no stop and no target,
and charges **12.5 bps** round trip. Direction is the one the sweep implies: a run above the highs is
a SHORT, a run below the lows is a LONG.

```
node scripts/sweepStudy.js --days=2026-10-26,2026-10-27,2026-10-29 --horizons=10,15
node scripts/sweepStudy.js --days=2026-10-28 --horizons=5,10,15,30
```

### 2026-10-28 — 893 liquid symbols

| hold | n | win% | mean gross | **mean NET** | median NET |
|---|---|---|---|---|---|
| 5 min | 1695 | 22.4 | −0.6 | **−13.1** | −12.5 |
| 10 min | 1662 | 28.2 | −0.9 | **−13.4** | −12.5 |
| 15 min | 1601 | 30.5 | −2.3 | **−14.8** | −12.1 |
| 30 min | 1505 | 32.8 | −4.7 | **−17.2** | −13.6 |

### 2026-10-26 + 27 + 29 — 501 / 853 / 927 liquid symbols

| hold | n | win% | mean gross | **mean NET** | median NET |
|---|---|---|---|---|---|
| 10 min | 3743 | 31.0 | +0.1 | **−12.4** | −11.3 |
| 15 min | 3630 | 35.1 | +0.1 | **−12.4** | −10.6 |

**Control** (same direction, bars with no sweep): **−2.6 bps** on 10-28 and **−0.5 bps** on the other
three days. A sweep's gross expectancy is statistically the same as an arbitrary bar in its own
direction: **it carries no directional information.**

### The obvious rescue, tested and rejected

Loud sweeps only (RVOL ≥ 3×), 3 days, 15-minute hold: n = 1806, mean gross **0.0 bps**, mean net
**−12.5 bps**. Louder does not mean informative.

### By side (3 days, all horizons pooled)

| trade the sweep implies | n | mean net |
|---|---|---|
| swept highs → SHORT | 3904 | −14.6 bps |
| swept lows → LONG | 3469 | −10.0 bps |

Both directions lose; the long side loses less because the sample drifted up, not because the signal
works.

## Verdict

**Not tradeable as a directional entry.** Gross expectancy is ~0 bps over ~5.4k events across four
sessions, so no exit rule can manufacture an edge — it can only reshape the distribution — and the
12.5 bps toll turns ~0 into −12 to −17 bps every time.

The panel stays as **context**: it tells you a level was defended or taken, which is useful beside a
call that already exists. It must not become an entry trigger on its own.

## Layout fix (same evening)

The panel was `position: sticky; top: 0; z-index: 60`, measured sitting at **0–147 px while the app's
own header started at 80 px** — it was covering the top of the scalping dashboard, which is the
"overlapping" that was reported. It is now in normal flow (`position: static`): panel 0–147, app
starts at 157, no overlap, no horizontal overflow at 334 px wide.
