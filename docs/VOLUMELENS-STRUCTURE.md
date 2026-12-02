# VolumeLens rebuild — where everything lives

This is the map for the local rebuild of the VolumeLens SPA. It exists because the
same question kept coming back: *which file actually serves this page, and which
numbers are real?* Everything below is served by one Python process from the
real NSE bhavcopy panel in `data/`.

## Run it

```bash
PYTHONIOENCODING=utf-8 python backend_py/server.py      # http://127.0.0.1:4000
```

The SPA shell, its hashed JS/CSS chunks and static pages come from
`data/volumelens_dump/` (the captured production build, unmodified). The Python
server answers every `/api/...` call the SPA makes and falls back to
`dashboard.html` for page routes.

## Folder map

```
backend_py/
  server.py                    single FastAPI app: every route + SPA shell
  admin_ops.py                 admin-panel helper operations
  engine/                      all data + analysis logic (no routing)
    session_data.py            the market panel provider used by flow/sector pages
    market_engine.py           live market engine (indices, quotes, scanners)
    stock_scanner.py           live scanner execution for Sniper/Rocket/Custom/Delivery
    scanner_rules.py           the 12 strategy rules as pandas masks + indicators
    scanner_backtest.py        historical backtest engine (jobs, trades, curve)
    scanner_preset_backtests.py  full-history default-exit runs of the 12 presets
    condition_study.py         development/holdout study that tunes exits + entry conditions
    walkforward.py             rolling walk-forward validation of the same strategies
    flow_connections_study.py  money-flow / sector-rotation study
    money_flow_engine.py       Money Flow page
    smart_money_engine.py      Smart Money page (FII/DII, bulk deals, delivery history)
    sector_map_engine.py       Sector Map overview + sector & stock drill-downs
    coins_wallet.py            coin wallet, day passes, transaction history
    full_app_endpoints.py      handlers for scanner/watchlist/F&O/backtest routes
    fno_*.py, deepview_engine.py, market_eye_engine.py, ai_mentor_engine.py, ...
data/
  nse_bhav/raw/                daily NSE bhavcopy files
  scanner_backtest_panel.parquet   cached 715-session panel (built from bhavcopy)
  scanner_backtest_presets_detail.json  full-history default-exit backtest jobs
  scanner_backtest_verified.json        tuned holdout backtest jobs (see below)
  scanner_condition_study.json          tuning + holdout verdicts
  scanner_walkforward.json              rolling walk-forward verdicts
  flow_connections_study.json           rotation / delivery / flow study
  coins_wallet.json            coin balance + ledger
  volumelens_dump/             captured SPA (assets/, dashboard.html, ...)
scripts/
  build_verified_runs.py       regenerates scanner_backtest_verified.json
docs/                          notes, studies and this file
scratch/                       one-off inspection scripts (safe to delete)
```

## Page → API → engine

| Page | SPA route | API | Engine |
|---|---|---|---|
| Dashboard | `/dashboard` | `/api/dashboard/*`, `/api/market/*` | `market_engine`, `full_app_endpoints` |
| Stock Scanner | `/custom-scanner` | `/api/custom-scanner/*`, `/api/market/*-scan`, `/api/backtest/*` | `stock_scanner`, `scanner_backtest`, `full_app_endpoints` |
| Market Pulse | `/market-pulse` | `/api/market-pulse*` | `market_pulse_backtest_engine`, `market_engine` |
| Sector Map | `/sector-map` | `/api/sector-map/overview`, `/sector/{id}`, `/stock/{sym}` | `sector_map_engine` + `session_data` |
| Smart Money | `/smart-money` | `/api/smart-money/*` | `smart_money_engine`, `fii_dii_feed` |
| Money Flow | `/money-flow` | `/api/money-flow/*`, `/api/coins/*` | `money_flow_engine`, `coins_wallet` |
| Options Lens / F&O | `/fno-command-center` | `/api/fno/*`, `/api/fno/cc/*` | `nse_options`, `fno_brain_engine` |
| My Trades / Watchlist | `/my-trades`, `/watchlist` | `/api/watchlist/*`, `/api/trade-plans/*` | `my_trades_engine` |
| Charts | `/chart/:symbol` | `/api/chart-data/*`, `/api/chart-panel/*` | `market_engine`, `full_app_endpoints` |

## What is real, and what cannot be

Real, from bhavcopy + NSE bulk-deal/FII-DII feeds:

- prices, returns, delivery %, turnover, pace vs the 20-session average
- sector breadth, ranks, 5-week rank history, equal-weight sector indices
- delivery-based accumulation, bulk deals, repeated buying, FII/DII flows
- every backtest number (next-session-open entries, 0.28% round-trip friction)

Not available on this machine, so the UI hides it instead of inventing it:

- **buyer- vs seller-initiated flow** — needs a tick/order-book feed; the pages
  show delivery participation and label it as such
- **5-minute bars / footprint / delta** — same reason
- **P/E and fundamentals** — no fundamentals source, so the valuation block is
  `None` and the sector/stock pages omit it
- **news catalysts** — no licensed news feed; the catalysts list is empty

## The strategy backtest

Two different things used to be shown as if they were one, which is why the
history looked contradictory (`verified` next to a large loss):

1. **Full-history, default exits** — `data/scanner_backtest_presets_detail.json`.
   Every preset run over 2024-01-01 … 2026-11-23 with hold 10 / stop 5 / target 10.
   That exit set is the page default, not a tuned one, and most presets lose
   money with it. These are honest numbers, not a bug.

2. **Tuned, out-of-sample** — `data/scanner_condition_study.json` picks exits and
   up to three entry conditions on the development window (2024-01-01 …
   2025-09-30) only, then scores them once on the holdout (2025-10-01 …
   2026-11-23). A strategy is `verified` only with ≥20 holdout trades, positive
   holdout return and PF ≥ 1.

Backtest History shows the second group (`scanner_backtest_verified.json`,
regenerate with `python scripts/build_verified_runs.py`) under the name
`· out-of-sample holdout`, so the card's trades, win rate, P&L, dates and the
report it opens all describe the same 2025-10-01 … 2026-11-23 run. Its italic
line reads `out-of-sample run · study verdict: verified (+x% on n unseen
signals)`, which is the condition study's own number, not a re-label of the run.
The full-history default-exit runs stay on disk and are hidden only while a
tuned holdout run exists for that strategy.

The two simulators are not identical: the condition study scores every signal
with fixed capital, while the backtest engine fills a cash-limited book of ten
₹10,000 positions in rvol order. They agree closely most of the time (Momentum
Leaders +23.0% vs +23.6%, Minervini +24.3% vs +18.9%, Delivery Breakout +23.3% vs
+22.1%) but can disagree in sign on marginal setups (Rocket Reversal −5.5% run
vs +3.2% study). Where they disagree, the report is the stricter portfolio
number; do not treat a study verdict as a promise.

Dev vs holdout is never mixed: conditions are chosen on dev, the holdout is
scored once. The walk-forward study (`scanner_walkforward.json`) repeats the same
discipline with rolling folds and is exposed at `/api/backtest/validation`.

## Local patch to the captured bundle

Every edit is UI copy or layout, never data, and each original is kept next to
it as `.bak`:

- `CustomScanner-ReHwZ8FH.js`: the results header rendered `total` alone, so it
  could read "0 stocks matching your filters" while rows were visible. It now
  falls back to the rendered row count: `wt(a||(t&&t.length)||0,0)`.
- `SectorMap-CQXmqoDs.js`: bubble size is derived from traded value (no market
  cap source exists), so the help sentence now says "its traded value over the
  last 20 sessions" instead of "the market value of its stocks".
- `useChartSidePanel-WOV5hm6R.js`: the quarterly block showed "Couldn't load
  quarterly results right now." for a deliberate "no fundamentals source"
  answer; it now says that fundamentals are not connected.
- `OrderBlocks-D09uk4Io.js`: the index row was labelled "Index futures" and the
  map claimed to show NIFTY/BANKNIFTY/SENSEX futures, none of which exist on a
  connected feed. The row is now "Index moves" and the copy says so.
- `FnOCommandCenter-D7PkZDVP.js`: the two option-price panels sat on "Options show
  here once prices load." forever (there is no F&O candle feed). They now say
  "Option price history needs an F&O candle feed, which is not connected."
- `MoneyFlow-DXKiMZjc.js` and `MoneyFlow-jkN9xKOt.css`: without a tick feed the
  only measurable participation is delivery share, so every "buyers' share"
  label reads "delivery-backed share". The CSS also gained the missing styles
  for `.mf-routine` / `.mf-step` (the classes shipped unstyled and rendered the
  four-step strip as a run-on paragraph).
- `MarketPulse-Cul1LJWc.js`: the Market Pulse tabs only refreshed under
  conditions that never hold on this build, so every panel showed whatever the
  first request returned and then froze (the captured app expects a live tick
  socket, which `/socket.io` does not serve here). Every panel now polls its own
  REST endpoint while its tab is open:
  - Market Overview — `/market/top-movers` + `/market/market-breadth` every 20 s
    (was a 60 s timer behind a `Qt()` gate that stayed false, so it never ran);
    the index cards (`/market/indices`) now poll during `open`, not only
    `pre_open`. The gainers order therefore follows the server ranking again
    (it used to keep the pre-open list while the API moved on).
  - Momentum Leaders — the 60 s poll was gated to `pre_open`; it now runs for
    the whole session.
  - Top Movers — the timeframe ranking was fetched once on tab entry with no
    timer; it now refreshes every 30 s (quiet refresh, no loading flash).
  - Sector Rotation — `Rs` fetched once on mount; it now refreshes every 30 s
    so the stage table and Top Sector Leaders move with the session.
  - Stocks near 52-week / all-time high — the 20 s Market Overview poll now
    also refreshes `/market/52-week-high?threshold=5` and
    `/market/all-time-high?threshold=2` (they were fetched once on mount).
- `MarketPulse-Cul1LJWc.js` stock card (`pt`): the **All-Time High** card
  printed `t.yearHigh` — the 52-week high — under an "All-Time High" label, and
  computed "From High" from `percentFromHigh`. `/market/all-time-high` returns
  the real `athPrice` and `percentFromAth`, so the card now uses those when
  `type === "ath"` and keeps `yearHigh` / `percentFromHigh` for `type === "52w"`.
  (HONASA now reads ₹547.00 / 0.90 % instead of its ₹543.00 52-week high.)
- `HeatmapPanel-CDw8Cs7k.js`: two fixes. The tile treemap only laid itself out if
  its container ref existed on the first effect run, so opening Market Pulse
  with `?tab=heatmap` (or landing on the tab before the lazy chunk measured)
  left the body permanently blank; it now measures immediately and re-attaches
  the ResizeObserver when the constituent list arrives. The constituent poll is
  also 10 s instead of 30 s, because without the tick socket that poll is the
  only thing that moves the tile prices.

## Market Pulse rankings (why the mover list is complete)

`get_top_movers` used to rank only the symbols present in `angel_quotes`, a
pool filled from Angel One's `gainersLosers` endpoint (which returns **8** names)
plus whichever 25-symbol slice some other screen had quoted last. So "Top
Gainers" was a different, incomplete subset on every load — a stock up 11% could
be missing while a 6% name led the list, and the same symbol could show a live
price on one index view and a stale price on another.

`MarketEngine._sweep_universe_quotes()` now keeps a live quote for the whole
selected universe: 50 symbols per Angel call, in a daemon thread, cached 45 s.
`get_top_movers`, `get_top_movers_timeframe` and the index views all rank the
full universe from that pool, so the list is today's real top movers and every
view agrees on a symbol's price.

Two related fixes in the same path:

- `angel_quotes_last_fetch[filt_key]` was read but never written, so the 10 s
guard never applied and every request re-ran Angel's movers call — two POSTs
plus a 1 s sleep, about 4 s of latency on every poll. It is written now and the
call is a 120 s fallback, since the sweep is what feeds the ranking. Endpoint
time went from ~4 s to ~20 ms.
- The per-request 25-symbol blocking quote fetch is now a cold-start seed only.

The universe is `data/universe_filtered.json` (1,006 liquid names out of 2,934).
A mover outside it cannot appear no matter what it does intraday — for example
MHRIL (Mahindra Holidays) is rejected by the liquidity filter with ₹1.27 cr
turnover on the last session, so a site showing it as a top gainer will always
lead ours with names like that.

## Known gaps

- `/api/broker/zerodha/callback` and `/api/orderflow-trading/positions/close`
  are referenced by the SPA but have no handler; the broker wired here is Angel
  One, and paper-trade exit is served by `/api/positions/exit`.
- `/socket.io` polling returns 403 (the dump's socket client is not backed by a
  local server); live prices come from the REST endpoints instead.
