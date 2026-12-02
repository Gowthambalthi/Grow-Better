# Money Flow page — where every number comes from

This is the traceability sheet for `/money-flow`. Every figure the page can show is
listed with the field that carries it, the file or endpoint it originates in, and the
formula applied. Anything not listed here is not computed, and the page shows `—`.

The page is served from `data/volumelens_dump/` (the shipped VolumeLens SPA chunks)
and fed by `GET /api/money-flow/board` in `backend_py/server.py`, which calls
`MoneyFlowEngine.get_live_board()` in `backend_py/engine/money_flow_engine.py`.

## 1. The three data sources

There are exactly three, and no number on the page comes from anywhere else.

| # | Source | Freshness | What it is |
|---|--------|-----------|------------|
| A | NSE `sec_bhavdata_full_YYYYMMDD.csv` in `data/nse_bhav/raw/`, loaded by `session_data.snapshot()` | one file per session, published by NSE in the evening | official close, turnover, traded quantity, delivery quantity and delivery % for every listed security |
| B | Angel One quotes (`angel_engine.get_quotes`, 30 s cache), via `_live_quotes()` | ~30 s while the market is open | last price, cumulative volume, change % |
| C | The sampling tape, `data/money_flow_tape.json` | one sample per name per board rebuild (~15–60 s) | our own `(timestamp, cumulative volume, price)` rows, kept 6 h |

The board says which one it is using in `basis` and `source`, and the page prints those
strings in the footer under the river.

**A is never mixed with B on the same page.** While the market is open the board is
built from B (live quotes) plus A for the 20-session normals; once the market closes it
is built from A alone, and `sessionYmd` names the session the numbers belong to. If
NSE has not published today's file yet, the board shows the last published session and
`narr` says so ("The exchange file for 2026-11-25 has not landed yet…"). Before this
was fixed the closed board carried the current clock as `asOfLabel`, which made Monday's
file look like this minute's market.

## 2. Per-stock row (`stocks[SYMBOL]`)

| Field | Meaning | Formula |
|-------|---------|---------|
| `v` | traded value, ₹ crore | open: `volume × ltp / 1e7`; closed: `turnover_cr` from the bhavcopy |
| `turnover` | same as `v`, kept for the older chunks | — |
| `c`, `chg` | change % on the session | open: `changePercent` from the quote; closed: bhavcopy close vs previous close |
| `p` | pace = value ÷ what this stock normally does by this point | open: `v / (avg20_daily_value × elapsed)`; closed: `v / avg20_daily_value`. `elapsed` is the share of the 09:15–15:30 session already gone, so 10:30 is compared with 10:30 |
| `deliv` | delivery % | bhavcopy `DELIV_PER`; `null` while live, because NSE publishes it after the close |
| `ltp` | last price | quote `ltp`, or the bhavcopy close |
| `b` | **buyers' share** of classified volume, % | from the tape (§3). `null` when fewer than 6 moved intervals exist |
| `n` | net buy value, ₹ crore | `v × (2 × b/100 − 1)`, `null` when `b` is null |
| `v5`, `p5` | value in the last 5 minutes, and that against normal | §3, requires a window of at least 4.5 minutes of samples |
| `w["15"]`, `w["60"]` | the *Last 15 min* / *Last hour* tabs: `[v, pace, buyers, net, change%]` | §3 |
| `live` | whether the row's value came from a live quote | boolean |

`b` is **not** delivery. Until this was fixed the closed board put the delivery
percentage into `b`, so the header read "buyers' share 55 %" when it was really
"delivery 55 %". Two different quantities, one label. Delivery now lives only in
`deliv`.

## 3. The tape (buyers' share, 5-minute columns, the 15-minute and hour tabs)

`_TAPE[symbol]` is a list of `(timestamp, cumulative volume, last price)` rows, filled by
`_tape_append()` on every board rebuild while the market is open, and persisted to
`data/money_flow_tape.json` every 60 s so a restart does not lose the day. `_TAPE_F`
holds the same shape but only from deliberate quote calls (the ~40 watched names plus a
slow backfill), which is why it is preferred for direction.

All three figures use one rule — the tick rule:

- interval volume where the price **rose** counts for buyers,
- where it **fell** counts for sellers,
- where it was **unchanged** splits 50/50,
- the share needs **at least 6 moved intervals** (3 for a window); below that the field
  is `null` and the page prints no percentage rather than a coin-flip.

`b` = `(up + 0.5 × flat) / (up + down + flat) × 100`. `_TAPE_F` is used first; if it has
too few moves, the day's own pool samples are the fallback (this is what makes the
evening page show a share at all — the deliberate-call tape covers ~40 names).

`v5` = volume traded between the first and last sample inside the last 300 s × price.
It is only published from a slice of at least 270 s, and rejected if it exceeds the
whole session's turnover or holds more than 40 % of it after the first hour (that means
the first sample predates this quote carrying its volume). `p5` = `v5 ÷ (20-session
normal for 5 minutes)`.

`w["15"]`/`w["60"]` = the same, over 900 s and 3600 s, from the last sample back to the
first at-or-before the cutoff, requiring 60 % of the window to be covered.

