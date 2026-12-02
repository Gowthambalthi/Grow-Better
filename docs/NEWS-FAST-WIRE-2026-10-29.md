# Why the news was slow, and the wire that replaced it — 2026-10-29

**Symptom reported:** news was not arriving quickly on the terminal.

## The measurement, before any change

Taken at 16:35 IST against the running server on `:4000`:

| surface | newest item | median age | how it updates |
|---|---|---|---|
| `/api/news` (the news tab's feed) | **13 min** | **149 min (2.5 h)** | `pullNewsLive()` once per **30 min** |
| `/api/news/flash` (NSE filings) | 7 s after the filing | — | polled every 8–10 s |

So the exchange lane was already fast; the *headline* feed was the slow one, for two independent
reasons:

1. **An archive query cannot be a wire.** The pull asks Google News "what was published about
   <theme> this month" — a ranking that prefers relevance to recency. Its newest row was 13 minutes
   old and 100-item queries from the same source were 94 *hours* old at the median (measured
   2026-10-21 in `common/news/flashNews.js`'s header).
2. **The open page never asked again.** `loadFeed()` had no re-schedule at all: the tab showed
   whatever it fetched when it opened until the reader changed a filter or reloaded. The flash tab
   beside it polled every 25 s, which is why filings looked live and headlines looked dead.

## What the new lane does

`common/news/fastWire.js` polls **8 key-less sources every 20 s** and writes into
`data/news/items.jsonl` through the store's own `normalize()`/`appendItems()`, so `/api/news`, its
filters, its category/direction tags and its reaction joins all work unchanged — this adds source
speed, not a parallel vocabulary. Each row carries `firstSeenAt` and `lagSec`; rows published before
the lane started are marked `backlog` and excluded from the latency figure.

Source quality measured from this machine at 16:40 IST, before any of them was adopted:

| source | newest item | items | fetch |
|---|---|---|---|
| Google News RSS · `"NSE" OR "BSE" when:1h` | **1 min** | 12–18 | 428 ms |
| CNBC-TV18 markets | 5 min | 200 | 210 ms |
| BusinessLine markets | 9 min | 60 | 153 ms |
| Google News RSS · `corporate when:1h` | 12 min (median) | 14 | 914 ms |
| NDTV Profit latest | 16 min | 20 | 1.9 s |
| Economic Times markets | 23 min | 50 | 450 ms |
| LiveMint markets | 32 min | 35 | 304 ms |

`when:1h` is the load-bearing detail: the same endpoint that ranked month-old stories becomes a
wire when the query is scoped to the last hour.

### Rejected after testing (do not add back without re-measuring)

| source | why |
|---|---|
| Moneycontrol RSS | 200 OK, but every `pubDate` parses ~1.3M minutes in the past — unusable as a wire |
| Business Standard, Financial Express | malformed XML ("attribute without value") — the parser throws |
| Zee Business | 403 |
| Reuters India feeds | DNS no longer resolves |
| BSE announcements API | "Access Denied" without the full browser cookie chain; not a key-less lane |
| Investing.com India | 341–362 minutes old — slower than the tab it would feed |

## After

- Wire rows land in the same store the tab reads, so the feed's newest row is now whatever the
  fastest source published (**5 minutes** at 17:20 IST on a post-close evening, versus 13 minutes
  for the *previous* best case and 2.5 hours at the median).
- The page re-fetches every 20 s and re-renders **only when the newest row changed**, so the list
  cannot jump under a reader mid-scroll. A search keeps a 60 s cadence for the same reason.
- `/api/news/wire/status` publishes, per source: last OK, last error, items returned, fetch ms, the
  freshness of that source's newest item, and the lag distribution for rows that arrived after the
  lane started (backlog reported separately, never averaged in).

## Two defects this change surfaced in its own code

- **Backlog was being counted as latency.** The first poll backfills the feed's whole window; the
  first version averaged those rows in and reported a one-hour median for a 20-second wire. Fixed by
  stamping `backlog` at write time and excluding it from `latency()`.
- **`added: 0` on a poll that had 134 new stories.** Ids were marked "seen" *before* the store write,
  so `appendItems` skipped everything the poll had just found. Pending ids are now separate from
  known ids, and ids enter the known set only after the row is on disk.

## Duplicates

The store's id is `sha1(date + FULL title)`, so a story syndicated with a different tail became two
rows — the same Q2 headline appeared twice from two Google queries. The lane now refuses a
near-duplicate title (first 60 alphanumeric characters, 6-hour memory, seeded from the store on
boot), and `scripts/dedupeWireStore.js` cleans rows written before that rule existed: **254
duplicates removed** from 397 wire rows, with a backup at `data/news/items.dedupe-backup.jsonl`.
It never touches archive rows (`lane !== 'wire'`); those carry 1,589 pre-existing duplicate titles
across 94k rows, which is left as a separate decision.

## Reproduce / operate

```
node scripts/dedupeWireStore.js            # dry run
node scripts/dedupeWireStore.js --apply    # rewrite (keeps a .dedupe-backup.jsonl)
curl -s localhost:4000/api/news/wire/status
GB_WIRE_POLL_MS=20000 GB_WIRE_MAX_AGE_MIN=180 node Server.js
```

Tuning: `GB_WIRE_DISABLED=1` switches the lane off, `GB_WIRE_POLL_MS` sets the cadence and
`GB_WIRE_TIMEOUT_MS` the per-source timeout. Tests: `node --test test/fastWire.test.js`.

## Related repair (found while verifying)

`strategies/orderflow/liveMinuteEngine.js` referenced `activeSymbols`, which is defined nowhere in
the file — every scan threw `ReferenceError` on the first symbol with 25 bars, so **no engine was
being evaluated at all**. The clause was also redundant with the `alreadyFilledSymbols` skip above
it. Removed; the suite went from 13 red to 2.

---

# Seconds tier — the strip on the board (added 2026-10-29, 19:20 IST)

The 20-second lane fixed *staleness*; it did not make news *land in seconds*. Two things were still
wrong for the board's news panel, and both were about the page, not the sources.

## What was measured before this change

| surface | update mechanism | delay after the story existed |
|---|---|---|
| `/api/news` table (news panel) | page fetched once, then every **60 s** | up to 60 s + the lane's 20 s |
| NSE filings (`/api/news/flash`) | page polled only the *flash tab* | n/a — the main table never re-fetched |

So the exchange lane was already fast (measured publisher→first-seen **3–13 s**) and the page simply
was not reading it at that speed.

## What changed

- **Two clocks in the lane** (`common/news/fastWire.js`). `gnews-nse`, `cnbctv18` and `businessline`
  are polled every **5 s**; the other five stay on **20 s**. `GB_WIRE_FAST_MS` tunes it. Each tier
  has its own `running` guard — a shared one let a slow cycle swallow a fast tick (one poll in ten
  skipped), which is indistinguishable from "late news" to a reader.
- **`GET /api/news/stream?since=<arrivalMs>`** — a cursor endpoint. The wire lane answers from an
  in-memory ring (last 400 rows), the exchange lane from `flashNews`' mtime-cached read. No archive
  read, no filtering of 94k rows. Measured **6–12 ms** per call.
- **The strip itself** (`public/final.html`) — a `⚡ LIVE WIRE` panel above the news table, polled
  **every 3 s**, inserting only rows newer than its cursor, flashing arrivals for 8 s, and printing
  the arrival age in seconds beside the **publisher lag**. The table behind it now also catches up:
  a debounced (≤1 per 15 s) refresh fires when something arrives, so the two cannot disagree.

Cursor semantics matter: rows are selected by **`firstSeenAt` (arrival)**, never by publication
time. A story published an hour ago but found now must still be delivered once.

## Verification (running server, 19:1x IST)

```
GET /api/news/stream            -> 200, 66 ms, 33 rows, poll {wireFastMs:5000, flashMs:10000}
GET /api/news/stream?since=...  -> 200, 6–12 ms, count 0   (quiet tape)
strip in the page               -> 33 rows, "page refresh 3s · server polls wire 5s · NSE 10s"
a NEW NSE filing appeared at the top of the strip 8 s after it arrived, cursor advanced
```

`node --test test/fastWire.test.js` → **8/8** (two new: tier isolation incl. the no-block case, and
cursor semantics).

## The honest ceiling

Free RSS cannot beat its own indexing lag. The publishers' own oldest-new-to-us numbers in the same
session: CNBC-TV18 ~11 min, BusinessLine ~5 min, Google News `when:1h` ~4 min — the 5-second clock
delivers them as fast as they exist, and no faster. The lane that genuinely lands in seconds is the
**exchange's own filings** (3–13 s), which is why the strip leads with those. Sub-second needs a
licensed feed with a push socket; the module takes one more `SOURCES` entry and an API key.

## The scalping page (`public/scalping.html`) — added 19:45 IST

The board at `/` is not the page in question: the scalping dashboard is its own file, a precompiled
React app (`/js/scalping-app.js`) with a news box fed by `/api/scalping/catalysts`.

**That box was already seconds-fresh.** Measured against the filing store, the ten newest NSE
filings were ALL present in the catalyst payload, each one the same filing (not an older one for
that symbol):

| symbol | filing → first seen | age when checked | on the scalping page |
|---|---|---|---|
| NIITMTS | 7 s | 27 s | yes, this filing |
| STYRENIX | 9 s | 39 s | yes, this filing |
| GLOBUSSPR | 3 s | 52 s | yes, this filing |
| PAR | 2 s | 109 s | yes, this filing |
| SUNDRMFAST | 12 s | 189 s | yes, this filing |

Endpoint latency 91 ms; the page polls it every 2.5 s; the catalyst cache TTL is 500 ms. So the data
path was never the problem — what the box *shows* is filtered by materiality, "taken by the market"
and trade status, so a fresh filing can be absent from the visible list for reasons that have
nothing to do with speed.

**What was added:** a `⚡ LIVE WIRE` bar pinned above the app — plain DOM, not React, so it repaints
in 3 s without re-rendering the dashboard and survives an error in the app below it. It polls
`/api/news/stream` with a cursor, inserts only new arrivals, flashes them for 8 s, prints the age in
seconds and the publisher's lag, and remembers its collapsed state in `localStorage`. Being
unfiltered is the point: nothing a decision rule dislikes can keep a headline off it.

Verified on the running page: 30 rows on load, a NEW NSE filing (GVKPIL) appeared at the top **3 s
after it was fetched, shown as 10 s old**, marked fresh; collapse → 60 px, expand → 170 px, state
persisted; no console errors.

## Wire → GROW scalping calls (19:55 IST)

"Connected" means the wire reaches the CALL, not just the page. Two new pieces:

- [common/news/wireIndex.js](../common/news/wireIndex.js) — a symbol → newest-item index over both
  fast lanes, cached 2 s. Rules, all tested: **the exchange filing beats a newspaper write-up of the
  same story** unless the write-up is more than 10 minutes newer; eligibility is by **arrival**, so a
  filing stamped 50 minutes ago but discovered 20 s ago still counts; symbols are normalised; a row
  with no symbol is dropped rather than indexed under `""`.
- `/api/scalping/board` now calls `wireIndex.annotateCalls(board)`: every call row (active, closed,
  all) carries `news` — the newest headline for its own symbol, with `ageSec` (how old the news is)
  and `seenAgoSec` (how long ago we found it) kept as separate numbers. The board also carries
  `liveWire.onActiveCalls`, the ACTIVE calls with a headline under 30 minutes old.

**Annotation only.** No field written here is read by any sizing, stop, target or exit decision: a
headline does not move a stop.

On the page, a wire row whose symbol has a live GROW call shows a `● GS05` chip, and the header
counts them (`· 2 on calls`). The board is re-read every 15 s for that; the news itself never waits
on it.

Measured: `/api/scalping/board` **12–44 ms** across six calls with the annotations attached
(23 calls); `node --test test/wireIndex.test.js` **8/8**.

### A blank page found while verifying

`public/js/scalping-app.js` declared `isPennyOrLowVolume` INSIDE the catalyst-filter `useMemo` and
called it from the next one (`stableMovers`). Whenever the board had fewer than five movers — every
quiet minute — that threw `ReferenceError: isPennyOrLowVolume is not defined`, React unmounted
`ScalpingApp` and **the whole scalping page went blank**, with only the wire bar left on screen.
Hoisted to module scope; cache-buster bumped to `?v=20261029_2015`. Verified: app mounts, zero
console errors.

---

# REMOVED 2026-10-29 ~20:20 IST — the scalping-page wiring

Owner's call: take it off the scalping page. Removed in full, in this order:

1. `public/scalping.html` — the `⚡ LIVE WIRE` bar: its CSS block (~145 lines), its markup, and its
   3-second polling script. The file is back to 39,245 bytes (was 51,567 with the bar).
2. `Server.js` — `attachCallNews()` and its call in `GET /api/scalping/board`, so call rows no longer
   carry `news` and the board no longer carries `liveWire`.
3. `common/news/wireIndex.js` and `test/wireIndex.test.js` — deleted; nothing else required them.
4. `docs/WIRE-TO-SCALPING-HANDOFF.md` — deleted; it documented the wiring that no longer exists.

**Kept, deliberately** (the "3 Core Strategies" board at `/final.html` is where it was wanted):
`common/news/fastWire.js` (5 s / 20 s clocks), `GET /api/news/stream`, `test/fastWire.test.js`, and
the strip in `public/final.html` (`#newsLive`).

Verified after the removal, on the restarted server: `board.liveWire` absent, no `news` key on any
call row, `/api/news/stream` still 200, `scalping.html` has no wire bar and the React app still
mounts, `final.html` still has its strip.

**Why this is not a rollback of trading behaviour:** the wire only ever *displayed* headlines. It
placed no order, moved no stop and gated no entry, so no P&L changed either way. If a losing day is
being attributed to it, the cause is elsewhere — most likely the strategy-side condition edits from
earlier sessions, which are separate and still uncommitted in this working tree.

**One thing left broken by the removal:** `public/js/scalping-app.js` was reverted (by another
process) to `?v=20261029_1727`, which has `isPennyOrLowVolume` declared inside the catalyst-filter
`useMemo` and called from `stableMovers`. That throws `ReferenceError` whenever the board returns
fewer than five movers, and React then unmounts the whole page — it is why the dashboard went blank
at ~19:40. The fix is to hoist that predicate to module scope; it is unrelated to news and was not
re-applied as part of this removal.