- Chart side panels are computed by `backend_py/engine/chart_facts.py` from the
  stored daily bars: EMA 20/50/200, Wilder RSI, MACD, stochastic, Bollinger,
  SuperTrend, classic pivots and Camarilla from the last session, 52-week
  high/low from 250 sessions, delivery series and stats from bhavcopy delivery
  quantity. Trend/score/sentiment come from those signals. The old panel values
  were fabricated (EMA = price x 0.985, RSI 44.2/62.5 by the day's sign, pivots =
  price x 0.995, a fixed 3-day delivery stub, fixed revenue/profit/EPS rows) and
  are gone. Quarterly fundamentals are reported unavailable; only real exchange
  filings are listed, and a symbol with no filings shows an empty state instead
  of an invented "Market Update" item.
- Chart narration is built by `backend_py/engine/mentor_facts.py`:
  `/orderflow/analyze-price-action` and `/orderflow/mentor-narration` describe
  the computed EMA/RSI/MACD/SuperTrend state, classic pivots, the 52-week range,
  volume vs its 20-session average and the delivery row. They no longer use
  `price * 0.985` for EMAs, `price * 0.995` for a POC, "delta +1,420",
  "confidence 86" or a 25,014/1,000 fallback quote. Targets are measured from
  the recent 10-session low and labelled as measured levels, not advice.
  `/orderflow/marketeye-analyze`, `/orderflow/whisper` and
  `/orderflow/marketeye-ask` use the same facts; POC/VAH/VAL/VWAP, delta, CVD,
  footprint and big-trade fields are returned as absent with a stated reason
  because no intraday tick tape is connected. `/orderflow/pattern-match` now
  reports that historical pattern statistics are unavailable instead of
  returning invented match counts and examples.
- Chart candles come from Angel One when the broker session is up (1m/5m/15m/
  1h/day/week/month; hourly falls back to aggregating the real 15-minute bars),
  otherwise from the stored panel. There is no synthetic candle generator: an
  unavailable interval returns   `source: "unavailable"` with no candles. A
  developing candle is only appended while the exchange is actually open.
  The chart's own header/log confirms the swap: `Successfully loaded N candles
  via angelone` (formerly `via bhav_parquet_cache`).

  Angel's historical endpoint answers a burst with a plain-text
  `403 Access denied because of exceeding access rate`, and the chart fires
  several candle requests at once (initial load, three MTF timeframes, infinite
  scroll, big trades). Before, that single 403 armed a 3-minute cooldown and the
  page silently fell back to the stored bhavcopy panel - the daily chart then
  stopped on the previous session while the header showed a live quote.
  `AngelEngine.get_historical_candles` now:

  - queues calls behind one lock with a 0.35 s minimum gap (all workers share
    it) and re-checks the cache after queueing, so a duplicate request reuses
    the response instead of calling the API twice;
  - retries a rate-limited reply twice with backoff instead of arming the
    cooldown (only auth errors AG8001-3 still do that);
  - caches responses for 20 s (intraday) / 120 s (day, week, month) keyed by
    symbol+interval+range, and serves an expired entry immediately while a
    background thread refreshes it (stale-while-revalidate), so only a cold
    key waits on the network;
  - after a request still fails, pauses the endpoint for 45 s
    (`_candle_backoff_until`) so callers get cached or bhavcopy data at once
    instead of queueing behind requests Angel is going to reject anyway.

  Measured on RELIANCE: six concurrent requests (day/5m/15m/60m/week/month) all
  return `source: "angelone"` with the current session; cold fetch ~3.2 s,
  cached repeat 0.02 s (it was 10-39 s and bhavcopy-only before). The bhavcopy
  fallback also appends today's
  developing daily bar while the exchange is open, so a rate-limited minute
  still shows the live candle instead of stopping on yesterday.
- Chart technicals (`/api/chart-panel/technicals/{symbol}`) now report a **live**
  price block while the exchange is open: `price.source` is `"live"` and the
  level/change come from `MarketEngine.get_live_stock_tick`, matching the chart
  header. The indicator set stays computed on stored daily closes and says so
  via `indicatorSession` (e.g. `2026-11-23`), instead of presenting the previous
  session's close as today's price.
- Pattern overlays (`/api/pattern-overlay`) are detected on stored daily bars:
  fractal swings for VCP and double bottoms, a 60-session regression channel.
  Only detected patterns are returned.

### Options Lens (NSE option chain)

`backend_py/engine/nse_options.py` reads NSE's own `option-chain-v3` JSON (cached
45–300 s). The page's spot, day change, OHLC, expiry list, DTE, ATM strike, IV,
PCR, max pain, call/put walls, ATM straddle, expected range, India VIX, the OI
profile, the option chain and the MarketEye note cards are computed from that
snapshot. Strategy Builder payoff/greeks use the real premiums for the selected
strikes (Black-Scholes values with the chain's IV for today's curve).

`/options-lens` now redirects to `/fno-command-center` (the actual page route).
SENSEX is a BSE index, so it is reported as unsupported instead of showing
NIFTY-shaped numbers.

Not on that feed, so returned empty rather than invented:

- index **futures** price/basis/OI (`/api/fno/cc/futures`)
- option **price history** candles (the CE/PE panels)
- intraday **OI windows** (15 min / 5 min, the "through the day" movie)
- **participant-wise** F&O open interest ("Who holds what")

- `/api/orderflow/history/deltas` returns no deltas ("available": false):
  cumulative delta needs the intraday tick tape, which is not connected.
  The Market Eye briefing is composed from the stored session instead of a
  canned order-flow script.
- `hall-of-fame` is disabled.
- `/smart-money` (order blocks) and `/money-flow` are real, but computed from the
  stored daily bhavcopy panel: displacement, swing BOS/CHoCH, 3-bar FVG,
  demand/supply zones, sector changes and yesterday comparisons come from real
  sessions. The board is filtered to NSE's listed F&O underlyings
  (`backend_py/engine/fno_universe.py`, refreshed weekly from the public Kite
  instrument master; cash-only stocks are excluded). Its index row uses the real
  NSE index level/change and Angel One daily index candles for the path
  (NIFTY, BANKNIFTY, SENSEX, NIFTY IT), not an equal-weight proxy.

  The index row is refreshed **live**, separately from the cached board
  (`backend_py/engine/smc_board.py`, `_index_cards`): a background thread reads
  Angel One's daily candle for each index token (`NSE` 99926000 / 99926009 /
  99926008, `BSE` 99919000 for SENSEX), and the running candle gives today's
  level and change plus a real 21-session path. It is cached in memory and in
  `data/index_board_cache.json`, refreshed every 2 minutes, and the board JSON
  carries it on every request, so the strip stays live while the bhavcopy board
  stays cached. Requests only read the cache. Notes on how it is fetched:

  - the BSE index token is the only SENSEX source the app has, so SENSEX used to
    fall back to a hard-coded `0.0` change (NSE's snapshot has no BSE feed); it
    was also the reason the tiles had no path;
  - the candle request is made directly (not through
    `AngelEngine.get_historical_candles`), because a single non-JSON reply there
    arms a global 3-minute cooldown that would starve every other candle
    consumer. Each call is paced 2 s apart with one retry pass for indices the
    burst dropped;
  - an index with no level is left off the strip rather than printed as `+0.00%`.

  The strip's sparkline area is still drawn empty: the tile painter
  (`vn` in `OrderBlocks-*.js`) needs per-bar volume shelves and returns early for
  every tile in this build, stock cards included - it is not fed by `path`.

### Smart Money page ported to the current live build

The captured `/smart-money` chunk was an older revision than the one
volumelens.com serves, and most of the markup it renders had **no CSS at all**:
the captured `OrderBlocks-*.css` was 16 KB and styled 54 classes while the
chunk emitted 127 (`obk-idx`, `obk-alert`, `dk-*` keyboard menu, the locked
overlays, the tiles' rank/structure pills...). That is why the page looked
unfinished next to the live one. The live build's assets were fetched and
adapted locally:

- `OrderBlocks-I-RmguUT.css` is now the live `OrderBlocks-DNaIfDqJ.css`
  (64 KB, 258 classes, self-contained theme tokens on `.obk`). Our
  `.obk-help-btn` rule is appended after it; original kept as `.css.bak`.
- `OrderBlocks-D09uk4Io.js` is the live `OrderBlocks-CV7nRvji.js` with every
  asset reference remapped to this dump's hashes (37 references: sibling chunks,
  `index-*.js`, `useChartData-*.js`, the CSS files) and two side-effect imports
  the dump never captured (`ZoneChart-mYhjHd8I.js`,
  `useChartPanelData-upGipeHn.js`) dropped. All 21 named imports resolve against
  the local modules. Original kept as `.js.bak`.
- The old light-theme overrides that fought the shipped design were removed:
  16 `.obk` rules from the `<style>` block in `dashboard.html` (plus one grouped
  selector trimmed) and 86 `.obk` rules from `index-G_0qaS6N.css`. Both files
  have a `.bak`.
- The live chunk expects a newer board contract, so `smc_board._with_indices`
  now sends `asOf` as epoch milliseconds (it was `"HH:MM"`, which rendered as
  `LIVE · NaN:NaN:NaN`) plus `asOfLabel`, and rebuilds `rank` per side from the
  live displacement after live quotes flip a name to the other side - without
  that, ranks collided (two names holding rank 11).

The page now renders the live header (`Find a stock`, session selector, `LIVE ·
HH:MM:SS`, Events/Alerts/Share), rank badges, BOS/CHoCH pills and the structure
row. `/market-pulse`, `/sector-map` and `/chart/:symbol` are unaffected by the
removed rules (they never use `.obk`).

### Money Flow board rebuilt from real data

`money_flow_engine._build_board` used to return a fixed picture of one
screenshot session: a literal 20-row `exact_sectors_list` (Metal 14018, pace
2.8 ...), `market.v = 112191.0`, four invented block trades (INFY sell 1.1 cr at
15:29), invented rolling windows (`w[15]`, `w[60]`) as fixed fractions of the
day, and `state: "closed"` with `asOf: "15:30"` regardless of the clock. The
hero therefore read `CLOSED · MON, 23 NOV` at 11:00 with the market open, and
no number on the page moved when the tape did.

It now computes everything from the stored bhavcopy panel plus the live Angel
One quote pool:

- **state / clock** - `live` when `is_market_open()`, otherwise `closed`;
  `sessionYmd`, `asOf` (epoch ms), `asOfLabel`, `minute`, `open`/`close` all
  follow the real clock.
- **stocks** - traded value and day change from the live quote while open
  (`qty x last price`), the stored session's delivery share and change when
  closed. `avg20_v = turnover / pace` gives the stock's normal traded value.
- **pace** - traded value against that 20-session normal, scaled by the share
  of the session elapsed while live, so `1.4x a normal day by this time` is
  comparable. Averaging per-stock pace multiples was replaced because one
  27x name dominated the whole market figure (it read 4.2x on a 1.5x day).
- **sectors / market** - value-weighted change, value-based pace, sum of net,
  share-vs-previous-session, previous-session ghost (`y`/`yv`).
- **delivery and net buy/sell** - `b` is `null` while live (NSE publishes
  delivery after the close) and therefore `n` and `lists.sum` are `null` too,
  so the hero shows `—` instead of a made-up split.
- **whales** - empty: there is no trade-print feed, so `₹1 cr+ trades` says
  "No ₹1 cr+ trades seen yet" rather than inventing fills.
- **windows (`w[15]`, `w[60]`)** - not emitted, so the page falls back to Today
  and marks those windows unavailable instead of modelling them.
- **heartbeat** - only buckets this process actually sampled while open, from
  `data/money_flow_beat.json`; empty bars elsewhere.
- **narr** - composed from the top-pace sector, busiest stock and the sector
  that lost the most share, not a fixed sentence.

The pushing columns are cut to 7 buyers / 6 sellers because the river draws one
label per row and 20+ per side collided at the panel's height.

### Money Flow chunk brought up to the current production build

The captured `MoneyFlow-DXKiMZjc.js` was one build behind the live
`MoneyFlow-AMZpWI8K.js` (99.3% identical: same CSS hash `MoneyFlow-jkN9xKOt.css`,
different copy and `locked` guards). The live chunk was ported with its imports
resolved to this dump:

- imports whose hash exists locally are kept as-is; `index-*` is remapped to the
  local `index-BoKXV38K.js` (never the prod index - a second copy of the app would
  break every React context);
- the 12 modules that only exist in the newer build were downloaded at their
  production hashes (`AlertMeButton-C2JcWmIg`, `ShareAction-XmiRmj1i`,
  `socket-Y4Ttdcba`, `ChartViewer-BGXbI8VQ`, `ProOfferLine-McfUqpnf`,
  `vendor-icons-Bgmkbrcb`, `TelegramConnect`, `alertMeCopy`, `useAlertSlots`,
  `ModalChunkFallback`, `useFnoBrain`, `useShareV2`) and their own imports resolved
  the same way; no dangling specifier is left.
- the old chunk is kept as `MoneyFlow-DXKiMZjc.js.pre-port.bak` (the original
  capture is still `.bak`).

The page now carries the live copy (`SIZE BY`, `TRADED`, `BUYERS' SHARE`,
`FASTEST NOW`) and the newer locked/unlocked guards, on top of the real-data
backend described above.