**Windows are measured against the session, not the clock.** After 15:30 the tape stops
growing, so the reference time is clamped to the session's own close. Before this,
every window was empty from 15:35 onwards and the tabs looked broken each evening.

## 4. Sector rows (`sectors[]`)

Sector membership comes from `market_engine._classify_sector`, which reads the industry
from `data/ind_*.csv` first and `data/symbol_industry_map.json` second, with explicit
name rules for Railways and Financial Services.

| Field | Formula |
|-------|---------|
| `v` | sum of member `v` |
| `c` | value-weighted member change |
| `p` | `sum(member v) / sum(member avg20 × elapsed)` |
| `b` | value-weighted buyers' share **of the members that have one** (this is what "51 % buyers" next to a sector means) |
| `n` | sum of member nets |
| `y`, `yv`, `yc` | the same pace, value and change from the previous session's bhavcopy row |
| `s15` | share of the market's value now minus the same share in the previous session, in percentage points |
| `w` | the same roll-up over the 15-minute and hour windows |
| `topP`, `topV` | the 5 members with the highest pace and the 5 with the highest value |

A name with no industry in either map lands in the `NIFTY 500` bucket. 344 of the 987
board names are still there, which is why that bucket is large; it is a gap in the
industry data, not a trading signal. NSE's own taxonomy is behind the pass on
volumelens.com and cannot be read from here, so no attempt is made to imitate it.

## 5. Market row (`market`)

| Field | Formula |
|-------|---------|
| `v` | sum of the sector values = sum of the 987 universe names. NSE's own headline covers every traded security, so this reads ~10 % low (₹1,08,170 cr vs ₹1,20,718 cr on 25 Nov); the difference is the securities outside our universe, not an error in the sum |
| `p` | `v ÷ sum(avg20 × elapsed)` |
| `c` | value-weighted member change |
| `b` | value-weighted share of the names that carry one |
| `n` | sum of the sector nets — deliberately **not** `v × (2b−1)`, which would put a sampled share over the entire book |
| `stocks` | number of names in the sum |

## 6. The heartbeat (`beat`)

`beat.v` is one bar per 5-minute bucket: the difference between the market total
recorded at that bucket and the one before it, kept in `data/money_flow_beat.json` as a
running maximum (so a revision downwards never draws a negative bar). `beat.b` is the
buyers' share per bucket from the tape, **weighted by rupees** (`volume × price`), since
it sums across every name and raw share counts would let a low-priced stock outvote a
large one.

`beat.b` used to be empty in every bucket: the loop demanded a fourth field in each
sample row that the tape never stored. That is the "left side is not there but the value
line is drawn right across" complaint — the volume series was drawn and the share series
never was. It is filled from the first bucket where samples exist.

**The chart starts where sampling started.** There is no backfill before the board was
first requested that day, so an empty left edge is an empty left edge: on 25 Nov the
first recorded bucket was 11:00. Nothing is invented to fill it.

## 7. Lists (`lists`)

| Key | Contents |
|-----|----------|
| `unusual` | names with `p5 ≥ 2` (or `p ≥ 2` before the tape has a 5-minute window), ranked by pace |
| `upsP`, `dnsP` | one representative per sector plus the highest-pace risers/fallers, capped at 7 and 6 so the labels in the "who is pushing" column do not collide |
| `upsV`, `dnsV` | the same by traded value |
| `byPace`, `byValue` | the full ranking used by the sector/stock tabs |
| `pmP`, `pmV` | the pressure-map entries |
| `w15`, `w60` | the window leaders |
| `sum` | totals used by the header of each list |

## 8. Trades of ₹1 crore and above (`whales`)

Empty unless a single print of ₹1 crore or more is seen. The quote feed gives cumulative
volume every 30 s, not individual trades, so a ₹1 cr print can only be inferred from a
jump between two samples; when that inference is not possible the card reads "No ₹1 cr+
trades seen yet" rather than a guess. VolumeLens shows 20 such trades from the exchange
trade feed, which is not available here.

## 9. What the page cannot know, and does not pretend to

- **Buyers' share is an estimate, not the exchange's number.** The tick rule over 15–60 s
  samples approximates trade-level aggressor classification. On 25 Nov it read 58 %
  against VolumeLens's 49 %; a few points of disagreement is expected and is a property
  of the method, not a bug to be tuned away.
- **Delivery % is unavailable while live** (NSE publishes it in the evening file).
- **The universe is 987 names**, not every traded security, so totals run low (§5).
- **No 5-minute history before the first sample of the day** (§6).
- **No trade-level prints**, so no ₹1 cr+ tape (§8).
- **VolumeLens's own sector families** (Tourism, Cap Markets, Defence, …) are server-side
  behind the pass and not reconstructable from the public page.

## 10. How to check a number yourself

```bash
# the raw board, exactly what the page receives
curl -s http://127.0.0.1:4000/api/money-flow/board | python -m json.tool | head -40

# the tape behind every share and window
python - <<'PY'
import json, time
d = json.load(open("data/money_flow_tape.json"))
rows = d["tape"]["THOMASCOOK"]
print(len(rows), "samples;", round((time.time() - rows[-1][0]) / 60), "min since the last one")
PY
```

The server log prints `[money-flow] tape restored: N samples` on startup, which is the
quickest confirmation that the windows have data to work with.