### 5-minute pace and value (`p5` / `v5`)

The live page shows each stock's last-5-minute value and how far that is above
its normal for the same slot, in the pushing and unusual columns. That comes
from a tape this process keeps itself (`_TAPE`): every ~30 s it appends
`(time, cumulative volume, last price)` for the quotes it already holds, so it
costs no extra API calls. `v5` is the volume difference over the window times
the price, `p5` is that against `avg20_v / 75` scaled by the window length.

Angel's 5-minute candle endpoint was tried first and abandoned: fetching bars
for ~50 names tripped the 403 rate limit and starved the charts. The tape needs
about five minutes of samples after a server restart before the columns fill.

### Buyer share and net buy/sell

The live board prints `62% buy` on every sector and `≈₹748 cr net buy` per
group, from its own tick feed. This machine has no tick feed, so the same rule
is applied to the tape above at 30 s resolution: volume in intervals that
printed on a rising price counts to buyers, a falling price to sellers, an
unchanged price is split evenly. The names on screen are sampled with a **fresh
quote call** every 30 s (`_TAPE_WATCH`, one Angel call for up to 40 symbols);
a cached quote repeats its price, so its interval would carry no direction.

`n` (net) is `v × (2b − 100)/100`, the definition the shipped help text gives:
`≈ ₹ traded × (buyers − sellers)`. A share is reported only when at least six
intervals actually moved, so a quiet name shows `—` rather than 0 % or 100 %.
Each pushing column keeps only names whose share agrees with it, so the group
header reads `≈₹… cr net buy` positive and `net sell` negative, as live does.

Two guards stop the tape printing impossible numbers: a five-minute value
larger than the day's own turnover is dropped (the first sample predated the
quote carrying its volume), and the five-minute figure needs a window of at
least 270 s, so a short slice is never labelled `/ 5 min`.

Checked against the live teaser: at 13:03 live `₹78,124 cr · 1.16× · 50 %`,
local `₹76,249 cr · 1.17×`; at 13:47 local `₹87,734 cr · 1.13× · 53.3 %`.

### What still cannot match

The live board groups stocks into 21 of its own families (Railways, Tourism,
`Others` among them, `Railways` leading at 13.5× on 25 Nov). Its membership is
server-side and behind the pass: `/api/money-flow/board` returns
`{locked:true, teaser}` for the only signed-in account on this machine (0 coins,
`pass.active:false`, cost 10), `/api/sector-map/overview` is locked too, and the
public `/api/sectors` returns 24 GICS-style groups with only five `top_stocks`
each, no full membership. So this board keeps its 13 NSE index sectors instead
of inventing a `Railways` list. The teaser does expose the aggregates used to
check the totals above (`market.v/p/b`, `topSector`, `unusual` count).

### Today / Last 15 min / Last hour

The three tabs read `market.w["15"|"60"]`, `lists.w15` / `lists.w60` and each
stock's `w["15"|"60"] = [v, pace, buyer share, net, %change]`, so all three now
answer with real numbers instead of an empty state.

The source is the tape in `data/money_flow_tape.json`, which is rewritten every
60 s and read back on startup, so a restart no longer empties the windows.
Two tapes are kept: `_TAPE` takes a sample of every quoted name (volume and
price) for the windows and pace, `_TAPE_F` only the samples taken with a
deliberate quote call, because a cached quote repeats its price and cannot say
which side was in a hurry.

`_tape_seed` backfills the names the page leads with from their own 5-minute
bars, eight at a time, then five more every ten minutes for the hour history;
the candle endpoint rate-limits a burst but tolerates that trickle. A window is
only published for the market once 30 % of the universe has it, otherwise the
page shows its own "still being collected" note rather than a figure covering a
sliver of the market. A window value larger than 40 % (5 min) or 60 % (15 min)
of the day's own turnover is dropped as a stale first sample.

### Railways sector (2026-11-25)

Live "Money Flow" page lists Railways as its own sector family (most unusual
sector on 25 Nov). Our classifier only produced NSE index sectors, so railway
names (IRCTC, IRFC, RVNL, RITES, CONCOR, RAILTEL, TITAGARH, IRCON, TEXRAIL,
JWL, plus any industry containing "railway"/"rail ") were folded into
Construction/Financial/Capital Goods catch-alls and never surfaced.

- `backend_py/engine/market_engine.py`: added a Railways rule at the top of
  `_classify_sector` returning "NIFTY RAILWAYS", and bumped
  `MARKET_ENGINE_CACHE_VERSION` 5 -> 6 to force a rebuild of the persisted
  sector map.
- Verified: board now reports a "Railways" sector (₹376 cr on 25 Nov) and
  `python -m py_compile` passes for market_engine/money_flow_engine/
  session_data/server.

### Money Flow: correct session, real share, live windows (2026-11-25, later)

Four mismatches between this page and volumelens.com's live page traced to the
board's own bookkeeping rather than to the data.

1. **Closed board claimed to be "now".** It stamped `asOfLabel` with the current
   clock (17:16) while the rows came from the 23 Nov bhavcopy, so an evening visit
   read Monday's file as this minute's market. Now a closed board is stamped with
   its own session close (`15:30`) and `sessionYmd` is shown as the session it is;
   when the exchange file for today has not landed, `narr` says so explicitly.
2. **Buyers' share was delivery %.** `stocks[sym]["b"]` (and the sector and market
   `b` built from it) carried `deliv_pct`, so the header printed delivery (~55 %)
   under a "buyers' share" label. `b` is now only a buyers' share from the tape,
   `deliv` keeps delivery, and `null` degrades to "₹X cr" with no percentage — all
   shipped chunks guard `r.r.b != null` (checked in `MoneyFlow-DXKiMZjc.js`).
3. **Windows died at 15:35.** `_tape_stats`/`_tape_window` measured against
   `time.time()`, but the tape stops growing at the close, so every 5-minute column
   and both window tabs went blank every evening. Added `_tape_now()`, which clamps
   the reference time to the session's 15:30 when the market is shut. The 15-minute
   tab now reads a real ₹4,320 cr / 51 % buyers after the close.
4. **The heartbeat had a volume line but never a share line.** `_beat_buy_tape`
   skipped every sample because it required a fourth field in each tape row
   (`len(arr[i]) > 3 and arr[i][3]`); rows are `(ts, volume, price)`, so the series
   was empty in all 75 buckets. The guard is gone and the sum is now weighted by
   rupees instead of raw share counts. Also `beat.v` returns the session's recorded
   bars after the close (`_beat_read`) instead of an empty curve.

Additionally `market.n` was hard-coded `null`; it is now the sum of the sector nets
(the sum of the per-stock nets that carry a share), not `v × (2b−1)` over the whole
book, so the three levels of the page agree: market `n` 5,302.6 = sum of sector `n`.

New: `docs/VOLUMELENS-MONEY-FLOW-DATA.md` — field-by-field traceability for every
number the page can show, the three data sources, and the list of things that
cannot be known (sampled buyers' share, live delivery, 987-name universe, no
₹1 cr+ trade feed).

`python -m py_compile` passes for `money_flow_engine.py` and `server.py`; board
endpoint 200 in 0.19 s with `sessionYmd 2026-11-23`, `asOfLabel 15:30`,
`beat.b` 49/75 buckets filled, 980 stocks with a share, 977 with `p5`.

### River legend tells the truth about its data (2026-11-27)

The river legend claimed "each dot = a trade" and "comet = a ₹1 cr+ trade", but
the feed behind this page is 15-60 s quote snapshots, not the exchange trade tape,
and `whales` is empty without trade prints. The legend now reads "each band = one
name's traded value (sampled)" and "comets need a trade-level feed, so they stay
off". Chunk edited in place (`MoneyFlow-DXKiMZjc.js`), backup `.bak2` kept.

Also observed and left alone: when the last published bhavcopy is older than the
newest tape (today: panel 2026-11-23, tape 2026-11-25), no windows or buyer shares
can be shown without mixing two sessions, so the page falls back to the compact
view and prints "—". Fetching the missing files is not possible here - the NSE
archive returns 404 for 20261124..20261127.

### Smart Money: three numbers that were invented (2026-11-27)

Reported as "smart money was wrong, a lot of difference". Three of the four
quantities on that board were not what their labels said.

1. **Order blocks were not order blocks.** `smc_board._calc_smc_metrics` took
   "the lowest low of the last five bars, widened by 1.2 %" (and the highest high
   for supply). It is now the last candle of the opposite colour before the
   current leg, with that candle's own high/low as the zone - and `null` when
   there is no such candle, which the UI prints as "—".
2. **Fair value gaps were invented when none existed.** With no real 3-bar gap the
   code returned a synthetic one (`pct: 0.8`, prices at ±1.2 % of the last price).
   Removed. The bearish-gap distance also measured to the far edge instead of the
   near one.
3. **The displacement divisor included the day being scored.** The "normal daily
   move" was a 16-session mean that already contained the session's own range, so
   a -21 % day widened its own yardstick (~13 % for APLAPOLLO) and understated
   exactly the displacement being ranked. It now stops at the previous session.
4. **The FII/DII pressure score was a constant** - `85 if net > 0 else 38`, so a
   +100 cr window and a +60,000 cr window scored identically. It is now
   `50 + 50·tanh(net / 1.5·median|d-day net|)` over the last ~60 flows, clamped to
   1..99, and returns the basis it used (`score_basis`). 5/10/30-day windows now
   read 98 / 90 / 83 instead of 85 / 85 / 85.

Checked, not changed: the FII/DII cash flows themselves agree exactly between the
two independent sources in `fii_dii_feed` (NSE `fiidiiTradeReact` and
Moneycontrol) for 2026-11-26: FII +5,843.33 cr, DII +5,630.72 cr.

Still open: the board describes 2026-11-23 because that is the last bhavcopy in
`data/nse_bhav/raw/`, while flows run to 2026-11-26. Both NSE archive hosts return
404 for the bhavcopy files from this machine (even for 2026-11-23, a session we
already have), so the missing sessions cannot be filled from here.

### A reconciled river at /flow.html (2026-11-27)

The shipped river draws only the top five stocks per sector (`topV.slice(0,5)`
inside `MoneyFlow-DXKiMZjc.js`), and the number of stock nodes per sector is
`max(2, min(7, 2 + pace*2))`. So for a 40-name sector, five bands carry the label
and the rest of the sector's rupees have no band at all - the picture cannot add
up to the total it prints above it, whatever the numbers behind it are.

New page `data/volumelens_dump/flow.html` (served at `/flow.html`, linked from the
river card as "reconciled view ↗") draws the same board with three columns -
ALL NSE -> sectors -> stocks - and gives every sector an explicit **others** node
for the remainder, so:

    sum(sectors) == sum(stocks + others) == market.v

Verified on the 2026-11-23 board: sectors ₹1,08,170 cr, stocks+others ₹1,08,170 cr,
market ₹1,08,170 cr, 14 sectors, 987 names in the pool. The footer prints this
check, so an unreconciled payload is visible rather than implied.

Bands are sized by rupees; colour is the buyers' share (green for buyer-led, pale
green for seller-led, grey when the 5-minute classifier had too few samples - which
is the honest state after the close). Hovering a band prints its value, share and
pace. The layout is one SVG user unit per CSS pixel and re-renders on resize, so
labels stay legible at any width.

Chunk changes are string-only and backed up: `.bak2` (legend copy), `.bak3` (the
link into the river header).

### Smart money: three horizons, not one session (2026-11-27)

The board ranked exactly one thing - the last stored session's displacement - so
every refresh printed the same forty names for as long as the bhavcopy did not
advance (three sessions, on 2026-11-27). Scalping, intraday and swing are different
questions and were all being answered with that one number.

`smc_board.build_board()` now also returns a `modes` block, each ranked from the
same panel over its own window:

| mode | window | score |
|---|---|---|
| scalp | last 3 sessions | (close ÷ mean of last 3 closes − 1) ÷ (normal daily move × √0.6), weighted by volume ÷ 20-day average |
| intraday | last session | session move ÷ normal daily move |
| swing | last 5 sessions | 5-session move ÷ (normal daily move × √5) |

Each mode returns 12 bulls and 12 bears from the 183 eligible names, so the lists
genuinely differ: on 2026-11-23 the intraday leaders are TCS / PERSISTENT /
LAURUSLABS while the swing leaders are PGEL / BLUESTARCO / EICHERMOT, and scalp
puts PERSISTENT / TCS / DABUR on top with the volume weight.

`data/volumelens_dump/smart.html` (served at `/smart.html`) shows the three as tabs
with move, score and volume ratio per name. It reads the same endpoint, so it can
never drift from the board: `/api/order-blocks/board`.

The one-session `rows`/`stocks` structure is untouched, so the existing Smart Money
page keeps working. `numpy` was missing from the module's imports - added.

### The five engines are gone, not re-measured (2026-11-27)

The user asked for these to be deleted and they were measured again instead. Fixed:
nothing in the app can produce or serve Engine 1 Breakout .. Engine 5 Accumulation
any more.

Removed (files parked in `_trash/removed_engines/`):

- `backend_py/engine/swing_engines.py` (the module) and the `/api/swing/scan` route
- `api_backtests_summary`'s `combined_portfolio.json` read and the engine-detail
  handler; both now answer "the swing engines were removed"
- `core_swing` in the `/api/backtests/all` aggregator
- result files: `engine_1..5*.json`, `combined_portfolio.json`, `summary_report.json`,
  `engine_independent_breakdown.json`, `strict_engine_independent_breakdown.json`,
  `swing_engines_head_to_head.json`, `engine_scores.json`, plus the `angelone/`
  copies of the same five and `angel_composite_portfolio.json`
- generator scripts: `compare_all_swing_engines.py`,
  `backtest_engines_individually.py`, `backtest_strict_engines_individually.py`,
  `backtest_engine1_swing_breakout.py`, `backtest_engine4_support_bounce.py`,
  `rank_engines_by_pure_alpha.py`

Guards, so a stale scheduler cannot bring them back: `backtest_engine.run_all_engines_and_save()`
and `angel_backtest_runner.run_all_engines()` now raise
`RuntimeError("Engine 1-5 were removed on 2026-11-27; there is nothing to run.")`.

Verified after restart: `/api/backtests` -> `{"success":false,"message":"The swing
engines were removed; no engine portfolio is published."}`, `/api/swing/scan` -> 404,
home and `/api/order-blocks/board` 200.

### Smart Money board is now intraday, like the real one (2026-11-27)

The complaint was that our Smart Money page and VolumeLens' were "two different
steps": theirs shows FVG, OB, liquidity and structure as intraday events, ours
ranked one daily bhavcopy session. Three bugs made it worse:

1. every name carried the same `15:30` structure time, because the event was
   stamped with the session close rather than the bar it happened on;
2. every structure arrow pointed down, because the page's formatter reads `st[1]`
   numerically (`>0 ? "↑" : "↓"`) and the backend sent the strings `"bull"` /
   `"bear"`, so `"bull" > 0` was false for every row;
3. `stocks[].smc` was missing from the payload the tile strip reads, so the
   OB / FVG / LIQ lines never rendered at all.

New `backend_py/engine/smc_intraday.py` builds the board from the broker's own
5-minute candles:

- a bulk quote call ranks the whole liquid F&O universe by live displacement;
- candles are fetched only for the ~22 names each side that can reach the board,
  and cached per session under `data/smc_intraday_candles/<ymd>/` because the
  broker allows about twenty candle calls before a 45-second backoff;
- per name it computes the session's BOS / CHoCH with the bar it happened on, the
  last opposing candle as the order block, the most recent unfilled three-bar
  FVG, a sweep of the previous session's high/low, and the buyers' share from
  up-bar volume;
- the structure event shown is the *latest break in the direction of the move*,
  so a +3 % name no longer shows an unrelated bearish flip from the close.

`api_get_order_blocks_board` serves this board and falls back to `smc_board` only
when no candles are reachable. It is warmed at server start.

Verified on 2026-11-27: board `asOf 15:25`, 20 ▲ / 20 ▼, structure events at real
times (`CHoCH ↑ 13:15`, `CHoCH ↑ 12:25`, `BOS ↓ 15:20`), tiles rendering
`OB 0.1% below` / `LIQ PDH swept`, clock reading `LIVE · 15:25:00`.

`smc_board._calc_smc_metrics` was given the same numeric direction fix, so the
daily fallback's arrows are correct too.

### Chart delta and order flow: fabricated paths removed, numbers now reconcile (2026-11-27)

What the chart was actually being fed, in order of how wrong it was:

1. `generate_tradingview_matched_session()` returned a **hand-written session** -
   hard-coded deltas (`-143380`, `353550`) and `random.randint` filler - whenever a
   symbol resolved to "SIMULATED"/"TRADINGVIEW".
2. With no intraday feed, `get_session_candles()` built a whole **Brownian-bridge
   session** with `random.Random` paths, wicks and volume from the daily OHLC, then
   enriched it. The chart could therefore show bars that never existed.
3. When a 5-minute bar had no 1-minute sub-bars, the footprint placed volume on a
   **Gaussian hump** biased by candle direction, so every level of such a bar
   carried invented numbers.
4. Delta per minute was all-or-nothing (a whole minute counted as buying if it
   closed up), which pushed bar deltas to 60-100 % of volume - far more one-sided
   than a real tape.

Changes:

- candles come from the **broker** first (`_fetch_broker_candles`, 5m/1m real NSE
  prints), Yahoo only as a second source;
- both fabricated generators are gone; with no feed, `_stored_intraday()` serves the
  real stored 1-minute tapes resampled to the requested interval, and otherwise the
  caller gets an empty list;
- one delta rule for the whole series: each bar is split 50/50 +/- half of where it
  closed inside its own range (close-position estimator, shrunk 0.5). Measured over
  5 liquid names, a pure close-position split gave median |delta|/volume 0.38 and
  5 % of bars above 0.6; the shrunk rule gives 0.25-0.29 median and ~1 %;
- the footprint is scaled onto the bar's own buy/sell totals and settled on the POC
  row, so `sum(rows) == bar volume` and `sum(ask - bid) == bar delta` exactly;
- without sub-bars, volume is weighted towards the bar's typical price instead of a
  flat or Gaussian shape.

Verified on RELIANCE and TCS (5m, 5 sessions, 360 bars): footprint volume and delta
reconcile 360/360, `cvd == cumsum(delta)` 360/360, `|delta| <= volume` everywhere,
median |delta|/volume 0.286-0.288, 5 bars above 0.6, two consecutive requests
byte-identical (the old code changed a day's delta by 3x between requests depending
on which 1-minute calls the broker rate-limited).

Calibration harness: `scratch/delta_calib.py`. Not done: a side-by-side against
TradingView itself - its smart-money/volume-delta panes need an account, and without
tick prints the true aggressor split cannot be reproduced exactly. This is an
estimate from OHLCV, now a consistent and reconciling one.

## Best strategy, chosen by measurement (2026-11-28)

Asked "find the best strategy", so instead of re-reading the blended table in
`docs/ALL-STRATEGIES-BACKTEST.md` the whole bank was re-run: `scratch/best_strategy.py`
runs all 16 presets x 4 exit sets (64 runs, full window 2024-01-01 → 2026-11-23),
ranks by return per unit of drawdown with a 80-trade floor, then re-runs the six
leaders year by year (18 more runs). Results: `scratch/best_strategy.json`, log
`scratch/best_strategy.log`.

Winner: **delivery_breakout** - full window PF 1.35 / +63.1 % at 20/10/20, and the
only rule that is both near the top and still improving: at 25/8/25 (hold 25, stop
8 %, target 25 %) PF 1.24 -> 1.39 -> 1.41 across 2024/2025/2026, +19.0 % in 2026 with
a 9.1 % drawdown. `gap_and_go` (PF 1.55 -> 1.26 -> 1.03) and `minervini_stage2`
(0.99 in 2026) are decaying; `volume_breakout` (1.01 -> 0.90 -> 0.78, -26.3 % in
2026) is the one to stop trading.

Applied: the `delivery_breakout` preset note now carries the measured ranking and
its best exits, so the scanner UI shows the verdict instead of it living only in a
doc. No strategy code, sizes or exits were changed for every preset - that would
invalidate the generated `data/scanner_backtest_presets.json`, which still reflects
the 15/8/15 baseline. Regenerating it at 20/10/20 is a separate 32-run job.

Table and per-year evidence: `docs/ALL-STRATEGIES-BACKTEST.md` section 4.

## Built strategies page: win rate on the name (2026-11-28)

The 22 built strategies existed only as data (`/api/backtest/presets`,
`data/scanner_backtest_presets.json`) - nothing in the clone rendered them, so the
backtest win rate had no home. `data/volumelens_dump/strategies.html` (served at
`/strategies.html` by the existing DUMP_DIR static handler, no server change, no
restart) lists every preset and keeps the win rate **on the strategy name**:

    Delivery · Breakout + High Delivery  45.9% win   1.16  +36.4%  18.1%  879  15d

- win rate is the only number attached to the name (a pill right after it); PF,
  return, drawdown, trades and hold sit in their own columns;
- every value is read live from `/api/backtest/presets` - a preset with no measured
  run renders no percentage instead of a default (the SPA's own smart-money cards
  fall back to a hard-coded `71.6%`, which this page deliberately does not copy);
- rows are sorted by win rate, and the header line states the exit baseline
  (15/8/15), the window (2024-01-01 -> 2026-11-23) and the generation timestamp.

Verified in the browser: 22 rows, 22 with a measured win rate; e.g.
`Rocket · Momentum Breakout 43.6% win / PF 1.10 / +10.5% / 362 trades` and
`Delivery · Breakout + High Delivery 45.9% win / PF 1.16 / +36.4%`.

## Built strategies page: per-strategy detail (2026-11-28)

Each row now carries the whole measured run instead of six columns. Clicking a
strategy name expands a detail panel with no extra request (all fields come from
the same `/api/backtest/presets` payload; backup of the previous page is
`data/volumelens_dump/strategies.html.bak`):

- rule note plus the entry filters as chips (`is_stage2 = 1`,
  `delivery_percent >= 50`, ...), and the exits that run actually used;
- expectancy per trade, avg win / avg loss, winners/losers of total, Sharpe,
  Sortino, Calmar, alpha vs Nifty, exposure, net P&L, best and worst trade
  (symbol + %);
- "how trades ended" bars from `exit_breakdown` (stop_loss / hold_period /
  target_hit / still_open counts and share).

The win-rate pill stays on the strategy name only. Anything absent from the
payload renders `—`; nothing is computed or defaulted. Verified in the browser:
22 rows, 22 detail panels, panel opens/closes on click, e.g. leading-sector
pullback shows 367W / 395L of 762, expectancy ₹49, Sharpe 0.88, and 15/8/15 exits.

## Built strategies page: "suitable for" per strategy (2026-11-28)

Every row now answers what that run is actually good for, derived only from its own
backtest metrics - no new inputs, no invented bands beyond the thresholds stated in
the page's own code (backup: `data/volumelens_dump/strategies.html.bak2`):

- under each name, a muted line: holding horizon (`swing 2-3 wk`, `long hold 41d`),
  signal pace (`~17.7 signals/mo` = trades / sessions * 21) and time in market
  (`in market ~75% of days`, `mostly cash (~27%)`);
- the expanded panel leads with "Suitable for" chips plus a verdict banded on the
  run's own profit factor: >=1.3 core system, 1.1-1.3 secondary/thin edge,
  0.95-1.1 break-even, <0.95 loses at these exits; a drawdown >=20% and negative
  expectancy are appended as warnings.

Verified in the browser after reload: 24 rows (whatever `/api/backtest/presets`
returns), 24/24 with a suitability line, e.g. `High-Win-Rate · Stage 2 RSI(2) Dip
+ Fundamentals - swing 2-3 wk / ~26.5 signals/mo / in market ~75% of days`, and the
break-even row shows its warning text. Win rate remains on the name only.

## Fake-gap study: 09:15 vs 09:30 (2026-11-28)

New measurement, `scratch/fake_gap_study.py` + `docs/FAKE-GAP-INTRADAY.md`. Uses
the recorded 1-minute corpus (`data/ohlcv_1m_full`, 300 symbols, 2024-06-05 ->
2026-10-06), 31,399 gap days with |gap| >= 0.5% and 13,273 with >= 1.0%, after a
Rs 5 Cr turnover / Rs 50 price / 0.10% round-trip cost filter. Every price is a
real bar; the script refuses sessions missing the entry bar.

- gap fills by 09:30 in 46.8% of >=0.5% gaps and 31.6% of >=1% gaps (by close:
  68.9% / 56.0%);
- fading at the **09:15 open** and holding to the close: PF 1.157 (>=0.5%, avg
  +0.144%) and 1.209 (>=1%, +0.217%), but **2026 is PF 1.023 / 1.071**;
- waiting for the gap to fill and entering at **09:30**: PF 0.924 (all gaps) and
  0.935 (>=1%), and 0.843/0.860 in 2026 - the confirmation trade is a loser in
  every year;
- scalping with 0.3-0.5% target/stop loses after cost (PF 0.69-0.99); only a 1%
  target/stop survives and is break-even in 2026 (PF 0.999);
- gap-down longs carry the edge (PF 1.269 at >=0.5%, 1.522 at >=1%) while gap-up
  shorts are near break-even (1.104 / 1.062).

## Fake-gap study v2: full universe, all entry times (2026-11-28)

`scratch/fake_gap_study2.py` -> `scratch/fake_gap_study2.json`, 1,031 symbols and
89,247 gap days from `data/ohlcv_1m_full`. Extends the v1 result in
`docs/FAKE-GAP-INTRADAY.md` section 7:

- only the 09:15 entry survives: PF 1.111 net (+0.103%/trade, n=89,247); 09:30
  filled-gap PF 0.902, 09:45 0.880, 10:00 0.884, and the momentum side (trade with
  an unfilled gap) 0.903/0.869 - all negative gross too;
- 2026 by gap size (09:15, hold to close): 0.5-1% PF 0.979, 1-2% 0.897, 2-5%
  1.244 (+0.266%), 5%+ 1.679 (+0.886%);
- 2026 by side: LONG gap-downs PF 1.081, SHORT gap-ups 0.970;
- 1,027 symbols, top-10 names are 17.2% of net, but the best rows are ETFs
  (index/gold), the worst are silver ETFs - flagged in the doc as a separate
  instrument.

## Gap page in the app (2026-11-28)

New static page `data/volumelens_dump/gap.html`, served by `backend_py/server.py` as
`http://127.0.0.1:4000/gap.html` (no restart needed). Styled like `strategies.html`
(same variables, `.card`, tabular numbers, PF coloured at 1.0, win pill at 50/45%).

- data source is a served copy of the study: `data/volumelens_dump/gap_study.json`
  (byte copy of `scratch/fake_gap_study2.json`), fetched as a relative URL;
  every label is a description of a stored run id - no number is typed by hand;
- sections: header meta (corpus, gap floor, turnover filter, cost, generated at),
  four summary stats + a computed verdict, entry-timing table (14 variants in
  three groups), gap-size table with fill rates, year-by-year (2023-2026),
  2026 by gap size, long vs short, and best/worst symbols for the 09:15 fade;
- missing keys render `—` (helpers return null rather than a guess); a failed
  fetch shows the error in the meta line and empties the tables;
- verified in the browser: HTTP 200 for page (19,001 B) and JSON (57,158 B),
  no console errors, 17 run rows (14 variants + 3 group headers), 4 gap buckets,
  4 years, 4 2026 buckets, 6 side rows, 8 best/worst symbols, verdict reads
  PF 1.111 at 09:15 vs 0.902 at 09:30.

To refresh the page, re-copy the study JSON over `gap_study.json`; the HTML reads
it on every load.

## Better-strategy search (2026-11-29)

Full write-up in `docs/BETTER-STRATEGY-2026-11.md`. New scripts:

- `scratch/strategy_lab.py` — 66 configurations across ten families on `data/ohlcv_3y`
  (969 symbols, daily, 2023-09 -> 2026-09). Entry at the next open after the signal close,
  0.28 % round-trip cost, stop-before-target, Rs 1 L / Rs 10 k / 20 slots, cash-limited.
- `scratch/meanrev_lab.py` — 60-point sweep around the one family that survived.
- `scratch/meanrev_verify.py` — final rule vs monthly-liquid baselines, per-year internals.

Outcome: every classic entry (20/55/250-day breakout, VCP, pullback, RSI2, gap-and-go,
20-stock momentum) lost after cost; stops made mean reversion worse. The only rule positive in
all three years is buying a >= 12 % five-session drop while above the 200-DMA, holding five
sessions, no stop: PF 1.40, +0.91 %/trade, 919 trades, yearly PF 2.05/1.26/1.25, but only
+19.1 % on a cash-limited Rs 1 L / 20-slot portfolio (26.3 % DD) because signal bursts cannot
fit. A 50-DMA / 3-day variant returns +42.2 % at 8.3 % DD but earns almost all of it in 2026.

Two bugs were found and fixed while doing this, and both matter for how the numbers read:
breakout tests initially compared today's close to a high that included today's bar (zero
trades), and the portfolio sim allowed 20 x Rs 10 k against Rs 1 L (2x leverage), which
inflated returns and drawdowns; every figure now respects the cash limit.

## Reality check: why every rule reads as a loser (2026-11-29)

New `scratch/reality_check.py` -> `scratch/reality_check.json`; write-up in
`docs/BETTER-STRATEGY-2026-11.md` §10. It measures the null every rule must beat:

- Random next-open entry, hold 5 sessions, 30,000 draws: **-0.287 % net/trade, PF 0.869**
  (median -0.644 %, 5.6 % sd). With a 200-DMA gate it is -0.353 %, PF 0.843. Hold 10 is
  -0.102 %, PF 0.965. So the baseline for a five-day rule is roughly -0.3 %, not 0.
- Friction: 50.4 round trips a year at a five-session hold = **14.1 % a year** (10-day 7.1 %,
  20-day 3.5 %). Cost dominates short-horizon systems on this data.
- Universe 2023-10..2026-09: median +39.3 %, mean +102.9 %, 72.1 % positive; top 1 % of
  symbols = 32.4 % of all gains, top 5 % = 50.3 %. Yearly median 2024 +22.5 %, 2025 -6.8 %,
  2026 +3.8 %.
- The >= 12 % dip rule against its own null: day-clustered 95 % CI **[+0.07 %, +1.72 %]**, P(mean <= 0) = 1.4 %, outside the random-uptrend null ([-0.80 %, -0.07 %]). But the best
  5 % of trades supply 93.6 % of the net, ten symbols 35.1 %, worst losing streak 12, and
  39.4 % of 20-trade windows are negative.
- Tallies: 24/66 lab configs PF > 1 (4 positive every year, median PF 0.933, median return
  -6.7 %); 15/24 app presets PF > 1 (median 1.075, +10.7 %) against equal-weight +82.8 %.
- Gap study: momo variants 0.80-0.90 PF, fill-dependent fades 0.81-0.90, only 09:15 fades
  1.11-1.13 at 0.1 % cost over 89,247 gap days.

Nothing in the app was changed; these are measurement artefacts only, so no page or server
change was needed.

## Shipped: panic-dip preset + `dip.html` lens (2026-11-29)

Third change of the same day, this one is live code, not measurement. The one rule that survived
reality check is now a preset and a lens page.

Engine (`backend_py/engine/scanner_backtest.py`) gained two narrow capabilities instead of the
preset faking them:

- `rank_by` / `rank_asc` in a preset config: the scan loop now sorts by that column (default
  stays `rvol` descending), and the config is echoed in `_summarise` so the UI can say what it
  ranked on.
- Optional `exits`: `stop_loss_pct: null` and `target_pct: null` now mean "no stop / no target".
  An **absent** key still falls back to the legacy 5 % / 10 % defaults, so every saved config
  keeps its old behaviour.

New preset `panic_dip_15_200dma` — "Panic · 15% 5-Day Dip in an Uptrend", category Panic:
`perf_1w ≤ −15`, `above_ema200`, `price ≥ 50`, `min_liquidity ≥ 5` Cr, rank `perf1w` ascending,
`hold_days 5`, no stop, no target. Measured on the app bhavcopy panel 2024-01-01 → 2026-11-23:
**+54.9 %, PF 1.40, 551 trades, win 50.09 %, max DD 19.94 %, exposure 23.6 %**, and positive in
each year separately (+13.92 / +11.55 / +26.94 %). Why −15 % and not the lab's −12 %: at −12 %
the same run is −5.51 % / PF 0.98 on this panel. The ₹50 price floor is a measured no-op at that
level (a ₹5,000 probe cut it to 22 trades, so the filter does work — it just never binds).

Regenerated the whole bank so the row is not hand-written: `scratch/run_all_presets.py` →
`data/scanner_backtest_presets.json` and `..._detail.json`, 25 rows, backups at `.bak`. The
other 24 rows are unchanged (spot check: `all_factor_confluence_alpha` still PF 1.30 / +66.09 %).

New lens page `data/volumelens_dump/dip.html` + `dip_study.json` (built by
`scratch/build_dip_study.py`): the app-panel run, the eight-variant threshold table, the per-year
split, the random-entry nulls, and the lab's trade-level dissection, each block labelled with
which dataset it came from — plus a "what this page does not say" list (in-sample threshold,
unadjusted prices, 2026 carries it, no stop). Same visual language as `gap.html`; no build step.

Verified: `/api/backtest/presets` returns 25 rows with this one at `rank_by: perf1w` and the null
exit config; `strategies.html` renders the row in the browser (name pill 50.1 % win, PANIC,
"Suitable for short swing ≤ 5d · ~16.2 signals/mo · mostly cash (~24 %)", 1.40, +54.9 %,
19.9 %, 551, 5d); `dip.html` renders every stat with no blanks. Server for both pages:
`python -m uvicorn backend_py.server:socket_app --host 127.0.0.1 --port 4000`.

Scratch used: `scratch/run_dip_preset.py`, `scratch/dip_preset_sweep.py`, `scratch/dip_year_split.py`
(+ their `.json` / `.log`), `scratch/build_dip_study.py`. Write-up: `docs/BETTER-STRATEGY-2026-11.md`
§11.

### Signal density: `dip.html` now shows how often the rule finds anything (2026-11-30)

"The finder finds nothing" was measured rather than argued. New `scratch/signal_density.py`
-> `scratch/signal_density.json` reproduces the preset's filters on the app panel per session
(perf1w from close[-5], 200/50-DMA, price floor, 20-day mean turnover) and counts qualifying
names. `scratch/build_dip_study.py` now carries the result into `dip_study.json` as `density`
(and `lastSession`), and `dip.html` gained a "What it finds, day by day" card.

Measured, 727 sessions 2023-12..2026-11-23:

| rule | signals | sessions with none | median/day | p90/day | max/day | 2026 mean/day |
|---|---|---|---|---|---|---|
| shipped −15 %, 200-DMA, liq 5 Cr | 651 | 66 % | 0 | 3 | 18 | 1.42 |
| −12 %, 200-DMA, liq 5 Cr | 1,781 | 47 % | 1 | 6 | 49 | 3.80 |
| −15 %, 50-DMA, liq 5 Cr | 305 | 76 % | 0 | 1 | 8 | 0.65 |
| −10 %, 200-DMA, liq 5 Cr | 3,672 | 38 % | 2 | 12 | 85 | 7.75 |
| −15 %, 200-DMA, liq 1 Cr | 679 | 65 % | 0 | 3 | 20 | 1.50 |
| −8 %, 200-DMA, liq 5 Cr | 7,280 | 32 % | 4 | 26 | 141 | 15.46 |

So the shipped rule is empty on two sessions in three, and on 90 of 219 sessions in 2026. That
is the rule working: the looser rows that fill the calendar are the same ones that measured
−4.68 % / PF 0.98 (−10 %) and have never been validated (−8 %). The page says exactly that
next to the table, so an empty day is not read as a broken finder.

The "last session" block lists the qualifying names for 2026-11-23 (SHRINGARMS, SKYGOLD) and
the ten closest misses above the 200-DMA with their `perf1w` (SSWL −14.05 %, MSTCLTD −13.39 %,
MACPOWER −12.01 %, ...), labelled as misses, not signals — and notes that the data ends there,
so a newer list needs a newer bhavcopy, not a code change.

Checked in the browser on `http://127.0.0.1:4000/dip.html`: all six density rows, the 66 % /
90-of-219 sentence and the last-session block render with values; JS was syntax-checked with
`node --check` after two quoting bugs were fixed in the new block. Backups:
`dip.html.bak`, `dip_study.json.bak`.

### Second-round sweep and `panic_dip_15_50dma` (2026-11-30)

`scratch/dip_v2_sweep.py` -> `scratch/dip_v2_sweep.json` ran 15 configurations of the same
five-session panic through the app engine (hold 7/10/15, thresholds −18/−20, 50-DMA instead of
200-DMA, delivery and rvol confirmations, ranking and sizing changes). Full table in
`docs/BETTER-STRATEGY-2026-11.md` §12. The result that matters:

- **−15 %, above 50-DMA, hold 5: +61.6 %, PF 2.04, 266 trades, win 58.7 %, max DD 14.1 %**, against
  +54.9 % / PF 1.40 / 551 trades / 19.9 % DD for the shipped 200-DMA preset. Positive in every
  year (`scratch/dip_v2_years.py`: 2024 +31.9 PF 3.46, 2025 +16.6 PF 2.18, 2026 +16.0 PF 1.55).
- Removing the trend gate entirely is catastrophic (−71.2 %, PF 0.67, 77 % DD), and −18 %/−20 %
  remove the edge (+2.4 %/+1.2 %), so the gate and the −15 % threshold are both load-bearing.
- Hold 15 earns +94.6 % at 36 % DD; hold 10 +78.4 % at 22.5 %. Hold 5 with the 50-DMA gate is the
  only row where return, PF, drawdown and expectancy improve together, so that is what shipped.
- ₹5 k positions (same rule, half the size) turn 19.9 % DD into 9.4 % DD at +46.6 % — the cheap
  risk dial if the drawdown matters more than the return.

Shipped as preset `panic_dip_15_50dma` ("Panic · 15% 5-Day Dip in a 50-DMA Uptrend") next to the
200-DMA one; the bank was regenerated from source, so both rows come from real runs
(`data/scanner_backtest_presets.json`, 26 rows, generated 2026-11-30T10:46). In the browser
`strategies.html` shows both panic rows with the win pill on the name and its own suitability
line (`~7.8 signals/mo`, `~10 %` time in market for the 50-DMA row).

Two corrections made along the way, both worth remembering:

- **`gap_and_go` and `gap_fade` were in the bank but missing from `PRESETS`**, so regenerating the
  bank silently dropped them. Both are re-added to `scanner_preset_backtests.py` with their
  existing filters and exits; the regenerated bank reproduces their old numbers exactly
  (gap_and_go PF 1.12 / +31.82 %, gap_fade PF 0.77 / −49.42 %).
- The two "50-DMA" rows in the earlier sweep were **mislabelled −15 %** on `dip.html`; that sweep
  left the threshold at its −12 % default while adding a 50-DMA gate on top of the 200-DMA one.
  Labels now read "−12 %, above 200- and 50-DMA"; the real −15 %/50-DMA rows come from the second
  sweep. `docs/BETTER-STRATEGY-2026-11.md` §11 was corrected the same way.

`dip.html` gained the two second-round rows in "Same rule, different gates" and a note pointing at
the new preset; JS re-checked with `node --check`, page reloaded in the browser and all 11 variant
rows render with values.

### Failure scan and the Rs 15 Cr floor (2026-11-30, later the same day)

`scratch/dip_failure_scan.py` -> `scratch/dip_failure_scan.json` splits the stored run into months,
streaks, symbols, drop-depth buckets, turnover buckets and equity episodes by joining the trade
list back to the panel for `perf_1w` and turnover at signal time. The point was to stop quoting one
PF and find which piece earns it.

It found a flat bucket: with the Rs 5 Cr floor, 55 of 266 trades came from names turning over
Rs 5-15 Cr at **PF 1.06 / +0.15 % average**, against 2.24 at Rs 15-50 Cr and 2.57 above Rs 50 Cr.
`scratch/dip_liq_fix.py` -> `scratch/dip_liq_fix.json` then swept the floor:

| floor | return | PF | trades | win | DD | expectancy |
|---|---|---|---|---|---|---|
| 5 Cr | +61.57 % | 2.04 | 266 | 58.7 % | 14.10 % | 231 |
| 10 Cr | +60.85 % | 2.18 | 236 | 59.3 % | 14.11 % | 258 |
| **15 Cr (shipped)** | **+65.30 %** | **2.53** | **215** | **60.9 %** | **13.96 %** | **304** |
| 25 Cr | +54.72 % | 2.65 | 177 | 61.6 % | 14.18 % | 309 |

Per year at 15 Cr: 2024 +30.85 PF 4.01, 2025 +14.78 PF 2.47, 2026 +19.30 PF 1.95 — better than the
5 Cr version every year, so `panic_dip_15_50dma`'s filter was changed to `min_liquidity >= 15` and
the bank regenerated again (26 rows, generated 2026-11-30T11:01). API now reports the preset at
PF 2.53 / +65.30 % / 215 trades / DD 13.96 %.

Other cuts from the scan, now on the page: 8 of 35 months negative (worst 2026-10 at -3.00 %),
longest losing run 9 trades (from 2026-02-10), 46 of 133 symbols lose money, the ten best carry
58.1 % of the net, signals between -20 and -25 % are weaker than -15 to -20 %, and the deepest
equity dip is 14.0 % over 145 days (2026-02-05 -> 2026-06-30). Weekday was a false lead: Wednesday
lost on the 5 Cr version and is positive after the floor change, so no weekday filter was added.

`dip.html` gained a "Where it loses" card (losing months, streak, worst symbols, turnover table
with the removed bucket, deepest episode) fed by `dip_study.json` `failures`, plus two more rows in
the variants table (15 Cr shipped, 25 Cr). JS re-checked with `node --check`; page reloaded and
every block renders with values. Write-up: `docs/BETTER-STRATEGY-2026-11.md` §13.

### Panic preset in the live scanner UI (2026-11-30)

The backtest was visible (Backtest History on `/scanner` listed both panic rows), but the rule could
not be run as a live screen: the custom scanner (`/custom-scanner`, `public/custom-scanner.html`
and the SPA builder) had no `perf_1w` or turnover filter at all, and `min_liquidity` means **market
cap** there, not traded value. So the preset could not be expressed in the UI even by hand.

Changes:

- `backend_py/engine/full_app_endpoints.py`, `eval_filter`: added `perf_1w` (with `<=` support) and
  `turnover` / `turnover_cr` (uses `turnoverCr`, i.e. the 20-day traded value in crores, explicitly
  distinct from `min_liquidity`'s market cap). Without these, a `perf_1w` filter fell through to
  `return True`, i.e. matched every stock.
- Same file, `SAVED_CUSTOM_SCANNERS`: new entry `panic_dip_15_50dma` ("Panic · 15% 5-Day Dip in a
  50-DMA Uptrend (PF 2.53)"), filters `perf_1w <= -15`, `above_ema50`, `price >= 50`,
  `turnover >= 15`. It now appears first in **Your Scanners** on `/scanner` (16 scanners) with its
  description, filter chips and a working Run Scan.
- `public/custom-scanner.html`: added a `PANIC` chip to the legacy preset row, the matching
  `PRESET_FILTERS.PANIC` set, and a preset-specific empty message so `0 matched` is explained
  ("rare by design, ~6 signals a month") instead of the generic "relax your filters".

Verified: `/custom-scanner` (API) returns 16 scanners with the panic one first; the SPA `/scanner`
renders the card and opens the builder with all four filters loaded (`Perf 1w <= -15`, `Above 50
EMA`, `Current Price >= 50`, `Turnover >= 15`) and 19 ms execution; the legacy page's PANIC chip
fetches and shows the rarity message; filter plumbing checked individually - `perf_1w <= -15`
returns 5 names, `turnover >= 15` 543, `above_ema50` 438, and the full chain driven at `-10 %`
returns SSWL (with `-15 %` it is legitimately empty on the 23 Nov panel).

### Every preset is now a runnable scanner (2026-11-30)

Instead of hand-copying one scanner per strategy, `api_get_custom_scanners` now returns
`SAVED_CUSTOM_SCANNERS + _preset_scanners()`: the second list is generated from
`scanner_preset_backtests.PRESETS` and the stored metrics, so the scanner page cannot drift from
the Backtest tab. Each entry is named `<preset name> · PF x.xx · +yy.y%`, carries the preset's own
note, and ends with the backtest exit (hold/stop/target) explicitly marked "not part of a live
scan".

Two translations are made, and both are deliberate:

- `min_liquidity` in the backtest means **20-day traded value**; in this scanner the same name has
always meant **market cap**. Generated scanners convert it to `turnover`, so a preset means the
same thing in both places.
- Filters the scanner did not implement (`uptrend_stack`, `abs_change_below`) were added to
  `eval_filter`; before that they matched every stock, because unknown types fall through to
  `return True`.

Result: **29 scanners** in Your Scanners on `/scanner`, covering all 26 backtest presets (nine were
already there as curated scanners, so 13 are generated) plus the five engine/curated extras. Spot-run
through the API: gap_and_go 2 matches (141 ms), volume_breakout 5, delivery_pullback 321,
rocket_breakout 13, panic_dip_15_200dma 0 on the 23 Nov panel. Rendered in the browser at 29 with
the PF tags.

Known softness, not fixed here: the live scanner's `delivery_percent` falls back to 42 when the
feed lacks a value, and several scoring fields (`rsi`, `adx`, `rs_rating`) are derived from price
change when the source has none. Any preset that filters on those therefore screens differently
from its backtest; the ones built on price, trend, volume and turnover (the panic rules, the
breakouts) line up.

### Scanner audit: 29 scanners, filter by filter (2026-11-30)

Measured instead of assumed, with two throwaway probes: `scratch/scanner_audit.py` runs every
scanner four ways (full set, each filter alone, each filter removed) and `scratch/scanner_filter_probe.py`
runs each filter type against the whole 1,006-symbol universe. Results in `scratch/scanner_audit.json`
and `scratch/scanner_filter_probe.json`; write-up in the artifact "Stock Scanner Audit".

What the measurement found, all of it still unfixed:

- The indicator columns in `api_run_custom_scanner` (lines ~1095-1145) are arithmetic on the day's
  change: `rsi = 50 + perf1M*0.9 + perf1W*0.6 + chg*0.5`, `adx = 26 + |chg|*1.5` (so ADX is never
  below 26), `rs_rating = 75 + chg*2` (30 distinct values across 1,006 stocks),
  `reversal_detected = chg > 0.5`, `pattern_vcp = delivery% > 35 and rvol < 1.3`.
- No-op filters: `pattern_vcp` passes 801/1006, `fundamental_score >= 60` passes 599/1006,
  `delivery >= 50` passes 445/1006 with a 42.0 default when the feed is missing.
- Duplicate scanners, proven by identical result sets: `sniper_stage2` == `sniper_vcp` (252 names),
  `st_sector_pullback_quality` == `hw_sector_pullback_of` (17).
- Over-loose screens returning 25-50 % of the universe: delivery_accumulation 509, delivery_exhaustion
  445, delivery_pullback 323, engine_2_trend_follow 290, minervini_stage2 289.
- `market_cap_cr = avgTurnover * 150`, so every market-cap filter is a turnover filter scaled by 150.
- Gap scanners run on the last daily close, so `gap_and_go` cannot express an intraday setup and
  `gap_fade` selects gap-ups that already failed.

Entry / no-entry rules with sources (Scanz, Clear Tape, ChartMill, Connors RSI-2 write-ups, TejHQ on
delivery) are collected per family in the artifact, since they are guidance rather than code.

### Case 1: sniper_vcp tuned from −1.5 % to +31.3 % (2026-11-30)

First scanner taken through the fix loop. Old definition was `rule: sepa_vcp` (stage 2 + VCP).
Measured on 2024-01..2026-11 it lost money (PF 0.98, −1.49 %), and the VCP flag is the reason:
`pattern_vcp` passes 80 % of the universe, so it selected nothing.

A first sweep looked like it proved something but proved nothing: `scanner_backtest._run_job`
replaces the mask with the rule's mask when `rule` is set, so every added filter was ignored and all
six variants returned identical numbers. That is worth knowing on its own — any preset carrying a
`rule` cannot be tuned by adding filters.

Second sweep expressed the scanner as filters only (real `vcp`/`stage2` features) and varied
exits and conditions (12 variants, `scratch/tune_sniper_vcp2.py`). Result: dropping VCP and requiring
a close within 5 % of the 52-week high, RVOL ≥ 2× and ≥ ₹15 Cr turnover took the same idea from
−2.18 % (PF 0.99) to +31.28 % (PF 1.11, 1071 trades, DD 22.7 %). Holdout 2025-06..2026-11
(`scratch/tune_sniper_vcp_holdout.py`), which the sweep never saw: base −7.85 %, tuned **+24.01 %**
(PF 1.16, alpha +21.45). Exit A/B was already 15/8/15, so the exit kept.

Promoted into `scanner_preset_backtests.PRESETS` as `sniper_vcp` → "Sniper · Stage 2 Near 52W High
(tuned)", no `rule` key, filters `is_stage2`, `volume_ratio ≥ 2`, `price_near_52w_high ≤ 5 %`,
`min_liquidity ≥ 15`. Bank regenerated (`data/scanner_backtest_presets.json`,
generatedAt 2026-11-30T12:36, row now +31.28 % / PF 1.11).

### Scanner cards now green / red (2026-11-30)

`api_get_custom_scanners` attaches a verdict to every scanner from the stored metrics:
`color` = `emerald` when the backtest made money, `red` when it lost, absent when the scanner has
no measured backtest (engine 3/4/5), plus a `perf` block (return, PF, trades, max DD, verdict).
The SPA builds the card tint from a hardcoded `Lt.purple`, so the built bundle
`data/volumelens_dump/assets/CustomScanner-ReHwZ8FH.js` was patched (`.bak` kept) from
`const g=Lt.purple,k=i.filters||[]` to `const g=Lt[i&&i.color]||Lt.purple,...`; any scanner without
a colour keeps the old purple. Split across the 31 scanners: 19 green, 7 red, 5 unmeasured.
Verified in the browser: "Engine 2 · Trend Follow" and "Rocket · Reversal" render red-500,
"Panic · 15 % 5-Day Dip in a 50-DMA Uptrend" and the tuned sniper render emerald-500.

### Order flow: the invented numbers removed (2026-11-30)

The order-flow page's bubbles were fabricated in `orderflow_engine.get_big_trades`:

```
frac = 0.18 + ((hash(str(ts)) % 16) / 100.0)
qty  = max(35000, int(vol * frac))
```

The printed quantity was a **hash of the bar's timestamp**, with a 35,000-share floor - so a
5-minute bar that traded 1,000 shares still showed a 35,000-share "institutional block". The
docstring even called it "calibrated with authentic institutional lot sizes". Side was
`close >= open`, price was the candle POC, and absorption used a fixed 30,000-share threshold that
meant nothing at ₹1,350 or ₹80.

What was *not* fake: per-candle delta and CVD are computed from real 1-minute sub-bars with a
tick-rule polarity (and a close-position split, flagged per candle, when there are no sub-bars).
Checked on the live payload: CVD equals the running sum of delta on every bar, and |delta| <= volume
always.

Changes:

- `get_big_trades` rewritten: a bubble is a bar whose volume is >= 4x the session median **and** in
the top decile. Quantity is that bar's own volume, price its close, side its own delta sign,
absorption decided relative to its own volume. Nothing is scaled or invented, and no bar can report
more than it traded. Each row carries `derived: true` / `basis: "bar_burst"`.
- `server.py`: `"synthetic": True` was hardcoded on every intraday response, real broker bars
  included. New `_of_provenance(candles)` returns `deltaBasis` (`1m_tick_rule` /
  `close_position_estimate` / `mixed` / `none`), `estimatedBars` and `candleCount`, and `synthetic`
  now means "delta came from estimates". All three candle responses also expose `bigTrades`
  alongside the old `syntheticBigTrades` key.
- `/orderflow/history/deltas` reports the same `deltaBasis` / `estimatedBars`.
- Scanner rows: `delta` and `cvd` were `vol * 0.08` and `50 + change * 4.5`. Both are now `null`
  with `deltaBasis: "unavailable_daily_bars"` - daily bars carry no order flow, so the honest answer
  is "not measured". The `cvd_divergence` filter no longer answers "the stock closed up".
- The built page's indicator description ("Single big orders, as bubbles") was patched to "Large bar
  prints (not single orders - no tick tape)" in `OrderFlow-79MJWPzI.js` (`.bak` kept).

Verified against the running server: RELIANCE 5m now reports `synthetic: false`,
`deltaBasis: 1m_tick_rule`, 0 estimated bars; all 16 bubbles have a quantity that is exactly a real
bar volume (checked by set membership) and |delta| <= quantity; 336 deltas with zero CVD
mismatches; scanner rows return `delta: null`. The page loads and logs "Successfully loaded 336
candles" / "Applied historical deltas" / "Historical big trades: 16".

### Big trades made visible on the chart (2026-11-30)

After the honesty fix the bubbles were correct but invisible in practice. The chart draw loop
(`useChartData-CYeGNGEf.js`, `bigTradesRenderer`) skips any trade whose candle index is outside the
visible range, and the detection rule - volume >= 4x the median of the whole 5-session window and in
the top decile - produced 16 bubbles, all on 23-27 Nov, **none on the live session** (30 Nov's
heaviest 5m bar was 339 359 against a window p90 of 389 096). Hence an empty chart.

Detection changed to a *recent* baseline, which is what the TradingView "Big Trades" scripts do
(bubble per volume cluster, sized by volume):

- a bar qualifies at volume >= **2x the median of the previous 50 bars**, or
- the bar is one of the **top 3 volume bars of its own session**;

quantity remains the bar's own volume, price its close, side its delta sign, plus `ratioToBaseline`
and `sessionTop` on each row. Nothing is invented - it only changes which real bars get a bubble.

Result on RELIANCE 5m: 54 bubbles instead of 16, and 3 on the current session (09:15 160 017,
12:00 141 899, 13:15 156 628), so the visible window is populated. Confirmed on screen: a green
"1.6L" bubble at 1388.3 and red/green markers from the same feed. `/chart` redirects to
`/order-flow`, so this one renderer covers the chart page.

### Big-trade signal families measured (2026-11-30)

Tested the logic families behind the TradingView "Big Trades" scripts (their Pine source is not
accessible, so these are re-implementations, not copies) in `scratch/pine_variants_fast.py`: seven
intraday families on 5-minute bars from the 1m tapes (980 symbols x 14 sessions, 20 Oct-29 Oct 2026)
plus a daily family on the bhavcopy panel. Next-bar-open entries, 0.10 % intraday / 0.28 % daily
cost, and a random-entry control through the same harness (gross -0.004 % at 5 minutes).

Findings (full numbers in `scratch/pine_variants.json`, write-up in the "Big Trades Pine scripts
tested" artifact):

- After costs, **no family is positive**. Volume-spike, time-of-day-rvol, delta-surge and
  cluster families all land at -0.10 to -0.13 % per trade, i.e. the cost and nothing else; their
  gross mean is within 0.5 bp of the random control.
- Gross of costs, two have an edge over random: **absorption** (heavy volume, small range, close
  mid-bar, faded, held to the close) at +4.9 bp gross / +6.7 bp over control on 4,550 signals, and
  **breakout_burst to the close** at +4.6 bp / +6.4 bp on 965. Both are ~half the 10 bp cost.
- **Daily volume burst is negative**: -5.8 bp gross per trade at 1 day, -13.5 bp at 3, -15.4 bp at 5
  (107,095 signals, PF 0.73-0.83). High-volume daily bars underperform their own direction, which is
  the swing version of the same idea - including the rule our chart bubbles use.
- Horizon classification: 5-15 min (scalping) PF 0.43-0.61; 30-60 min (intraday) PF 0.63-0.78; only
  the hold-to-close variants beat random; 1-5 day (swing) clearly negative.

Practical read for the app: keep the bubbles as an attention/marking tool, not an entry signal.
`absorption` is the one worth developing further.

### Live test on the sessions after the panel (2026-12-01)

The backtest panel ended 2026-11-23. Downloaded the five NSE bhavcopy sessions that traded since
(24/25/26/27/30 Nov; the 24 Nov archive file actually contains 23 Nov data and dedupes away) into
`data/nse_bhav/raw/`, so `scanner_backtest.load_panel()` now covers **20231213..20261130, 672,482
rows**. Old panel kept as `data/scanner_backtest_panel.parquet.bak_20261130`.

`scratch/live_strategy_test.py` runs every preset on those live sessions with its own rule (named
rules via `scanner_rules.mask`, filter presets via `scanner_backtest._mask`), entry at the next
session's open, marked to the 30 Nov close, 0.28 % round-trip cost. Output
`data/live_strategy_test_20261130.json`.

**Corporate actions:** bhavcopy is unadjusted, so TECHM's 1:2 split on 30 Nov looked like a -47 %
loss. The script detects split-shaped opens (previous close / open ~ a clean ratio >= 2) and divides
the entry price by the factor; 12 such events exist in the panel.

Results (live window 25-30 Nov, baseline = every tradable stock, 5,181 entries, avg +0.50 %, median
+0.09 %): panic_dip_15_50dma +17.50 % (1 position), panic_dip_15_200dma +4.14 % (10), VWAP #1 AVWAP
pullback +1.73 % / 76.5 % win (17), Minervini Stage 2 +1.22 % (611), Momentum Leaders +0.97 % (837),
Delivery Downtrend Exhaustion +0.95 % (93), sniper_vcp +0.71 % / median +1.17 % (19), Delivery
Pullback +0.59 % (656). Losers: Gap & Go -2.36 %, Stage-2 Base Breakout -2.27 %, RSI(2) dip -1.24 %.
Seven presets signalled only on 30 Nov and enter 1 Dec (Rocket 28 names, VWAP #2, both TradingView
ports, Whale Detector).

### Live-test fills written into the call history (2026-12-01)

`scratch/record_live_history.py` turns the live run into **closed calls** and appends them to
`data/live_history_board.json` (the closed-call board the history page and
`scripts/liveCallBookReport.py` read; old file kept as `live_history_board.json.bak_live_test`).

Each row is one lot: `qty: 1`, one entry price (next session's open), one exit price (30 Nov close),
`realizedPnLPct` gross, `netPnLPct` after 0.28 % friction, `realizedPnLVal` in rupees, plus
`strategyId`/`strategyName`/`category`, `target1` (+15 %), `stopLoss` (-8 %) and `source:"LIVE_TEST"`
so they can be told apart from the engine's own closures. Positions are capped at 20 per strategy per
session (the book's max-positions), so 501 fills were recorded across 186 symbols; history is now 664
rows. Entries from the 30 Nov signals are deliberately absent - they have no exit yet.

### POC + delta strategies tested (2026-12-01)

`scratch/poc_delta_strategy.py`: six intraday variants on 980 symbols x 14 sessions of 5-minute bars
(session profile built bar by bar from typical price, so the POC has no look-ahead) plus a daily
20-session composite-POC swing variant. Next-bar-open entries, 0.10 % / 0.28 % cost, random-entry
control through the same harness (gross -0.5 bp).

Result: **nothing clears cost.** POC reclaim long, fade up, break up/down are at or below random
(-0.10 to -0.32 % net). The only two with a gross edge are the short-side value-area failures held to
the close: `poc_fade_dn` +4.1 bp gross / +2.4 bp over control, `poc_reclaim_dn` +3.4 bp - both about
40 % of the 10 bp cost, so they lose 6-7 paise per trade net. Swing `day_poc_reclaim` is worse than
random at 1 day (-0.40 % vs -0.28 %), as expected when a profile is approximated from daily bars.
`poc_break_dn` (short a new low below POC) is the worst: -32 paise at the close.

### Shared Grow Better rail + top bar on every satellite page (2026-12-01)

`public/gb-shell.js` is a single drop-in that injects the same rail and top bar the Board uses, so the
side pages stop being dead ends:

- **Sidebar**: brand, three groups (Grow Better / Scanners & Strategies / Market & Order Flow) and   15
  links - Dashboard, Strategy History, Stock Scanner, Delivery Scanner, Scalping Wire, Opening Range,
  Mutual Funds, Order Flow, Smart Money, Market Pulse, Sector Map, News, Live Tape, Chart Viewer,
  Stock Lens. The current page is highlighted
  from `location.pathname` (`.html` and pretty routes normalise to the same entry). Collapsible to a
  72 px icon rail, remembered in `localStorage`; below 900 px it is an off-canvas drawer with backdrop
  and Esc to close.
- **Top bar**: page name, live NIFTY / BANKNIFTY from `/api/market/indices`, market status from
  `/api/market/market-status`, an IST clock and Refresh. A missing number renders as `-`, never a guess.
- The page body gets `padding-left/top` equal to the rail and bar, so page CSS did not have to change.
- Wired into: screener, custom-scanner, market-pulse, sector-map, delivery-scanner, dashboard2, news,
  tape, scalping, stock-lens, chart-viewer, or1. `data-hide` removes a page's own duplicate header row
  (`.topbar` on screener, `nav.nav-links` on the market trio + dashboard2).
- Six of those pages (custom-scanner, market-pulse, sector-map, delivery-scanner, dashboard2,
  stock-lens) also loaded `public/js/volumelens-nav.js`, which injected a second, dark-blue VolumeLens
  rail - two sidebars side by side. `initVolumeLensLayout()` now returns early when
  `window.__GB_SHELL__` is set (gb-shell's script runs first), so only the shell rail is drawn; the AI
  Mentor drawer and `window.openAIMentor` are still created because the Stock Scanner uses them.
  Backup: `public/js/volumelens-nav.js.bak_gbshell`.
- Brand follows the rail too: the page headers that still said VolumeLens now carry the Grow Better
  logo + name (market-pulse, sector-map, delivery-scanner, stock-lens, dashboard2 "Grow Better
  Terminal"), the scanner loading line says "Computing Grow Better quantitative models", and the
  `<title>` of those pages plus custom-scanner and chart-viewer end in Grow Better.
- One brand in the top bar: the crumb is just **Grow Better** - no page name beside it, because
  "Opening Range", "Stock Scanner" and the like read as a second product next to the GROW BETTER
  rail. `data-title` is now ignored by the bar (still accepted, so existing tags keep working);
  `or1.html` also joined `GB_PAGES` as "Opening Range" (`/or1.html`), so it is reachable and
  highlighted from every rail.
- One list drives every rail: `gb-shell.js` publishes `window.GB_PAGES` (plus `GB_ICONS`),
  `public/gb-nav-sync.js` appends only the entries a page's own rail is missing, cloning one of that
  rail's anchors so the styling matches, skips the page you are on, normalises `/x` vs `/x.html` so
  nothing duplicates, and re-applies after the React rail re-renders. Wired into `board.html`,
  `final.html` and the compiled `data/volumelens_dump/dashboard.html` with
  `<script src="/gb-shell.js" data-sync-only></script>` + `gb-nav-sync.js` (backups `*.bak_navsync`).
  Result: the Terminal rail gained a "Grow Better" section with 10 links (Live Board, Delivery
  Scanner, Scalping Wire, Mutual Funds, Sector Map, Time & Sales, News, Stock Lens, Chart Viewer,
  Quant Terminal); the Board rail gained Quant Terminal. `/final.html` always redirects to `/`
  (`handleHash`), so its "Terminal" entry was dropped from `GB_PAGES` instead of shipping a dead link;
  "Charts" was renamed "Chart Viewer" because the Terminal rail already has its own in-app Charts.
- The satellite pages now carry the **Grow Better app's own sidebar**, copied from the app: Dashboard,
  then Scan (Custom Scanner [AI], Market Pulse, Smart Money), Analyze (Charts [AI], AI Mentor [AI],
  DeepView [AI]), F&O (Options Lens [AI], Strategy Builder, F&O Brain) and Trade (Portfolio). `PAGES`
  in `gb-shell.js` holds exactly that list; an `ai: true` entry renders the purple AI tag, and each href
  is the app route, so `/custom-scanner.html` highlights Custom Scanner through the usual `.html`-vs-
  pretty-route normalisation. The `/api/gb-pages` discovery that used to append every page in `public/`
  is no longer called from the shell - the rail is this fixed list.
- The in-page embed pane was **removed completely** on request: the shell's iframe pane and its
  `#gb=` URL state are gone from `gb-shell.js`, the Board's `#view-embed` section and its handlers are
  gone from `board.html` (backups `*.bak_embedpane`, script `scratch/remove_embed_pane.py`), and the
  `/api/gb-pages` endpoint was cut out of `backend_py/server.py` (it now answers 404). A rail click is a
  normal navigation again. Verified: `/custom-scanner.html` still renders its 11-entry rail with 5 AI
  tags and no frame element, AI Mentor opens `/mentor` as its own page, `/board.html` loads with 20 rail
  links and the strategies view, and a Board rail click opens `/news.html` normally.
- `/api/gb-pages` was removed from `backend_py/server.py` when the embed work was taken out; nothing
  reads it, so the rail stays the fixed list above.
- The Board rail stays **icon-only**: a 70 px column of icons (the reference strip) that no longer jumps
  open when the pointer crosses it. Every entry gets `title` from its label (and again for anything
  `gb-nav-sync` appends, via a MutationObserver on the rail), the bottom toggle is the only way to
  widen it, and that choice is remembered in `localStorage` (`gb.board.rail`). Verified on `/board.html`:
  70 px, labels hidden, hovering leaves it at 70 px, the toggle opens it to 220 px, and the icon-only
  state survives a reload.
- The Board rail is icon-only (70 px) and carries the Board's **own** entries and nothing else:
  Dashboard, Strategies & Showdown, Custom Scanner, Market Pulse, Portfolio, Orders, Positions, Stock
  Holdings, Smart Money, Individual / Family, Foreign Funds, Alerts, Delivery Scanner, Scalping Wire,
  Sector Map, Mutual Funds, News, Time & Sales, Stock Lens, Charts. Every entry has a `title` tooltip
  because the labels are hidden, and the rail does not load `gb-shell.js` / `gb-nav-sync.js`, so nothing
  appends to it. The Strategy History and Opening Range entries added while trying the VolumeLens list
  were removed again; `scratch/board_icon_rail.py` and `scratch/board_rail_pages.py` are the scripts
  that built those versions (backups `public/board.html.bak_iconrail`, `.bak_railpages`). Settings keeps
  its own entry in the rail footer. Verified on `/board.html`: 20 anchors, 70 px, strategies view shown.
- Palette follows the rail too: `scratch/retheme_growbetter.py` remaps the old cyan/blue VolumeLens
  colours to the Grow Better set on the twelve satellite pages and `public/js/volumelens-nav.js`
  (backups `*.bak_color`). Accents `#00e5ff` / `#00b4d8` / `#0099b8` -> `#00c08b`, light blue
  `#38bdf8` -> `#34d399`, blues `#3b82f6` / `#2563eb` -> `#059669`; backgrounds `#060a14` /
  `#060913` -> `#080f1c`, cards `#0d1527` / `#0a0f1d` / `#0b1120` -> `#0b1526`, panels `#090e1a` ->
  `#0a1322`; the matching `rgba(0,229,255,…)` glows -> `rgba(0,192,139,…)`. Reds, ambers and the
  purple AI-Mentor accents are untouched, so gain/loss/warning still read instantly. `scalping.html`
  is a light page by design, so it keeps its white background and only its accents changed.
- `board.html` and `final.html` rails got the same nine links. Their Custom Scanner link was repointed
  from `/custom-scanner` - which is the **JSON API** - to `/custom-scanner.html`.
- The pretty routes `/market-pulse`, `/delivery-scanner`, `/sector-map`, `/public-market-pulse` are SPA
  fallbacks that serve the bundle, not these pages, so every nav link uses the `.html` file.
- `/dashboard` and `/` serve the compiled VolumeLens bundle (`data/volumelens_dump/dashboard.html`), so
  the shell is not injected there; its own rail is untouched.

Backups: `public/*.html.bak_nav`. Verified in a browser at 1280 px and 430 px: rail 236 px -> 72 px
collapse, content starts at the rail edge, drawer opens/closes, no horizontal overflow on chart-viewer.

### `/api/final/history` — all scanners, all live days (2026-12-01)

The endpoint returned `history[:500]` (664 rows existed) and its scorecard was computed only over
rows whose `date` equalled today - so on a day with no closed calls the page looked empty even
though three live sessions were on file. It now returns every row, plus:

- `days`: one scorecard per session that has closed calls (25 / 26 / 27 Nov: 191 / 155 / 155 calls,
  +0.41 % / +1.11 % / +0.26 % avg net) instead of today only;
- `strategies`: one row per scanner (19 live-test scanners) with calls, win %, avg and median net;
- `overall`: 501 closed LIVE_TEST calls, 54.9 % winners, +0.58 % avg net;
- `scorecard`: still today, and honestly reports 0 closed - the 30 Nov signals enter at the 1 Dec
  open and have no exit price yet.

### Retired strategies — no future scope (2026-12-01)

Five presets were cut from the app, each because the live 24-30 Nov window and the full-history run
agree that there is no edge left after the 0.28 % cost:

| id | full history | live window | decision |
|---|---|---|---|
| `gap_and_go` | +31.82 %, PF 1.12, 868 | -2.36 % per-signal / -1.22 % replay, 16.7 % win | buys the gap top; worst live win rate |
| `lt_stage2_breakout_fund` | +1.54 %, PF 1.02, 195 | -2.27 %, 33.3 % win | nothing to tune |
| `fresh_52w_high` | +0.94 %, PF 1.00, 801 | +0.38 %, 9 pos | 801 trades for under 1 %: the rule is cost |
| `engine_1_breakout` | +9.49 %, PF 1.03, 977 | +0.17 %, median -0.14 % | cost-eaten |
| `hw_stage2_rsi2_dip` | +29.87 %, PF 1.16, 901 | -1.24 %, 27.3 % win | dip-buying failed in the rising tape it targets |

Implementation: `RETIRED` dict in `backend_py/engine/scanner_preset_backtests.py` (id -> reason) filters
`PRESETS` at import, so the id is never re-run and never offered. `full_app_endpoints.py` filters the
same ids out of `SAVED_CUSTOM_SCANNERS` (`_RETIRED_SCANNERS`). The JSON stores were pruned in place with
`*.bak_retired` backups: preset bank `26 -> 21` results, preset detail `26 -> 21` sessions, verified
runs `12 -> 11`, live sessions `10 -> 9` (Gap & Go). The bank keeps a `retired` map with the reasons.
Re-enabling one is deleting its line from `RETIRED`.

Kept on purpose: `st_sector_pullback_quality` (-5.79 % live) because that is a **single** position, and
`delivery_pullback` / `george_hwang_52w_high` because they were positive per-signal in the live test
while losing in the preset replay - four sessions is not enough to write either off.

### Live runs into the Stock Scanner history (2026-12-01)

The Stock Scanner's History page lists `GET /backtest`, not `live_history_board.json` - which is why
the live test was invisible there. Fixed at the source:

- `scanner_preset_backtests` configs replayed over **2026-11-24..2026-11-30** as real backtest
  sessions (`scratch/publish_live_backtests.py`), named `LIVE 24-30 Nov - <strategy>`. 10 sessions:
  panic 200DMA +4.62 %, Minervini +1.55 %, VWAP #1 +1.52 %, panic 50DMA +1.43 %, sniper -0.69 %,
  momentum leaders -1.06 %, gap&go -1.22 %, delivery pullback -1.52 %, 52W high -1.59 %, rocket 0 trades.
- `list_jobs()` used to drop every completed session whose return was not positive, so a losing run
  looked like it had never been run. It now lists all of them, newest first.
- New `LIVE_PATH` (`data/live_backtest_sessions.json`) merged into `_persisted_details()` **after** the
  verified-bank replacement (those rows share the preset `scannerId`, which the bank filter was
  dropping), so live sessions survive a restart.
- `scratch/harvest_live_sessions.py` copies finished sessions into that file (the job summary carries
  neither `trades` nor `created_at`, so both are pulled separately - without them the card renders
  "Untitled Backtest" with an empty trade table).
- Jobs are now created one at a time; ten at once starved the feature build and left five stuck in
  `running`.

`scratch/poc_delta_live.py` reads the current session from the engine's own 5-minute candles (profile
from today's bars only, delta/CVD from the engine) and prints state, POC distance, entry, 1R stop and
1.5R target for a 25-name watchlist. Full write-up in the "POC + delta strategy" artifact.

Python gained `GET /api/final/history` (and `/final/history`) serving that file with a same-day
scorecard (closed / wins / losses / win-rate / net R / net %), because the Node live engine that
normally owns the file was not running. When Node starts it loads the same rows through `loadState()`,
so both paths show one book.

### Real RSI / ADX / RS rating in the scanner (2026-11-30)

New module `backend_py/engine/scanner_indicators.py` computes, from the daily bhavcopy panels
(`data/bhav_panel_250d.parquet` + `data/scanner_backtest_panel.parquet`, de-duplicated on
SYMBOL+DATE_INT, last 260 bars per symbol):

- RSI(14) - Wilder smoothing of gains/losses on the close series;
- ADX(14) - Wilder TR/+DM/-DM, DI, DX, then the Wilder average of DX; needs 30 bars;
- RS rating - percentile 1-99 of the 63-session return across the universe on the latest session,
  matching `rs_rank` in `scanner_backtest._features` so live and backtest agree.

No history -> `None`. The cache is built once (4.1 s for 1 006 symbols) and shared.

`api_run_custom_scanner` now reads `rsi`, `adx`, `rs_rating` from that cache; the fabricated block
(`rsi = 50 + perf1M*0.9 + perf1W*0.6 + chg*0.5`, `adx = 26 + |chg|*1.5`, `rs = 75 + chg*2`) is
gone, and the payload emits `null` rather than a number when a symbol has no history.
`eval_filter` gained None guards on `rsi` / `adx` / `rs_rating` / `bollinger_position` /
`rsi_divergence`, and the legacy fudge that rewrote any `rsi <= 35` threshold to 40 is removed.

Cross-check against the backtester's own features on the last panel date: RSI agrees within 0.3
(RELIANCE 64.89 vs 65.15, SBIN 70.28 vs 70.45, TCS 57.15 vs 57.29) and the RS percentile within 1.5
points (RELIANCE 71.9 vs 73, HDFCBANK 87.4 vs 86). ADX now spans 6.95-67.65 instead of never
dropping below 26. Filter sanity: `rsi >= 70` 38 names, `rsi <= 30` 255, `adx >= 25` 417,
`adx >= 40` 85, `rs >= 80` 207 (was 56 when the rating was `75 + 2*change`).

Audit rerun (`scratch/scanner_audit.py`, before/after in `scanner_audit.before.json` /
`scanner_audit.json`): **21 of 29 scanners changed count**. Largest: sniper_vcp 252 -> 9 (its tuned
filters), minervini_stage2 289 -> 210, engine_2_trend_follow 290 -> 243, engine_3_pullback 87 -> 47,
engine_4_support_bounce 107 -> 79; rocket_reversal 41 -> 57, engine_1_breakout 13 -> 17,
volume_breakout 2 -> 6, fresh_52w_high 5 -> 8. Filters that stopped being dead: `rs_rating` moved in
engine_2_trend_follow and `fundamental_score` in st_sector_leader_breakout. Still fake and untouched:
`sepa_score` and `momentum_score` remain change-based arithmetic.
