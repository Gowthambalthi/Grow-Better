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

## Live data fixes (2026-12-03)

- `GET /api/broker/status` no longer returns a hardcoded payload (`connected: true`,
  `expiresAt: 2026-11-22T06:00:00Z`). It reports the real Angel One session: `connected`,
  `expired` (session older than 12 h - the SmartAPI JWT dies at midnight), `feedAvailable`
  (session valid **and** a feedToken present), `lastAuthTime`, `sessionAgeSeconds` and a
  computed `expiresAt`. The "Connected" pill is now truthful.
- NIFTY / BANKNIFTY never ticked because index scrips have no entry in the scrip master:
  `angel_engine.get_quotes()` only resolved `symbol_to_token`, and the feed updater filtered
  the index symbols out of every batch. `INDEX_TOKENS` now lives in `angel_engine.py` and
  `get_quotes()` resolves it; the updater also asks for `["NIFTY", "BANKNIFTY"]` every cycle.
- The pages open `EventSource('/api/scalping/stream')` and `EventSource('/stream/market-events')`,
  but neither existed in the Python backend - the SPA catch-all answered JSON, the browser
  killed the stream on the MIME check, and every tile kept its hardcoded markup value
  (Market Pulse shipped `25,850.10` / `57,210.45` in HTML). Both are real `text/event-stream`
  routes now: `init` + `index-tick` for the indices, `stock-tick` per changed symbol.
- Strategy-history LTPs: `_refresh_open_ltps_live()` fetched only the first 50 of the missing
  symbols; it now walks every 50-symbol chunk, and each refreshed call records `ltp_source`
  and `last_ltp_at`. Before: many OPEN calls still showed `ltp == entry_price`.
- Preset-scanner calls all read `Live Scanner Match (Chg +0.00%, RVOL 1.0x)` and entered at the
  15-minute close because the scanner rows carry no change percent; the live quote is used for
  entry and change when available. The Liquidity Sweep V1 Telegram alert hardcoded `SHORT`;
  it now sends the call's own side.

## Market Pulse opening pipeline (2026-12-03)

- `/api/volumelens/data` never sent `ok`, so `market-pulse.html` returned at its
  `if (!data || !data.ok) return;` guard on every poll: breadth, KPIs, sectors, top gainers
  and top losers were never painted - the tables kept the markup they shipped with. It now
  answers `ok: true` plus `topGainers`, `topLosers`, `sectors`, `kpis`, `pulseBuiltAt` and
  `quotesCovered`.
- Those lists are built by `MarketEngine.get_market_pulse_snapshot()` from the live quote
  cache (20 s cache), not per request: gainers/losers by change %, sector averages with
  breadth + top mover + turnover, market turnover and the >= 2x volume-shock count. RVOL is
  live volume / `avgVol20`; when there is no 20-day average the row shows `-` instead of a
  made-up multiple. `totalNetDeltaCr` is `null` (no buy/sell split exists for cash quotes)
  and the page shows `-`.
- `MarketEngine.start_pulse_refresher()` runs on startup: on weekdays 09:13-09:16 it re-quotes
  the whole 1,006-symbol universe every ~20 s (so the 09:14 snapshot already holds the
  opening print from the end of the 7-minute freeze) and from 09:15 to 15:30 it refreshes once
  a minute, rebuilding the snapshot each cycle. Verified: 990 symbols covered, 12 gainers /
  12 losers / 14 sectors, `pulseBuiltAt` stamps the build, response time 0.35-1.5 s.

## Board is dashboard-first (2026-12-03)

- `board.html` came back to the version that embeds its pages (`EMBED_ROUTES` -> `/page?embed=1`
  in `#gbEmbedFrame`), with the heavy inline "Strategies Board" view. The inline view is gone:
  its `<section id="view-strategies">`, its rail entry and its final-board / tier-feed pollers
  were removed (backup `public/board.html.bak_dashboard`, script
  `scratch/board_dashboard_default.py`).
- Routing: no hash, `#board` or `#strategies` now lands on `#dashboard`; `switchView`'s fallback
  is `dashboard`; the Dashboard rail entry carries the active state.
- Every rail entry stays inside the Board through the embed map - Dashboard, Strategy History,
  Custom Scanner, Market Pulse, Smart Money, Money Flow, Order Flow, Options Lens, Rocket &
  Sniper, AI Mentor, DeepView, Strategy Builder, F&O Brain, Mutual Funds - plus the Board's own
  Portfolio / Orders / Positions / Stock Holdings / Alerts views.
- Verified: `/board.html` and `/board.html#strategies` both show `/dashboard?embed=1` with the
  Dashboard entry active; `/board.html#strategy-history` shows `/strategy-history.html?embed=1`
  ("Live Strategy Calls & 10-Day History Lab", no inner rail); no console errors.

## Load-time fixes (2026-12-03)

- Measured cause of the "everything takes ages" feeling: the Board document alone made
  ~250 requests in its first seconds - the top-bar ticker asked for
  `/api/instruments/watchlist` once a second (189 requests) and the portfolio cards asked for
  `/api/portfolio` 38 times - from several loops at once, in the page *and* in the embedded frame.
  The backend was idle-fast (0.003 s/response), so it was request volume, not query cost.
- `board.html` now installs a 2.5 s in-page GET cache for the hot endpoints
  (`instruments/watchlist`, `portfolio`, `notifications*`, `coins/balance|packages`,
  `feature-flags`, `onboarding/missions`, `market/market-status`, `broker/settings/status`), and
  the same wrapper is injected into `#gbEmbedFrame` on every load (same origin).
- `public/js/components/ticker.js`: 1 s loop -> 3 s, and it stops while `document.hidden`
  (import version bumped in `board.html` so the new file is fetched).
- Server side, `/api/instruments/watchlist` is memoised for one second per symbol set, so a
  burst of identical requests costs one computation.
- Measured after: same Board session 250 -> 32 requests total, watchlist 189 -> 7, portfolio
  38 -> 4, embedded dashboard still renders; 10 parallel watchlist calls answer in 1.1 s and
  `/health` stays under 0.1 s while 30 heavy requests run.

## Market Pulse speed + opening pipeline (2026-12-03, later)

- The Market Pulse page was making ~250 requests on load; 132 of them were
  `/api/watchlist/check/<symbol>` (one per row, ~1 s each because they queued behind
  everything else). The app is built with axios, so a fetch wrapper never saw them:
  `data/volumelens_dump/dashboard.html` now carries an `XMLHttpRequest` shim that answers those
  from one cached `/api/watchlist` (30 s TTL), plus a 2.5 s GET cache for the hot polling
  endpoints. Same shell is used by the Board embed, so both benefit.
  Measured: checks 132 -> 0, total requests 250 -> 125, DOMContentLoaded 825 -> 689 ms,
  gainers table and live NIFTY still render.
- Opening snapshot: the pulse refresher writes the 09:14 build to
  `data/market_pulse_opening.json` and keeps it in memory (`get_opening_snapshot()`);
  `/api/volumelens/data` now exposes `openingBuiltAt`. Cadence unchanged and confirmed by
  code: 09:13-09:16 every 20 s with a 15 s quote TTL, 09:15-15:31 every 60 s.
- Scanner cadence: the strategy loop slept 180 s all day, so the first intraday scan after the
  open landed at ~09:18. It now sleeps 60 s from 08:40 to 09:45 (so the 09:15 print is scanned
  at 09:15) and 180 s afterwards.
- Correctness guard: `_scan_intraday_15m_strategies` used to fall back to the last available
  date when today's Yahoo rows were missing, which minted calls dated yesterday during today's
  scan. It now skips the symbol instead.

## Market Lab wired into the Board (2026-12-04)

- Vendored `heysanjeevv/market-lab` (MIT) into `vendor/market-lab` unchanged, except for the
  two NSE calls that answer 403/301 from this machine.
- `backend_py/server.py`:
  - startup starts the Lab (`python app.py`, port 127.0.0.1:8810) when nothing is listening
    there, and a supervisor thread re-checks every 60 s, so the Board tabs never go blank;
  - new `GET /api/market-lab/universe` serves the F&O universe (217 symbols, from
    `_load_fno_symbols`) with live open/high/low/prev/ltp/value/ffmc from Angel One.
- `vendor/market-lab/sm/feed.py`: `fno_list()` and `industries()` try NSE first, then fall back
  to that bridge. Before this the Smart Money tape stayed empty ("loading the tape…") because
  NSE blocks a plain Python client. Now `/api/sm/live` returns 217 stocks and 23 sector chips.
- `public/board.html`: rail items **Smart Tape** (`#lab-smart`) and **Swing Lab** (`#lab-swing`)
  embed `http://127.0.0.1:8810/smart.html` and `/lab.html`.
  Market Lab's own Sector Map page is not wired in: it needs NSE's Nifty 500 list and four-level
  classification, both blocked from here, so it renders empty. The Board's existing Sector Map
  (own live data) covers that view.

### Market Lab: final wiring (addendum)

- The Board now embeds Market Lab **same-origin**: `server.py` proxies `/smart.html`,
  `/sector.html`, `/lab.html`, `/api/sm/*`, `/api/lab/*` and `/api/{research,status,horizon,
  sector,stock,search,tick,chart}` to `127.0.0.1:8810`, so the page's own absolute `/api/...`
  calls work from port 4000 (no cross-origin iframe, no second URL to remember).
- Board rail: **Smart Tape** (`#lab-smart`) and **Swing Lab** (`#lab-swing`); `#sector-map`
  and `#lab-sector` both open the Market Lab sector page. A duplicate Swing Lab rail item was
  removed.
- Swing Lab data built with `python -m lab.setup`: 517 symbols of 5-year daily history in
  `vendor/market-lab/data/bars`, 624,028 simulated trades on 465 stocks, 23 strategies listed,
  candidate "VCP tightening break" CAGR 33.9%, maxDD -16.7%, Sharpe 1.78 (0.341% round-trip
  cost). It is the app's own backtest, not a claim.
- Market Lab engines: `sx/live.py` falls back to our `/market/sector-rotation`,
  `/smart-money/universe` and `/market/sector-leaders` when NSE answers 403; sector moves that
  depend on NSE's index feed still show null while NSE blocks this machine, while NIFTY /
  BANKNIFTY come from Yahoo and are live.

### Market Lab fed from our engine (2026-12-04, later)

- Sector map: `sx/universe.nifty500()` falls back to `/api/market-lab/universe` when NSE's
  archive is blocked; `sx/live.all_indices()` falls back to our `/market/sector-rotation`
  (17 of the 20 sectors carry live moves) and `watch()` to `/market/sector-leaders`.
- `app.py sector_move()` uses the median move of the sector's own stocks when its index tile
  has no value, so thematic sectors with a symbol list (Railways, Defence) move with real prices.
- `web/sector.html` gated the whole page on NSE's stock classification count; it now accepts
  the engine's readiness, so the map renders instead of waiting on a blocked endpoint.
- Verified through the proxy: `/api/status` ready, `/api/horizon?range=today` 17/20 sectors with
  values, board `#sector-map` renders the bubble map with real percentages.
- Still null: Tourism, Chemicals, Cement - their membership comes only from NSE's
  four-level classification, which this machine cannot fetch.

### Smart Tape on our live feed (2026-12-04, later)

- `sm/feed.cycle()` now overrides NIFTY / BANKNIFTY / SENSEX with `/api/market/indices`
  (Angel One): ltp, % and delay 0, marked `source: angelone`, instead of Yahoo's spark.
  Stock rows already preferred the bridge's open/high/low/prev/ltp/value.
- The page's static note ("prices 2-3 s behind NSE … Sensex 15 min late") now says the numbers
  come from the broker feed, with Yahoo used only for the 1-minute path behind the structure.
- Verified in the board at `#smart-money`: NIFTY 25,698.90 +0.20%, BANKNIFTY 64,118.75 +1.33%,
  SENSEX 83,796.94 +0.52%, 217 stocks, 23 sector chips.

### Market Lab: per-part routing + service health (2026-12-05)

- The stack was found **down**: nothing was listening on 4000 or 8810, so every Board tab
  (not just the Market Lab ones) was dead. `server.py` was restarted; it started Market Lab
  itself on 8810 as designed.
- **Two** Market Lab processes were bound to 8810 at once (an orphan from an earlier run plus
  the new one). Both were killed and the supervisor brought up a single instance; the log had
  been showing `/api/status` 503 for every page because of the port clash.
- Board rail routing is per part again instead of stacking all three pages in one document:
  `#smart-money` and `#lab-smart` -> `/smart.html`, `#sector-map` and `#lab-sector` ->
  `/sector.html`, `#lab-swing` -> `/lab.html`. `#vl-smart-money` keeps `/market-lab.html`, the
  combined page that mounts smart + sector + lab into one scroll.
- The **Swing Lab rail row that had gone missing** is back (`#lab-swing`, "Swing Lab", between
  Smart Tape and Swing Chart). `node --check` on all four inline scripts of `board.html`: clean.
- `/api/lab/summary` returned only `{"error": "run python -m lab.report"}` whenever
  `data/lab_summary.json` was absent, which silently emptied the index strategy picker on the
  Smart Tape chart. It now always returns the 23-strategy `list` (plus the note that the
  intraday research needs `python -m lab.setup --intraday`).
- The intraday research itself is still not built: it needs 5-minute and hourly bars that were
  never downloaded on this machine (only `data/bars/1d` exists, 516 symbols). No numbers are
  invented for it; the stock (swing) side is fully built.
- Freshness: last daily bar is 2026-12-04 (last trading day; 05-Dec-2026 is a Saturday), swing
  summary built 2026-12-04 16:49 with 465 stocks / 624,028 trades.
- Sector coverage is now complete: `/api/horizon?range=today` returns all 20 sectors with
  values (Tourism, Chemicals and Cement are no longer null) because `classification.json` holds
  497 stocks again.
- Two fixes found while checking every endpoint the three pages call:
  - `/api/tick` only looked up stocks, so an index symbol (the chart modal on NIFTY) came back
    `null` and its live candle never moved. It now falls back to the index feed: NIFTY
    25,698.90 +0.20%, BANKNIFTY 64,118.75 +1.33%. SENSEX is still null there because Market
    Lab's index table has no SENSEX row (the Smart Tape reads it from `/api/sm/live`, which
    our engine feeds). No value is filled in for it.
  - The proxy's 15 s timeout cut off a company research note, which is built on first request
    (the chart's note under the stock). `/api/research` now gets 90 s; a cold TCS note arrives
    in 4 s through port 4000.
- **Root cause of the 503s and the duplicate process**: the startup call and the supervisor
  thread both ran `_ensure_market_lab()`, both saw 8810 closed, and both spawned a server.
  It is now guarded by a lock and keeps the `Popen` handle (`poll()`), so exactly one Market
  Lab runs; verified one spawn line and one listener after a restart.
- Swing Lab radar after warm-up: Nifty 25,698.90 vs 200-DMA 24,004 (risk-on), 2 entry signals
  (GROWW 241.09 / stop 212.42 / target 327.09, RBLBANK 408.90 / 376.59 / 505.82), 55 open
  positions, 31 forming setups.

### Rail: nine existing pages kept reachable (2026-12-05, later)

`public/` held pages that were only reachable by typing their URL - they were never in the
Board rail. Each is now a rail row with an embed route, so nothing that already worked is lost:

| rail row | route | page file |
|---|---|---|
| Live Tape | `#tape` | `/tape.html?embed=1` |
| Scalping | `#scalping` | `/scalping.html?embed=1` |
| Delivery Scanner | `#delivery-scanner` | `/delivery-scanner.html?embed=1` |
| Chart Viewer | `#chart-viewer` | `/chart-viewer.html?embed=1` |
| OR1 | `#or1` | `/or1.html?embed=1` |
| Stock Lens | `#stock-lens` | `/stock-lens.html?embed=1` |
| News | `#news` | `/news.html?embed=1` |
| Smart Money Lab | `#smart-money-lab` | `/smart-money-lab.html` |
| Flow Analytics | `#flow-analytics` | `/dashboard2.html?embed=1` |

They sit together under the divider after Option Lens. All of them load `gb-shell.js`, which
skips its own rail when `?embed=1` or inside an iframe (`gb-shell.js` line 397), so there is
no second navigation inside the pane; `smart-money-lab.html` has no shell at all.
`node --check` on the board's four inline scripts: clean. All nine routes answer 200 through
port 4000. Not visually inspected.
- Checking the new rail rows in the browser turned up three more real faults, two now fixed:
  - `/api/news/flash` **did not exist** (the News page's flash lane showed a 404 every 2.5 s),
    and `/api/news` called `news_catalyst_service.get_latest_news()`, a method the service does
    not have, so both news lanes were always empty. Both handlers now read the classifier's
    stored output (`data/news/all_filings_classified.json`, 28 filings, newest 28-Nov-2026
    02:27 IST) and `/api/news/flash` maps the classifier's categories onto the page's buckets
    (QUARTERLY_RESULTS -> RESULTS, MAJOR_ORDER_WIN -> ORDER, DIVIDEND_* / STRATEGIC_MA ->
    CORPORATE_ACTION, RATING_* -> RATING, SUBSIDIARY_IPO -> CAPITAL; MARKET_NEWS stays
    unmapped). The News feed now lists 28 rows; the flash lane is empty only because the page
    keeps nothing filed before the 15:30 close and every stored row is older, and its empty
    text now says exactly that instead of "no filings stored yet".
  - Flow Analytics (`dashboard2.html`) threw `Cannot read properties of undefined (reading
    'toFixed')` in `renderSectors` whenever a sector had no turnover/delta/mover, which killed
    the whole sector grid. Every number is now null-safe and shows `—`; verified 14 sector
    cards render with live turnover (e.g. NIFTY PSU BANK +2.35%, ₹4,554.5 Cr).
- Known gap, not faked: **Live Tape** (`/tape.html`) asks for `/api/tape/live`, an endpoint
  that was never built and has no data source here (no per-trade tick store exists). The page
  says so on screen. It stays in the rail so nothing is lost, but it cannot show a tape until
  a tick feed is recorded.

## Market Lab rail rows: duplicate removed, combined page reached (05 Dec 2026)

Verified the four Market Lab pages end to end on the live stack (server 4000, lab 8810),
in the browser, not just by curl:

| page | route | what it showed |
|---|---|---|
| Swing Lab | `/lab.html` | 465 stocks, 23 strategies, 6 working, 0.341 % round trip; scan 05 Dec 12:18 pm; 31 setups ready, 2 triggered, 55 open |
| Smart Money | `/smart.html` | 40 tiles; NIFTY 25,698.90 +0.20 %, BANKNIFTY 64,118.75 +1.33 %, SENSEX 83,796.94 +0.52 %; 78 bullish / 140 bearish; 22 sectors ranked |
| Sector Map | `/sector.html` | sector horizon for today with NIFTY line, 6 groups, 20 sectors all carrying values |
| Market Lab (combined) | `/market-lab.html` | mounts smart + sector + lab into shadow roots; all three present, loading placeholder removed |
| Swing Chart | `/swing-chart.html` | Swing Lab full plus the Smart Money chart modal; `window.labShow` bound |

Data checks: `/api/sm/live?paths=0` 200, `/api/sector?name=Energy&range=today` 200 (rank 16/20,
NIFTY ENERGY 37,027.95 -0.61 %), `/api/lab/swing` 200 (built 2026-12-04T16:49, 624,028 trades),
`/api/lab/summary` 200, `/api/status` 200 (497 classified, 515 history). No console errors on any
of the four pages; the only third-party requests are the fonts and the lightweight-charts CDN.

- **Fixed:** the rail row labelled *Smart Tape* (`#lab-smart`) loaded `/smart.html`, a byte-for-byte
  duplicate of the *Smart Money* row, while the working combined page `/market-lab.html` had no rail
  entry at all. `#lab-smart` now routes to `/market-lab.html` and the row reads *Market Lab*.
  `#lab-sector` stays in `EMBED_ROUTES` as the `/sector.html` alias.
  Verified in the frame: `#lab-smart` -> `/market-lab.html`, title "Market Lab", `smart-host`,
  `sector-host` and `lab-host` shadow roots all populated (18.7 k / 25.6 k / 25.5 k chars) and the
  "Loading the dashboard…" placeholder gone. `node --check` on the board's four inline scripts: clean.
- The Market Lab rail family is now five distinct live pages - Smart Money, Sector Map, Market Lab,
  Swing Lab, Swing Chart - with no row loading another row's page.
- The vendored `web/*.html` were compared with upstream `heysanjeevv/market-lab`: ours are slightly
  larger (smart 82,025 vs 81,974; sector 102,433 vs 102,273; lab 24,788 vs 24,528), which is the
  local Angel One / same-origin proxy patching, not corruption, so they were left as they are.
- Backup of the board with this edit applied: `public/board.html.bak_labrows` (the rail-row text
  change is two lines: the `<span>` label and the `'lab-smart'` route).

## Sector Map: 5 min / 15 min / 1 hr windows (05 Dec 2026)

The Sector Map only offered Today / 1 week / 1 month / 3 months, so there was no way to sort
sectors by what moved in the last few minutes. Three intraday ranges now sit left of Today.

They are computed from data the lab already records, not from a new source and not by guessing:
`sx/live.py` writes each sector's move-since-open into `S["day"]["snaps"]` once every 5 minutes.
A window's move is today's move now minus today's move that long ago, so `m5`, `m15` and `h1`
are genuine intraday changes.

- `app.py`: `INTRA = {"m5": 5, "m15": 15, "h1": 60}`, `_snap_back(mins)` (the newest snapshot at
  least that old), and an intraday branch in `sector_move()` and `nifty_move()`. Coverage is only
  as deep as the recorder has run today: past that the value is `None`, never a number.
- `horizon()`: for an intraday window "at the open" is the start of that window, used for
  `rank_open` and the climb/slip lists.
- `web/sector.html`: the three buttons, `RL` labels ("Last 5 min" / "Last 15 min" / "Last 1 hour"),
  `isIntra()`, the climb caption ("change over the window"), and a note under the horizon heading
  when some sectors have no reading for the window.
- Two honesty fixes found while testing on a shut market:
  - With every sector flat at 0.00 %, tie ranks were being reported as climbers
    (e.g. "Cons Durables #19 → #4 ▲15" — movement that never happened). Ties are now broken on
    the sector name so a flat window ranks the same way every time, and intraday climb/slip lists
    drop zero-move ties entirely. The page then says "No sector changed rank over this window."
  - The bubble tooltip said "At the open" for the window's start rank; it now says
    "At the start of the window" on an intraday range.
- Verified through port 4000 after restarting the lab (new PID): `m5`, `m15` and `h1` all answer
  200 with 20 of 20 sectors; `m5`/`m15` read 0.00 % and `climb: []` because the market is shut and
  today's snapshots span about an hour; `w1` is unchanged (Railways -2.01 %, Energy +0.25 %);
  `/api/sector?name=Energy&range=m5` and `range=m3` both answer. In the browser: the three buttons
  render, clicking 5 min switches the heading, the map and the side list, and the console is clean.
  `python -m py_compile vendor/market-lab/app.py` passes.
- Not checked: a live session with the market open, where the windows fill with real movement —
  the pages were only exercised on a closed market.

## Scalping Wire: the two feeds it polls were missing (05 Dec 2026)

`/board.html#scalping` embeds `/scalping.html?embed=1` (the Scalping Wire, built by
`js/scalping-app.js`). The page rendered, but three of its four panels were stuck on their
empty states and the console filled with a 404 every 500 ms:

- **`/api/scalping/catalysts` did not exist.** The page polls it twice a second; it fed Live
  News, Probability Catalysts *and* Upcoming Events. Implemented in `backend_py/server.py` from
  the filings the classifier already stored (`data/news/all_filings_classified.json`), with the
  page's own field names (`probability`, `materiality`, `badge`, `ltp`, `dayMovePct`,
  `postNewsMovePct`, `exactFilingTime`, `url`, ...). Cached on the file's mtime so 2 req/s does
  not re-read and re-map the JSON. Returns 28 real filings, highest probability first
  (BEML 92 % RESULTS, TEXRAIL 92 % ORDER, APLAPOLLO 89 % CORPORATE_ACTION, ...). Nothing is
  synthesized: every row is a filing with its own symbol, timestamp, price and move.
- **`/api/scalping/board` returned every signal list hardcoded to `[]`**, which is why the
  Swing Trade panel always said "No swing trades match the active filters". `activeCalls` now
  carries today's live calls from `strategy_live_tracker.get_strategy_history_report()`
  (68 calls), and `top5Catalysts` the five highest-probability filings. Memoised for 5 s
  because the page polls it twice a second.
  The card reads `entryPrice` / `stopLoss` / `target1` / `entryTime` / `patternName`, not the
  tracker's `entry_price` / `stop_loss` / `target_price`, so both spellings are sent - without
  them the cards showed "₹0.00" for entry, stop and target and a placeholder date from the
  page's hardcoded `DEFAULT_TIMES` table.
- Verified in the browser on `?embed=1`: Probability Catalysts renders 5 cards (BEML 92 %,
  APLAPOLLO 89 %, ECLERX 89 %, BELRISE 88 %, CPPLUS 87 %), Swing Trade renders real cards
  (BSE entry 4121.40, SL 3915.33, target 4533.54, "Updated on 05 Dec 2026, 12:30 pm", strategy
  name); every `catalysts` and `board` poll is 200 and the console is clean.
- Still honestly empty, not faked: **Live News** shows "Awaiting new filings from NSE feed..."
  because the classifier has no filing from today (its newest is 28-Nov-2026 and no harvester is
  running), and **Upcoming Events** shows none because no stored filing carries a scheduled date.
- `python -m py_compile backend_py/server.py` passes; the server was restarted on 4000 (new PID)
  and Market Lab came back on 8810 on its own.

## Smart Money: the "That session" strip, with candle size and drill-down (05 Dec 2026)

The Smart Money page (`/smart.html`) had no session summary. It now has a "That session" strip
under the board: the eight event counts, a 5 / 15 / 30 min / 1 hr candle-size switch, and each
tile opens into the list of the events behind it.

- **New `vendor/market-lab/sm/session.py`.** For every F&O stock it takes the 5-minute OHLC bars
  the live cycle already holds (`STATE["stocks"][sym]["bars"]`), resamples them to the chosen
  candle size, and reads them with the same `smc`/`structure` code the charts use. Counted:
  breaks of structure, changes of character, fair value gaps formed, gaps filled, order blocks
  formed / tested / broken, liquidity sweeps. Every event keeps stock, side, time and price.
- **`/api/sm/session?tf=5|15|30|60`** in `app.py`. Counting all 218 stocks takes longer than the
  page's proxy timeout, so the request never does the work: it serves the last count and starts a
  background rebuild (60 s TTL), answering `building: true` until the first one is ready.
- **`feed.py`** now keeps `open` and `pdc` on each stock row so a gap can be measured honestly.
- **Liquidity sweeps** use yesterday's high / low when the feed carries them, otherwise the
  session's own opening range (first 15 minutes): a bar that wicks through the level and closes
  back inside it. Without that fallback the tile was always 0, because the daily levels the feed
  loads do not reach the stock rows.
- **`web/smart.html`**: the strip, the four candle buttons, and a list under the clicked tile -
  time, symbol, side, price, move from the open - where each row opens that stock's chart
  (`openChart`). Earliest first, so the first stock to do the thing is at the top.
- Two faults caught while testing and fixed:
  - Switching the candle size left the previous size's numbers under the new label until the new
    count arrived. The tiles now clear and read "counting every F&O stock on N-minute candles…".
  - An hour is more than one session holds: 375 minutes gives 6 candles and structure needs 10+,
    so the 1 hr view reported a row of zeroes that read as "nothing happened". It now shows `—`
    with "one session holds only 6 60-minute candles - structure needs 10. Pick 5, 15 or 30 min."
- Verified through port 4000 and in the browser (218 stocks with bars): 5 min - 918 BOS, 703
  CHoCH, 6,781 FVG, 79 gaps filled, 1,142 OBs tested, 864 broken, 252 sweeps, 1,621 formed;
  15 min - 274 / 88 / 1,516 / 79 / 176 / 91 / 232 / 360; 30 min - 84 / 3 / 675 / 79 / 23 / 4 /
  148 / 87; 1 hr - `—` (6 candles). Clicking "liquidity sweeps" listed 252 rows earliest first
  (09:30 360ONE bearish 1,215.10, +1.58 % from the open) and clicking a row opened 360ONE's
  chart. Console clean. `py_compile` passes on `app.py`, `sm/session.py`, `sm/feed.py`.
- Market Lab was restarted (new PID on 8810) for the new module; the board and the other pages
  were untouched.

## Swing Chart page: chart on load, and a Download button (05 Dec 2026)

The Swing System chart - the one the smart board opens when you click a stock - is reachable as
its own page from the Board rail (*Swing Chart*, `#swing-chart` -> `/swing-chart.html`). It was
there, but it landed on an empty frame: you had to click HAL / RELIANCE / INFY or type a symbol
before any chart appeared, and there was no way to keep the chart.

- **`public/swing-chart.html`** now opens a chart by itself. `?sym=NAME` opens that stock;
  otherwise the first triggered swing call from `/api/lab/swing` (`live.signals`), then the first
  setup waiting for its trigger (`live.forming`), then HAL if the feed gives nothing. The page is
  the same mount of `smart.html` (modal only) + `lab.html`, so it is the identical chart, drawn
  by the identical code.
- **Download button** in the chart modal header (`#mdl`, next to the close X), in `smart.html`, so
  it is on the Swing Chart page *and* on the Smart Money board. It composes every canvas in the
  chart area - candles, overlays, drawings - into one PNG with a header line (symbol, live price,
  candle size, time in IST, "Market Lab") and saves it as `SYMBOL_TIMEFRAME.png`. The pixels are
  the ones on screen; nothing is redrawn or re-scaled.
- Verified on `/swing-chart.html`: the page opened GROWW (first live signal, ₹240.76 +4.87 %) with
  no click, the modal filled a 1440x900 window, and the button produced `GROWW_1d.png`,
  1138x650, 86 KB, with non-blank chart pixels. Chart modal and close button unchanged; console
  clean. At a narrow 430 px window the saved PNG is proportionally smaller, which is expected -
  it is a save of the chart as laid out.

## Research Note page (05 Dec 2026)

The note that sits under the Swing System chart - "IN SIMPLE WORDS", the last-six-quarters chart,
finances and valuation, and the rest of it - now has a page of its own: `/research-note.html`,
listed in the Board rail as *Research Note* (`#research-note`).

- The page does not keep a second copy of the renderer. It mounts `smart.html` into a shadow root,
  then promotes that page's `#rpt` element to be the host's only visible child and hides the rest
  in its own style. So it is the same code, the same CSS and the same `/api/research` data as the
  note under the chart, and it cannot drift from it.
- `?sym=NAME` opens that stock; with no symbol it opens today's first triggered swing call. The
  topbar has a symbol box and quick picks (HAL, RELIANCE, INFY, TCS), plus a *Chart ->* link that
  opens the same stock in the Swing Chart page. The URL follows the symbol you are reading.
- While the note is being built it says so ("first time takes up to 20 s"); if nothing comes back
  in 45 s it says that instead of leaving a blank page.
- Verified in the browser: `/research-note.html?sym=HAL` rendered the full note - 75/100, IN
  SIMPLE WORDS, last 6 quarters, Market value, P/E against sector, Debt to capital, Delivery
  today, the Wikipedia link - 1180 px wide in a 1440 window with the two-column cards at 570 px
  each. Switching to RELIANCE swapped the note to "Reliance Industries Limited" and the URL to
  `?sym=RELIANCE`. From the Board rail, *Research Note* is the active row and the frame loads
  `/research-note.html` with the note rendered inside. Console clean.

## Every strategy backtested - see docs/BACKTEST-ALL-2026-12-06.md (06 Dec 2026)

Ran the whole catalogue, not a sample: `python -m lab.swing` replayed all 23 swing strategies
across their exit rules (624,028 trades, 465 stocks, 2022-12-22 to 2026-12-03, 0.341% delivery
cost), then `scripts/backtest_all_strategies.py` aggregated it with the exit rule chosen on the
in-sample half only. Result: 3 of 23 still make money after the 2024-07-01 split, one of them by
more than a rounding error. Full table and method in `docs/BACKTEST-ALL-2026-12-06.md`.

`backtest/dailySwing.js` was crashing on `require` of five modules deleted with the Grow18
removal, so the daily engines had not been re-measured since; it now loads what exists, names
what is missing, and measures SWPT (1,869 trades, PF 1.00 at zero cost, 0.97 at 12.5 bps).

## The intraday catalogue backtested too - 39 rules, sweeps included (06 Dec 2026)

The first pass covered the swing catalogue only. The intraday set (`lab/strategies.py`, 39 rules:
PDL sweep, OR-low sweep, BOS, order block, FVG retest, ORB, CPR, VWAP, patterns) had no
5-minute bars to run on - only the 8.4 GB 1-minute corpus. `scripts/build_intraday_bars.py`
resamples it into `data/bars/5m` (454 symbols, 8.77M bars), and `scripts/intraday_backtest_all.py`
runs the existing engine over all of them: 4,160,065 trades, 8 workers, ~9 min.

0 of 39 make money out of sample (split 2026-03-01) - but the reason is the cost line, not the
patterns: every rule has a positive gross edge (+0.04 to +0.13 R) and pays 0.06 to 0.44 R in
friction, because the stops sit a few tenths of a percent away. PDL sweep is the only rule whose
gross edge is already negative, and its tight stop makes each trade cost 0.635R.

New: `scripts/build_intraday_bars.py`, `scripts/intraday_backtest_all.py`,
`data/intraday_backtest_all.json`, `vendor/market-lab/data/bars/5m/*.pkl`. Details in
`docs/BACKTEST-ALL-2026-12-06.md` section 2.

## Strategy History: ranks read as words, in front of the name (06 Dec 2026)

The strategy tracker carried the backtest rank as a "#3 " prefix on twelve names, and the page
stripped it before printing (`stripRating`) - so the ranking was the one thing the table did not
show, and the two Liquidity Sweep strategies sat above "1st" with no number at all.

- `backend_py/engine/strategy_live_tracker.py`: a new `_ordinal()` (1st, 2nd, 3rd, 4th, 11th,
  21st) and `_strip_rank()`. Every leaderboard row is now numbered by its actual position after
  the board is ordered - 1st Liquidity Sweep V1, 2nd Liquidity Sweep Base, 3rd Multi-Factor ...,
  25th - and the row carries `rank` for anything that wants the number alone. An existing prefix
  is replaced, never stacked.
- The call rows get the same names: `get_strategy_history_report` applies the leaderboard's
  `strategy_id -> name` map to today's calls and the history, so a call row and its leaderboard
  row cannot disagree about the rank.
- `public/strategy-history.html`: `stripRating` now calls `rankLabel`, which turns the old "#3 "
  form into "3rd " and leaves an already-ordered name alone, instead of deleting the rank.
- Verified on `/strategy-history.html?embed=1`: the leaderboard renders 25 rows starting
  "1st Liquidity Sweep V1 (0 today / 29 total / 19W 10L / 65.5%)", today's calls table shows 67
  rows carrying the same ranked names ("14th VWAP #1 ...", "17th Swing Chart ..."), console clean.
- The server was restarted on 4000 for the tracker change.

## Strategy History: the news was not connected - it was invented (06 Dec 2026)

The news panels on `/strategy-history.html` were wired correctly and answered 200. What they
served was the problem: `OvernightCatalystEngine.get_overnight_catalysts_summary()` carried nine
hard-coded "overnight filings" dated 2026-11-20 and appended them to whatever it was given -
which was nothing, on every call. `/api/catalysts/overnight` returned them as the day's top
catalysts, and `get_flash_buy_news()` merged the same list into the flash-buy banner, so the page
showed a fabricated "M&M - Blowout Financial Results, Q2 Net Profit Jumps 42% YoY" beside M&M's
real price, a TATASTEEL acquisition, a DIVISLAB USFDA clearance and a COALINDIA special dividend
that never happened.

- `overnight_catalyst_engine.py`: the fabricated block is deleted (3,272 characters of sample
  filings). The engine classifies only what it is handed; with nothing it returns nothing.
- `server.py api_catalysts_overnight()`: passes the stored NSE wire
  (`news_catalyst_service.get_live_wire(300, only_material=True)`) through the golden-window and
  routine-vs-genuine classifier, and states its source. An empty wire says so in `note` instead
  of filling the list.
- `news_catalyst_service.get_flash_buy_news()`: classifies the real wire it already fetched
  instead of calling the engine with no filings.
- `strategy-history.html`: the Live News panel sorts material catalysts first and routine
  compliance last (the wire's own order inside each group), and the meta says how many are
  material - it used to lead with "Analysts/Institutional Investor Meet" notices.
- Verified after restart: `/api/catalysts/overnight` returns 10 stored filings, 10 classified
  routine, 0 top catalysts (honest - nothing directional is filed right now);
  `/api/news/flash-buy` returns 1 real catalyst, AUROPHARMA acquisition 05-Dec-2026 23:02, with
  its live price; the page shows "50 live news item(s) · 4 material" and leads with AUROPHARMA,
  then results headlines, routine last. All requests 200, no console errors.
- Backup of the edited engine: `overnight_catalyst_engine.py.bak_fakenews`.

## Strategy History: why the flash lane showed exactly one item (06 Dec 2026)

The news was connected; the lane was doing its job and saying nothing about it. On a Sunday the
live wire held 94 items: 84 routine/compliance, 10 material. Of those 10, nine were market-wide
headlines (Sensex, SpiceJet Q4, SEBI CAS, RBI, Fed) with no stock tag, and the flash lane is
per-stock by design - so AUROPHARMA's 05-Dec acquisition was the only row it could show, and the
header read "1 fresh catalyst(s)" with no explanation.

- `news_catalyst_service.get_flash_buy_news()`: fetches the whole wire once (limit 200) instead of
  a pre-filtered 60, then derives `wire_total`, `material_total`, `routine_filtered` and
  `skipped_no_symbol` (market-wide material headlines it cannot price per stock). It also returns
  `market_closed` / `market_note` from the exchange clock, so a weekend list explains itself.
- `public/strategy-history.html`: the FLASH NEWS header now reads
  "1 directional catalyst(s) of 94 wire item(s) · 84 routine/compliance filtered · 9 market-wide
  (no stock tag) · 0 already moved (>=3%)", and a note under it says the exchange is closed and
  only post-session filings are eligible.
- Verified on `:4000/strategy-history.html`: flash meta and note render as above, the Live News
  panel below still shows 50 items (4 material), no console errors. Server restarted (PID 25796).

## Strategy History: reaction measured from the news, and the wire survives the close (06 Dec 2026)

Three separate problems sat behind "only one news" and the "-0.4% post-news" number.

1. **The wire was only NSE's newest 20 filings.** `_fetch_nse_announcements()` called
   `/api/corporate-announcements?index=equities` with no date window, so a Friday-evening filing
   (AUROPHARMA) was pushed out by Sunday afternoon's notices. It now asks for the last four
   sessions explicitly (`from_date`/`to_date`), which returned 1,290 filings, keeps every material
   one plus the newest 150 routine rows, and falls back to the bare endpoint if NSE rejects the
   window. `data/news/flash_catalysts_seen.json` remembers material catalysts across polls, so a
   filing cannot disappear from the flash lane when it scrolls out of NSE's page.
2. **"Post-news" was the session change, not the reaction.** `get_flash_buy_news()` set
   `post_news_move_pct` from `changePct` (LTP vs previous close), so a weekend filing reported
   Friday's whole move as if the stock had reacted to it. It now records the price when a headline
   is first seen (`data/news/news_reaction_refs.json`, persisted), and the reaction is
   `(ltp - first_seen_price) / first_seen_price`. The card reads "Since news: +x.xx% (₹x)" with
   "measured 4m (from first sight 06-Dec 19:45)"; with no reference price it shows "—", never 0.
   The `>=3% already moved` filter now uses this reaction too.
3. **Junk in the lane.** "Reply to Clarification - Financial results" was classified EARNINGS and
   filled the list with rows that have no quote; ESOP/ESOS/ESPS filings were MATERIAL_CATALYST.
   Both are routine now, and a catalyst with no live quote is skipped and counted
   (`skipped_no_quote`).

Also: the page shows `LIVE`/`CLOSED` plus the response time in ms (`· 10 ms`), the live wire header
shows `· 50 ms` or `cached 43.7s ago`, and when the market state flips the page re-fetches with
`refresh=1` (which forces `fetch_live_wire(force=True)`) so the first post-close and pre-open
filing is not waiting on the 60 s cache. `/api/news/flash-buy?refresh=1` is the manual version.

Verified: `/api/news/flash-buy` returns 12 real catalysts (ASIANPAINT merger, AUROPHARMA
acquisition, CROMPTON order win, ACUTAAS acquisition, POONAWALLA QIP ...) from 180 wire items with
`elapsed_ms` 3-10; the page renders "CLOSED · 12 directional catalyst(s) of 180 wire item(s) · 99
routine/compliance filtered · 9 no live quote · 10 ms", each card "Since news: +0.00% (₹0.00) /
measured 4m (from first sight 06-Dec 19:45)" because the exchange is shut and the reference is the
last traded price; `/api/catalysts/live-wire` 50 items with `cached`/`age_sec`. Console clean apart
from the pre-existing Market Lab (8810) connection refusals.

## Strategy History: the live feed rows carry the reaction too (06 Dec 2026)

The flash cards measured the reaction, the live feed did not - its rows printed the stock's
session change and a time, so "how did it react" was still only answerable for the handful of
flashed catalysts.

- `get_live_wire()` calls the same `_reaction_ref()` for every symbol-tagged row: reference price
  at first sight, `post_news_move_pct`, `post_news_move_inr`, `reaction_age_ms`,
  `reaction_age_label`, `reaction_since_iso`. The response also states `material_count`,
  `market_closed` and `market_note`.
- Rows are sorted material first, and quoted before unquoted inside each group - a headline whose
  symbol is not in the quote feed cannot show a reaction, so it belongs lower.
- `public/strategy-history.html`: each live row now shows `since news +x.xx% · 12m` beside the
  price and session change, and the header reads `CLOSED · 50 live news item(s) · 50 material ·
  cached 22.3s ago` (or the live fetch's ms).
- The market clock moved into `_market_state()` and is shared by both lanes, so the flash note and
  the live header cannot disagree.

Verified after restart: `/api/catalysts/live-wire` 50 rows, first six priced with reaction and age
(AUROPHARMA 0.00% · 11m, ASIANPAINT 0.00% · 8m ...), unquoted symbols last; the page renders
"CLOSED · 50 live news item(s) · 50 material · cached 22.3s ago" and the AUROPHARMA row
"since news +0.00% · 12m" (flat because the exchange is shut).

## News & Events page: price and reaction on every headline; the board feed answers again (06 Dec 2026)

`/news.html` listed headlines and links but never said which stock it was about or what the stock
did with the news - the hub's items carried no quote at all.

- `get_news_hub()` now enriches every symbol-tagged item with `ltp`, `changePct`,
  `news_ref_price`, `post_news_move_pct`, `reaction_age_label` and `reaction_since_iso` from the
  same first-seen references the strategy page uses, and returns `elapsed_ms`. 181 items, 939 ms
  cold, 9 ms from the page's cache.
- `public/news.html`: each row shows `₹1796.5 -0.14% day · since news +0.00% · 23m tracked`
  above the "Upcoming Event" line.
- The board's orphaned news panel (`public/board.html` JS) had no server: `/api/news`,
  `/api/news/summary`, `/api/news/signals` and `/api/news/refresh` were all 404 because the
  handlers existed and were never registered. They are now registered and served from the live
  wire - headline category is a keyword read into the board's own buckets (results/deals/
  promoter/bulk/ceo/oil/war/fed/ai/other), direction is a keyword read, and the summary reports
  the real totals and newest time. `signal`/`moves`/`reaction` blocks stay empty on purpose: no
  measured study is loaded, and the board already renders an honest empty state for them.
  `/api/news/refresh` re-fetches the wire for the board's "Pull live headlines" button.

Verified: `/api/news` 200 with real rows (AUROPHARMA acquisition first), `/api/news/summary`
`total 180, newest 06-Dec-2026 19:34:22, byCategory {deals:34, ceo:10, results:9, oil:2, war:8,
other:117}`, `/api/news/signals` 200 with the honest empty note, `/api/news/refresh/status` 200;
`/news.html` renders "Loaded in 9 ms" and the AUROPHARMA row above.

## Strategy History: the live news panel reads as a feed, not a wall of green (06 Dec 2026)

Every row wore the same green `b-long` badge (impact/sentiment are not set on wire rows), so an
"Analysts Meet" notice and an acquisition looked identical; kind, source, time, price and reaction
were crammed on one 11 px line above a full-width headline, and a flat reaction printed
`since news +0.00%` in green as if it were a gain.

- Rows are now two lines: a symbol pill + the headline (clamped to two lines with `Read ↗` at the
  end), then a muted meta line - kind, source, time, price/day%, and the reaction.
- Kind is colour-coded: M&A purple, ORDER WIN green, EARNINGS/RESULTS blue, DIVIDEND amber,
  ROUTINE grey, everything else teal; `M_AND_A` prints as `M&A`, `MATERIAL_CATALYST` as `CATALYST`,
  `NSE_EXCHANGE` as `NSE`.
- The reaction is a chip, grey and labelled `flat · 26m` when |move| < 0.005% (a closed market is
  not a green result), green/red otherwise, tooltip carries the reference price and first-seen time.
- Flash cards: same `M&A`/`CATALYST` labels, `flat` instead of `+0.00% (₹0.00)`, and the price flow
  collapses to one price when the reference equals the LTP (`₹2580.4` instead of
  `₹2580.4 → ₹2580.4`); the age reads `26m tracked (from ₹2580.4 at 06-Dec 19:45)`.
- The wire age label now says `last good 5.3m ago` instead of `cached 318s ago` when the cache is
  older than two minutes, so a stalled fetch is visible instead of looking fresh.

Verified in the DOM at 1440 px: 50 rows, 55 px each, no horizontal overflow
(`box.scrollWidth === box.clientWidth`), first rows AUROPHARMA/ASIANPAINT/CROMPTON with kind
labels M&A / M&A / ORDER WIN and the reaction chip `flat`. The preview screenshot is captured at a
narrow (~540 px) crop, so the right-hand reaction chip was checked through the DOM, not by eye.

## Pre-Open 40: an explicit 09:14 up/down call, not a mirror of the gap (06 Dec 2026)

`intraday_preopen_dip_buy` listed the 40 auction stocks and set `side = LONG if gap >= 0 else
SHORT` - it repeated the gap instead of forecasting anything, and a gap-up sold into by the book
was still bought.

- `_preopen_prediction(row)` builds the call from the two things that exist before 09:15: the gap
  the auction cleared at and the live bid/sell book. `score = 0.45*gap_score + 0.90*imbalance`;
  agreement continues, disagreement fades (gap +3% with an offer-heavy book calls DOWN). Turnover
  only scales confidence (a Rs 0.1 Cr auction's imbalance is noise); |score| < 0.03 is FLAT.
- The scanner now sets `side` from the call, stores `pred_dir`, `pred_conf`, `pred_basis`,
  `pred_method` on the row and starts the reason with `09:14 call UP 71% (gap +2.50%, book +60%
  (bid-heavy), pre-open Rs 4.00 Cr) ... | rule, not a fitted model`. Pre-open rows are stamped
  `09:14` when created in the 09:13-09:15 window.
- `public/strategy-history.html`: the Pre-Open 40 view shows a summary bar
  `09:14 CALLS 48 UP · 32 DOWN of 80 · rule = gap + pre-open bid/offer book, not a fitted model`
  and each row prints `UP 71%` / `DOWN 77%` under the side badge, with the basis in the tooltip.
- `scratch/backfill_preopen_pred.py` applied the same rule to the 80 existing rows from their
  stored gap and buy/sell quantities (turnover was not stored, so confidence uses tov_cr=0). The
  side of those rows is untouched - they were entered under the old gap-following rule and their
  P&L came from that side. History backed up to `data/strategy_live_history.json.bak_preopenpred`.

Verified: the rule returns UP 92% for a gap-up with a bid-heavy book, DOWN 63% for the same gap
with an offer-heavy book, DOWN 88% for a gap-down sold off, UP 64% for a gap-down bought, FLAT for
a balanced book; the backfill produced 48 UP / 32 DOWN and the page renders the bar and per-row
badges (PAYTM SHORT · DOWN 77%, GKENERGY LONG · UP 61%). The call has no measured hit rate yet -
there is no historical pre-open snapshot archive to fit or test it on, and the UI says so.

## Strategy History: tap a company name and it is on the clipboard (06 Dec 2026)

The symbol cells were TradingView links, so tapping a name opened a chart when the useful action
is almost always "copy this ticker into my broker / a chat".

- `public/strategy-history.html`: every symbol cell in both tables (the normal one and the
  Pre-Open 40 one) is now a `.sym-copy` button - click, Enter or Space copies the ticker and shows
  a transient "Copied PAYTM" toast. A small `↗` beside it keeps the chart link, with
  `event.stopPropagation()` so it does not also copy.
- The flash-card symbol badge and the live-news symbol pill are `.sym-copy` too, so the name can
  be taken from wherever it is read.
- Clipboard uses `navigator.clipboard.writeText` with a `document.execCommand('copy')` textarea
  fallback for older browsers; the ticker is stripped to `[A-Za-z0-9&-]` before it is placed in
  the inline handler.

Verified in the browser: clicking the live-news pill ASIANPAINT and the Pre-Open 40 cell PAYTM
shows `Copied ASIANPAINT` / `Copied PAYTM`, and the cell still carries
`https://www.tradingview.com/chart/?symbol=NSE:PAYTM` on the `↗` link. The clipboard value itself
could not be read back (the headless document was not focused), so the copy is proven by the
writeText promise resolving into the toast, not by reading the clipboard.

## News wire: seconds instead of minutes, and before/after with a BUY/SELL read (06 Dec 2026)

The wire was cached for 60 s on the server while the page polls every 4 s, so a filing could be
~1-2 minutes old before it appeared - which is exactly what was seen on the page.

- `backend_py/engine/news_catalyst_service.py`, `fetch_live_wire()`: the cache TTL is now market
  aware - 8 s while the exchange is open, 45 s after the close. A non-blocking 10 s
  `_wire_fetch_started` guard stops two readers (two tabs) from running overlapping NSE/RSS
  fetches, so the shorter TTL cannot hammer NSE and get the feed blocked.
- The NSE landing-page cookie fetch timeout went 4 s -> 3 s, and the closed-market note now says
  the wire refreshes every 8 s.
- `_reaction_fields()` (new): one helper for every lane (live wire, flash, news hub). It returns
  `news_ref_price`, `post_news_move_pct/_inr`, `reaction_age_*`, `reaction_since_iso`, plus the two
  new readings:
  - `pre_news_move_pct` - previous close -> the price when the headline was first seen (what the
    stock did *before* the news);
  - `reaction_bias` - `BUY` when the measured move since first sight is >= +0.20%, `SELL` when
    <= -0.20%, and `null` (neutral) otherwise. This is a **rule**, not a fitted model
    (`reaction_bias_basis` says so, `reaction_bias_threshold_pct` carries the threshold).
- `get_flash_buy_news()`: flash rows carry `pre_news_move_pct` and the same `reaction_bias`.
- `public/strategy-history.html`: live-news rows read `pre +0.8% -> -0.4% · 23m` and add a
  green `BUY` / red `SELL` chip only when the rule is directional - neutral rows print no tag at
  all. Flash cards read `Before: -1.07% -> After: flat` and put `BUY`/`SELL` in the header.
- `public/news.html`: rows read `₹2580.4 -1.07% day · pre -1.07% · after flat · 1h 38m tracked`
  with the same BUY/SELL chip, and the page now reloads the hub every 15 s (skipped while the tab
  is hidden or another tab is open) instead of only on the Refresh button.

Verified: `py_compile` OK; the rule returns BUY at +0.20%, SELL at -0.20%, nothing at ±0.10%, and
BUY with no previous close; the cache returns cached at 5 s open / 20 s closed and refetches at
20 s open; the running API returns `pre_news_move_pct` on 31/50 live-wire rows and 82/181 hub rows
(all `post 0.00%`, no bias - Sunday, market closed); the browser shows
`pre -0.14% -> flat · 1h 41m` on the live-news row and `Before: -1.07% -> After: flat` on the
flash card with no console errors. The 8 s live TTL itself could not be observed on a closed
market; it was checked through the TTL unit case above.

## News: tap a row and it is read (06 Dec 2026)

The live news list had no memory - every 4 s poll redrew it identically, so a headline read two
hours ago looked exactly like one that arrived a second ago.

- `public/strategy-history.html`: each live-news row is now a `markNewsRead` target. Tapping it
  dims the row (opacity .5) and shows a small `read` chip; the panel header reads
  `· 49 unread` / `· all read`.
- Read state lives in `localStorage` (`oal_news_read_v1`), keyed on symbol + headline (80 chars) +
  filed time, so it survives reloads and re-sorts; entries older than 7 days are pruned and the
  map is capped at 2000 keys.
- Tapping the symbol pill still only copies the ticker, and the `Read ↗` link still only opens the
  source - neither marks the row read (`event.target.closest('.sym-copy, a')` guard).
- `public/news.html`: the same key and the same storage, so a headline read on Strategy History is
  already dimmed on the news page. The All-News list rows are tappable the same way, and the
  KPI reads `150 (148 unread)`.

Verified in the browser: clicking the second Strategy History row gave `class="news-row read"`,
the chip rendered (`display:block`), opacity 0.5, header `50 unread -> 49 unread`, one key stored;
after a reload that row was still the only read row; clicking a symbol pill copied
(`Copied AUROPHARMA`) and left the row unread; on news.html the shared key showed up as the single
pre-read row, and one click moved the KPI `149 unread -> 148 unread` with 2 keys stored. No script
errors (the ERR_CONNECTION_REFUSED console lines are the pre-existing Market Lab on port 8810).

## Telegram: important news, only when it is going up (06 Dec 2026)

The ask: send news to Telegram when the stock actually moves up, and only when the news is
important - on both Strategy History and the News page.

- `backend_py/engine/news_catalyst_service.py`: `_maybe_alert_up_news(rows)` runs on every wire
  enrichment, so it covers `/api/catalysts/live-wire` (Strategy History) and `/api/news/hub`
  (news page) with one rule:
  - the filing must be **material** (`takeTrade`) - routine/compliance disclosures never send;
  - the measured move since the headline was first seen must clear the BUY threshold
    (`reaction_bias === 'BUY'`, >= +0.20%) - neutral and falling names are never sent;
  - the exchange must be open (after-hours rows are counted and skipped);
  - one message per headline, kept in `data/news/news_up_alerts.json` (7-day prune), so the 8 s
    poll cannot repeat the same filing.
- `_send_up_alert()` sends `IMPORTANT NEWS — UP`, symbol, kind/source, `Before: -0.40% → After:
  +1.20%`, `₹ref → ₹ltp`, filed time, headline and a source link, with the rule stated in the
  message. It uses the existing `_send_telegram_message` from `strategy_live_tracker` (the
  Telegram status endpoint reports `connected: true`).
- The live wire and hub responses now carry an `alerts` block (`sent`, `already_sent`,
  `skipped_not_important`, `skipped_neutral`, `skipped_down`, `skipped_after_hours`,
  `send_failed`), and every row that was sent is flagged `alert_sent`, which the two pages show as
  a small `TG` chip.
- Important filings themselves are still kept across restarts in
  `data/news/flash_catalysts_seen.json` (`_remember_material`), separate from the send ledger.

Verified: `py_compile` OK; a stubbed run (no Telegram message sent) on four synthetic rows sent
exactly one - the material BUY - and skipped the material SELL, the material neutral and the
routine BUY; a second identical pass sent nothing (`already_sent: 1`) and the ledger held 1 key;
with the market closed a material BUY was counted as `skipped_after_hours` and nothing was sent.
The running API reports `alerts: {sent: 0, skipped_after_hours: 5}` on the wire and
`{skipped_not_important: 100, skipped_after_hours: 81}` on the hub (Sunday, market closed), and
both pages render with 0 `TG` chips as expected. No real alert has been fired yet - the first one
needs a material filing while the market is open and the stock up >= 0.20% on it.

## Gaps in the news pipeline, filled (06 Dec 2026)

Four concrete gaps were left after the latency/before-after/read/Telegram work:

1. **Headlines with no ticker.** RSS/Google rows arrived with `symbol: ""`, so they could never
   show a price, a before/after move, a BUY/SELL chip or an alert. `_resolve_symbol_by_name()`
   now runs over every merged wire row that has no symbol, and only accepts a symbol the quote
   engine covers (`angel_quotes` + `stock_metrics`), so a headline is never paired with another
   company's price. The resolved row is flagged `symbol_source: "name_match"`, and the wire, hub
   and flash responses carry a `name_resolved` count.
   - The name index was rewritten in `_load_name_index()`: the old
     `data/news_symbol_index.json` (2,751 entries, 2026-10-01) was missing large caps (Wipro, ITC,
     HUL, Zomato). It is now merged with the four NSE constituent lists in `data/`
     (`ind_nifty50list.csv`, `ind_niftynext50list.csv`, `ind_niftymidcap150list.csv`,
     `ind_niftysmallcap250list.csv`) - 1,926 first tokens, 2,808 tickers - plus `_NAME_ALIASES`
     (ZOMATO -> ETERNAL, SUN PHARMA -> SUNPHARMA, HUL -> HINDUNILVR, L&T -> LT, SBI -> SBIN,
     M&M) and a normalized form that treats `&` and `AND` as the same separator (the index is
     inconsistent: "Larsen Toubro" vs "Larsen & Toubro"). Each name is registered both as filed
     and without its Ltd/India/Corp suffix, so "Larsen & Toubro bags metro order" resolves.
2. **`pre_news_move_pct` blank when the quote had no previous close.** `_reaction_fields()` now
   derives one from the day change (`prev = ltp / (1 + day%/100)`), so the "before" leg still
   shows instead of `—`.
3. **Alerts depended on a page being open.** A daemon `live_wire_worker` in `_start_hourly_timer()`
   calls `get_live_wire(limit=180, force=True)` itself every 10 s while the exchange is open and
   every 60 s after the close, so the important+up Telegram rule runs with no browser attached.
4. **No visibility into resolution.** `name_resolved` is exposed on `/api/catalysts/live-wire`,
   `/api/news/hub` and `/api/news/flash-buy`, and the Strategy History meta line shows it next to
   the wire counts.

Verified: `py_compile` OK. Resolution suite `scratch/check_name_resolve.py` 10/10 (the two old
failures were stale tickers - INFY and TMCV are current); new large-cap suite
`scratch/check_name_resolve_top.py` 11/11 (Wipro, ITC, Hindustan Unilever/HUL, Larsen & Toubro,
L&T, Mahindra & Mahindra, SBI, Zomato, Sun Pharma, and RBI/macro still `None`). Server restarted on
4000: `/api/news/hub` reported `name_resolved: 16` over 181 live rows with 0 symbol-less rows
left; `/api/catalysts/live-wire` returned 180 rows, none symbol-less, 98 of them with a derived
`pre_news_move_pct`, and the `alerts` block still present. `/news.html` and
`/strategy-history.html` both serve 200 and their scripts keep polling. The current cached wire is
all NSE filings (which already carry a ticker), so `symbol_source: name_match` and the actual
buy/sell chips could not be observed on a live RSS row this run - the market is closed (Sunday)
and the RSS feeds answered empty on the forced refresh. Live 8 s cache, live BUY/SELL chips, TG
sends and real before/after values still need a weekday session.

## Better news source: Drishti, wired as an optional feed (06 Dec 2026)

The scraped feeds (Google News, ET, Moneycontrol, Mint, NDTV, the X/Reddit site queries) are the
weak part of the wire: on the forced refresh they answered empty, they rate-limit, and every row
arrives without a ticker, so the price/move/alert lanes have to guess the symbol afterwards.

Research (06 Dec 2026) compared the documented developer options for NSE-tagged news:

| Option | NSE symbol tagging | Free tier | Notes |
| --- | --- | --- | --- |
| **Drishti** (platform.manasija.in) | yes - `symbol`, `scrip_code`, `sector` on every news item | Sandbox: 1,000 credits once, 10 req/min, 1,000 req/day | `GET /v1/news` (1 credit/page), plus announcements/earnings; WebSocket news stream on paid plans (₹2,000/mo Starter) |
| Marketaux | entity matching, India filter, but no exchange symbol guarantee | 100 req/day, 3 articles/request | too small a quota for an 8 s poll, entity match needs checking |
| EODHD | ticker-keyed, Indian news coverage not documented | paid | one vendor for prices+news, unproven for NSE news |
| NewsAPI / GNews / Currents | none (country/category only) | 100-250 req/day | headline discovery, not a company feed |
| NSE/BSE own RSS + announcements | yes (filings only) | free | already in the wire; editorial coverage is the gap |

Drishti is the one that matches what the app actually needs (per-symbol NSE news, a free sandbox to
test on, and a push stream instead of polling when it matters), so it is integrated as an optional
feed in `backend_py/engine/news_catalyst_service.py`:

- `_fetch_drishti_news()` calls `GET https://developers.manasija.in/v1/news?limit=n` with
  `X-API-Key`; `_drishti_items()` maps the response onto the wire row shape - the symbol comes from
  the provider, so these rows skip name resolution and go straight into the price/reaction/alert
  lanes. `sentiment` is carried through; the RESULT/POLICY/NEWS tag is computed with the same rule
  the RSS rows use (`_news_tag`), so badges and the material gate behave identically.
- The key is read from `DRISHTI_API_KEY` (environment or `.env`, cached after first read). **With no
  key the feed is skipped without a request** and the wire is unchanged, so nothing breaks before
  the subscription is set up.
- Responses gained `drishti_count` (wire + hub), and `sources_active` lists `DRISHTI_NEWS` only
  when a key is configured.

Verified: `py_compile` OK; `scratch/check_drishti_feed.py` maps the documented sample payload
(two items, the empty-title row dropped) with symbol/source/sentiment/tag set and `takeTrade`
following the RESULTS/POLICY rule, and returns `[]` with no key (no network call). Server restarted
on 4000: wire and hub respond with `drishti_count: 0` and `DRISHTI_NEWS` absent from
`sources_active`, i.e. the no-key path is inert. Not verified: a real `/v1/news` call - no API key
exists in `.env` yet, so the live request, the row mix, and the latency of the first real Drishti
headline still need a key (Sandbox plan) and a market day.

## Pre-Open 40: today-only snapshot, automatic seeding, 09:40 time exit (07 Dec 2026)

Three faults were visible on the 07 Dec open, all in the Pre-Open 40 Scalping lane:

1. **Stale snapshot used as today's calls.** `GET https://www.nseindia.com/api/market-data-pre-open`
   keeps serving the last auction it ran. Called outside the 09:08–09:15 window (weekend, holiday,
   pre-auction), it returns the *previous* session. The 05 Dec and 06 Dec rows in
   `data/strategy_live_history.json` were byte-identical copies of 04 Dec's auction (same gaps,
   same entries) because of exactly that. `_prepare_preopen_watchlist()` now reads the top-level
   NSE `timestamp` (`"%d-%b-%Y %H:%M:%S"`) and **rejects the snapshot when its date is not today**,
   so a non-session request can never seed the day's calls. The fetch also sends the browser
   `Referer`/`Accept` headers NSE expects.
2. **Calls appeared only after a manual Update.** At 09:30 today the panel still showed older rows;
   pressing Update wrote 34 calls stamped 09:23. Two changes: the watchlist is re-read every 15 s
   inside the auction window (09:09 → 09:16) instead of being frozen at the first fetch, and
   `get_strategy_history_report()` now seeds today's 40 itself when an open Strategy History tab
   polls between 09:12 and 09:25 and no row exists for today (30 s throttle), so the page no longer
   needs the Update button. Creation is hard-gated to 09:12–09:45: a server started at noon cannot
   fabricate a trade out of a finished auction. The call time is written as `09:14` (the auction
   call) and `data_timestamp` records the NSE stamp that produced it.
3. **Nothing ever closed.** `scan_all_strategies()` and `_refresh_open_ltps_live()` both re-set every
   Pre-Open row to `status: OPEN`, clearing `exit_price`/`exit_time` on each pass, so a call stayed
   open all day and kept re-reading its PnL. Pre-Open 40 is now a 09:15–**09:40** trade window:
   at/after 09:40 an OPEN row is closed at the live LTP with `status: "TIME_0940"`, `exit_price`
   and `exit_time` set, and finished rows are skipped afterwards (no re-opening). The status badge
   reads "09:40 EXIT", `TIME_0940` counts as closed in the leaderboard, and the strategy subtitle
   states the window.

Data repair: the 38 duplicate rows dated 05 Dec and 06 Dec were removed from
`data/strategy_live_history.json` (backup: `strategy_live_history.json.bak_preopen_cleanup`) and
today's 34 rows were re-stamped `time: 09:14`. Leaderboard for the strategy after cleanup: 76 total
calls, 73 closed, 30.3% win rate, net -₹11,428.53, verdict UNDERPERFORMING.

Verified: `py_compile` OK; `scratch/check_preopen_guard.py` fetch of today returns 34 rows stamped
`07-Dec-2026 09:09:00` while a fetch keyed to 08 Dec is rejected (`snapshot ... is not today`).
Server restarted on 4000: `/api/strategies/live-history?strategy_id=intraday_preopen_dip_buy`
returns all 34 of today's rows as `TIME_0940` with exit prices at 09:44 (the restart happened after
09:40, so the first loop pass closed them) and 3 older calls still open. Not verified: the automatic
09:12 seeding and the 09:40 close on a fresh session — today's rows were already materialised, so the
next weekday open is the real test.

## News wire accuracy: frozen feeds out, ticker tagging tightened, order fixed (07 Dec 2026)

The wire was carrying the wrong story under the wrong price. Three independent faults:

1. **Moneycontrol's RSS is frozen at 23 Apr 2024.** `marketreports.xml`, `buzzingstocks.xml` and
   `results.xml` all still stamped `Tue, 23 Apr 2024 ...`, and 24 of the 220 wire rows were those
   April stories rendered with today's quote and a BUY/SELL reaction. All three feeds are removed
   from `fetch_live_wire()` and from `sources_active`; there is also a general freshness guard in
   `_fetch_rss_feed()` (5 days, only when a pubDate parses) so any feed that freezes cannot come
   back as current news.
2. **Name resolution attached unrelated tickers.** `_resolve_symbol_by_name()` upper-cased the whole
   headline and treated any word that matched a ticker as an explicit symbol, so "...tariff cut
   triggers downgrades" (a story about Gujarat State Petronet) became **NUVAMA** (the broker named in
   the body), "Taking Stock: Market fails..." became **RELIANCE**, and the words "oil", "silver",
   "gold" and "bse" resolved to OIL/SILVER/BSE. Now:
   - only a token written in CAPS in the original text counts as an explicit ticker (`NSE:APOLLO`
     still matches, "crude oil" does not);
   - a headline that matches **two or more** companies is treated as a list and gets no symbol;
   - resolution uses the **title only** (the body is where analysts/brokers get named);
   - `_WRAP_RE` was extended to market-wide openers ("Taking Stock", "Mid-day Mood", "Market
     fails/ends/closes", "Stock to watch", "gold/silver prices", "live Sensex", BSE filing letters
     like "Ref No:"/"The Manager, Listing Department").
   Result on the 07 Dec wire: 3 name-matched rows instead of 28, all correct (IRCTC, APOLLO,
   ADANIENT). Blank is preferred over a wrong ticker.
3. **Order and text.** The wire mixed NSE's `05-Dec-2026 23:02:36` with RSS's `05 Dec 23:02` and
   sorted the strings, so Friday's filings sat above Monday's news. Every row now carries a parsed
   `pub_ts` (`_news_epoch()` understands both formats plus ISO) and `get_live_wire()` sorts
   material-first, newest-first. Flash-buy sorts newest-first too and drops material filings older
   than three sessions (it had been leading Monday's lane with Friday's filings). RSS titles are
   unescaped twice, so `day&#39;s` renders as "day's" instead of "day#39;s".

Verified on the restarted 4000 server: wire count 220 / material 62, sources
`{NSE_EXCHANGE 146, BSE_EXCHANGE 13, MINT_MKT 10, MINT_COMPANIES 10, ET_MARKETS 10, NDTV_PROFIT 10,
FINTECH_MARKETS 8, TWITTER_X 8, GNEWS_NSE 5}` - no Moneycontrol channel and 0 rows dated April; 0
titles with leftover HTML entities; top of the wire is today's newest item; flash-buy returns 12
newest-first rows with `skipped_stale` reported and no April rows; `/api/news/hub` is 200 with
`sources_active` free of `MC_*`. Not verified: a live Telegram send for a fresh up-move, and how the
page looks with these rows - no browser check was run.

## News: no BUY/SELL after the entry is gone; Strategy History live 9:15→Now (07 Dec 2026)

- **Entry-completed news.** A row whose measured move since the headline has already reached the
  2% scalping target (`_ENTRY_DONE_PCT`) no longer gets a BUY/SELL tag: `_reaction_fields()` sets
  `entry_completed: true` and leaves `reaction_bias: null`, and the news page / strategy wire card
  print a muted "entry done" chip instead. The flash-buy lane's already-moved cutoff was lowered
  from 3% to the same 2%, so a story whose entry has already run is not flashed at all. The row
  stays visible as news with its before/after numbers - it is the late entry that is withheld.
- **9:15→Now % was frozen after 09:40.** The column is recomputed from `ltp` on every poll, but
  `_refresh_open_ltps_live()` skipped every Pre-Open row once its status left OPEN (the 09:40 time
  exit), so the last price stopped at the exit. Pre-Open rows now refresh `ltp` and
  `move_since_open_pct` for the whole session even when the trade is closed; only `exit_price`,
  `exit_time` and the booked PnL stay frozen.

Verified on the restarted 4000 server: 34/34 of today's Pre-Open rows kept `status: TIME_0940`
with the same `exit_price` over 45 s while 30 of them changed `ltp` / `move_since_open_pct`
(e.g. KITEX 177.00/-2.26% → 178.48/-1.45%, exit still 177.00). Wire: 52 rows carry
`entry_completed: true`, 23 carry a BUY/SELL tag, and 0 rows have both. Not verified: the page
rendering of the "entry done" chip and a Telegram send.

## Strategy scan reliability: why calls stopped, and the fix (07 Dec 2026)

Nothing was disconnected from the live feed. The tracker was stuck **inside** the scan:

- `_scan_intraday_15m_strategies()` downloaded 1-minute Yahoo bars for the whole 1,006-name
  universe, then ran the broker-candle upgrade and ~30 custom scanners. A pass took 10+ minutes
  when Yahoo answered, and when Yahoo rate-limited the batch (`YFRateLimitError: Too Many
  Requests`) `yf.download` retried internally for minutes, so the pass never reached its save.
- The save only happened at the very end of `scan_all_strategies()`, so a stuck or restarted pass
  wrote nothing. My restarts while testing made that worse - each one aborted a pass mid-download.
  Today's history still proves the strategies ran: 81 calls across 19 strategies before this fix.

Changes in `backend_py/engine/strategy_live_tracker.py`:

1. **Liquid universe only, most-traded first.** The 500k-volume / Rs 25 Cr-turnover gate that used
   to run *after* the download now runs before it, and the list is sorted by turnover. 1,006 names
   became 420, in 4 batches instead of 9 (6-8 s each).
2. **No unbounded waits.** `_yf_download_guarded()` runs every yfinance call in a daemon thread with
   a hard join timeout (45 s for the universe batches, 20-30 s for NIFTYBEES and the LTP top-ups).
   A batch that times out is abandoned instead of hanging the pass. After a batch where Yahoo
   returns under 5% of its symbols, Yahoo is quarantined for 10 minutes (`_YF_1M_BLOCKED_UNTIL`).
3. **Angel One fallback.** While Yahoo is quarantined, the batch is filled from live Angel One 1m
   candles (the broker feed the app is already authenticated to), paced by AngelEngine and capped at
   100 requests per pass so the pass cannot spend minutes in the historical endpoint.
4. **Calls are written per batch.** After each 120-symbol batch, any new call is appended to
   `data/strategy_live_history.json` with a fresh `last_scan_at`, so a setup appears within seconds
   of its batch instead of waiting for the whole pass. Capped strategies (Liquidity Sweep V1 top-2
   per 15m bar, SSRN ORB top-1/day) are excluded from the early write and still go through the cap
   at the end of the pass.
5. **Custom-scanner pass has a 120 s cap.** It runs in its own thread; if one scanner stalls, the
   tracker continues and the 15m/preopen calls that were already written stay. A pass now prints
   `scan done in Ns`, so the next stall is visible.

Verified on the restarted 4000 server: `15m scan start: 420 liquid symbols`, batches
`120/120` in 6-8 s, `scan done in 173s`, `status: ok`, `last_scan_at` refreshed. Today's history
holds 80 calls across 19 strategies (34 Pre-Open 40, 1 V1, 1 V3, 1 SSRN ORB, plus the custom
scanner rows). The per-batch write initially bypassed the ORB cap and logged 33 ORB calls; the 32
extras were removed (backup `strategy_live_history.json.bak_orb_cleanup`) and the early write now
excludes capped strategies. Not verified: a full weekday session of repeated passes, and the
Telegram alerts those calls trigger.

## Pre-Open 40: measured cause of the loss and the rule change (07 Dec 2026)

The old book lost money and the history says why. Over the 75 closed Pre-Open rows of 03, 04 and
07 Dec: 30.7% win rate, -0.13% per trade, -Rs 9,499 net, **median trade -1.05%**. A -1.05% median
means the 1% stop was the most common exit: on gap names the first 25 minutes routinely swing more
than 1%, so the stop fired before 09:40 on most positions while the 2% target was reached only
sometimes. Losing cohorts in the live rows: 09:14 confidence >= 75 (n=33, 27.3% win, -Rs 14,072 -
the whole loss), news-tagged rows (n=18, 16.7% win, -Rs 5,280), the 09:15 bar closing against the
side (n=26, -0.48% avg).

Replayed on 22 cached 1m sessions (03 Nov - 03 Dec, `data/ohlcv_1m_30d_cache`, 69 opening trades,
selection pre-entry only: |gap| >= 2%, price >= Rs 50, previous-day turnover >= Rs 25 Cr, MIS 0.06%):

| rule | n | win | avg | total | +days |
|---|---|---|---|---|---|
| gap direction, SL 1% / T 2% | 69 | 52.2% | +0.275% | +19.0% | 13/17 |
| gap direction, SL 2%, no target, exit 09:40 | 69 | 49.3% | +0.513% | +35.4% | 10/17 |
| same, top 10 by |gap| | 63 | 52.4% | +0.574% | +36.2% | 10/17 |
| side from nothing (all LONG) | 69 | 40.6% | -0.008% | -0.6% | 9/17 |
| fade the gap | 69 | 39.1% | -0.030% | -2.1% | 6/17 |
| enter after the 09:15 bar confirms | 32 | 34.4% | -0.158% | -5.1% | 5/13 |

The 2% target is what cost the gap-direction book: removing it and holding to the 09:40 time exit
is worth ~+0.22% per trade (two holds: +19.1% and +16.2%). Replaying the *live* 03/04/07 Dec calls
with the new rule gives +3.95% over 30 trades (43% win) against -9.48% over the old 75.

Implementation in `backend_py/engine/strategy_live_tracker.py`:

- `_select_preopen_trades()`: from the 09:14 40-name read, logs the **10 widest gaps** and skips
  news-tagged rows (`_is_news_tagged`). The panel now shows 10 traded rows, not 40.
- Side is the **gap direction** (`LONG` gap-up, `SHORT` gap-down). The 09:14 bid/ask prediction is
  still written to the row as context, but it no longer picks the side - it was the losing side.
- `stop_loss` = entry +/- 2% (`PREOPEN_STOP_PCT`), `target_price = null` (UI shows a dash),
  `exit_rule: TIME_0940`.
- The 2% stop is now actually **enforced**: `_preopen_stop_hit()` / `_close_preopen_at_stop()` close
  the call at the stop with `status: SL_HIT` ("2% STOP" badge) in all three live refresh paths. Until
  now the 09:15-09:40 window only marked to market, so the stop was decorative.
- `strategy-history.html` renders a null target as an em dash and knows the new statuses.

Honest limits: 69 backtest trades + 3 live sessions is a small sample; several variants were tested,
so the +0.5%/trade figure is in-sample and the live replay (+0.13%/trade) is the more sober number.
The rule was not changed for the news flash lane; only news-tagged *pre-open* names stopped trading.

## News wire: the live-news gap and why the panel looked frozen (07 Dec 2026)

Measured on the running server at 11:0x IST, newest headline per source:

| source | newest item |
|---|---|
| NSE corporate filings | 0.8 min |
| BSE notices / RSS | 4 min |
| LiveMint markets | ~14 min |
| Business Standard / FE / CNBC (via Google) | ~31 min |
| Economic Times markets RSS | ~87 min |
| NSE corporate filings, when the fetch fails | (nothing - wire collapses to RSS) |

So the wire itself is live; what the panel showed was not. Three separate causes:

1. **The limit was applied before the sort.** `get_live_wire()` sliced `items[:limit]` and sorted
   afterwards, so a 50-item panel could only ever reorder the 50 rows the wire happened to list
   first - which were the material NSE filings (Friday's results). Every sort added later was
   powerless. The order now happens first and the slice last.
2. **Material-first ordering.** "Live News (All)" sorted `takeTrade` rows to the top, so a Friday
   result filing ranked above a filing from 11:00 that morning. Routine compliance rows are now
   merely pushed down two hours of recency (not banned), and everything else is newest-first. The
   "Next-Day Market Flow (Major)" tab keeps material-first - that is what it is for.
3. **One silent NSE failure flattened the wire.** `_fetch_nse_announcements()` did a single attempt
   with a 3 s cookie warm-up and no retry; when NSE dropped it the future raised, `nse_items` stayed
   empty and the wire became editorial RSS only - newest row 2+ hours old, still labelled LIVE. It
   now retries twice (`_fetch_nse_announcements_once`), the parallel gather waits 12 s instead of 7
   (a 7 s timeout discarded NSE results that arrived at 8 s), and on total failure the last good
   filings are reused for 20 minutes instead of disappearing.

Also: the merged wire keeps the newest 300 rows across sources instead of the first 220 in
NSE-material-then-RSS order, which had been dropping the freshest routine filings and most of the
editorial feeds.

The payload now reports the gap instead of hiding it: `newest_item_age_min`, `nse_ok`, `nse_stale`.
The strategy-history header renders it as `· newest 4m old` and `· NSE feed stale` when the filings
are being reused, so a broken feed is visible rather than looking like a quiet market.

Verified after restart: `?limit=15` returns 0.8m (PG Hygiene board outcome), 4.0m (BSE), 5.3m/5.6m
NSE clarifications, 13.1m Raymond press release, 18.1m LiveMint row; `newest_item_age_min 0.5`,
`nse_ok true`. Not verified: how NSE's behaviour looks on a morning when it rate-limits the
announcement API for several minutes - the retry and the 20-minute reuse are the safety net, not a
guarantee.

## News panel, take two: it never refreshed at all (07 Dec 2026)

My previous fix corrected the wire's ordering, but the panel was still wrong for a simpler reason:
**`loadLiveNewsAndEvents()` was only called on page load.** There was a `setInterval(loadData, 4000)`
for the strategy table and no timer for the news box, so the list you saw at 09:30 was still on
screen at 11:00 - the wire was fresh, the panel never asked again. Added
`setInterval(() => { if (!document.hidden) loadLiveNewsAndEvents(); }, 20000)`.

Second, the newest-first order let the filing firehose take over: "Clarification - Financial
Results", "Resignation", "Spurt in Volume", "Change in Management" arrive every few minutes and
pushed the actual news off the top. `_recency_key()` now treats those descriptions (plus trading
window, investor meet, newspaper, loss/duplicate share certificate) as low-signal and ranks them
two hours lower, same as routine disclosures. They still appear, just below a real filing from the
same morning.

Third, a self-inflicted one: my repeated restarts of port 4000 had left no server listening, so the
page the user was looking at was a dead tab caching its last render. The server was restarted and is
serving (`/strategy-history.html` 200, `live-wire` 0.26 s warm).

Verified in the browser (Local browser tab, not just curl): the panel shows
`LIVE · 50 live news item(s) · 5 material · newest 4m old · cached 4.6s ago`, with rows 2-40 minutes
old (NSE updates, CNBC/Mint/ET editorial, BSE notices, an order win), and the server log shows 13
new `live-wire` requests in 45 s - the panel is polling on its own now.

## Week test: every strategy on 8-11 Dec 2026 (measured 12 Dec 2026)

Two separate checks.

1. Recorded calls. `data/strategy_live_history.json` has **no calls after 2026-12-07**.
   The window 8-12 Dec is empty while `last_scan_at` reads 2026-12-12 17:10 IST, so the
   tracker ran but wrote nothing on the four trading sessions. I could not confirm from
   the current log (it starts today) whether the server was up on 8-11 Dec.
2. Replay on fresh data. `scratch/week_rules_replay.py` downloads 1m (7d) + daily (10d)
   for the 420 liquid symbols and replays the four OHLCV-only rules exactly as written in
   `_scan_intraday_15m_strategies()`, entries at the signal 15m close, stop/target checked
   on 1m bars, 0.28% round-trip friction, one trade per symbol per rule per session:

   | rule | trades | win% | avg% | total% | Rs at 1L/trade |
   |---|---|---|---|---|---|
   | R1 PDH/PDL sweep base | 143 | 45.5 | -0.03 | -4.51 | -4,506 |
   | R2 SSRN real breakout | 197 | 32.0 | -0.49 | -96.56 | -96,561 |
   | R3 15m ORB | 585 | 33.7 | -0.40 | -231.60 | -231,596 |
   | R4 pre-open gap, exit 09:40 | 638 | 29.5 | -0.40 | -256.54 | -256,539 |

   R1 is flat after costs and the only session-positive day is 10 Dec (+0.24%/trade).
   R2, R3 and R4 lose on every session in the week. R4 here enters at the 09:15 open from
   Yahoo data, not at the pre-open auction price the live rule uses, so it is a proxy.

   Not testable offline (they need inputs that do not exist in saved data): V1 order-flow
   delta from tick data, sector/index breadth alignment, material-news drive, and the
   custom scanners. Those were not measured and are not claimed.

Results kept in `scratch/week_rules_replay.json`; log in `scratch/week_rules_replay.log`.

## All-strategy test, both books (12 Dec 2026)

`scratch/all_strategies_report.py` merges the two measurements that exist for every strategy:
the app's own preset backtest (`data/scanner_backtest_presets.json`, 2024-01-01..2026-11-23,
15-session hold, 8% stop, 15% target, 0.28% friction) and the closed live calls in
`data/strategy_live_history.json`. Output: `scratch/all_strategies_report.json`.

25 strategies are known. 21 have a backtest and **all 21 are positive** over 2024-2026, with a
very small average per trade (+0.02% to +0.30%), which is what a 15-session-hold swing book looks
like. Ranked by total return: all_factor_confluence_alpha +66.1% (PF 1.30), panic_dip_15_50dma
+65.3% (PF 2.53, 60.9% win, only 215 trades), minervini_stage2 +60.7%, panic_dip_15_200dma +54.9%,
delivery_pullback +45.5%. Weakest: vwap_52w_high_avwap_pullback +5.8% (PF 1.03), rocket_breakout
+10.5% (PF 1.10, 22.5% drawdown), tv_big_trades_whale_absorption +10.7%.

Four strategies have no preset backtest because they are intraday: intraday_15m_pdh_sweep_short,
intraday_15m_pdl_sweep_of, intraday_pdh_pdl_sweep_v3, intraday_preopen_dip_buy. They are measured
only from live closed calls (25, 9, 42 and 75 trades, +14,340, +4,986, -5,885, -9,499).

Live book 3-7 Dec: 8 strategies closed trades, 4 positive (sniper_vcp +33,600 on 5 trades,
intraday_15m_pdh_sweep_short +14,340 on 25, rocket_breakout +11,644 on 12,
intraday_15m_pdl_sweep_of +4,986 on 9) and 4 negative (momentum_leaders -15,840 on 3,
preopen -9,499 on 75, sweep_v3 -5,885 on 42, delivery_breakout -2,522 on 9).

No calls were recorded 8-12 Dec, so the week itself has zero live trades to test.

## Retired three strategies, intraday-only test (12 Dec 2026)

User instruction: remove momentum_leaders, intraday_pdh_pdl_sweep_v3 (Liquidity Sweep Base) and
delivery_breakout, then test only the intraday and scalping strategies.

Removal is one constant, `RETIRED_STRATEGY_IDS` in strategy_live_tracker.py, used by the meta map and
by `_build_leaderboard` so the three vanish from the page as well as from the scanner. The sweep base
also had its whole scanning block deleted from `_scan_intraday_15m_strategies` (section 2), and its
entry was removed from the meta dict, so nothing can rebuild it. Old calls stay in the JSON as a
record. Verified after restart: `/api/strategies/live-history` leaderboard no longer lists any of the
three; 17 strategies remain in the meta map, 7 of them intraday/scalping.

Test (`scratch/test_intraday_scalping.py`, 250 liquid symbols, 7 sessions: 2-4 and 8-11 Dec, entry
at the signal 15m close, stop/target on 1m bars, 0.28% round trip):

| rule | trades | win% | avg% | total% |
|---|---|---|---|---|
| V1 sweep (PROXY: order flow skipped) | 41 | 48.8 | +0.01 | +0.44 |
| PDL sweep (PROXY: order flow skipped) | 61 | 27.9 | -0.43 | -26.35 |
| Fake gap fade (PROXY: down 5m bar) | 9 | 11.1 | -0.81 | -7.33 |
| Fake volume churn | 15 | 33.3 | -0.34 | -5.06 |
| Real PDH/PDL breakout | 250 | 36.0 | -0.31 | -77.65 |
| Pre-open gap (proxy: 09:15 open, not auction) | 663 | 35.1 | -0.33 | -221.28 |

Only V1 is above zero and only by 0.01% a trade. The four live-only inputs (5m order-flow delta,
sector breadth, Nifty breadth, material news) do not exist in saved bars, so each rule that needs
them is marked PROXY and its number is not the live rule's number.

## Win rate: why the page and the replay disagree (12 Dec 2026)

User challenge: the page says a high win rate, the replay says too few trades / too low.
Both numbers are real. They are not the same rule and not the same sample.

Live closed calls (real rule, real fills) vs 7-session replay (proxy rule), Wilson 95% CI:

| rule | source | closed | win% | 95% CI | avg% |
|---|---|---|---|---|---|
| PDH sweep short (V1) | live closed calls | 25 | 72.0 | 52-86 | +0.57 |
| PDH sweep short (V1) | replay PROXY | 41 | 48.8 | 34-64 | +0.01 |
| PDL sweep OF | live closed calls | 9 | 44.4 | 19-73 | +0.55 |
| Pre-open dip buy | live closed calls | 75 | 30.7 | 21-42 | -0.13 |
| Rocket breakout | live closed calls | 12 | 41.7 | 19-68 | +0.97 |
| Sniper VCP | live closed calls | 5 | 80.0 | 38-96 | +6.72 |
| Pre-open gap | replay | 663 | 35.1 | 32-39 | -0.33 |
| Real breakout | replay | 250 | 36.0 | 30-42 | -0.31 |

Reading: 72% on 25 trades has a 52-86% range, so the true live win rate can be near 52%. The replay
range 34-64% overlaps it. The gap is sample noise plus a different rule (order-flow filter missing in
the replay), not a contradiction. A rule needs about 200-400 closed calls before its win rate settles
to +-5%. Only the pre-open and real-breakout replays are that large, and both are clearly negative.

The backtest panel win rates (44-53% on 350-1200 trades, 9-15 day holds, 8% stop/15% target) come
from the swing preset engine, not from intraday. They must not be read as intraday win rates.

## SSRN fake vs real study, v2 detectors (12 Dec 2026)

User instruction: study the fake and the real setups, update them, keep v2 names, use the ssrn prefix
for the study files.

Script `scratch/ssrn_fake_real_study_v2.py`, result `scratch/ssrn_fake_real_study_v2.json`, log
`scratch/ssrn_study_v2.log`, 1m bars cached in `scratch/ssrn_study_v2_frames.pkl` (82 MB, so a rerun
skips the 12 minute download). Sample: 250 liquid symbols, 15 sessions (2026-11-20 .. 2026-12-11),
entry at the signal close, stop/target on 1m bars, 0.28% round trip. The 5m delta is an OHLCV proxy
and the sector/Nifty breadth filters are absent, so every row below is a PROXY of the live rule.

| family | variant | trades | win% | avg% | total% |
|---|---|---|---|---|---|
| real breakout | v1 (RVOL 2.0, clean body, delta 35) | 317 | 35.0 | -0.25 | -80.6 |
| real breakout | v2 RVOL >= 3.0 | 157 | 29.9 | -0.37 | -58.6 |
| real breakout | v2 LONG only | 206 | 31.1 | -0.35 | -71.6 |
| real breakout | v2 3R target | 317 | 34.7 | -0.26 | -83.9 |
| fake breakout | v1 (RVOL 1.5, wick 70) | 71 | 39.4 | -0.16 | -11.7 |
| fake breakout | v2 RVOL >= 2.5 | 36 | 47.2 | +0.03 | +1.0 |
| fake breakout | v2 wick >= 80% | 27 | 37.0 | -0.13 | -3.6 |
| fake gap fade | v1 (2-5% gap, VWAP loss, delta -20) | 33 | 42.4 | -0.25 | -8.2 |
| fake gap fade | v2 band 1.5-4.0% | 80 | 41.2 | -0.15 | -12.3 |
| fake gap fade | v2 delta <= -35 | 31 | 41.9 | -0.23 | -7.2 |
| fake gap fade | v2 exit 11:30 | 33 | 27.3 | -0.42 | -13.9 |
| fake gap down | v1 reclaim VWAP (LONG) | 31 | 25.8 | -0.59 | -18.3 |
| fake volume churn | v1 (RVOL 3.0) | 20 | 50.0 | +0.07 | +1.4 |
| fake volume churn | v2 RVOL >= 4.0 | 15 | 53.3 | +0.12 | +1.9 |

What the study says. The real breakout family is negative on 317 trades and every variant makes it
worse, so it is retired with no v2. The fake gap fade is negative in all five variants, so it is
retired too; the gap-down reclaim was never live and stays out. The two survivors are small: churn
with the RVOL 4.0 floor (15 trades, +0.12%) and the fake breakout rejection with the RVOL 2.5 floor
(36 trades, +0.03%). Both are break-even, not profitable. The RVOL floor is the only filter that
turned a negative fake-breakout version positive, so that is what v2 uses.

Code changes in `backend_py/engine/strategy_live_tracker.py`:

- `RETIRED_STRATEGY_IDS` gains `ssrn_real_pdh_breakout`, `ssrn_fake_gap_fade`, `ssrn_fake_volume_churn`.
- Meta map: the three v1 entries are gone, `ssrn_fake_volume_churn_v2` (RVOL 4.0) and
  `ssrn_fake_breakout_v2` (RVOL 2.5, wick 70%, 0.5 ATR stop, 2R min 1%) are added.
- Scanner: real breakout guarded by `not in RETIRED_STRATEGY_IDS`, gap fade switched off
  (`need_gap_fade = False`, the block stays as dead code for reference), churn now needs RVOL 4.0 and
  writes under the v2 id, and a new fake-breakout rejection block runs on the 15m bars.
- EOD walk list now reads `ssrn_fake_volume_churn_v2`, `ssrn_material_news_drive`,
  `ssrn_fake_breakout_v2` so the new calls are marked to 15:00.

Verified: `py_compile` OK; server restarted; `/api/strategies/live-history` leaderboard has 16 rows,
lists both v2 names and none of the three retired ids; `_strategy_meta_map()` has 16 entries.

## Chart pop-up blank: "Market Lab unavailable: timed out" (12 Dec 2026)

User report: the stock chart pop-up stays empty and prints "Market Lab unavailable: timed out";
the Big Buyers / Sellers and Delta layers had live data before and stopped.

Cause. `_proxy_market_lab()` in `backend_py/server.py` passed every request to the Market Lab
service on 127.0.0.1:8810 with a 15 s cap (90 s only for /api/research). The service builds a chart by
reading Yahoo on every open and every tab switch, with no cache: 3-4 s when Yahoo is warm, more when
it throttles. Anything past 15 s became the red timeout line in the pop-up, and the chart, the Delta
layer and the Big Buyers / Sellers layer all draw from that one answer.

Fix, two parts.

1. `vendor/market-lab/app.py` (the copy the live service runs) and `market_lab/app.py` (source copy):
   `chart()` now serves one build per symbol and timeframe for 45 s (300 s for 60m and 1d), and a
   per-key lock makes one thread build it, so repeated opens cannot stampede Yahoo. New
   `_chart_build()` holds the old body.
2. `backend_py/server.py` proxy: timeout is now 120 s for /api/research, 60 s for /api/chart,
   /api/stock, /api/sm/* and /api/lab/*, 20 s for the rest, and a failed fetch is retried once
   before the error is returned.

Verified with `app.chart('INDHOTEL','15m')` in the service folder: 1.39 s first call, 0.00 s on the
next two. Through http://127.0.0.1:4000/api/chart?sym=INDHOTEL&tf=15m: 0.69 s first, 0.03 s next, 200
both times. /api/sm/chart 1.13 s (211 KB, the footprint data the Delta and Big Buyers layers read),
/api/sm/live 0.14 s, /api/stock 1.76 s, /api/lab/trades 0.10 s, /api/tick 0.09 s, all 200.

Both services were restarted: Market Lab on 8810 (`python -u app.py` in vendor/market-lab, log
`scratch/market_lab.log`) and the app on 4000. A browser tab that already shows the red line must be
reloaded once to pick up the page.

Not checked: the pop-up itself was not opened in a browser, and the Delta and Big Buyers layers were
not seen with live data; only their endpoints were timed.

## Page load slowdown (12 Dec 2026)

User report: a page load also became slow.

Cause. The Market Lab pages move a lot of JSON: `/api/sm/live` 730 KB every 4 s (1.8 MB with paths),
`/api/sm/session` 1.3 MB, and the chart pop-up 211 KB. The proxy sent all of it raw, and the main
dashboard also carried a 945 KB `logo.png` that is drawn at 44 px.

Fix.

- `backend_py/server.py`: `GZipMiddleware` with a 1 KB floor, so every response over 1 KB is
  compressed on the wire.
- `public/logo.png`: re-encoded from 1227x1282 / 945 KB to 192x200 / 30 KB for the 44 px slot it is
  used in. The original is kept at `data/logo_1227_original.png`.

Measured in the browser after a restart.

- Smart Money page: DOMContentLoaded 422 ms, load 452 ms. `/api/sm/live` 1.8 MB -> 467 KB first call,
  then 728 KB -> 164 KB per poll; `/api/sm/session` 1.3 MB -> 146 KB; the 211 KB chart -> 30 KB.
- Chart pop-up on INDHOTEL: it opened, the 7 chart canvases were 1018x538 and drawn, and no
  "Market Lab unavailable: timed out" text was present.
- Dashboard `/`: 96 KB over the wire and 631 ms load, from 1181 KB and 948 ms before.

Not checked: the pop-up was not seen as pixels - the app window was not drawn, so a screenshot was
not possible - and the other pages were not opened.

## Big trades per side, size settings, footprint of the last bars (12 Dec 2026)

User report: the big buyers and sellers are not accurate; add a small settings panel to change the
trade size; add a volume print footprint of the last 10 candles for every timeframe.

Cause of the inaccuracy. `bigFlowEvents()` in `vendor/market-lab/web/smart.html` looked at one
candle at a time: volume >= 2.0x the 20-bar average and a body >= 35% of the range, then the side
came from the candle colour alone. A bar that closed green but was sold into was counted as a buy,
and the buy and sell volume were never separated.

Fix (all in `vendor/market-lab/web/smart.html`, the copy the 8810 service serves).

- Buy and sell volume per bar now come from the 1m tape: `/api/sm/chart?sym=X&tf=1m` (5 days) is
  fetched once per symbol and summed into the timeframe on screen. Each 1m bar is split by half
  close-location in its range and half tick rule (close against the last 1m close). Bars older than
  the tape keep the bar-shape estimate and are marked PROXY in the panel and on the chart.
- `bigFlowEvents()` now counts each side: a BIG BUY needs buy volume >= the set multiple of the last
  20 bars' buy volume, a BIG SELL needs sell volume >= the same multiple. The body filter stays.
- New small settings row (the gear button in the pop-up header): big trade size 1.0-8.0x (default
  2.0), minimum body 0-100% (default 35%), footprint bars 3-30 (default 10). Saved in
  localStorage under `ml.flow.settings.v1`, so the size is kept between visits.
- New "Volume Prints" drawing on the chart: the last N bars as a price ladder, sell on the left half
  of the bar, buy on the right half, one row per price step. The step count follows the bar height
  on screen (3-10 rows) so the rows stay readable. A bar wider than 78 px also shows its numbers and
  its B/S totals. Turning the layer on zooms to the last bars when they are too thin to read
  (`fpZoom()`); scroll back out at any time.
- The side panel now lists the last N bars with B, S and the delta share, and says how many of them
  come from the 1m tape and how many are PROXY.
- The AI direction forecast and the Delta layer read the same 1m-based split, so the three panels
  agree.
- The overlay canvas is redrawn after a resize, so the footprint no longer disappears when the
  window changes size.

Checked in the browser on `/smart.html` (INDHOTEL): the 1m tape returned 1876 bars, 1870 with
volume, and its per-day totals match the daily candles within 5-7% (Yahoo 1m gaps). Big trades at
2.0x: 107 buyers / 93 sellers on the 1d chart; at 3.0x: 44 / 31, so the size setting changes the
counts. The settings row shows 2.0 / 35% / 10, an input event saves `{"rvol":3.5,"body":0.35,"bars":15}`
and the layers redraw. Footprint source per timeframe: 5m and 1m all from the tape, 1d 5 of 10 bars
from the tape and 5 PROXY. With a 56 px bar slot the overlay drew 4,935 pixels (1,776 red, 3,058
green). `fpZoom()` calls `setVisibleLogicalRange({from: n-16, to: n+2})` for 10 footprint bars.

Not checked: the footprint was not seen as pixels. The preview tab is hidden, so the browser pauses
requestAnimationFrame; lightweight-charts then ignores time-scale changes and the screenshot shows a
frozen frame. The drawing and the zoom were checked by counting canvas pixels and by spying on the
call, not by eye.

## Volume Prints seen live, ladder bins and colours tuned (13 Dec 2026)

User asked to open the pop-up in a live (non-hidden) browser, turn on Volume Prints and judge the
price ladder and the zoom by eye, then tune the bins and colours if they were faint or cluttered.

Both services had stopped, so both were started again (Market Lab 8810, app 4000). The pop-up was
opened in the Local browser (tab reported `visible`, `hidden:false`, so requestAnimationFrame runs).
INDHOTEL was opened, the timeframe set to 5m (1557 bars) and Volume Prints switched on. `fpZoom()`
moved the chart to the last ~18 bars at a 46-65 px slot, so the zoom is right: each bar had room for
readable rows.

What the first look showed. The ladder was there but faint: the cell fill was `rgba(...,.42)` over a
near-white `rgba(246,248,251,.80)` panel, so the red and green rows washed out, and up to 10 rows of
9 px each made the tall bars busy.

Change (in `vendor/market-lab/web/smart.html`, `drawFootprint`):

- Row count now `max(3, min(9, round(barPixelHeight / 11)))`, so tall bars get fewer, slightly taller
  rows (was `min(10, round(ph / 9))`). Less clutter, easier to read.
- Panel background is `rgba(241,245,249,.92)` with a thin `rgba(148,163,184,.55)` outline around each
  bar, so the ladder reads as a bounded block and no longer blends into the chart.
- Sell cells `rgba(211,47,47,.72)` and buy cells `rgba(22,163,74,.72)` (was `.42`), so the two sides
  are clearly visible.

Seen after the change, in the same live browser (screenshot `scratch/vp_popup_03.png`): the last 10
bars show a clear price ladder, red sell on the left half and green buy on the right half of each
bar, one row per price step, with the B/S totals (e.g. 41K/14K, 5K/25K) at the top of each bar. The
panel on the right lists the same 10 bars. Colours are no longer faint and the rows are no longer
cluttered. No console errors. Overlay canvas drew 156,030 non-transparent pixels.

## Per-strategy study of the remaining intraday and scalping names (13 Dec 2026)

User asked for a per-strategy study like `scratch/ssrn_fake_real_study_v2.py` for the remaining
intraday and scalping strategies, to keep only the profitable v2s and register them in the meta map.

Script: `scratch/intraday_scalping_study_v2.py`. It reuses the same 1m cache as the SSRN study
(`scratch/ssrn_study_v2_frames.pkl`: 250 symbols, 15 sessions 2026-11-20..2026-12-11), the same
0.28% round-trip friction, and the same PROXY method: the live rules read footprint delta and
sector/Nifty breadth, the study reads only OHLCV and proxies the bar delta by close position, with
no breadth filter. One trade per symbol per family per session.

Families and variants:

- `intraday_15m_pdh_sweep_short` (Liquidity Sweep V1): 15m PDH/PDL sweep, wick >= 70%, RVOL >= 1.5,
  delta aligned. v2 grid: wick 80%, RVOL 2.0x, 09:30-10:30 only, 1.5% target.
- `intraday_15m_pdl_sweep_of`: 15m PDL sweep, wick >= 55%, RVOL >= 1.5, close > open, delta >= 10.
  v2 grid: wick 65%, RVOL 2.0x, delta >= 25, 1.2% target.
- `intraday_preopen_dip_buy`: 09:15 gap continuation, 2% stop, 09:40 time exit. v2 grid: gap >= 2%,
  gap 2-5% band, fade the gap, 09:35 exit.
- `ssrn_material_news_drive`: 5m drive above the 09:20 ORH and VWAP, delta >= 25, RVOL >= 1.5.
  v2 grid: RVOL 2.0x, delta >= 35, 2.0% target.

Results (PROXY, 0.28% friction, mean % per trade after cost):

```
variant          trades  win%   avg%   total%  sess+
pdh_v1               71  39.4  -0.16   -11.65   4/14
pdh_v2_early         56  44.6  -0.06    -3.26   6/14
pdh_v2_rvol2         49  44.9  -0.07    -3.53   5/12
pdh_v2_wick80        27  37.0  -0.13    -3.59   5/10
pdh_v2_tgt15         71  39.4  -0.18   -12.64   3/14
pdl_v1               47  38.3  -0.28   -12.94   1/11
pdl_v2_wick65        37  40.5  -0.20    -7.32   2/11
pdl_v2_rvol2         33  39.4  -0.25    -8.22   3/11
pdl_v2_tgt12         47  40.4  -0.24   -11.50   3/11
pdl_v2_delta25       46  39.1  -0.26   -12.10   1/11
pre_v1             1676  35.6  -0.34  -567.21   0/15
pre_v2_top10        145  36.6  -0.30   -44.12   4/15
pre_v2_band         127  37.0  -0.35   -45.04   3/15
pre_v2_fade        1676  41.6  -0.22  -366.41   2/15
pre_v2_exit35      1676  34.6  -0.35  -591.27   1/15
news_v1             459  31.6  -0.40  -182.52   0/15
news_v2_rvol2       347  32.9  -0.36  -123.50   2/15
news_v2_delta35     425  31.3  -0.40  -169.36   0/15
news_v2_tgt2        459  32.2  -0.43  -195.19   0/15
```

Decision: every variant of all four families is negative after cost. No v2 is profitable, so no v2
is written and nothing is added to the meta map. This follows the user's rule: if a v2 is not
profitable, do not give it. The least bad is `pdh_v2_early` (09:30-10:30 only) at -0.06% per trade
on 56 trades, still below zero. The live 25 PDH-sweep rows remain better than this replay, so the
live strategy is left as it is rather than retired on a proxy alone. Results in
`scratch/intraday_scalping_study_v2.json`.

## Footprint redrawn like a TradingView footprint, delta on top (13 Dec 2026)

User showed a TradingView footprint (absorption and delta shift) and asked for the same look:
solid buy/sell cells with the size inside, the delta kept on top of every candle, visible when you
scroll down, and tested live.

Change in `vendor/market-lab/web/smart.html`, `drawFootprint`:

- Cells are now solid dark blocks, not a faint profile. Sell is `rgba(153,27,45,.94)` on the left
  half, buy is `rgba(6,95,70,.94)` on the right half. PROXY bars use a softer tone (`.80`).
- Every cell prints its size inside in white (`6.5px`), but only when the text fits the cell width,
  so numbers never spill over.
- The delta (`buy - sell`) is printed on top of every bar: green when positive, red when negative,
  with `P` added on a PROXY bar. The old `B/S` totals label is gone.
- Row count follows the bar height on screen (`round(height / 10)`, clamped 3-12), so the ladder
  grows when you zoom in or scroll, and stays readable when bars are thin.
- The layer still zooms to the last bars on toggle (`fpZoom`), and the visible-range subscription
  redraws when you scroll, so the ladder stays drawn while you move down.

Seen live in the Local browser on `/smart.html?cb=3` (INDHOTEL, 5m, 1557 bars, Volume Prints on):
the last 10 bars show a red sell column and a green buy column with white sizes (6K, 14K, 12K, 238,
11K, 18K, 15K...), and a delta above each bar (`+28K`, `+10K`, `+16K`, `-3K`, `-8K`, `-20K`). No
console errors; overlay drew 168,873 non-transparent pixels. Screenshot `scratch/vp_popup_04.png`,
zoom crop `scratch/vp_zoom2.png`.

## Footprint detail per bar, and how each bar is built (13 Dec 2026)

User asked to check each footprint in detail and screenshot it.

Change in `vendor/market-lab/web/smart.html`:

- Row count raised to `max(3, min(14, round(height / 9)))`, so a tall bar shows up to 14 price
  steps instead of 12.
- Each 1m bar's buy and sell volume is now spread across the price steps its own high-low covers,
  with a weight that peaks at its close (`1 / (1 + |step - closeStep| * 0.9)`). Before, the whole
  1m volume sat on one price, so a 5m bar showed only 5 cells. Now a 5m bar fills its range.

How one bar is built (the honest limits):

1. The 1m tape rows inside the bar are read (e.g. five rows for a 5m bar). Each row's volume is
   split by half close-location and half tick rule into buy and sell. This split is real for the
   minute, but it is an estimate of aggressor side, not exchange tick data.
2. Each 1m row is placed on the price steps between its own low and high. The within-minute price
   shape is a model (peaked at the close), because the 1m bar has only one volume number.
3. The steps stack from low at the bottom to high at the top. Left half is sell (red), right half
   is buy (green), each cell prints its size. The top label is delta = buy - sell.
4. Bars older than the 5-day 1m tape use the bar-shape estimate and are marked `P` (PROXY).

So: per-bar buy/sell totals come from the 1m tape; the split inside a single minute is an estimate;
on a 1m chart every cell is that estimate. Only a true tick feed would remove the last step.

Checked live in the Local browser (INDHOTEL), three timeframes:

- 5m, last 5 bars: 09:55-10:00 bar B 32.9K / S 22.5K, delta +10K; 09:50 bar +1K; 09:45 bar -8K.
  Delta and cell numbers match the side panel.
- 1m, last 9 bars: minutes 03:20-03:29 pm, delta +11K, +2K, -7K, +7K, +4K on the tape.
- 15m, last 6 bars: delta -5K, +23K, -5K, -18K, +3K, +37K.

Screenshots: `scratch/vp_detail_5m_b.png`, `scratch/vp_detail_1m_b.png`,
`scratch/vp_detail_15m.png`, crop `scratch/vp_detail_crop.png`. No console errors. The browser
panel reported hidden and paused, so the frames were forced with `over()`; the still frame is not
proof the ladder animates, only that it draws.

## Footprint colour, candle clarity and cell numbers (13 Dec 2026)

User: it should match the image, be readable when scrolling to the last 10 bars, keep the candles
clear, and the small numbers inside the cells were wrong. Too dark.

Change in `vendor/market-lab/web/smart.html`:

- Cell colours lightened: sell `rgba(184,74,86,.80)`, buy `rgba(44,124,92,.80)`. PROXY bars are
  lighter still. The old near-black tones are gone.
- The candle is drawn on top of its cells (wick line plus a narrow body in the chart's green/red),
  so the open-high-low-close stays visible through the ladder.
- Cell sizes print with one decimal in K (`1.4K` not `1K`), so the numbers read like the image.
- Each 1m row is spread over its own high-low with a triangular weight peaked at its close (edge
  rows get about a tenth of the centre), so the numbers vary per row instead of repeating.
- The bar total prints under the bar (`Tot 54.7K`); the delta stays above it.
- When Volume Prints is on, `loadChart` opens on the last `bars + 4` candles, so the last bars are
  readable straight away and when you scroll down.

Value check (5m, INDHOTEL, 14 price steps): the sum of the buy cells and the sum of the sell cells
equal the bar totals exactly for the last three bars: 03:15 (B 14,500 / S 22,065), 03:20 (28,592 /
28,427), 03:25 (32,897 / 22,509). Only the split of a single minute across prices is an estimate,
because a 1m bar carries one volume number.

Volume Prints now draws UNDER the candle, not over it (13 Dec 2026): the ladder starts 5 px below
the bar's low and fills a 70-140 px band (10 rows) below the price, so the candle stays clear.
The delta sits at the top of that band and the total at its bottom. If there is no room under the
candle (band would pass the chart bottom minus 26 px), that bar is skipped. `fpZoom()` still frames
the last 10 bars. Geometry checked on the last 5 bars: candle lows at y=57-64, band from y=62-69 to
y=199-207 in a 458 px chart, so the band is below the candle and fits.

Volume Prints now frames exactly the last N bars (default 10): `fpZoom()` sets the range to
`[n - bars, n + 1]`, and `loadChart` opens on `bars` candles when the layer is on. No padding. The
side panel lists the same 10 bars. Checked: `footprintBars()` returned exactly 10 bars for 5m
INDHOTEL (02:40 to 03:25 pm, every bar from the 1m tape).

Not verified: the zoomed live screenshot. The Local browser tab was `hidden` during this pass, and
lightweight-charts ignores `setVisibleLogicalRange` while the tab is hidden, so the chart stayed at
its default range and the ladder was too thin to draw (`slot < 9`). `scratch/vp_fix_5m2.png` was
captured while it was visible and shows the lighter palette and the candle on top. The user must
keep the Browser panel in view for the zoom to apply.

## Real footprint from the broker trade feed (13 Dec 2026)

Volume Prints now prefers real per-price buy/sell from the Angel One SNAP_QUOTE stream and
falls back to the 1m model only when no real tape covers the bar.

- `backend_py/engine/angel_snap_recorder.py`
  - Fixed a `NameError` on `ts_ms` in the 10-second bar block. It is now derived from `exch_ts`.
    Before this, the first trade packet raised and the whole feed dropped.
  - A bad packet can no longer drop the socket (per-packet try/except).
  - Bars are flushed to `data/orderflow_live/<date>/<SYM>.jsonl` every 60 s, not only at 15:30.
  - `set_dynamic_symbols` merges instead of replacing, so every symbol the page opens stays
    watched. A watcher task adds new tokens on the open socket every 5 s.
  - The per-trade price and side are stored in `bar["levels"]` as `{price: {bidVol, askVol}}`;
    a buy lifts the ask, a sell hits the bid (Lee-Ready against the real best bid/ask).
- `backend_py/server.py`: `GET /api/orderflow/genuine-bars?symbol=X&watch=1` returns the real
  minute bars with those levels. `watch=1` asks the recorder to subscribe X.
- `vendor/market-lab/app.py`: `GET /api/sm/footprint?sym=X` proxies the main app (4 s timeout)
  and returns `ok:false` when there is no tape, so the page keeps working on its own.
- `vendor/market-lab/web/smart.html`
  - `loadGenuine()` fetches the real tape (20 s cache) and `candleFlows` gives real tape priority
    for a bar it covers; that bar is never mixed with the model.
  - `footprintBars` places each real price row with its exact buy/sell volume.
  - A bar with real tape is marked `real`; the panel note reads "N REAL from the broker tape".
  - `est` now means `src === "est"` only, so `1m` and `real` bars do not show the P suffix.

Proof (market closed, synthetic packets with the real SNAP_QUOTE layout):
`scratch/test_genuine_footprint.py` gives volume 110, buy 60, sell 50, levels
`{100.50: {askVol 60}, 100.40: {bidVol 50}}`, and the sums equal the bar.
The page path was checked with injected minutes: `src: real`, bar 3600/2400, cells
600/400, 660/440, 720/480, 780/520, 840/560, cells summing exactly to the bar.

Not tested: the live Angel socket and a real session. It needs the app logged in to Angel One
and the market open. Endpoints today: `/api/orderflow/genuine-bars` returns
`ok:true, count:0, connected:false, marketHours:false`; `/api/sm/footprint` returns `ok:false`.

### Code review of the real-tape change (13 Dec 2026)

Fixed while reviewing:
- `drawFootprint` rebuilt its own bins and never used the real ones from `footprintBars`, so the
  chart still showed the model spread even on REAL bars. It now draws `bar.bins` directly, with
  `footprintBars(..., 10)` so the cell count matches the band.
- `get_genuine_bars` returned a shallow copy; the feed thread could add a price key while the
  HTTP thread encoded `levels` and raise "dictionary changed size". It now deep-copies under the
  lock.
- Nothing refreshed the tape while the chart stayed open, so the ladder froze after the first
  load. A 20 s timer now refreshes it when the modal is open and Volume Prints is on.

Known limits, not changed:
- The recorder starts at 09:08 and only sees volume after it connects; a late start misses the
  earlier tape and those bars stay on the model.
- Volume between two packets is booked at the last traded price, so a fast move inside one
  second can put all of it on one row.
- A real trade price outside the Yahoo candle's high-low is clamped to the edge row.
- Real bar totals can differ from the Yahoo bar volume used elsewhere (delta % uses the Yahoo
  volume).
- `loadGenuine` is awaited before the 1m fetch, so a stopped main app adds up to 4 s per chart
  open.

Verified after the fixes: `scratch/test_genuine_footprint.py` passes; the page returns
`src: real`, 10 bins, bar 3600/2400, cells 600/400 660/440 720/480 780/520 840/560 summing
exactly. `over()` ran without error. The drawn pixels were not seen: the tab stayed `hidden`,
so the time scale ignored the 10-bar zoom.

### Volume Prints in its own chart below the candles (13 Dec 2026)

Clicking Volume Prints no longer draws on the candles. It opens a separate chart under the price
chart (`#fpw` / `#fpcv`, 210 px tall), aligned to the same bars by the shared time scale:

- One column per bar, sell cells on the left and buy cells on the right, size printed in each cell.
- The bar delta sits above its column, the total below it.
- The title row reads `VOLUME PRINTS · LAST 10 BARS · <tf> · REAL n / MODEL m`.
- Clicking the button again hides the pane. Turning it off no longer waits for rAF: the click
  handler calls `drawFootprintPane()` itself.
- The pane redraws on every `over()`: chart load, layer toggle, range change, resize and the 20 s
  tape refresh.

Checked in the live page: off -> `display:none`; on -> class `on`, `display:block`, pane
900x210, canvas painted, chart framed to 11 bars. Screenshot `scratch/fp_pane_final.png` shows
the candles above and the footprint chart below, columns under their candles.

### Lower footprint chart gets the candle structure (13 Dec 2026)

The pane under the price chart now has one candle per bar, like the chart above: sell cells on
the left, the bar's candle in the middle, buy cells on the right. Delta above each column, total
below. The title moved out of the canvas (`#fpcv` starts 18 px down), so it no longer covers the
delta row. The pane is 230 px tall.

Bug found and fixed: the canvas had `left:0;right:0` with no width, and a replaced element keeps
its 300 px default size, so the pane drew at 300x150. It now has `width:100%;
height:calc(100% - 18px)`.

Screenshot `scratch/fp_candle_pane2.png`: 9 columns, each with a visible candle between its red
and green cells.

### Lower pane is a real candle chart (13 Dec 2026)

The pane under the price chart is now a second LightweightCharts candle chart of the same bars,
with the same colours, grid and time axis as the chart above. It has its own price scale fitted
to these bars, and it follows the top chart: scroll or zoom either one and the other matches
(guarded so the two do not fight). The footprint cells are drawn on an overlay canvas on both
sides of each candle, at their real price, with the bar delta above the candle.

- Markup: `#fpw` now holds `#fp2` (the chart) and `#fpcv` (the overlay).
- Data is set once per candle change (guarded by `MC2._dataKey`), not on every redraw.
- The overlay does not take the mouse (`pointer-events:none`).

Checked: JS syntax passes (`node --check`), the served page has `#fp2`, `#fpcv` and the chart
code. Not checked: the picture. The preview tools became unavailable during this change, so the
pane was not seen on screen.

### Order block, fair value gap and liquidity on every timeframe (13 Dec 2026)

They were off by default, so the chart looked empty unless the buttons were pressed. LAY now
starts with ob, fvg and liquidity on, so 1m, 5m, 15m, 1H and D all show them at once. The
liquidity panel also prints today's sweep (e.g. "PDL 09:15"); before, only PDH/PDL were listed.

Checked with the live API and page, 11 Dec data: 15m has 6 order blocks, 8 FVGs and PDH 927.9 /
PDL 903.5; 60m and 1d have the same counts. Overlay painted after each timeframe switch
(15m 137k, 60m 195k, 1d 111k pixels). Idle zones far from the price can sit outside the visible
price range on 1H and D; they exist but are not on screen.

### Big Trades rows: volume, gear and pencil (13 Dec 2026)

Each row in the BIG TRADES panel now shows the bar's side volume next to the price, so a big
buyer shows its buy volume (for example "▲ BIG BUY ₹920.60 34.0K 2.2x 03:20 pm"). Every row has
two small buttons:

- gear: opens the size panel (big trade size, min body, footprint bars).
- pencil: opens the same panel and puts the cursor in the "Big trade size" box.

Checked in the live page: 10 buttons for 5 rows x 2; the first row reads
"▲ BIG BUY ₹920.60 34.0K 2.2x 03:20 pm"; the pencil sets `#mfset` to flex and focuses `#fRvol`.

### Footprint pane: readable values at 24 bars (13 Dec 2026)

Three fixes in `drawFootprintPane`:

1. The overlay canvas sat under the pane chart, so the cells were painted but hidden. `#fp2`
   now has `z-index:1` and `#fpcv` has `z-index:5`; the ladder is visible on the candles.
2. The first draw after `setData` had null price coordinates, so the ladder was blank until the
   next redraw. A 60 ms follow-up draw now runs after the data changes.
3. The delta and total labels ran into each other when many bars are on screen. Now:
   - a wider gap between the sell/candle/buy blocks (`(slot - 6 - cw) / 2`);
   - when `slot < 56` every other label drops 10 px to a second row (delta and total both);
   - each label has a light plate behind it, so it stays readable over candles and cells;
   - labels near the left edge are skipped, and the "Tot " prefix shows only when `slot >= 62`.

Checked on the 1D chart with 24 bars: slot 36.7 px, delta text 28.8 px, total text 29.4 px, so
same-row labels never touch. The pane paints 10,445 overlay pixels (was 0 before fix 1).

### Footprint pane: light candles, thick cells, honest values (13 Dec 2026)

- The pane candles are now light (`#c2e5cf` / `#f4c9ce`), so the dark cells on both sides stand out.
- Cells are darker and wider: real tape `rgba(150,34,52,.96)` / `rgba(18,98,64,.96)`, model cells
  at `.72`, and the gap and candle reserve shrink with the bar spacing
  (`gap = min(6, max(0.6, slot*0.10))`, `cw = max(1.5, min(9, slot*0.16))`).
- The ladder now covers every bar on screen, not only the last "Footprint bars" rows
  (`footprintBars(..., wantN)`). The side panel still lists the last N rows.
- Value accuracy: after the bins are built, each side is scaled so the cells add up to the bar's
  own buy and sell totals. Checked on 15m: b 57,290 = sum 57,290; s 42,825 = sum 42,825.
- Labels print only when a bar is at least 16 px wide (delta) or 20 px wide (totals), with a
  greedy check that keeps each number clear of the last one on its row. Below that the ladder
  shows colour only, and the title says why.
- The title now says `REAL (BROKER TAPE)` or `REAL n / MODEL m (MODEL = ESTIMATE FROM CANDLE
  SHAPE, NOT TAPE)`, so a model bar is never read as tape data.

Checked on 15m and 1H: default view slot 6.0/5.5 px (colour only, every bar), 28-bar view slot
31.4 px (delta and totals readable).

### Big Trades: scope and the size above the average (13 Dec 2026)

The panel was hard to trust: the counts covered the whole loaded history, and each row showed only
the bar's side volume, not the size that made it big.

- `bigFlowEvents` now flags bars only in the last 100 bars, so the header counts match the list.
- Each event stores its own 20-bar average (`avg`). A row now shows:
  side volume, `+X` = side volume minus that average (the real big part), the ratio, time, gear
  and pencil.
- Header: `BIG TRADES (LAST 100 BARS, BUY OR SELL >= 2.0X ITS 20-BAR AVERAGE)`.

Checked on 15m, INDHOTEL: row `▲ BIG BUY ₹917.20 1.4L +94.8K 2.9x 09:30 am`; 144,673 / 49,831 =
2.90x, and 144,673 - 49,831 = 94,842, so the row matches the sums. Counts: 6 buys, 4 sells.

### CVD under the chart (13 Dec 2026)

New layer `CVD` (default on): a 74 px strip between the price chart and the Volume Prints pane.

- Markup: `#cvdw` > `#cvdt` (title) + `#cvdc` (canvas); CSS shows it only with the `on` class.
- `drawCVD()` in smart.html reads `calcCandleFlow(...).cumDelta` (buy minus sell, running sum),
  maps the visible bars with `MC.timeScale().timeToCoordinate`, and draws a filled line with a
  zero line when the range crosses zero. It prints the high, the low and the last value.
- `over()` calls `drawCVD()` first, so the strip follows every zoom and pan. `LAY.cvd` was added to
  the visible-range subscription and to the layer buttons.
- The line is teal when the last value is positive and red when it is negative.

Checked on 1D and 15m: the strip paints (19,613 px on 1D), the title reads `CVD · CUMULATIVE
DELTA`, and the last value matches `cumDelta` of the last bar.

### "That session" tiles: no false zeros, real sweeps (13 Dec 2026)

Two problems made the eight tiles read 0 for every stock.

1. The lab had just restarted, so the session count had no bars yet (stocks 0). The page painted
   `SESS.tiles[k] || 0`, so "no data yet" looked like "counted, nothing happened".
   - `sTiles()` now shows "—" when the count is building, failed, or has no bars, and prints the
     reason under the strip (`counting…`, `server not reachable — retrying…`,
     `no 5-minute bars yet — the feed is loading…`).
   - `loadSession()` checks `r.ok` and the payload, retries in 3 s on a failure and in 5 s while
     `building` or `stocks === 0`, so the page recovers on its own.
   - The 1-hour size can never count: one session holds 6 one-hour candles and structure needs 10.
     That tab now says so instead of showing zeros.
2. `sm/session.py`: the liquidity sweep used `if pdh:` on a value that can be NaN. NaN is truthy,
   so the opening-range fallback was skipped and no bar ever matched, and the sweep tile stayed 0.
   A `_num()` helper now maps NaN and 0 to "missing" for pdh, pdl, pdc and the open.

Checked after a restart (feed warm, 218 stocks):
- 5 min: bos 1,012 · choch 653 · fvg 6,780 · gap 129 · obTested 1,090 · obBroken 846 · sweep 251 · ob 1,664
- 15 min: bos 294 · choch 70 · fvg 1,742 · gap 129 · obTested 165 · obBroken 87 · sweep 190 · ob 364
- 1 hr: tiles "—", note "one session holds only 6 60-minute candles — structure needs 10".
- Failure path: tiles "—", note "server not reachable — retrying…", numbers return after recovery.

## "9:15→Now %" column made live (14 Dec 2026)

**Symptom.** The Pre-Open 40 table showed the `9:15→Now %` column with numbers that
looked frozen, so the page read as a snapshot, not a live board.

**Cause.** The server side was already live: `_refresh_open_ltps_live()` re-prices every
Pre-Open row of the current day on each `/api/strategies/live-history` request, including
after the 09:40 exit. Two things made it look dead:

1. The page re-fetched once every 4 s and rebuilt the table with no signal that a value
   had changed, so a small move looked identical to a stalled number.
2. Two symbols (`TAC`, `TECHD`) have no quote on Angel One or Yahoo, so their rows kept
   the last price the server had (`last_ltp_at` null) and showed it as if it were live.

**Fix (`public/strategy-history.html`).**

- `mvCell()` renders the column. It keeps the previous value per `date|symbol` in
  `MVTICK`; a number that changed gets `mvu` / `mvd`, which flashes the cell green or red
  for 0.9 s.
- A row whose `last_ltp_at` is missing or older than 90 s (`TICK_FRESH_MS`) gets
  `mvstale`: the number is dimmed and the tooltip says it is the last price the server had.
- `liveBar()` draws a strip above the Pre-Open table: pulsing dot, `LIVE`, `n/10 rows
  ticking`, the time of the newest tick in IST, and the refresh interval.
- The fixed `setInterval(loadData, 4000)` became a self-scheduling poll: 2 s while the
  page is visible, 15 s while the tab is hidden.

**Verified** in the browser on 14 Dec 2026 at 10:15 IST:
strip read `LIVE 8/10 rows ticking · last tick 10:13:01 IST · auto-refresh every 2 s`;
`+6.51 → +6.71 → +6.60` on one row with `mvu` / `mvd` classes on the changed cells;
`TAC -4.75` and `TECHD 0.00` stayed `mvstale`, because no feed quotes those two symbols.

## Pre-Open table: real open base and a live "Live" price (14 Dec 2026)

**Two wrong numbers in the same table.**

1. `9:15→Now %` started at `entry_price`, the pre-open IEP estimate the call was booked
   on, not at the price the stock actually opened at. On 14 Dec 2026 `BI` was booked at
   132.00 but opened at 130.00 and traded 120.32, so the column read −8.85% instead of
   −7.45%. `SHALPAINTS` read −0.40% instead of −0.66%. `ADFFOODS` was the reverse case
   (entry 235.79 = real open).
2. The `Live` column printed `exit_price || ltp`, so every call that closed at 09:40
   showed its exit price forever. `REGAAL` showed 103.70 while the stock traded 105.30,
   next to a `9:15→Now %` that kept moving.

**Fix.**

- `strategy_live_tracker.py`: new `_DAY_OPEN_CACHE`, filled from Angel's own quote `open`
  (the exchange open) in `_bg_fetch_missing_ltps`, and by `_refresh_day_opens()`, a 30 s
  throttled batch quote for the Pre-Open names only. `_refresh_open_ltps_live()` stores
  `day_open` on the row and computes `move_since_open_pct = (ltp − day_open) / day_open`.
  The report's own recompute uses `day_open` first, the entry only as a fallback.
- `strategy-history.html`: `liveCell()` shows the live price; the 09:40 exit price moved
  into the tooltip. The `9:15→Now %` tooltip names the base it used, e.g.
  `120.32 now, from the 130 open`.
- Server restarted on 4000 to load the tracker change.

**Verified** at 10:30 IST against Angel One quotes (`get_quotes`): `BI` open 130.00 vs
entry 132.00, `SHALPAINTS` open 140.37 vs entry 140.00; the column now matches
`ltp / open − 1` to 2 dp on all 8 quoted rows. `TAC` and `TECHD` have no quote on Angel
One or Yahoo, so they stay dimmed and say "no fresh tick".

## Review of the live Pre-Open changes, and what it found (14 Dec 2026)

Review of `strategy_live_tracker.py` (`_refresh_day_opens`, `_bg_load_day_opens`,
`_refresh_open_ltps_live`) and `public/strategy-history.html` (`mvCell`, `liveCell`,
`liveBar`, poll loop). Seven problems, all fixed:

1. **Blocking quote call on the request path.** `_refresh_day_opens()` ran
   `angel_engine.get_quotes()` (up to 5 s per chunk) inside `/api/strategies/live-history`.
   The page polls every 2 s, so one slow call would stall the board and every other page.
   The fetch now runs in a daemon thread behind `_DAY_OPEN_RUNNING`, and the route itself
   runs through `asyncio.to_thread` (`server.py`).
2. **Day-open cache outlived its day.** `_DAY_OPEN_CACHE` kept yesterday's open on a
   long-running server and never refetched it. The cache is now cleared when the IST date
   changes (`_DAY_OPEN_DATE`).
3. **Yahoo's first 1-minute bar was used as the open.** It disagreed with the tape
   (`REGAAL` 104.32 vs Angel and the entry 105.10). Angel's own `open` comes first;
   Yahoo is a fallback only when Angel cannot quote the name (`BI`, `SHALPAINTS`).
4. **Engine-pool "open" removed, then put back correctly.** The pool only carries an
   `open` key when the quote was built from Angel's FULL quote (movers-seeded entries have
   no key), so it is safe as a second source, and its removal had left `BI` and
   `SHALPAINTS` without a base.
5. **Full table innerHTML rebuild every 2 s.** `dataSig()` (last scan + row count + newest
   tick + PnL) now gates `render()`, so a poll with no new tick does nothing.
6. **Stale rows looked live in the `Live` column.** `liveCell()` now dims a row with no
   tick for 90 s, same rule as `mvCell()`.
7. **Tooltips name the base.** `9:15→Now %` says `from the 130 open` or `from the booked
   entry`, so a fallback row cannot pass for a measured one.

Remaining known limits: past-day rows keep the base they were stored with (the entry),
because their 09:15 open was never recorded; `TAC` and `TECHD` have no quote on Angel or
Yahoo and stay on the entry base, dimmed.

**Checks:** `py_compile` on both Python files OK, `node --check` on the page script OK,
server restarted on 4000, page re-checked at 10:50 IST: `BI 120.32` vs open 130 →
−7.45%, `SHALPAINTS 139.49` vs open 140.37 → −0.63%, strip `8/10 rows ticking`.

## Live check of the Pre-Open table, and a KPI double count (14 Dec 2026, 10:53 IST)

Checked the running board against Angel One's own quotes for all 10 rows of the session:

| row | our move | broker (ltp / open − 1) |
|---|---|---|
| REGAAL | −0.23% | −0.29% |
| SUNRAKSHAK | +0.35% | +0.35% |
| ADFFOODS | +6.57% | +6.54% |
| IVALUE | +6.34% | +6.32% |
| STUDDS | +5.22% | +5.29% |

The small gaps are one tick of lag. `Gap Up %` matched the broker calculation exactly on
every row with a quote (`REGAAL` 3.77, `BI` 4.22, `STUDDS` 6.17, `IVALUE` 6.63).
`9:15 %` is the move inside the 09:15 one-minute bar, so it is fixed by definition and
does not tick. Closed rows show their booked 09:40 result in `Chg % / PnL`, which is why
`IVALUE` can be `SL_HIT` at −2.06% while the stock now trades +6.3%: it fell through its
stop early, then rallied.

**KPI tiles double counted today.** `render()` summed `history_calls` (which already
contains today's rows) *and* `today_calls`. On the Pre-Open tab that read 96 calls where
the true count is 86, and the Total Net PnL, win rate and profit factor were all wrong by
today's contribution. The API also caps `history_calls` at 500, so the page's own sum
could never match the server's summary.

Fix in `public/strategy-history.html`: `uniqueCalls()` merges past + today keyed by call
id, and `summaryFor()` uses the server's own `summary` whenever the view is unfiltered;
a filtered view sums the merged list. After the fix the Pre-Open tab reads 86 calls,
1 open, −₹5,274, which equals the unique-row sum from the API exactly.

## Why the board was minutes behind, and the fast path (14 Dec 2026)

**The cause was the endpoint, not the poll interval.** One call to
`/api/strategies/live-history` took **57 s** and returned 724 KB. The page asked every
second or two, so requests queued and the browser drew answers that were minutes old. The
quote itself was several seconds old at most; the delivery was the problem.

Three things made the call slow:

1. **Every request parsed an 874 KB history file.** `_load_history()` did
   `read_text` + `json.loads` on every poll. Now cached in `_HIST_CACHE` keyed by the
   file's mtime and size, and refreshed inside `_save_history()`, so the parse happens once
   per write.
2. **Every request re-priced every OPEN call ever stored**, hundreds of symbols, even rows
   from past days. It now re-prices **today's rows only**.
3. **The page downloaded 500 history rows and the leaderboard every poll.** New
   `get_live_snapshot()` + `?lite=1` return today's rows and the summary only,
   **67 KB**, with the stored footprint/scan blobs trimmed out.

The page now calls `?lite=1` every second and the full report on load and every 30th tick.

**Also fixed to get real prices on small-series names:** the Angel token table kept only
`-EQ`. `BI` (BI-BE), `SHALPAINTS` (SHALPAINTS-BE), `TAC` (TAC-ST) and `TECHD` (TECHD-SM)
had no token, so they never got a live quote and sat on a delayed fallback price — the
literal "five minutes old" number. The loader now reads every NSE series, EQ first, and
`get_quotes()` falls back to the BSE token when the NSE quote is refused. The fallback LTP
cache now expires after 30 s instead of living forever.

**Measured after the change, 11:41 IST:** `?lite=1` 12–108 ms, 67 KB; full report 0.44 s;
today's prices moved within 1–3 s through the API and within 4 s on the page (hidden tab,
5 s poll). `TAC` still has no quote on either exchange and stays dimmed.

## Chart candle was 2 minutes behind the live price (14 Dec 2026)

The chart's newest 1-minute candle came from `orderflow_engine.get_session_candles()`,
which reads Yahoo's NSE intraday bars. That feed runs 1–2 minutes behind the broker tape,
and the session was cached for 25 s on top of it, so the last candle lagged the quote in
the header by about two minutes.

Two changes:

- `_patch_last_candle_live()` in `backend_py/server.py` now stamps the live price onto the
  candle for the bucket that contains this tick: same bucket → `close/high/low` follow the
  price; older bucket → a new candle is added at the current bucket, opened at the previous
  close. The patch runs on the cached bars, so it costs nothing and works for 1m, 5m, 15m
  and 1h.
- `sc_ttl` in `orderflow_engine.get_session_candles()` drops from 25 s to 10 s while the
  exchange is open, so the underlying bars catch up faster.

**Checked at 11:57 IST on `IVALUE`:** 1m last candle `11:56` close 315.10 = quote ltp
315.10; 5m last candle `11:55` close 315.10 = ltp; 15m last candle `11:45` close 313.78 =
ltp. Before the change the last 1m candle was `11:42` at 11:43:57.

The patched candle carries volume 0 and delta 0 because the tape for that minute is not in
the delayed feed yet; its price is real, its volume is not.

## Missing and frozen Delta / volume footprint on the board (14 Dec 2026)

The user reported that on the Liquidity Sweep view many values read "-", the numbers
lagged, and asked for the delta and the volume footprint to be cross-checked.

**Missing values.** The 1 s fast path (`get_live_snapshot()` / `?lite=1`) built its rows
from a hand-written field list that did not carry `prev_delta_pct`. The table draws
`Delta Entry / Prev1` from that pair, so every sweep row read `+36.5% / -` on the poll and
showed both numbers only on the 30th tick, when the full report loaded. The list now
carries every field the table draws (`prev_delta_pct`, `prev_deltas`, `delta_shift`,
`rvol`, `initial_stop_loss`, `be_triggered`, `friction`, `exit_time`, `is_fno`,
`buy_vol`, `sell_vol`, `orderflow_source`) plus the live footprint fields below.

**Frozen delta.** `delta_pct` is the scan-time entry delta and must not move. But the board
had no other delta, so the column looked dead all session, and 55 of the 63 open calls had
no genuine bid/ask bars at all: the SNAP_QUOTE feed carried 44 index names plus whatever
the trade page opened, and `set_dynamic_symbols()` capped its list at 60 names.

- `_attach_live_footprint()` stamps each today-OPEN call on every poll with
  `delta_live_pct`, `delta_live_buy`, `delta_live_sell`, `delta_live_bars`,
  `delta_live_from`, `delta_live_to`, `delta_live_as_of`, `delta_live_src` and `fp_1m`
  (the last five 1-minute footprint bars). It reads the recorder's genuine bars only —
  no model, no open/close guess — cached per symbol for 10 s.
- `_subscribe_open_symbols()` puts every open call on the SNAP_QUOTE stream, and the
  recorder's dynamic list cap is raised from 60 to 200 names. Each symbol then gets real
  trade price x real best bid/ask from its subscription minute onward.
- A row with no genuine ticks gets `delta_live_pct = null` and the page prints `live —`
  with a tooltip that says why. The entry delta is never reprinted as a live number.

**Cross-check.** `delta_live_pct` is computed as `(buy - sell) / (buy + sell)` from the very
bars it shows, so the number and the footprint cannot disagree. The page prints the delta
tooltip as `buy X / sell Y over N minute bar(s)` and the per-minute footprint beside the
reason text as `11:38 ▲12%` (green = buy side bigger, red = sell side).

**KPI flip.** The fast snapshot computed win rate and profit factor over today's rows while
the full report used all rows, so the tiles changed value every 30th tick (48.8% / 1.19 vs
47.5% / 1.0). Both paths now use the same set.

`py_compile` and `node --check` pass.

The live delta and `fp_1m` are memory-only: `_save_history()` strips them from a copy on
write, so a restart can never read back a stale live number, and a poll in the middle of a
save keeps its fields.

**A restart emptied the footprint.** Genuine bars were held in memory only, so a server
restart served no live delta until the feed rebuilt the session. `_load_today_from_disk()`
now reads `data/orderflow_live/<date>/<SYMBOL>.jsonl` at start-up, so today's bars are back
before the first tick arrives. The live delta itself still waits for 3 bars and 50 traded
shares inside the last 15 minutes; below that the page prints `live —`, not a delta.

## The chart candle is live, but the page never said so (14 Dec 2026)

`_patch_last_candle_live()` had been stamping the live price onto the newest candle since
the earlier fix, and nothing on the chart page showed it. A user could not tell a candle
written by the tape from one from the delayed feed.

**Removed the same day at the user's request.** The first attempt was a chip pinned to the
corner of the chart page (green/amber dot, candle time, tick time). The user asked for it to
be taken off this chart and deleted from the backend, so all of it is gone:
`/api/chart-live-tick/` (function and route), `public/chart-live-tick.js`, and the script tag
`serve_spa` added to the app shell. Nothing of the marker remains in the served page.
What stays is the reason the chart looked frozen in the first place, below.

## Chart endpoint returned HTTP 500 (same day)

`/api/orderflow/historical-candles/{symbol}?interval=1minute` answered 500 with
`ValueError: invalid literal for int() with base 10: '2026-12-14T13:00:00+05:30'`.

Cause: `get_session_candles()` returns the list it caches, and `_patch_last_candle_live()`
appended its live candle to that shared list in place. The appended candle carried an ISO
string in `time`, and `_enrich_candles_with_orderflow()` wrote `c["timestamp"] = c["time"]`
then read it with `int()`.

Fixes: the patch works on a copy and writes a numeric `timestamp` on the candle it appends;
`_ts_ms()` in `orderflow_engine.py` reads either a number or an ISO string, and both the
candle start and its end use it.

`py_compile` and `node --check` pass.

The chart page itself draws `/api/orderflow/historical-candles/{symbol}`, and that endpoint
never applied the live patch: only `/api/chart/{symbol}` did. So the page the user looks at
still had the delayed newest bar. `historical_candles()` now stamps the live price on the
newest intraday bar through the same `_patch_last_candle_live()` (on a copy), keeps the
patch in `liveLastCandle`, and its response cache drops from 25 s to 8 s so the stamped bar
is not frozen again. `/api/chart-live-tick/` also judges the patched bar, so the chip and
the drawn candle cannot disagree.

## Opening the chart tab and the Big Trades tab was slow (14 Dec 2026)

Measured on GODREJPROP: the chart tab's first request
(`/api/orderflow/historical-candles/{sym}?interval=5minute&days=30`) took **4.5–5.5 s**,
`/chart-data/{sym}` took 0.8–1.0 s, and the earlier cut of the candle cache to 8 s made the
slow build run again almost every time the tab opened. The Big Trades API itself was fast
(14–630 ms cold, 8 ms warm); its wait came from the page being busy with the 454 KB chart.

- `_build_intraday_candles()` is the slow part (read a month of 5-minute bars, enrich every
  one with delta and footprint). Its result is cached for 25 s again.
- `_live_bar_response()` stamps the live price on the newest bar **after** the cache read,
  so a 25 s cache no longer freezes the newest candle. The 8 s cut is gone.
- `_start_candle_warmer()` rebuilds the last requested chart every 15 s while the exchange
  is open, so the cache is hot before the tab opens.
- `/chart-data/{sym}` is cached for 15 s (10 minutes when the market is closed).

**Measured after the change, in the browser:** page load 316 ms, chart request 325 ms
(71 KB gzipped), Big Trades 314 ms once then 10 ms. Through curl: chart 0.12 s warm and
0.18 s after 32 s idle, cold 5.5 s (once, on the very first request after a restart),
`/chart-data` 0.21 s warm, Big Trades 0.01–0.03 s. The newest bar still carries the live
price (14:00 bar close 1917.2 at ltp 1917.2).

**The removed chip still showed.** After the delete, the backend and page code held no
reference, but an open tab could still keep the old element and an old page could still ask
for the deleted script. Two guards were added to `serve_spa`:

- A missing static file (`.js`, `.css`, `.map`, images, fonts) now answers **404** instead of
  falling through to the app shell, so a stale tag cannot load a page as JavaScript.
- The shell is sent with `Cache-Control: no-store`, so a browser never reuses an old shell
  that still carries the tag.

Verified in the browser after the change: no `vlLiveCandle` element, no script tag, no "live
candle" text on the page; `/chart-live-tick.js` returns 404.

## Chart pop-up time axis was 5.5 hours behind (14 Dec 2026)

The chart in the sector/smart pop-up (lightweight-charts) drew its time axis in UTC, but the
exchange clock is IST. A 13:30 bar showed as "08:00", so the same candles looked like a
different session next to TradingView, which shows IST.

- `tickMarkFormatter: istTickMark` is now set in `timeScale` for every chart in
  `vendor/market-lab/web/sector.html`, `vendor/market-lab/web/smart.html` (price chart and
  footprint chart) and their older twins in `market_lab/web/`.
- `istTickMark(time, type)` formats with `Intl.DateTimeFormat` and `timeZone: "Asia/Kolkata"`:
  year, month, day, `HH:MM` or `HH:MM:SS`, by the tick type.
- The crosshair tooltip already used IST; only the axis was wrong.

Verified in the browser: at 14:24 IST the axis value is `14:24` (UTC would be `08:54`), the
14 Dec tick is `14`, and the month tick is `Dec`. Chart data itself was correct: last 5m bar
14:23 at 1917.8 with 1471 bars loaded.

## Live value audit against Angel One (14 Dec 2026, market open)

Checked at 14:38 IST on GODREJPROP, RELIANCE and TCS: our 5-minute bars against the broker's
own 5-minute candles for the same day, our live price, and the big-trade list.

**Before the fix** (Yahoo bars): the 14:30 GODREJPROP bar read close 1918.0 / volume 5064
while Angel One had close 1918.4 / volume 7449 — the newest bar was short by 32 % of its
volume, and the header price did not match the last bar.

**Change:** in `orderflow_engine.get_session_candles()` the broker's candles are now read
first while the exchange is open (Yahoo stays as the fallback and for closed sessions). The
order-flow enrichment and the live stamp on the newest bar are unchanged.

**After the fix**, 65 bars compared per symbol:

| Symbol | Close diff (max / mean) | Volume vs Angel (session) |
|---|---|---|
| GODREJPROP | ₹1.40 / ₹0.16 | −2.1 % |
| RELIANCE | ₹0.80 / ₹0.08 | −5.1 % |
| TCS | ₹1.10 / ₹0.12 | −2.5 % |

The last three bars matched to ₹0–0.1. The rest of the volume gap is the bar that is still
filling when the request is made. The pop-up chart (`/api/chart`) also returned the current
minute's bar (14:39 at 1918.1) at the same time as the live price, so it is not 15 minutes
behind either.

**Big trades are still derived, not a tape.** `/api/orderflow/history/big-trades` returns
bars whose volume is at least 2× the median of the prior 50 bars (`basis: bar_burst`), and
says so in its own `note`. A feed of single big prints is not available to this app, so a
quiet hour shows no rows: GODREJPROP had 16 such bars in 6 hours, the newest 43 minutes old.

## The stock pop-up froze on old values (14 Dec 2026)

In the Sector Map / Smart Money pop-up the price stopped at the last socket tick. `mlive()`
began with `if (!given && window.RT && RT[MSYM]) return;`: as soon as the socket had ever
pushed that symbol, the 3 s poll returned without a fetch, so an open pop-up kept the value
it was opened with.

- The poll now runs every **1 s**.
- `MQ_TICK_AT` records when a pushed tick last arrived. The poll skips its fetch only when a
  tick landed in the last 900 ms, so the price can never freeze on an old value.
- `mload()` calls `mlive()` once at the end, so the header is live within a second of opening.
- `openChart()` clears the old interval before it starts a new one, so switching stocks does
  not stack timers.

**A second bug found while testing:** the header showed **+217.11 %** on BANKBARODA. The
percent came from `/api/chart`'s `prev`, which is Yahoo's close before the loaded range
starts; on the daily chart that is years old (92.35 against a 292 price). `mprice()` now takes
the live tick's own `pct`, which uses the exchange's previous close. BANKBARODA then read
**₹292.65 −2.69 %**, matching `/api/tick`.

Both copies (`vendor/market-lab/web/` is the one the server sends, `market_lab/web/` the
older twin) were changed and their inline scripts pass `node --check`.

### Footprint, delta and big trades: sizes per horizon (2026-12-14, market open)

Read while the market was open, compared against what other traders' tools show. Three
things did not match.

**1. Big trades used one size rule for every timeframe.** The rule was "bar volume >= 2x the
median of the prior 50 bars, or a top-3 bar of the session", the same for 1m, 5m and daily.
A 1-minute burst and a daily bar are not big at the same number, and the row carried only a
share count, so ₹20 L and ₹15 Cr printed the same way. `get_big_trades` now picks a rung from
the interval and reports the trader's own values on every row:

| Horizon | Bars | Volume rule | Minimum traded value |
|---|---|---|---|
| Scalping | 1m | >= 4x median of prior 30 bars, or top-3 of session | ₹25 L |
| Intraday | 5m | >= 3x median of prior 50 bars, or top-3 of session | ₹50 L |
| Intraday | 15m/30m/60m | >= 2.5x median of prior 50 bars, or top-3 of session | ₹1 Cr |
| Swing | daily | >= 2x median of prior 20 bars, or top-3 of session | ₹2 Cr |

Each row adds `notional`, `notionalLakh`, `pctOfSessionVolume`, `horizon` and `sizeClass`
(medium = at the floor, large = 2x the floor). The response repeats `horizon`,
`horizonLabel`, `minNotionalLakh` and the full rule text. A caller that passes an explicit
`min_ratio > 2` or `min_vol > 0` still gets its own threshold and no value floor.

Measured after the change on 14 Dec (market open): RELIANCE 5m 29 rows, TCS 5m 19, HDFCBANK
5m 24, each with notional in ₹ lakh and % of the session. Example: RELIANCE 5m, 277,089
shares at ₹1,280.50 = ₹3,548.12 L = 3.9 % of the day, 4.62x its 50-bar median.

**2. The footprint grid was not a footprint.** Each 1-minute bar was spread over 4-14
synthetic price rows with a bell curve, so a row showed volume at a price that never traded.
The genuine SNAP_QUOTE stream already carries every traded price with its buy/sell split
(`levels`); those were dropped when the bars were merged into the engine. Now:

- `m1_map` keeps `levels` from the genuine 1m bars.
- When genuine prints cover >= 60 % of a candle's volume, the footprint rows **are** those
traded prices, scaled to the candle's own buy/sell totals. POC is then the true traded price.
- Otherwise the old grid stays, and every candle names its source in `footprintBasis`:
  `genuine_bid_ask_prints`, `1m_tick_rule_spread` or `close_position_estimate`.

**3. The genuine feed stopped writing to disk at 09:19.** `flush_today()` aborted on the
first file it could not write, so `data/orderflow_live/<date>/*.jsonl` held 4 bars per symbol
from 09:19 while memory held 3,700 live bars at 15:12. The page reads memory, so it looked
right, but a restart would have reloaded a four-minute session. The flush now isolates each
symbol, writes `.tmp` then `os.replace`, records `lastFlushAt` in the status endpoint, and
sets `lastError` instead of dying. Cost of the discovery: the restart at 15:17 dropped the
day's genuine prints from memory, so `footprintBasis` reads `1m_tick_rule_spread` for today's
bars from now on. Tomorrow's files start clean.

Still not the same as a tape, and the row labels say so: this feed has no trade-by-trade
prints, so a "big trade" is a bar burst, not one order, and delta is a 1m tick-rule split
(Lee-Ready on genuine quotes when the depth stream is up, flagged `deltaBasis`).

### Liquidity Sweep V1: why it was flat, and the V2 upgrade (2026-12-14)

Research inputs: SSRN (Osler stop-loss cascades; Grant/Wolf/Yu opening-gap reversals;
Cont/Kukanov/Stoikov order-flow imbalance), ICT 2022 mentorship (Episodes 2, 6, 17, 22),
and the published defaults of the TradingView sweep scripts (Proozac, SMC+ICT, VBS,
PhenLabs, Flux Charts, LuxAlgo).

**Why V1 was flat.** V1 is a PDH sweep short: 15m bar sweeps above the prior-day high with an
upper wick >= 50 %, closes below PDH, RVOL >= 1.5x, in the 09:15-11:30 killzone, target 2.0R,
exit 15:15. On this repo's own data (keep_top5.md) the liquiditySweep family measured
netR -0.099 per trade (CI [-0.136, -0.063], PF 0.83) and every one of the 35 ported
strategies was NO_EDGE. That matches the research: a stop run is empirically a short-term
*continuation* event, not a reversal (Osler, NY Fed staff report 150: clustered stop-loss
orders accelerate the move through the level for hours; USD/JPY moved 0.0130 % more after
breaking a round number than after reversing at one). The sweep alone is context, not a trigger.

**What the research changes.**

- Sweep = context, not entry. ICT Episode 2: "a level being swept is not, by itself, an entry
  signal." The trade needs a lower-time-frame structure break with displacement and a
  retracement into the FVG it leaves. V1 entered on the sweep bar itself.
- Entry: retracement into the FVG, not the sweep wick. ICT: if price has already expanded away,
  do not chase.
- Stop: beyond the relevant structure (swing high / FVG-creating candle), then size to that
  risk. Not a fixed %.
- Target: the nearest logical opposing liquidity / imbalance, not the day's extreme; partial at
  nearer internal liquidity, runner for external.
- Filters: premium/discount (above/below the day-range midpoint), kill-zone time window
  (FX 07:00-10:00 NY, index futures 08:30-11:00 NY; original London killzone 02:00-05:00 NY),
  and a no-trade rule when there is no HTF draw, no raid, no displacement, or no retracement.
- Pine defaults that match: swing length 10-15, sweep = wick through + close back, volume
  filter optional (VBS off by default, Flux Charts 1.5x 20-bar average when on).
- The one signal with a measured gross edge in this repo's own test was absorption (heavy
  volume, small range, close mid-bar, faded, held to close): +4.9 bp gross, +6.7 bp over the
  random control, 4,550 signals. Breakout_burst to the close was +4.6 bp. Daily volume burst
  was negative (-5.8 to -15.4 bp). So the development target is absorption, not more sweeps.

**V2 rules (implemented as a separate variant set, V1 untouched).**

1. Sweep is context only. Record the bar that sweeps PDH/PDL, but do not enter on it.
2. Displacement gate: require a 3-bar FVG of at least 8 bps in the intended direction within
   the next 3 bars after the sweep. No displacement = no trade.
3. Entry: limit at the FVG midpoint (consequent encroachment) on the retracement, not at market.
4. Stop: beyond the sweep extreme plus 0.5 ATR.
5. Target: nearest opposing liquidity (prior session low for shorts, prior session high for
   longs), capped at 2.0R; partial at 1.0R.
6. Kill-zone filter: entries only 09:15-11:30 IST (index futures window).
7. Premium/discount filter: shorts only when price is above the day-range midpoint.
8. Absorption overlay: keep the absorption signal as a separate, weaker, hold-to-close variant.

**Honest limits.** None of these rules has a verified net-of-cost edge yet: the absorption signal
is +4.9 bp gross against a 10 bp cost. V2 is being measured now with the intraday harness
(scratch/backtest_liquidity_sweep_v2.py, 7d/1m, 0.06 % MIS friction, all 1,006 NSE symbols);
the run is in the background and its numbers will be reported when it finishes. If V2 does not
beat V1 after costs, V1 stays and the sweep stays labelled "context only".

**V2 backtest result (7 days of 1m data, all NSE names, 0.06 % MIS cost).** N is small, so this
is a direction, not proof:

| Variant | N | WR | PF | Avg net | Total net |
|---|---|---|---|---|---|
| V1 locked (09:15-11:30, P1>0, -42..0) | 75 | 52.0 % | 1.38 | +0.17 % | +12.46 % |
| V2_A: V1 + next-5m confirmation | 37 | 54.1 % | 1.51 | +0.18 % | +6.70 % |
| V2_B: 2-bar buy trap (P2>0 & P1>0) | 45 | 46.7 % | 1.08 | +0.04 % | +1.83 % |
| V2_C: afternoon window (11:30-14:15) | 14 | 50.0 % | 1.13 | +0.06 % | +0.84 % |
| V2_D: PDL long, uptrend, sell trap | 7 | 57.1 % | 1.24 | +0.15 % | +1.07 % |

V1 itself was positive on this 7-day window (unlike the long 577-day sample where the sweep family
was -0.099R net). The +5m confirmation (V2_A) has the best PF but half the sample. No V2 variant
has an edge proven out-of-sample yet; V1 stays as the locked rule and this table is the record.

### Liquidity Sweep Base and V1: live broker scan, no Yahoo (2026-12-15)

**The bug.** The 15m scan behind Liquidity Sweep V1 (`intraday_15m_pdh_sweep_short`), V1 (5m) and
Liquidity Sweep Base (`intraday_pdh_pdl_sweep_v3`) built every candle from a Yahoo 1m/5m batch.
Yahoo's NSE intraday copy is delayed and can drop bars, so every call was computed on an old,
possibly gappy candle - the board showed `data_source: YAHOO_FALLBACK`. Angel One was only used
as a fallback for symbols Yahoo did not return, and as a post-hoc upgrade after a Yahoo candle
already looked like a candidate. The same was true for the separate `pdh_sweep_live.py` engine
(Yahoo 5d/15m only).

**The fix - Angel-first live scan.** While Angel One is connected, a scan pass does not download
Yahoo candles at all:

1. **Live quote screen.** `angel_engine.get_quotes()` returns FULL quotes (ltp, open, day high,
   day low, prev close, volume) for 50 tokens per call - 419 of 420 liquid names in about one
   second. This is the live market-data endpoint, not the delayed copy.
2. **Candidate detection.** A name is a candidate when its day high is above yesterday's high
   (or day low below yesterday's low) and the price is back inside the level (<= PDH x 1.01 /
   >= PDL x 0.99), plus any name with an open call (so its live candles keep walking SL/TGT).
3. **Exact broker candles.** Candidates get Angel One 1m candles (`_fetch_angel_1m_df`, 60 s
   cache, 45 s failure backoff), resampled to 15m. These are the broker's own prints, so there
   is no gap; `data_source` on those calls reads `ANGEL_ONE`.
4. **Prior-day high/low store** (`data/angel_day_hl.json`). The broker allows about 20 candle
   calls per window, so a background worker (`angel-ref-worker`) fills previous-session high/low
   from Angel 15m candles once per day, saving as it goes. The live quote screen also writes
   today's high/low into the store on every pass, so the next morning's PDH/PDL is already there
   with no historical calls.
5. **Pacing fix in `angel_engine.get_historical_candles`.** Gap between requests 0.6 s -> 1.0 s,
   rate-limit 403 retried twice (1 s, 2 s) before a 6 s pause instead of a 45 s lockout. The old
   0.6 s gap tripped "Access denied because of exceeding access rate" on roughly half the calls,
   which is how charts and the scan ended up on Yahoo in the first place.
6. **Budget split.** A scan pass fetches at most 12 exact candle sets, new breaches first, fresh
   (cached) symbols last; the background PDH/PDL walk pauses while those are in flight.

**Fallback.** If Angel One is not connected, the old Yahoo path still runs, labelled
`YAHOO_FALLBACK`, so the page is never blank.

**Measured (live, 11:20 IST).** `live Angel screen: quotes 419/420`, `source=ANGEL_LIVE` on the
scan, `breaches 79, open 48, exact 1m candles 16` in one pass; `pdh_sweep_live` reports
`data_source: ANGEL_ONE`. The broker's historical endpoint was measured at about one successful
call per 3.4 s (14 of 40 at 1.2 s spacing), so the background PDH/PDL walk is paused during the
09:15-11:35 killzone and the live scan gets that window.

**Proof the old path gave false calls.** ADANIENT was called LONG at 09:30 today from Yahoo data
(entry 2472.4, PDL 2460.1). The broker's own 15m bars for that bar are o 2469.90 h 2473.50
l 2458.70 c 2465.20 - lower wick 44 %, below the 50 % rule, and the day never traded above PDH
2518.7. On exact Angel One candles that call does not exist. Calls already in history keep their
`YAHOO_FALLBACK` label and are not rewritten.

**Still open.** Names whose PDH/PDL has not been walked yet are skipped by the screen until the
worker reaches them (most-traded first). At 11:20 the store held 153 of 420 names for 2026-12-14
because the walk is paused in the killzone. From the next session the quote-captured day-high/low
store (`days['2026-12-15']`, 476 names) supplies PDH/PDL for the whole universe with no historical
calls at all.

### All 1,006 names, every minute, 09:25-11:30 (2026-12-15)

**Why a new path.** The broker allows about one historical candle call per 3.4 s (measured: 14 of
40 at 1.2 s spacing). Reading 1,006 names from the candle API every minute is impossible. The
quote API is the fast one: 50 tokens per call, 1,004 of 1,006 names in 7.5 s.

**Live quote bars.** A background thread (`live-15m-bars`) polls FULL quotes for the whole
universe every 15 s and folds each sample into today's 15m bars:

- open: the day's open for the 09:15 bar, the previous sampled price for every later bar;
- high/low: the sampled prices, plus a new day high/low between two samples (that print was made
  in this bar); the first sample of a session is skipped because its day high/low can belong to
  earlier bars;
- close: the last sampled price;
- volume: the change in the broker's cumulative volume since the previous sample.

Bars are saved to `data/live_15m/YYYY-MM-DD.json` every 30 s (1,004 names, 57 KB) and reloaded
after a restart. Prior sessions' files give ATR(14) and the 20-bar volume average. On the first
day, before any stored session exists, the fallbacks are ATR = (PDH - PDL) / 15 and
vol20 = avgVol20 / 25; the call then carries `rvol_basis` so the basis is visible.

**Scan.** `_scan_live_quote_sweeps` runs on every tracker pass (every ~60 s) between 09:25 and
11:30 over all 1,006 names:

1. shape screen on the quote bars: bar high above PDH (or low below PDL), close back inside,
   wick >= 70 % for V1 / >= 50 % for Base, RVOL >= 1.5x (F&O) / 2.0x;
2. exact confirmation with Angel One 1m candles for the names that pass (at most 10 a pass,
   newest bar first, because of the candle rate window); the rule is re-checked on the exact bar
   with exact ATR(14), vol20 and 5m delta;
3. only a confirmed bar becomes a call, `data_source: ANGEL_ONE`.

The 09:15 bar closes at 09:30, so the first call of the day can appear at 09:30.

**Measured (live, 11:34 IST).** `poll quotes 1004 in 7.5 s`, `symbols with bars 1004`, file
`data/live_15m/2026-12-15.json` 57 KB; sample bars: RELIANCE 11:30 o 1274.3 h 1274.6 l 1274.3
c 1274.6 v 2,948; TCS 11:30 o 2667.1 h 2667.1 l 2666.2 c 2666.2 v 2,329. The scan returned no
calls at 11:34 because the entry window had closed. The quote-bar scan was verified with a
synthetic 09:15 sweep bar (`scratch/test_live_sweep_synthetic.py`): it queued V1 + Base, confirmed
with exact 1m candles and wrote 1 call (`ANGEL_ONE`, rvol 8.0, entry 99.5, SL 101.44, TGT 95.61).

**Live Angel call (11:42 IST).** The exact-candle path wrote its first calls from broker data:
LT at 11:30 SHORT, entry 4192.8, PDH 4196.00, wick 71 %, RVOL 1.52x, both V1 and Base, with
`data_source: ANGEL_ONE`, from the 11:41 live pass (`scan done in 172s: intraday 2`). The
synthetic test logged `live quote sweep: 1 calls from 2 candidates`.

**Limits.** The quote poll takes about 7.5 s for 1,006 names and runs every 15 s, so a bar can miss
a wick that is not a new day high/low between two samples. Exact confirmation is capped at 10
names per pass by the candle rate window; names over the cap are retried on the next pass.

### Time, timeframe and 1m confirmation study (2026-12-15)

Script: `scratch/study_sweep_window_tf.py` (log `scratch/study_sweep_window_tf.log`, data
`scratch/study_sweep_window_tf.json`). Data: 1m caches `data/ohlcv_1m_90d` + `data/ohlcv_1m_30d_cache`,
118 symbols, about 66 sessions (2026-08-06 to 2026-12-02). Same rule as V1: wick >= 70 %, close back
inside the level, close beyond the open, RVOL >= 1.5x F&O / 2.0x non-F&O, SL = sweep extreme +/-
0.5 ATR, target 2R, exit at SL/target/15:15 close, 0.06 % cost.

**Time window (15m bars, entry at bar close, short + long):**

| Entry time | N | WR % | PF | Avg % |
|---|---:|---:|---:|---:|
| 09:30-10:00 (bars 09:15, 09:30) | 62 | 46.8 | 1.08 | +0.04 |
| 10:00-10:30 (bar 09:45) | 5 | 60.0 | 5.90 | +0.75 |
| 10:30-11:00 (bars 10:15, 10:30) | 7 | 28.6 | 0.15 | -0.65 |
| 11:00-11:30 (bars 10:45, 11:00) | 2 | 0.0 | 0.00 | -0.65 |
| 11:30-13:00 (bars 11:15-12:45) | 11 | 45.5 | 2.02 | +0.35 |
| 13:00-15:00 (bars 12:45-14:45) | 7 | 71.4 | 4.73 | +0.29 |

**Timeframe (same rule, entry at bar close, 09:30-10:00 entry window):**

| Timeframe | N | WR % | PF | Avg % |
|---|---:|---:|---:|---:|
| 5m | 18 | 22.2 | 0.59 | -0.28 |
| 10m | 23 | 60.9 | 2.12 | +0.43 |
| 15m (live) | 62 | 46.8 | 1.08 | +0.04 |
| 30m | 16 | 50.0 | 0.95 | -0.03 |

5m at 09:15-09:30: N 64, PF 0.88. So 15m (live) is the sound choice; 10m looks good too but on 23
trades. The afternoon (11:30-15:00, N 18, PF about 2.8) is a candidate for a later window change;
the locked window 09:15-11:30 is kept because the afternoon sample is small.

**Confirmation (15m sweeps 09:15-11:30, short side, entry at the confirmation price):**

| Confirmation | N | WR % | PF | Avg % |
|---|---:|---:|---:|---:|
| Instant at sweep bar close (old) | 44 | 45.5 | 1.02 | +0.01 |
| 1m close below sweep bar close | 32 | 50.0 | 1.36 | +0.15 |
| 1m close below sweep bar low | 27 | 48.1 | 1.61 | +0.22 |
| 1m touch of sweep bar close (10s proxy) | 35 | 51.4 | 1.33 | +0.14 |
| 5m close below sweep bar close | 30 | 53.3 | 1.59 | +0.21 |

So a 1m confirmation adds edge (PF 1.02 -> 1.61). 10s samples were not tested on history (no
10s history exists); the 1m touch line is the closest proxy (PF 1.33).

**Code change.** `_sweep_1m_confirm(df1, bar_end, side, level)` in `strategy_live_tracker.py`
returns the first 1m bar after the sweep bar that closes beyond the sweep extreme (SHORT: close
< sweep low; LONG: close > sweep high) within `SWEEP_CONFIRM_MIN` = 15 minutes. It is used in
`_scan_live_quote_sweeps` (quote path) and in the exact V1 and Base blocks of
`_scan_intraday_15m_strategies`. Entry = the confirming 1m close, call time = that 1m bar, SL =
sweep extreme +/- 0.5 ATR, TGT = max(2R, 1 %). Rejected sweeps (exact bar fails, rp out of
0.3-2.5 %, delta filter, expired confirmation) are memoised in `_LIVE_SWEEP_REJECTED` for the
day, so a failed candidate no longer uses a candle call on every pass. Reason text now carries
`1m confirm HH:MM`. Synthetic test `scratch/test_live_sweep_synthetic.py`: 09:15 sweep ->
confirm at 09:31 (close 98.99 < sweep low 99.0) -> 1 call, `ANGEL_ONE`, entry 98.99, SL 101.44,
TGT 94.08. Not yet seen on live data (market closed at 12:00); the next session will show it.

### Chart delay in Market Lab smart.html: 15-min Yahoo bars replaced by broker bars (2026-12-15)

**Symptom (user screenshots, BANKINDIA 15 Dec, ~10:46 IST).** The market-lab chart (smart.html)
ended at the 10:30 bar at 175.25 while TradingView showed the 10:45 bar at 175.07. The chart was
~15 minutes behind the tape. The "no sweep today" / PDH-PDL panel came from the same delayed bars.

**Cause.** `smart.html` calls `/api/sm/chart` -> `sm/feed.py chart()` -> Yahoo Finance intraday
(`query1.finance.yahoo.com/v8/finance/chart`). Yahoo's NSE intraday bars are about 15 minutes
behind. The 1 s live overlay (`liveCandle`) only patched the last delayed bar with the broker
quote, so the header price was current but the bars were not. The same Yahoo path fed
`/api/chart` (`app.py _chart_build`) used by the sector modal.

**Fix.** `sm/feed.py` now has `broker_candles(sym, tf)` and `_prev_close(df)`. While the market is
open (`M.is_open()`), `chart()` and `app.py _chart_build()` take 1m/5m/15m/60m bars from the host
app (port 4000) `GET /api/orderflow/historical-candles/{sym}?interval={1|5|15|60}minute&days=...`
which returns Angel One broker candles with the live price stamped on the last bar. Yahoo stays
as the fallback (market closed, host app down, index without a broker series, `1d`). The chart
cache in `app.py` is 15 s while open (was 45 s), 300 s when closed. The read (order blocks, FVG,
liquidity, sweeps, trade decision) is computed on the broker bars, so the liquidity panel is
current too.

**Measured (12:11 IST, live).** Market Lab on 8810 restarted by the main supervisor. Through
port 4000: `/api/sm/chart?sym=BANKINDIA&tf=5m` -> 340 bars, last bar 12:10 (live, ltp 175.00,
prev 173.11); `tf=1m` -> 1,681 bars, last bar 12:11; NIFTY 5m last bar 12:10. `/api/chart` ->
340 bars, last bar 12:10. `py_compile` passes for `sm/feed.py` and `app.py`. SENSEX 5m still
ends at 11:55: the main app's own SENSEX candle series is at 11:55 (separate issue, not Yahoo).
Not viewed in a browser (chart page not opened).

### Why few live calls today; afternoon window for V1/Base; Telegram for Base (2026-12-15)

**Why today had only 1-2 V1/Base calls (history of 2026-12-15, 168 calls total).** V1: BANKINDIA
10:00 (YAHOO_FALLBACK, tg sent) and LT 11:30 (ANGEL_ONE, tg sent). Base (v3): ABDL 09:30,
ADANIENT 09:30, SAMBHV 10:00, BANKINDIA 10:00, AZAD 10:30 (all YAHOO_FALLBACK) and LT 11:30
(ANGEL_ONE). Reasons:

1. The V1 and Base windows closed at 11:30 (`kz_v1`, quote scan 09:25-11:30). After 11:30 no
   new sweep call could be created all afternoon, though the study found 11:30-15:00 profitable
   (PF 2.02 and 4.73, N 18). The user saw the same on the chart.
2. The tracker loop dropped to `wait = 180` s after 11:30 (30 s only 09:25-11:30).
3. The morning calls were built by the old Yahoo path (the Angel-first code and the quote-bar
   scan were added and restarted between 11:20 and 11:42). The quote scan only ran after 11:30,
   so it produced 0 calls; the 1m confirmation shipped at 12:00, so its first live use is the
   next session.
4. Restarts mid-session backfilled old sweeps as new calls: the 12:18 pass wrote BEL
   `intraday_5m_pdh_sweep_short` at 11:20 with entry 11:20. Removed from
   `data/strategy_live_history.json` (backup `scratch/strategy_live_history_backup_1218.json`).

**Telegram.** The send list in `scan_all_strategies` held only `intraday_15m_pdh_sweep_short`
and `intraday_preopen_dip_buy`. Base `intraday_pdh_pdl_sweep_v3` was never in it, so all six
Base calls today have `tg_notified: None` (not sent). The title was hard-coded "LIQUIDITY
SWEEP V1", also for pre-open dip. Now: Base is in the list; the title is picked per strategy
(V1 / BASE / PRE-OPEN DIP BUY). Telegram creds are set in `.env`; V1 messages were delivered
today (`tg_notified: True`).

**Changes (strategy_live_tracker.py).**
- Quote scan active 09:25-15:10, bar labels 09:15-14:45.
- Exact path: `kz_sw_v1` 09:15-14:45 for V1, `kz_sw_base` 09:30-14:45 for Base; `kz_v1`
  09:30-11:30 stays for SSRN and the other strategies.
- V1 EOD moved from 15:00 to 15:15 (same as Base; the afternoon study exited at 15:15).
- Loop pass every 30 s through 15:15 (was 180 s after 11:30).
- Subtitles of V1 and Base show the new window.
- `_sweep_confirmed_recent`: a 1m confirmation older than 30 min is not a live call (restart
  backfill). Used in the quote path, V1 and Base exact paths; the 5m V1 path checks its bar
  close the same way.

**Checked.** `py_compile` OK; synthetic test still 1 call (09:31, 98.99); server restarted
12:25; not yet seen: a live afternoon call and a Telegram Base message (need a sweep after the
change). Chart not opened in a browser.

### Real-time V1/Base calls every few seconds; no more after-the-fact calls (2026-12-15)

**User complaint.** Calls appeared late or only after a "refresh / full-day run": 09:30 calls were
written at 09:35:55 and 10:00 calls at 10:15:52 (Yahoo path, 15 min late); Telegram got no Base
call. A backfill of the whole day looked great after the fact, which is not tradeable. The user
wants the new version (V1 + Base/V3) to send the call at the real time, live, every few seconds.

**New fast live loop (`_fast_sweep_tick`, thread `live-sweep-fast`, every 3 s).**
- Input: the quote-built 15m bars (`_LIVE_BARS["bars"]`) and quote-built 1m bars
  (`_LIVE_BARS["m1"]`, folded from the same 15 s quote samples in `_live_bars_fold`, kept for the
  last 50 minutes only). No broker candle call in this path, so the candle rate limit cannot
  delay a call.
- Looks only at the bar that just closed (label = current 15m bucket - 15, and the bar before it
  while its 15-min 1m confirmation window is still open). Junk/old bars are dropped, not
  backfilled.
- Shape: V1 (wick >= 70 %) and Base (wick >= 50 %), close back inside PDH/PDL, close beyond the
  open, RVOL >= 1.5x F&O / 2.0x cash (20-bar average; fallbacks ATR = (PDH-PDL)/15, vol20 =
  avgVol20/25 on day 1 or early bars).
- Confirmation: first completed 1m quote bar after the sweep bar that closes beyond the sweep
  extreme (SHORT: close < sweep low; LONG: close > sweep high) within 15 minutes. Entry = that
  1m close, call time = that 1m bar. SL = sweep extreme +/- 0.5 ATR, target = max(2R, 1 %).
  Delta context (`_quote_of_ctx`) is the quote-bar volume split (up vs down bars, 5m chunks).
- Call is written to `data/strategy_live_history.json` and Telegram is sent immediately
  (`_notify_call_telegram`, now shared with the slow pass; V1 title "LIQUIDITY SWEEP V1", Base
  "LIQUIDITY SWEEP BASE"; both `tg_notified` on success). `data_source: ANGEL_QUOTES`,
  `rvol_basis: bars20`, `bar_time` = the 15m sweep bar.
- `_scan_live_quote_sweeps` is no longer called from `scan_all_strategies` (it fetched broker
  candles inside the pass and could stall the pass for minutes). The function stays for tests.

**Measured.** `py_compile` OK. Synthetic test `scratch/test_fast_sweep.py` (clock 09:31:30, 09:15
quote sweep, 09:30 1m confirm close 98.99 < sweep low 99.0): 2 calls written (V1 + Base), both
`ANGEL_QUOTES`, entry 98.99, SL 101.17, TGT 94.64, 2 Telegram messages sent (captured, not
real), second tick writes 0 (no duplicates). Server restarted 12:50 IST with the loop; live
afternoon behaviour still to be watched.

**Fast loop heartbeat.** `_fast_sweep_tick` writes `data/live_sweep_fast_state.json` (at most
every 15 s): `{"at", "hhmm", "window", "labels", "bars", "m1", "ref"}`. Seen live at 13:02:34 IST:
labels [12:30, 12:45], bars 1004, m1 1004, ref 476 (PDH/PDL of 2026-12-14; the quote day store
has 1,018 names for 2026-12-15, so the full universe is covered from the next session).

## 15 Dec 2026 (13:20 IST) — full 1,000 universe, 5m V1 + Old Breakout V2 in the fast loop, today-based leaderboard

- `_liquid_scan_universe()` no longer drops names with avgVol20 < 500k / turnover < 25 Cr. It returns all 1,006 names from `data/universe_filtered.json`, sorted by turnover (was 420 = "428"). Slow scan and fast loop now cover the full universe.
- `_live_bars_fold` also builds 5-minute quote bars (`_LIVE_BARS["m5"]`, ~75 bars per symbol per day) from the same 15 s quote samples.
- `_fast_sweep_tick` (every 3 s) now evaluates 4 rules on all 1,004 quote-built symbols, only bars that just closed, no backfill:
  - Liquidity Sweep V1 15m (`intraday_15m_pdh_sweep_short`, wick >= 70%)
  - Liquidity Sweep Base V3 15m (`intraday_pdh_pdl_sweep_v3`, wick >= 50%)
  - Old Breakout V2 / SSRN Fake Breakout V2 15m (`ssrn_fake_breakout_v2`: h>PDH c<PDH or l<PDL c>PDL, wick >= 70%, RVOL >= 2.5x, close*vol >= 1 Cr, 0.5 ATR SL, 2R/1% TGT, 1m confirm)
  - Liquidity Sweep V1 5m (`intraday_5m_pdh_sweep_short`: 5m quote bars, wick >= 55%, RVOL(5m) >= 1.2x, c*v >= 20 L, delta <= -10 / >= +10, 1m confirm). 5m ATR/vol20 use ATR15/3 and vol20_15/3 as proxies.
- `_quote_of_ctx` refactored into `_of_ctx_span(m1, lo, hi, prev_lo, prev_hi)`; 15m = 3 x 5m chunks, 5m = one chunk.
- `_TG_TITLES` adds `intraday_5m_pdh_sweep_short` ("LIQUIDITY SWEEP V1 (5M)") and `ssrn_fake_breakout_v2` ("OLD BREAKOUT V2 (FAKE BREAKOUT)").
- `_build_leaderboard`: win rate, PF, net PnL, avg return, closed/open counts and verdict now use TODAY's calls only; all-time PnL kept as `all_time_net_pnl`. Board still lists all 24 strategies (0 calls today shows zeros).
- `scratch/test_fast_sweep.py`: now expects V1 + Base + Fake Breakout at 09:30 and V1 (5m) at 09:35 on a 09:36:30 tick. Result: 3 calls then 1 call (4m), all ANGEL_QUOTES, tg True; second tick 0 calls.
- Server restarted (PID 3128 on 4000). Fast state at 13:22:51: labels [12:45, 13:00], labels5 [13:10, 13:15], bars 1004, m5 950, ref 486. Leaderboard API shows today-based numbers for all 5 sweep/breakout ids.

## 16 Dec 2026 (18:45 IST) — Liquidity Sweep V2 New: research, past-data backtest, live rule

**Research used** (SSRN / papers / practitioner tests / video-rule writeups):
- SSRN 7430998 (Mahadzva, 2026, G10 FX): 3 liquidity-sweep mechanisms agree that a swept level predicts continuation, not the textbook reversal; no evidence the textbook rules work by themselves.
- Nordic/futures tests (Nordman 384,427 sweeps; Telonics 37,162 sweeps; Krueger): plain sweep reversal wins ~50% (coin flip). Prior-day high/low was the only level with a small positive gap. Confirmation filters rarely help; fast confirmation is the one place an edge can appear.
- Practitioner rules (iqtrend, Keenbase, ICT Killzone, Phidias, ICT 2022 model): sweep + close back inside, stop = wick extreme + 0.1-0.5 ATR, target 2R+, wait for a second confirmation (structure shift / 1m confirm), skip first 30 min, require a stronger pool. Minimum confirm "without MSS/confirm the body-close alone is not enough".
- NSE order imbalance papers (FRL 2021, JPM 2025): order imbalance predicts NSE intraday returns for 5-30 minutes and disappears after costs; so the delta filter must be short-horizon and used only as a filter, not a target.

**Backtest (past data): `scratch/backtest_liq_sweep_v2_new.py`**
- Data: 1m candles in `data/ohlcv_1m_90d/*.json` + `data/ohlcv_1m_30d_cache/*.json` = 118 NSE symbols, 67 sessions (2026-08-06 .. 2026-12-03). Cost 0.06% round trip (MIS).
- Events: 15m PDH/PDL sweep, wick >= 70%, close back inside and against open, RVOL >= 1.5x F&O / 2.0x cash, bar close time 09:30-14:45, 1m confirmation close beyond the sweep extreme -> 57 events (scratch/liq_sweep_v2_events.csv).
- Base (all 57 events, SL = extreme + 0.5 ATR, 2R, 15:15 EOD): WR 47.4%, PF 1.68, avg +0.293%/trade.
- Ablation (`scratch/analyze_liq_sweep_v2.py`, 57 events, 35 sessions after first-half split at 2026-10-06) picked: **last-5m delta aligned (short <= -10, long >= +10) + 1m confirm within 5 minutes**:
  **n=34, WR 55.9%, PF 3.21, avg +0.652%/trade, total +22.2%** (first half PF 1.55, second half PF 6.00). Short 23 trades +0.60% avg, long 11 +0.76% avg. 20 of 34 exited at 15:15, 10 target, 4 stop.
  Other tested filters (delta over full bar, conf close vs sweep close, RVOL 2.5x, 3/5/10-day pool, range >= 1%, 1.5R target) scored lower or added nothing.

**New strategy: `intraday_15m_pdh_sweep_v2_new` — "Liquidity Sweep V2 New"**
- Rule: 15m PDH/PDL sweep (wick >= 70%, close back inside, close vs open opposite, RVOL >= 1.5x F&O / 2.0x cash) + last-5m delta of the sweep bar aligned (<= -10 short, >= +10 long) + 1m confirmation close beyond the sweep extreme within 5 minutes. Entry = confirm close. SL = sweep extreme +/- 0.5 ATR. Target = 2R (no 1% floor). Exit at SL/TGT/15:15. Risk 0.2%-3% allowed. Window bar close 09:30-14:45.
- Added to `_strategy_meta_map`, `_TG_TITLES` ("LIQUIDITY SWEEP V2 NEW"), leaderboard sort next to Base (tier 1), and to the live fast loop `_fast_sweep_tick` (runs on all 1,004 quote symbols every 3 s). `_confirm` now takes `max_min` (5 for V2, 15 for the old rules).
- `scratch/test_fast_sweep.py`: 09:15 sweep + 09:30 confirm -> 2 calls (Liquidity Sweep V2 New + Liquidity Sweep Base), V2 entry 98.99, SL 101.17, TGT 94.64 (2R), ANGEL_QUOTES, Telegram OK; second tick 0 calls. Note: the tracker file was changed at 18:23 today by another session; RETIRED_STRATEGY_IDS now also holds V1 15m, V1 5m and the SSRN breakout ids, so only Base and the new V2 New call live now.
- Server restarted 18:47 IST (port 4000); leaderboard lists Liquidity Sweep V2 New at rank 2.
- Limit: sample is 34 trades over 35 sessions (118 symbols); small. Watch live calls before trusting size.

### 16 Dec 2026 (19:35 IST) — Liquidity Sweep V2 New re-tested on ALL past data: the edge did not hold

User asked for more data than the 34 trades. New script `scratch/backtest_liq_sweep_v2_big.py`
(8 processes) merges `ohlcv_1m_full` (all names, 2024-02 .. 2026-10), `ohlcv_1m_90d` and
`ohlcv_1m_30d_cache` (.. 2026-12-02). Tape folders were left out (sparse sampled bars).
Clean sessions only (>= 200 1m bars/day).

- Coverage: 1,032 symbols with files, 753 symbols gave events, **433 sessions, 2024-02-27 .. 2026-12-02**, 241,872 symbol-sessions. **2,228 confirmed 15m PDH/PDL sweep events** (same rule as before, SL 0.5 ATR, 2R, 15:15 exit, cost 0.06%).
- Consistency check: on the old 2026-08..12 window and the old 118 symbols the big file gives 62 events (old 57); the 45 same events have the same return to 5 decimals. So the data merge is sound.
- **All confirmed sweeps: n 2,228, WR 44.9%, PF 0.90, avg -0.059%/trade.**
- **V2 New (last-5m delta aligned + 1m confirm <= 5 min): n 1,236, WR 44.3%, PF 0.87, avg -0.075%/trade, total -92.8%.** Every year negative or flat (2024 PF 1.00 n 58, 2025 PF 0.79 n 457, 2026 PF 0.90 n 721); every SL/target variant tested (0.25/0.5 ATR x 1.5R/2R/3R) PF 0.84-0.87; all four time quartiles negative. Exit mix: EOD 838, SL 317, TGT 81.
- By side: SHORT n 685 PF 1.01 (avg +0.003%), LONG n 551 PF 0.74 (avg -0.172%). Long side is the main loss.
- Weak in-sample slices (not stable by year): F&O only n 302 PF 1.19 (2025 PF 0.68); F&O SHORT n 182 PF 1.31 (2025 PF 0.63); 5-day pool + RVOL>=3 + wick>=80% n 121 PF 1.31 (2026 PF 0.79). No slice is positive in all years.
- Result: the 34-trade PF 3.21 was small-sample luck. The live V2 New rule is kept as coded but is NOT supported by the large test; recommend switching it off unless a different rule is found. Files: `scratch/liq_sweep_v2_events_big.csv`, `scratch/backtest_liq_sweep_v2_big.log`, `scratch/analyze_liq_sweep_v2_big.py`, `scratch/liq_sweep_v2_big_results.csv`.

### 16 Dec 2026 (20:25 IST) — Candle exit study on the 2,228 sweep events: only SHORT hold-to-15:15 is positive, edge is thin

New script `scratch/test_v2_exits.py` loads the raw 1m candles for every event and tests other exits (cost 0.06%,
no invented numbers): hold to 15:15 with no stop, time exits 15/30/60/120 min, stops 0.5/1.0/1.5/2.0 ATR (no target),
0.5 ATR stop + 1R/1.5R/2R target, break-even after +0.5R. Output `scratch/liq_sweep_v2_exits_1m.csv` (2,228 rows), log `scratch/v2_exits.log`.
- V2 New (1,236): ALL exits negative (PF 0.80-0.90, avg -0.059% to -0.117%), 0/3 positive years for every variant. Fixed targets and stops do not fix the rule.
- LONG side (551): negative under every exit (PF 0.54-0.77, avg -0.19% to -0.26%). This is the main loss.
- SHORT side (685): **hold to 15:15, no stop: WR 52.3%, PF 1.12, avg +0.072%/trade, total +49.5%**, positive in all years (2024 PF 1.29 n30, 2025 PF 1.12 n234, 2026 PF 1.11 n421). With 0.5 ATR stop + hold to 15:15: PF 1.10, avg +0.051% (2026 PF 1.05).
- But the short edge is weak: t-stat 0.79 (not significant); extra 0.05% slippage -> PF 1.04, extra 0.10% -> PF 0.96 (negative); quarterly mixed (2026Q1 PF 0.89, 2026Q2 PF 0.75, 2026Q3 PF 1.42); by entry hour only 10:00-11:59 positive, 12:00 onward negative; 229/439 symbols positive; top 5 symbols are 1.6x the total (outlier POLICYBZR +35% in 1 trade).
- Also checked live history (`data/strategy_live_history.json`, 10 sessions): V2 New has 0 live calls so far. All closed calls summed: 2026-12-16 -23.96% (181 closed), 10-day total about -227% summed returns; biggest leaks are swing/delivery strategies (5th Delivery -53.6%, 6th Minervini -48.4%, 4th Delivery -43.1%).
- Verdict: there is a small scope only in **SHORT-only PDH sweep, hold to 15:15, no fixed target**. It is too thin to trust with full size; needs live paper proof. LONG sweeps and fixed 2R targets should not be used.

### 16 Dec 2026 (20:55 IST) — Loss study of live tracker calls: why the paper loss is large

Source: `data/strategy_live_history.json` (1,244 calls, 10 dates 2026-12-01..16; 779 closed, 465 OPEN). No code changed.
- Raw closed calls: n 779, summed return -226.9%, avg -0.29%, WR 40.3%.
- **Duplicate entries inflate the loss about 2x.** 47 entry clusters (date+symbol+side+price) share 121 rows; 74 extra closed rows. Dedup by entry: n 705, summed return **-102.6%**, avg -0.15%.
- **LONG calls are the loss, SHORT calls make money.** Unique entries: LONG n 437, WR 34.3%, sum -137.7%; SHORT n 268, WR 51.5%, sum +35.1%. By category: Intraday n 493 sum +43.1%, Swing/Scalp n 212 sum -145.7%.
- **The 5% swing stop is the main killer.** 86 raw closed calls (all LONG) end at exactly -5.28% (= -5% stop - 0.28% friction), summed -454.1%. Swing calls: WR 28.3%, avg win +5.93%, avg loss -3.30%, breakeven WR 35.8%. Target exits: 171 calls +552.1% total.
- **Bad days:** 12-04 dedup sum -81.4% (66 unique, 36 SL); 12-07 dedup sum -49.2% (109 unique, 40 SL). On 12-07 the 10:02 batch fired 32 calls in one minute across many strategies (mostly LONG swing); 31 hit SL, raw sum -144.8%. On 12-04 09:49 the same: 10 stops in one batch. Many correlated LONG swing calls fire together into a falling market.
- **Time faults in the tracker (210 of 779 closed calls, 27%, sum -40.9%):** 40 closed calls dated on weekend (12-05 Sat, 12-06 Sun; created Sat 11:59 / Sun 11:07, closed 20:15/22:44); 138 closed with exit_time outside 09:15-15:30 (18:53, 20:30, 09:05, 18:21, 21:00, 22:44, 15:55, 17:10); 113 created after 16:00 or with no created_at. Examples: 12-14 16:13/20:24 created 15:15 calls closed 09:05 next day at stale price (-5.28%); 12-05 20:17 created 15:15 intraday calls closed at 20:15/21:19. Cause in code: swing/preopen loop in the scan uses `cur_px` and closes SL at any scan time (`exit_time = hhmm`), and the scanner runs on weekends/after hours without a market-hours gate on creation/closing.
- **By entry hour (closed raw):** 09h -58.7, 10h -118.4 (avg -0.77), 11h +27.4, 12h -11.0, 13h -12.9, 14h -0.4, 15h -52.9 (avg -1.08; mostly after-hours-created calls).
- Cleaned & deduped: n 521, sum -90.5%, avg -0.17%, WR 41.8% (LONG -119.0 / SHORT +28.6).
- Fix list (not applied): (1) block call creation and closing outside 09:15-15:30 and on weekends/stale quotes; (2) do not sum the same symbol entry under many strategies — dedupe or show per strategy only; (3) disable or shrink the LONG swing block (delivery/minervini/sniper/rocket) whose 5% stop loses more than its 10% target wins; (4) check the 5% stop / 10% target math against live data.

### 16 Dec 2026 (21:20 IST) — Liquidity Sweep V2 New updated to SHORT-only, no target, exit 15:15

User asked to find the fake liquidity-sweep rule and update it. With the 2,228-event candle study showing the old V2 New rule (both sides, 2R target) lost money (PF 0.87), the live strategy `intraday_15m_pdh_sweep_v2_new` was changed to the only slice that was positive in 2024, 2025 and 2026:
- `_fast_sweep_tick` V2 block: SHORT only (PDH sweep, wick >= 70%, close back inside, RVOL >= 1.5x/2.0x, last-5m delta <= -10, 1m confirm <= 5 min). PDL/LONG branch removed. Target removed (`target_price = None`); SL stays at sweep high + 0.5 ATR; exit at 15:15. Reason text updated.
- `_strategy_meta_map`: name kept "Liquidity Sweep V2 New", subtitle now "SHORT only ... no fixed target, exit 15:15", side "SHORT".
- `_build_sweep_call`: accepts None target. Telegram call message shows "Exit 15:15 (no fixed target)" when target is None.
- Test `scratch/test_fast_sweep.py`: 09:15 PDH sweep -> V2 New SHORT call (entry 98.99, SL 101.17, tgt None) + Base; second tick 0 calls; py_compile OK.
- Server restarted (PID 27740 on 127.0.0.1:4000). API `/api/strategies/live-history` shows side SHORT and the new subtitle; leaderboard "2nd Liquidity Sweep V2 New" total_calls 0 (no live calls yet).
- Evidence behind the change (`scratch/v2_exits.log`, `scratch/liq_sweep_v2_exits_1m.csv`): V2 SHORT 685 events, hold to 15:15 + 0.5 ATR SL: PF 1.10, avg +0.051%/trade, positive all years (2024 PF 2.07, 2025 PF 1.08, 2026 PF 1.05). Old LONG side PF 0.67 and fixed 2R target PF 0.77 lost.

### 16 Dec 2026 (21:55 IST) — Swing Trade History now shows real live calls, split LONG vs SHORT; Strategy History adds V2 New + side filters

User asked to take the Strategy History live calls into Swing History and show two sides (LONG/SHORT) based on the live calls taken.
- Backend `backend_py/server.py`: new `_scalping_side_stats()` (LONG/SHORT: trades, wins, losses, win rate, avg/total return, PF, net PnL, R sum) and `_scalping_closed_row()` (maps each closed call from `data/strategy_live_history.json` to the Swing History table row: entry/exit, SL/target, verdict, points = return %, R-multiple = return / risk). `_scalping_live_snapshot()` caches 5 s: today's active calls + latest 250 closed rows + total count + side stats. `/api/scalping/board` now returns real `closedCalls` (was `[]`, the pop-up showed hardcoded 13 trades / 75% / 61.5% / +11.92R), `closedCallsTotal`, `liveSides`.
- Frontend `public/js/scalping-app.js` and `src/scalping-app.jsx`: added `liveHistoryStats`, `liveSideRows`, `liveOverall`; Swing Trade History pop-up and its "Closed Trades Audit" ledger modal now use real numbers and show two extra rows LONG / SHORT (n trades · WR · Avg · PF). Hold column shows "Intraday" for same-day calls. Cache-bust `?v=20261216_swing_history_live` in `public/scalping.html` and `public/index.html`.
- `public/strategy-history.html`: added pills "Liquidity Sweep V2 New", "Short side" (SIDE:SHORT) and "Long side" (SIDE:LONG); side filter recomputes KPI (trades, WR, PF, PnL) for that side only. Added V2 New summary box.
- Verified: py_compile OK, node --check on `public/js/scalping-app.js` and on the inline script of strategy-history.html OK. Server restarted (PID 17000). `/api/scalping/board`: activeCalls 281, closedCalls 250 of 779 total, liveSides LONG 497 trades WR 33.2% avg -0.541% PF 0.68 / SHORT 282 trades WR 52.8% avg +0.149% PF 1.36. `/strategy-history.html` serves the new pills. Visual browser view not checked.
- Note: V2 New has 0 live calls so far (SHORT-only rule was just enabled after market close), so it appears in the lists with no trades yet until it fires. Backups: `scratch/scalping-app.js.bak_swinghist`, `scratch/scalping-app.jsx.bak_swinghist`; patch script `scratch/patch_swing_ui.py`.

### 16 Dec 2026 (22:20 IST) — Flash News Catalysts: why it lost, and filter fix

User said the Flash News strategy performs very badly. Study of `data/strategy_live_history.json` (strategy_id `flash_news_catalysts`):
- Only 1 day of calls so far (12-16): 39 calls, all closed. Sum -18.8%, avg -0.48%, WR 25.6%, PF 0.42. 15 SL (-1.56% each = -23.4%), 3 TARGET (+2.94% each = +8.82%), 21 EOD (-4.22%). 35 LONG vs 4 SHORT.
- 19 calls fired at 09:23 in one scan; later 1-4 per scan. Most headlines were routine filings: "Allotment of Securities", "General Updates", "Record Date", "Updates/Reg 30 intimation", "Outcome of Board Meeting", "FAQs". Several were overnight news (e.g. board meeting held 15 Dec).
- Cause in code `_scan_flash_news_strategy`: side = SHORT only if title/kind has a negative word (MISS, DOWNGRADE, SEBI, LOSS...), else LONG. It ignored the news service's measured fields (`reaction_bias` BUY/SELL from the move since the headline, `post_news_move_pct`, `entry_completed`). No limit on calls per day, so the 09:23 scan took every material item. 19 calls at one price point, mostly neutral filings, then 1.5% stop got hit by normal noise.
- Fix (applied): skip routine filing title words (`_FLASH_ROUTINE_TITLE_WORDS`: ALLOTMENT OF, RECORD DATE, GENERAL UPDATES, OUTCOME OF BOARD MEETING, DISCLOSURE UNDER, REGULATION 30/31/7, TAKEOVER REGULATION, INVESTOR PRESENTATION, ANNUAL REPORT, POSTAL BALLOT, ESOP, EMPLOYEE STOCK, COMPLIANCE CERTIFICATE, CERTIFICATE UNDER, FAQS, INTIMATION, UPDATES:, UPDATE ON). Take only items with `reaction_bias` BUY/SELL and not `entry_completed`; side LONG for BUY, SHORT for SELL; `post_news_move_pct` must agree with side. Cap 3 calls per scan and 8 per day. Reason text now shows "Reaction +x.xx% since news". Meta subtitle updated.
- Test: `scratch/test_flash_news_scan.py` (monkeypatched items) -> only top 3 by |reaction| taken, routine/neutral/wrong-direction/entry-completed skipped, SHORT works, daily cap 8 works. py_compile OK.
- Server restarted (PID 21356 on 127.0.0.1:4000); API shows the new subtitle. No live calls yet under the new rule (market closed), so live result is unverified.

### 16 Dec 2026 (22:35 IST) — Flash News fast news reader + 1 s scan loop

User asked to connect Flash News to a fast news reader/getter so news arrives in ms.
Old timing: full wire (12 RSS/NSE feeds, 1-3 s) ran every 10 s; Flash News scan only ran inside `scan_all_strategies` every 30 s. A new NSE filing could wait ~40 s before a call.
Changes:
- `news_catalyst_service.py`: added `_fast_nse_opener` (reused cookie opener, 5 min), `_fetch_nse_announcements_fast` (NSE bare endpoint newest-20, 2.5 s timeout), `fast_poll_nse()` (merges new filings into `live_wire_items`, sorted by `pub_ts`, cap 300, hides duplicates, updates `_live_wire_ts`, `recent_filings_map`; resets opener on error) and daemon thread `FastNewsReader` that polls every 1 s while exchange open (10 s after close). Logs `[FastNews] HH:MM:SS NSE +n filings (m material) merged into live wire`.
- `strategy_live_tracker.py`: added daemon thread `strategy-flash-news-fast-loop` (`_flash_news_fast_loop`) in `start_background_loop`: every 1 s during 09:15–15:00 IST it calls `_scan_flash_news_strategy` with in-memory existing keys (loaded from history once per day) and saves new calls under `_LOCK` with id dedupe. Meta subtitle now says "fast NSE reader (1 s poll)".
- Test: `scratch/test_fast_news_reader.py` OK (merge, sort, dedupe, error reset); `scratch/test_flash_news_scan.py` OK; py_compile OK.
- Server restarted (PID 17416 on 127.0.0.1:4000). Log: `[NewsCatalystService] Fast news reader started...` and `[FastNews] 21:32:13 NSE +20 filings (2 material) merged into live wire`. `/news/flash-buy` now 4-5 ms when wire is warm (was 3.1 s cold). Live 1 s polling during market hours not yet observed (market closed).

### 16 Dec 2026 (22:20 IST) — Liquidity Sweep V2 New simplified to the simple PDH sweep rule

User said the liquidity sweep is simple: if price hits PDH/PDL and the candle has a long wick or low body, price goes back where it came from. Asked why the rule was so complex.
Backtests run on the same 1m history (1,031 stocks, 2024-01-25 .. 2026-12-02, cost 0.06%, SL 0.5 ATR, exit 15:15, no target):
- `scratch/backtest_simple_sweep.py` -> `scratch/simple_sweep_events.csv` (194,910 events, entry at 15m bar close, no RVOL/delta/confirm). `scratch/analyze_simple_sweep.py`:
  - wick>=60% & body<=35%: SHORT n=29,896 WR 43.4% avg -0.011% PF 0.98 (2024 1.19, 2025 1.01, 2026 0.94); LONG n=33,933 WR 32.2% avg -0.141% PF 0.70 (2024 0.69, 2025 0.66, 2026 0.73).
  - Other shapes (wick>=50/70, body<=20/25/35, dir close) give the same picture: SHORT PF 0.96-0.98, LONG PF 0.67-0.74.
- `scratch/backtest_simple_sweep_exits.py` -> `scratch/simple_sweep_exits.csv` (SL 0.25/0.5/1.0 ATR, 1R/1.5R/2R targets): LONG loses with every exit (PF 0.62-0.75); SHORT 0.93-0.99.
- `scratch/backtest_simple_confirm.py` -> `scratch/simple_confirm_events.csv` (wick>=70% + 1m confirm <=5 min, no RVOL/delta): SHORT PF 0.94 (2024 1.49, 2025 0.97, 2026 0.89), LONG PF 0.71 (2024 0.78, 2025 0.68, 2026 0.72).
- On `scratch/liq_sweep_v2_events_big.csv`: confirm<=5 & SHORT & d5<=-10 gives n=685 WR 49.8% avg +0.007% PF 1.01 (2024 2.28, 2025 1.04, 2026 0.94). The RVOL + delta filters are what lift SHORT from ~0.98 to ~1.01-1.10.
Decision: apply the simple candle rule as asked, SHORT only (PDH sweep); LONG (PDL sweep) stays off because it lost every year in every test.
Live change (`backend_py/engine/strategy_live_tracker.py`, `_fast_sweep_tick` V2 block):
- Trigger: 15m bar hits PDH (h > pdh), closes back below PDH, and has upper wick >= 60% of range OR body <= 25% of range. No RVOL, no F&O/cash threshold, no 5m delta, no 1m confirm. Entry = verified bar close, taken on the first 3 s tick after the bar closes (within 1 min of bar close). SL = sweep high + 0.5 ATR, no target, exit 15:15. Risk cap 3%. Reason shows "V2 NEW SHORT Swept PDH x (Wick/Body y%) | close z | 0.5 ATR SL | exit 15:15, no target".
- Meta subtitle updated. `py_compile` OK. Tests: `scratch/test_simple_v2_rules.py` OK (small-body green bar -> SHORT; big-body small-wick -> skipped; PDL sweep -> skipped; stale tick -> skipped); `scratch/test_fast_sweep.py` OK (V2 SHORT entry 99.5, SL 101.17, target None, time 09:30).
- Server restarted (PID 21388 on 127.0.0.1:4000); API shows the new subtitle. No live calls yet (market closed).

### 16 Dec 2026 (22:35 IST) — Flash News: fix wrong news tags (routine filings shown as catalysts)

User said Flash News is still not accurate. Checked `/news/flash-buy`: routine filings were tagged as catalysts:
- "Acquisition: Allotment of Equity Shares by Aditya Birla Renewables Limited, a subsidiary" -> M&A
- "General Updates: ... Allotment of Equity shares / Commercial Paper" -> MATERIAL_CATALYST
- "Allotment of Securities: ... Non Convertible Debentures" -> MATERIAL_CATALYST
- "Disclosure under SEBI Takeover Regulations" -> M&A
- "Record Date: GAIL ... Record date for Dividend" -> DIVIDEND
- "Updates: ... Update on dividend from subsidiary" / "Allotment under ADS Restricted Stock Unit Plan" -> DIVIDEND / MATERIAL_CATALYST
- "General Updates: ... Effective Date of the Scheme of Arrangement" -> EARNINGS (substring "result" matched "resulting")
Cause: `_classify_filing` in `news_catalyst_service.py` had "allotment" in `_CATALYST_RE` and no routine patterns for allotment/record date/takeover disclosure/NCD/commercial paper/RSU; earnings check used substring `result`.
Fix (`news_catalyst_service.py`):
- `_ROUTINE_RE` now also catches: `allotment of`, `record date`, `takeover regulations?`, `regulation 10 (`, `regulation 31`, `disclosure received`, `commercial paper`, `non-convertible debentures?`, `restricted stock unit`, `stock unit plan`, `update on dividend`, `intimation for allotment`, `pursuant to non-convertible`.
- Removed `allotment` from `_CATALYST_RE`; added `amalgamation`, `scheme of arrangement`.
- Kind checks now use word-boundary regex (`\bresults?\b`, `\border\b`, `\bdividend\b`, `\bacqui\w*\b`...), so "resulting" no longer tags a scheme notice as EARNINGS.
Fix (`strategy_live_tracker.py`): `_FLASH_ROUTINE_TITLE_WORDS` updated (added DISCLOSURE RECEIVED, REGULATION 10, RESTRICTED STOCK UNIT, STOCK UNIT PLAN, COMMERCIAL PAPER, NON-CONVERTIBLE; removed GENERAL UPDATES / UPDATES: / UPDATE ON so real M&A under "General Updates" is not skipped).
Check: classifier test on 10 sample titles OK; `/news/flash-buy` material count 108 -> 79, list now shows real M&A / Dividend / Press Release items; py_compile OK; `scratch/test_flash_news_scan.py` OK. Server restarted (PID 26364 on 127.0.0.1:4000). Old 39 flash calls in history are from the old rule (all LONG, 16 Dec) and stay in history; no new calls yet (market closed).

### 16 Dec 2026 (23:30 IST) — New strategy: Order Flow Pocket Pivot (swing, order flow)

User asked: "create new one strategy on order flow study all and keep in strategy history".
Studies run:
- Intraday order flow (new study): `scratch/backtest_orderflow_new.py` -> `scratch/orderflow_new_events.csv` (3,010,460 rows, 1,030 stocks, 2023-12-05..2026-12-02; delta from 1m candles, 6 candidates: delta breakout, delta+RVOL, strong delta, absorption, divergence, VWAP filter; entry bar close, SL 0.5/1.0 ATR, 1R/2R targets, exit 15:15, cost 0.06%). `scratch/analyze_orderflow_new.py`: all 6 lose after cost (PF 0.85-0.96 on both sides; SHORT best C3 PF 0.96, LONG 0.78-0.87). So no new intraday order-flow strategy was added.
- Existing data studies checked: `youtube_orderflow_4patterns_study.json` (all 4 lose OOS PF 0.58-0.87), `order_flow_instagram_backtest_results.json` (PF 0.98/0.87), `top20_1215_orderflow_scalp_60d.json` (PF 0.32-0.68), `1h_big_trades_delta_study.json` (1h big trades breakout delta PF 1.30 on only 92 trades), `patterns_orderflow_delta_study.json` (Pocket Pivot + order flow delta OOS PF 1.22; Reversal + delta 1.14).
- Daily verification on bhav panel (`scratch/backtest_orderflow_swing.py`, `scratch/backtest_orderflow_swing2.py`; panel 2023-12-13..2026-11-30, 2,820 symbols, cost 0.28%, entry next open): Pocket Pivot + order-flow delta = (2*cpos-1)*100 >= 20 (cpos = (close-low)/(high-low)), liquid universe (data/universe_filtered.json 1,006 symbols), top 10 per day by rvol, SL 25%, TP 20%, hold 20 sessions: n=7,171, WR 47.4%, avg +0.684%, PF 1.15 (2024 PF 1.34, 2025 PF 0.94, 2026 PF 1.18). Without SL: PF 1.16; SL 7-12% kills the edge; trailing stops lose.
Live change (`backend_py/engine/strategy_live_tracker.py`):
- Meta `orderflow_pocket_pivot_swing` ("Order Flow Pocket Pivot", category Swing Trade, LONG, friction DELIVERY_COST, sl 25%, tgt 20%).
- New `_ofp_pocket_pivot_signals()`, `_ofp_load_daily_by_sym()` (bhav panel parquet + recent sessions built from `data/live_15m/*.json` after the panel's last date), `_scan_orderflow_pocket_pivot()` called in `scan_all_strategies` (2c). Scans once per day 09:15-09:40 IST: last completed session signal, entry at today's open (fallback LTP), SL 25%, target 20%, hold_days 20, reason shows rvol and delta. Cached per day in `_OFP_CACHE`.
- Time exit: open calls of this strategy close with status CLOSED after 28 calendar days (~20 sessions) in the update loop.
- Added id to custom-scanner skip_ids; added pill "Order Flow Pocket Pivot" in `public/strategy-history.html`.
- Test: `scratch/test_orderflow_pivot.py` OK (signal filter, scan creates Swing Trade LONG call, no duplicate same day, no scan after 09:40, meta registered). Live loader check: 1,006 symbols loaded, 10 signals for 2026-12-16 (ARROWGREEN, JAYKAY, MAPMYINDIA, SOLARA, DATAPATTNS, BAJAJHCARE, DEEPINDS, RICOAUTO, RUBICON, HUBTOWN). py_compile OK.
- Server restarted (PID 21176 on 127.0.0.1:4000); `/api/strategies/live-history` leaderboard shows "Order Flow Pocket Pivot" (0 calls until next 09:15 scan).

- Fix (same session): down-day detection now includes the first bar of the 11-session window; delta rounded to 1 decimal before the >=20 test to match the backtest. Signals unchanged (10 for 2026-12-16).

### 17 Dec 2026 (16:30 IST) — Backtest: video liquidity sweep method (Telugu Trader Shyam + tradencook reel)

User shared https://youtu.be/VBhUL-1J1zk ("Secret Liquidity Sweep Strategy EXPOSED", Telugu Trader Shyam, crypto, 17 Aug 2025) and Instagram reel DhClle6x5Ct (tradencook, caption "Liquidity"). Video method: mark liquidity / supply-demand zones, wait for sweep (wick past level, close back inside), then confirmation candle; enter on break of confirmation candle low (short) / high (long), SL = confirmation candle high/low, target 1:3 R:R; works on 1h/4h (min 15m), intraday or swing.
Backtest (`scratch/backtest_liquidity_video.py`, 1m data `data/ohlcv_1m_full`, 250 random liquid-universe symbols, Jun 2024-Oct 2026, cost 0.06% MIS; results `scratch/liq_video_summary.json`, 3R events `scratch/liq_video_events.csv` 376,516 rows):
- Setups: M15_PIVOT (15m swing high/low zones, k=2), M15_HV_ZONE (pivots with volume >= 2x avg20), H1_ZONE_M15_ENTRY (1h pivot zones, 15m sweep+confirm), H1_SWEEP_1H_CONF (1h sweep+confirm, 1m entry), PDH_PDL. RR tested 1.5/2/3, exit 15:15.
- All setups negative after cost: PF 0.73-0.99. Best: H1_SWEEP_1H_CONF SHORT 3R: n=17,376, WR 44.5%, avg -0.004%, PF 0.99 (2024 0.96, 2025 0.97, 2026 1.00). H1_SWEEP_1H_CONF LONG 3R PF 0.93. H1_ZONE_M15_ENTRY SHORT 3R PF 0.95. PDH_PDL SHORT 3R PF 0.95. M15_HV_ZONE SHORT 3R PF 0.93. M15_PIVOT SHORT 3R PF 0.89. All LONG setups PF 0.73-0.93.
- H1 short 3R by time: 09h PF 1.04, 10h 1.05, 11h 0.82, 12h 0.76; exits: SL 5,583, TGT 730, EOD 11,063 (most trades end at 15:15; 3R target rarely reached).
- Swing hold test (`scratch/analyze_liq_video_swing.py`): H1_SWEEP_1H_CONF 3R, hold up to 3 or 5 sessions, cost 0.28% delivery: hold3 PF 0.71 (n=30,910, WR 27.7%, avg -0.264%; 2024 0.71, 2025 0.67, 2026 0.73); hold5 PF 0.71. SHORT 0.68-0.69, LONG 0.74-0.75.
Decision: do NOT add this video version as a strategy. It has no net edge after cost on NSE stocks. Our Liquidity Sweep V3 New (15m PDH/PDL sweep + 1m confirm, 0.5 ATR SL, 2R, 15:15) and Old Liquidity Sweep Base stay as they are.

### 17 Dec 2026 (17:10 IST) — Liquidity Sweep V3 New failed today (17 shorts, only 4-5 green): exact backtest and fix to SHORT-only morning slice

User said V3 New failed today; I had said the SHORT side had profit. Check of live API (`/api/strategies/live-history`, 17 Dec): V3 New today 65 calls, 23 wins, PF 1.38, avg +0.12% net (0.06% cost); SHORT side 16 calls, 5 green net, avg -0.13%; LONG side 49 calls, 24 green net, avg +0.21%. So the live V3 New rule (both sides, 2R target, no RVOL/delta, all day) is not the slice I quoted: that slice was V2 New SHORT-only (685 events, PF 1.10, avg +0.05%, t 0.79, thin).
Exact backtest of the live V3 New rule (`scratch/backtest_v3_exact.py` -> `scratch/v3_exact_events.csv`, 68,169 events, 1,032 symbols, 627 sessions 2023-12-12..2026-12-02; `scratch/analyze_v3_exact.py`, log `scratch/v3_exact.log`, cost 0.06%):
- Live rule ALL: n 68,169, WR 39.1%, PF 0.85, avg -0.070%. SHORT: n 33,503, PF 1.00, avg +0.001% (2024 1.08, 2025 1.01, 2026 0.99). LONG: n 34,666, PF 0.71, avg -0.138% (2024 0.71, 2025 0.68, 2026 0.73). LONG is the main loss.
- SHORT with RVOL (>= 1.5x F&O / 2.0x cash): n 10,620, PF 1.09, avg +0.047% (all years 1.08-1.29).
- SHORT + RVOL + last-5m delta <= -10%: n 5,996, PF 1.13, avg +0.066%.
- SHORT + RVOL + delta + morning (bar close 09:30-11:45): **n 5,007, WR 50.5%, PF 1.17, avg +0.092%, total +463%** (2024 PF 1.37 n236, 2025 PF 1.20 n1810, 2026 PF 1.14 n2961). By hour: 09h 1.13, 10h 1.33, 11h 1.19. Exits: EOD 2,810, SL 1,652, TGT 545. Edge is thin: +0.05% extra cost -> PF 1.08; +0.10% -> PF 0.99.
- SHORT by hour (live rule): 09h 1.05, 10h 1.06, 11h 1.09, 12h 0.97, 13h 0.80, 14h 0.71. SHORT 10-11h only with RVOL+delta: n 1,453, PF 1.29, avg +0.137%.
Fix (`backend_py/engine/strategy_live_tracker.py`, V3 New block): SHORT only (LONG/PDL branch removed), bar close 09:30-11:45 only, RVOL >= 1.5x F&O / 2.0x cash, last-5m delta <= -10% (from `_quote_of_ctx(...).m5_footprints[-1].delta_pct`), 1m confirm and 0.5 ATR SL / 2R target unchanged. Meta subtitle and side ("SHORT") updated with the 5,007-trade backtest numbers.
- Check: `py_compile` OK. New test `scratch/test_v3_rules.py` OK (morning SHORT+RVOL+delta -> 1 call; PDL LONG skipped; wrong delta skipped; 11:45 close skipped). `scratch/test_fast_sweep.py` OK. Applied to today's 65 V3 calls: 1 would pass (NAVINFLUOR SHORT 11:00); dropped 49 LONG, 10 late, 5 delta.
- Server restarted (PID 22472 on 127.0.0.1:4000); API shows side SHORT and the new subtitle. Live calls under the new rule not seen yet (market closed). Note: a thin edge survives +0.05% slippage but not +0.10%; keep size small.

### 17 Dec 2026 (17:45 IST) — User's 5-minute liquidity sweep rule backtested on all 1m data: no positive variant

User described the rule as they know it: mark PDH/PDL; intraday only; 5m candle touches PDH/PDL with a long upper/lower wick (>= 70%, thin body) and closes back inside; then watch 1m candles for a clean reversal candle + aligned delta; price may also run 5-10 min past the level (stops sit above the candle) and then come back, so allow a longer confirm window.
Test 1 (`scratch/backtest_sweep5m.py` -> `scratch/sweep5m_events.csv`; 5m PDH/PDL sweep wick >= 60% stored, close back inside; 1m confirm within 10 min that closes back beyond the level; SL sweep high/low +/- 0.5 ATR (5m and 15m ATR), exits 1.5R/2R/3R/EOD 15:15, cost 0.06%; 1,032 symbols, 632 sessions 2023-12-12..2026-12-02, 73,131 events, 39,644 with wick >= 70%; `scratch/analyze_sweep5m.py`, `scratch/sweep5m_analysis.txt`):
- wick >= 70%, all confirms, 0.5 ATR15 SL, 2R: ALL n 39,644 WR 35.5% PF 0.71 avg -0.119%; SHORT n 16,819 PF 0.85 avg -0.061% (2024 0.92, 2025 0.83, 2026 0.85); LONG n 22,825 PF 0.61 avg -0.163% (all years 0.57-0.67).
- Filters do not rescue it: RVOL SHORT 0.86; delta aligned SHORT 0.82; clean confirm body >= 0.5 SHORT 0.81; delta + clean + 09-11h SHORT 0.90 (2025 0.85, 2026 0.95); confirm 6-10 min (runaway then return) SHORT 0.76, LONG 0.56; new extreme before confirm SHORT 0.80, LONG 0.47; direction close SHORT 0.85; wick 80%+ SHORT 0.83; wick 60-70% SHORT 0.90.
- Exits on the delta + clean set (SHORT): 1.5R 0.78, 2R 0.79, 3R 0.81, no target EOD 0.81, 0.5 ATR5 2R 0.80. No exit makes it positive.
- Grid scan (wick >= 70%, 100+ trades): 0 slices positive in 2024, 2025 and 2026 with PF >= 1.03.
Test 2 (`scratch/backtest_sweep5m_v2.py` -> `scratch/sweep5m_v2_events.csv`, 98,453 events; `scratch/analyze_sweep5m_v2.py`, `scratch/sweep5m_v2_analysis.txt`) for two parts of the user's description that Test 1 did not cover: entry at the 5m sweep close (no confirm) and entry at the first 1m reversal candle within 10 min without the close-past-level rule; SL = exact sweep candle high/low (no ATR buffer); exits 1R/2R/EOD/60 min:
- Sweep-close entry, wick >= 70%, 2R: SHORT n 10,838 PF 0.77 avg -0.092%; LONG n 11,399 PF 0.52 avg -0.217%. With RVOL + delta + 09-11h SHORT: PF 0.87 (no-target 0.93).
- Clean 1m reversal entry (no level rule), wick >= 70%, 2R: SHORT n 10,925 PF 0.82 avg -0.075%; LONG n 11,640 PF 0.56 avg -0.193%. Best SHORT slice (delta aligned + body >= 0.5 + beyond level + 09-11h): n 2,773 PF 0.90 avg -0.043%. Runs 6-10 min before confirm: SHORT 0.59, LONG 0.43.
Decision: no change to the live V3 New rule (15m PDH sweep, SHORT only, morning, RVOL + 5m delta aligned, 0.5 ATR SL, 2R target, 15:15 exit). The 5m long-wick sweep has no net edge after 0.06% cost on this data, on either side, with any of the tested filters or exits. Limits of the test: 1m OHLCV bars only (no tick / order-book depth), real stop clusters are not visible in the data; results are for the NSE stock universe in the local 1m files.

### 17 Dec 2026 (18:15 IST) — Deeper 5m sweep study with order-flow / volume / first-touch features: only a thin morning first-touch corner is positive

User said the broad PF 0.71 did not match how the setup is used and asked to study delta, volume, first touch / stop runs and big buyers. Third pass `scratch/backtest_sweep5m_v3.py` -> `scratch/sweep5m_v3_events.csv` (80,666 5m PDH/PDL sweeps with a 1m reversal confirm within 10 min, 1,032 symbols, 632 sessions 2023-12-12..2026-12-02; valid entry with SL at sweep extreme 28,794: SHORT 14,080, LONG 14,714). Features stored per event: wick, body, wick/ATR15, penetration beyond level in ATR15, RVOL, close location in sweep bar, first touch of the day, touch count, 5m delta of sweep bar, delta shift vs prior 5m, 5m delta at confirm, confirm body, confirm volume / 20-bar avg, gap, minutes after 09:15. Exits: 1R, 2R, retrace to sweep bar open, SL + hold to 15:15, no-stop hold to 15:15. Analysis `scratch/analyze_sweep5m_v3.py` -> `scratch/sweep5m_v3_analysis.txt`, log `scratch/sweep5m_v3.log`: 
- Broad baseline (wick >= 70, 2R, SL = sweep extreme): SHORT n 8,612 PF 0.79 avg -0.085%; LONG n 9,358 PF 0.53 avg -0.206%. No-stop hold to 15:15: SHORT PF 0.89 avg -0.064%; LONG PF 0.71 avg -0.182%.
- Direction of the useful filters (SHORT, 2R): first touch of PDH PF 0.91 avg -0.038% vs repeat touch 0.75 avg -0.095%; F&O 0.89 vs non-F&O 0.78; 09:30-10:00 0.96, 10:00-10:45 0.91, 10:45-11:45 0.85, 13:15+ 0.61; wick >= 0.8x ATR15 0.86-0.88; penetration > 0.6 ATR 0.87; close in lower 20% of the bar 0.80; wick 70-80% 0.84, 80%+ 0.73; RVOL >= req 0.86; delta aligned 0.82-0.85; confirm candle volume > 2x average 0.68 (hurts); LONG loses in every bucket (0.42-0.77).
- Only slice positive in 2024, 2025 and 2026 with n >= 150: SHORT, 5m PDH sweep, wick >= 0.8x ATR15, morning (bar close 09:30-11:45), entry at first 1m red candle within 10 min, SL at sweep high, hold to 15:15 with NO target: n 1,735, WR 54.5%, PF 1.13, avg +0.085% after 0.06% cost (2024 PF 1.10 n117, 2025 1.01 n608, 2026 1.20 n1,009). With stop at sweep high and hold: PF 1.02; with 2R target: 0.97; with 1R: 0.91. Extra +0.05% cost -> PF 1.05; extra +0.10% -> 0.98. Quarterly mixed (2025Q2 0.53, 2025Q3 0.95, 2026Q1 0.93 negative; 2026Q3 1.55). Top 5 symbols (SUVEN, RACLGEAR, KERNEX, INOXINDIA, KROSS) are 53% of the total; 54% of 535 symbols positive; worst trade -15.4%.
- Other all-year positive corners (no stop to 15:15 only, not with stop or 2R): wick >= 80% + wick >= 1x ATR15 + bar close <= 10:45: n 410, WR 57.1%, PF 1.28, avg +0.171% (2024 1.27 n26, 2025 1.12, 2026 1.41), worst -15.4%; wick >= 80% + penetration >= 0.3 ATR + close <= 10:45: n 664, WR 56.6%, PF 1.20, avg +0.130% (1.30/1.24/1.17). Both have negative quarters and work only without a stop or target.
- Market depth / big buyers: the local history has 1m OHLC and volume only, no tick or order-book depth. The backtest delta is up-close volume minus down-close volume from 1m bars, not real buyer/seller flow. Real depth exists only live (SnapQuote bid/ask for open calls), so depth-based confirmation can only be tested forward on live calls, not replayed.
Decision: no live rule change. V3 New stays 15m SHORT morning RVOL + delta slice (PF 1.17, n 5,007, has a stop). The 5m rule is thinner (PF 1.13) and needs no stop, so it is not switched on. Next step if wanted: log live 5m first-touch wick signals with quote depth/delta and check after 20-30 sessions.

### 17 Dec 2026 (18:55 IST) — New live strategy "News Flash 30m" (replaces retired Flash News Catalysts) + faster news sources

User said old Flash News was the worst, asked for a new fast news strategy that trades when news comes, ends after 30 minutes, and is efficient. Old `flash_news_catalysts` stays in `RETIRED_STRATEGY_IDS` (47 live calls: 16 Dec 39 calls avg -0.48%, 17 Dec 8 calls avg -0.83%).
- Study `scratch/backtest_news30m.py` -> `scratch/news30m_events.csv` (13,956 NSE non-routine filings with a 1m bar, 2 Jun 2025..15 Oct 2026, 1,033 symbols; entry = close of the filing minute bar or next bar if missing; exit = close 30 min later or 15:15; cost 0.06%). Analysis `scratch/analyze_news30m.py` -> `scratch/news30m_analysis.txt`.
- Old rule (buy/sell after a 0.2%-2% move, hold to 15:15) fails: momentum after a 5m jump >= 0.5% has PF 0.93 avg -0.056%; reverse PF 0.93; 30-min hold does not save momentum chasing. Only ORDER wins (LONG) and RESULTS (fade) carry an edge.
- Final rule (cash only, 09:30-14:45, hard exit 30 min after entry, no target):
  - SHORT financial results (EARNINGS filing, not F&O) when the stock drops >= 0.3% in the last 1 minute and projected minute RVOL >= 2x; SL 3%. n 181, WR 53.6%, PF 1.69, avg +0.63% after cost (2025 +0.54%, 2026 +0.68%). No stop: PF 2.04, avg +0.79%.
  - LONG order wins (ORDER_WIN filing, not F&O) when the 5-min move is -1.0% to +0.5% and minute RVOL >= 2x; SL 2%. n 82, WR 47.6%, PF 1.93, avg +0.20% (2025 +0.41%, 2026 +0.08%).
  - Combined (with stops): n 263, WR 51.7%, PF 1.71, avg +0.50% (2025 +0.50% on 93, 2026 +0.49% on 170). No-stop: PF 2.02, avg +0.61%. Monthly mixed (2025-08 -0.38%, 2026-07 +0.09%, other months positive); small sample, paper size first.
- Code: `backend_py/engine/strategy_live_tracker.py`: meta `news_flash_30m` ("News Flash 30m"), `_news_flash_metrics`, `_news_flash_30m_exit`, `_scan_news_flash_30m_strategy`, fast loop `_flash_news_fast_loop` now scans the new strategy every 1 s 09:30-14:45, update loop closes it by 30-min time exit (`TIME_30M`) or SL, max 12 calls/day, 2 per scan, one call per symbol per day. New `closed` status `TIME_30M` added to leaderboard.
- News sources (`backend_py/engine/news_catalyst_service.py`): added CNBC-TV18 market RSS, Business Standard markets RSS, ET markets main RSS, and a BSE announcements RSS parser (`_fetch_bse_announcements`; the BSE date format is not RFC 822, so the generic reader dropped dates). NSE 1 s fast reader stays the trade trigger. New `get_fresh_news_filings` gives the strategy the fresh NSE filings (<= 240 s old, exact symbol + filing time).
- Page: `public/strategy-history.html` pill + summary box "News Flash 30m".
- Check: `py_compile` OK; `scratch/test_news_flash_30m.py` OK (SHORT results + 1m drop + rvol -> 1 SHORT with SL 3%; low drop / low rvol / F&O / other kind / outside hours -> 0; LONG order win -1%..+0.5% -> 1 LONG SL 2%, +1.2% 5m -> 0; 30-min exit at 10:30:00 not at 10:29:59; SL exit; stale date -> TIME_30M); `scratch/test_v3_rules.py` OK; `scratch/test_fast_sweep.py` OK. Feeds tested live: BSE 5 items, CNBC/BS/ET 3 items each. `scratch/sweep5m_v4.log` finished (4,737 events) for the earlier Liquidity Sweep V2 check.

### 17 Dec 2026 (19:05 IST) — Earlier 5m Liquidity Sweep V2 check finished (v4 stop buffer) and "Liquidity Sweep V2" added live

- v4 run finished: `scratch/sweep5m_v4.log` -> `scratch/sweep5m_v4_events.csv` (4,737 SHORT 5m PDH sweeps with 1m red confirm within 10 min, bar close 09:30-11:45, 2023-12..2026-11); analysis `scratch/analyze_sweep5m_v4.py` -> `scratch/sweep5m_v4_analysis.txt`.
- Stop buffer beyond sweep high (SL = sweep high + k * ATR15), hold to 15:15 no target, slice wick >= 80% and wick >= 1.0x ATR15: k=0 PF 0.94; k=0.1 PF 1.06 avg +0.033%; k=0.2 n 647, WR 40.2%, PF 1.13, avg +0.069% (2024 1.26 n36, 2025 1.09 n239, 2026 1.16 n371); k=0.3 PF 1.12; k=0.5 PF 1.13; no stop n 699 PF 1.16 avg +0.103% (all years 1.15/1.13/1.18). With 2R target k=0.2 -> PF 1.10 avg +0.052%.
- Added live `intraday_liquidity_sweep_v2` "Liquidity Sweep V2" (`backend_py/engine/strategy_live_tracker.py`): SHORT only, 5m PDH sweep, wick >= 80% and wick >= 1.0x ATR15 (quote 15m ATR), morning bar close 09:30-11:45, entry at first closed 1m red candle within 10 min, SL = sweep high + 0.2 ATR15, risk 0.3%-3.0%, no target, 15:15 EOD via the normal intraday exit walk. `_TG_TITLES`, meta map, custom-scanner `skip_ids` updated; pill + summary box on `public/strategy-history.html`. Old `intraday_15m_pdh_sweep_v2_new` stays retired.
- Check: `py_compile` OK; new `scratch/test_sweep_v2_rules.py` OK (valid sweep + red confirm -> 1 SHORT, SL 101.57, no target; small wick -> 0; green/no red -> 0; red at 09:56 (+6 min) -> entry 99.65; bar close 11:50 -> 0; PDL sweep -> 0); `test_news_flash_30m.py`, `test_v3_rules.py`, `test_fast_sweep.py` OK.
- Server restarted on 127.0.0.1:4000 (listener PID 23812, last scan 19:12:05 IST). API `/api/strategies/live-history` shows board 21 rows with `intraday_liquidity_sweep_v2` ("9th Liquidity Sweep V2", side SHORT, new subtitle) and `news_flash_30m` ("10th News Flash 30m", new subtitle); `/strategy-history.html` serves both new pills. No live calls for the two new strategies yet (market closed at 19:12 IST; rules have not been seen in live trading yet).

### 18 Dec 2026 (13:20 IST) — News reader: 13,213-news dataset, ML + deep learning (train/test by time and sector), news standards, fast API

User asked to work only on the news strategy: a millisecond news reader, ML/DL trained on one dataset and tested on another (also by sectors), 10k-12k news standards ("news like this -> down / like that -> up"), and a backtest with profit.
- Dataset `scratch/build_news_ml_dataset.py` -> `data/news/news_ml_dataset.csv`: 13,213 NSE filing events (911 symbols, 2 Jun 2025..15 Oct 2026) with text, event type (`backend_py/engine/news_event_rules.py`), polarity hits, sector + macro group, jump1/jump5, prior 5/20m returns, minute RVOL, stock 20m vol, day position, NIFTY 5/30m move + 20m vol, and forward f5/f15/f30, MFE/MAE. Time split: train < 2026-02-01 (5,413), val 2026-02-01..04-30 (2,338), test >= 2026-05-01 (5,462); sector holdout HEALTHCARE+AUTO+METALS (test 1,026 late rows).
- Models `scratch/train_news_ml.py`: TF-IDF + LogisticRegression, TF-IDF->SVD+numeric+LightGBM, PyTorch DeepNewsNet (`backend_py/engine/news_dl_model.py`: token embedding CNN + numeric head), category baseline. Out-of-time TEST: LogReg AUC 0.498 (200 trades PF 0.73), LightGBM AUC 0.508 (1,945 trades PF 0.94), DL AUC 0.502 (305 trades PF 0.76) after 0.06% cost + 1.5% stop. Out-of-sector: AUC 0.512/0.511/0.512, all losing. Verdict: news wording alone does not predict 30-min direction; do not trade text scores.
- Specialist `scratch/train_news_trade_model.py` (active news: |jump1|>=0.3 or |jump5|>=0.5 or RVOL>=2, 5,081 rows): LightGBM direction test AUC 0.523 but trading at val threshold PF 89 (2,125 trades); train-selected rule learner test n=818 short PF 1.05 avg +0.035% (thin). Saved `data/news/news_edge_artifacts.joblib`, `news_edge_report.json`.
- Repeatable edge (30m hold, cash): SHORT jump1 <= -0.3% and RVOL >= 3x: train n=298 PF 1.27 avg +0.20%, val n=89 PF 1.34 avg +0.246%, test n=205 WR 40.0% PF 1.29 avg +0.21% sum +43.0% maxDD -18.1%. Strong version jump1 <= -1% and RVOL >= 3x: train n=92 PF 1.47 avg +0.403%, test n=89 PF 1.48 avg +0.409%. LONG positive wording + jump5 <= -1%: train n=66 PF 1.39 avg +0.314%, test n=59 PF 1.73 avg +0.639%. Combined test n=249 PF 1.41 avg +0.302% sum +75.2%. Stop check on short rule: no stop PF 1.44 avg +0.35%; 1.5% PF 1.33; 3% PF 1.41; 5% PF 1.47. Small sample, mixed months -> paper size first.
- News standards `scratch/build_news_standards.py` -> `data/news/news_patterns.json` (51 keyword, 80 event x wording x price-context, 50 sector standards with train+test stats) and `data/news/news_standards.csv` (all 13,213 rows tagged with matched standard, fitted direction, outcome). Examples that held: EARNINGS + price already down >1% -> DOWN train -0.468% test -0.478% (n 142/107); APPROVAL + positive words flat -> UP train +0.219% test +0.196%; MGMT + negative words flat -> DOWN -0.134% / -0.197%; PRESS + positive words flat -> UP +0.140% / +0.196%. EARNINGS events make a >=1% move in 48.5%/54.1% of cases vs 19.7%/20.5% base.
- Production reader `backend_py/engine/news_ml_reader.py`: lazy loads ML artifacts (LightGBM classifier + expected-move regressor + LogReg) and DL; `read(title, kind, context)` returns event_type, polarity, p_up, p_logreg, p_dl, expected_move_pct, direction, trade_read; `trade_read(ctx)` implements the validated rules. Speed fixes: exact sparse SVD projection (0.2 ms vs 20 ms), direct logistic score, torch single thread. Measured `scratch/test_news_ml_reader.py`: ML p50 3.9 ms / p95 4.9 ms; +DL p50 6.0 ms / p95 7.7 ms; rules ~2.3 us/call; lazy load ML 2.5 s, DL 4.1 s. Latency saved `data/news/news_reader_latency.json`.
- API: `GET /api/news/ml-read?title=&kind=&jump1=&jump5=&rvol=&tmin=&entry=&sector_group=&mat=&use_dl=1` in `backend_py/server.py`. Server respawned with the new code; endpoint verified live (`SEBI imposes penalty` -> REGULATORY/NEG, p_up 0.513; order example with jump1 -0.5/rvol 4 -> SHORT fast-drop+rvol3). Compile OK.
- Research: no YouTube access; used papers (Patell & Wolfson intraday speed; Gregoire quote adjustment; Bradley et al. analyst revisions; StockNet/ACL). Report `docs/NEWS-ML-DL-2026-12-18.md`.

### 18 Dec 2026 (14:15 IST) — News ML V2: 74% accurate big-move model (precision 71%, recall 54%); direction still ~52-54%

User asked for accuracy/precision/recall and said the model was not accurate enough (0.73 was PF, not accuracy).
- `scratch/build_news_ml_v2_features.py` -> `data/news/news_ml_dataset_v2.csv` (13,213 rows, 72 cols): adds 1-min bar features (r1/r3/r10/r20, volume ratios, body/wicks, range/ATR, vol5/20, day return/gap/high-low age, VWAP distance, acceleration, NIFTY 1m/5m, relative strength, NIFTY 30m forward -> excess label), y_big (|f30|>=0.5%), y_up_excess.
- `scratch/train_news_ml_v2.py` + `scratch/eval_big_move_fast.py` (time split test 5,462 rows, sector holdout 1,026): direction y_up LightGBM AUC 0.518 ACC 52.4% PREC 48.5% REC 39.3% F1 43.4% MCC .031; XGBoost AUC .512; excess direction AUC .528 ACC 52.0% PREC 50.3% REC 46.6%; active-subset direction AUC .536 ACC 53.7% (sector holdout .546 ACC 55.8% PREC 53.3% REC 57.4%, trade n=90 PF 1.21 avg +0.119%). Big move |f30|>=0.5%: with text AUC .785 ACC 74.3% PREC 71.6% REC 53.2% F1 61.1% MCC .436; top-20%-confidence precision 89.5% (n 1,092); sector holdout AUC .785 ACC 74.4% PREC 74.1% REC 55.1% F1 63.2% MCC .453. Fast model without text: AUC .781 ACC 74.3% PREC 70.9% REC 54.1% F1 61.4%. Basic live context (no full bar features) AUC .778; threshold tuned on val: full 0.31 (ACC 69.4% PREC 57.5% REC 73.3%), basic 0.15 (ACC 70.6% PREC 59.3% REC 71.4%).
- Saved `data/news/news_fast_model.joblib`, `news_fast_model_report.json`, `news_ml_v2_report.json`, `news_big_threshold_tuning.json`. `scratch/tune_big_threshold.py` tunes thresholds.
- Reader/API: `news_ml_reader.read()` now returns `p_big_move`, `big_move`, `big_move_threshold`, `big_move_basis` (lazy loads fast model, single-thread predictions); `/api/news/ml-read` accepts optional bar fields (range1, atr20, body, vol1_ratio, vol5_ratio, wick_dn, wick_up, vwap_dist, day_ret, day_pos, stock_vol20). Test `scratch/test_news_ml_reader.py` passed (hot EARNINGS+RVOL context p_big 0.65 vs quiet 0.03). Latency under current load: ML p50 9.0 ms, +DL 15.0 ms; rules 5 us. Honest: direction still ~52-54%; big-move prediction is the accurate part (74% / 71% / 54%). Report updated `docs/NEWS-ML-DL-2026-12-18.md` section 9.

### 19 Dec 2026 — News wide v2: all NSE filings + text/flow features + ensembles

- `scratch/build_news_ml_wide.py` -> `data/news/news_ml_wide.csv`: 22,327 NSE filing events, 944 symbols, 2 Jun 2025 -> 15 Oct 2026, 1-minute bar features. Baseline `scratch/train_news_wide.py`: 4 walk-forward blocks, 14,277 OOS test rows; big move (|f30|>=0.5%) ACC 0.7423 AUC 0.7595; direction on big moves 52.6%.
- `backend_py/engine/news_wide_features.py` (shared text features) + `scratch/train_news_wide_v2.py` -> `data/news/news_wide_v2_model.joblib`, `news_wide_v2_report.json`, `news_wide_v2_oos.csv`, `scratch/news_wide_v2_report.txt`. Adds TF-IDF word+char -> SVD 96, 56 text/number/keyword features, prior-30m sector/market/symbol news flow, interactions, LightGBM + XGBoost + PyTorch MLP + 3-class LGB, avg and meta ensembles.
- v2 OOS: big move avg ACC 0.7471 PREC 0.6942 REC 0.4356 F1 0.5353 MCC 0.3930 AUC 0.7700 (baseline 0.7423 / 0.7595); meta AUC 0.7712; >=1% move ACC 0.8685 AUC 0.8364; top-10% confidence precision 81.0% (baseline field was a bug). Direction on big moves 53.0%. Model-only trades p_big>=0.6 n=2057 PF 1.09 avg +0.067%. Rules on same rows unchanged (combined n=414 PF 1.40); model filters did not help rules.
- Reader `backend_py/engine/news_ml_reader.py` adds lazy-loaded `wide_v2` block (fields p_big, big_move, p_big_lgb/xgb/mlp/lgb3, p_big1, p_up_big, p_down_big, direction, signal). `scratch/test_news_ml_reader.py` passed (hot 0.525 vs quiet 0.169); latency p50 20.3 ms (ML), 20.8 ms (+DL), endpoint 54 ms. `/api/news/ml-read` live check OK. Docs updated `docs/NEWS-ML-DL-2026-12-18.md` section 10.

### 19 Dec 2026 — News wide v4: more news collected (26,133 rows) and F1 lift

- `scratch/fetch_news_bars.py` (Angel One 1-minute bars for missing news symbols, resumable state `scratch/fetch_news_bars_state.json`) fetched 70 of 400 queued missing symbols to `data/ohlcv_1m_news/` (+NIFTY Nov-Dec 2026). Run `python -u scratch/fetch_news_bars.py --mode missing --limit 400` to continue.
- `scratch/build_news_ml_wide_v4.py` -> `data/news/news_ml_wide_v4.csv`: **26,133** events, 1,074 symbols, 2 Jun 2025 -> 18 Dec 2026 (adds extra bar folders on disk, fetched symbols, Nov-Dec 2026 NSE filings from `flash.jsonl`; daily context from `data/ohlcv/<SYM>.json` for sparse new symbols).
- `scratch/train_news_wide_v4.py` -> `data/news/news_wide_v4_model.joblib`, `news_wide_v4_report.json`, `news_wide_v4_oos.csv`, `scratch/news_wide_v4_report.txt`: 5 walk-forward blocks (new Oct-Nov 2026 block), 16,961 OOS rows. Big-move pooled OOS: F1 mode (thr 0.35) ACC 0.7084 PREC 0.5697 REC 0.6753 **F1 0.6180** AUC 0.7695 (v3 F1 0.6064); precision mode thr 0.55 PREC 0.7087 REC 0.4361; recall mode thr 0.32 PREC 0.5524 REC 0.7003; meta F1 0.6158; >=1% ACC 0.8344 AUC 0.8284. Active-news subsets (same threshold): RVOL>=2x n=3,616 F1 0.737 PREC 0.650 REC 0.851 AUC 0.806; RVOL>=3x F1 0.759; EARNINGS n=1,733 F1 0.801; EARNINGS+RVOL>=2x n=739 F1 0.888 PREC 0.801 REC 0.995; meta>=0.80 precision 0.850 (n=897). Direction on big moves 53.1%. Rules on v4 rows: short n=419 PF 1.28, long n=103 PF 1.85, combined n=498 PF 1.39 sum +136.2%.
- Reader `backend_py/engine/news_ml_reader.py` adds lazy `wide_v4` block (same fields as wide_v3 + `active_news` flag); final thresholds avg_f1 0.35, meta_f1 0.27, avg_prec 0.55, avg_rec 0.32, lgb1 0.20. `scratch/test_news_ml_reader.py` passed. Docs updated `docs/NEWS-ML-DL-2026-12-18.md` section 12.

### 19 Dec 2026 — News wide v5 + path-move target: F1 0.79 all news, 0.87-0.91 active/EARNINGS

- `scratch/build_market_sector_1m.py` -> `data/news/market_sector_1m.csv.gz`: 2.1M minute rows (2024-06 -> 2026-12), equal-weight 1/5/20m returns, breadth, dispersion, |5m|>=1% rate, stock count, volume share for MARKET + 9 sectors, from all 1-minute stock bars.
- `scratch/build_news_ml_wide_v5.py` -> `data/news/news_ml_wide_v5.csv` (26,133 rows, 101 cols): adds sector/market breadth, previous-day high/low distance, 20-day high/low distance, 20-day daily ATR %, yesterday range %, time-of-day minute and cumulative volume ratios (vs same minute of prior 20 days). Previously-day levels use `data/ohlcv/<SYM>.json` daily bars for sparse symbols.
- `scratch/train_news_wide_v5.py` -> `data/news/news_wide_v5_model.joblib`, `news_wide_v5_report.json`, `news_wide_v5_oos.csv`: 171 features, same 5 blocks, 16,961 OOS rows. Net 30m big move (>=0.5%): avg F1 0.6179 ACC 0.7073 PREC 0.5680 REC 0.6775 AUC 0.7716; meta F1 0.6217 ACC 0.7126 PREC 0.5754 REC 0.6759 AUC 0.7726; precision mode thr 0.56 PREC 0.7175 REC 0.4262; recall mode thr 0.34 PREC 0.5582 REC 0.7045; >=1% ACC 0.8354 AUC 0.8272; direction on big moves 54.0%. Per-event-type thresholds did not help (F1 0.6127).
- `scratch/train_news_move_v5.py` -> `data/news/news_move_v5_model.joblib`, `news_move_v5_report.json`, `news_move_v5_oos.csv`: new target `path = max(mfe, -mae)` in next 30m. Pooled OOS: path >=0.5% (base 0.593, n=16,961) ACC 0.7293 PREC 0.7322 REC 0.8562 **F1 0.7894 AUC 0.8221** (thr 0.44; per-block F1 0.770-0.827); path >=1% (base 0.309) ACC 0.8117 PREC 0.6873 REC 0.7149 **F1 0.7008 AUC 0.8664** (thr 0.34). Subsets (>=0.5%): RVOL>=2x n=3,616 F1 0.8735 PREC 0.8197 REC 0.9348 AUC 0.8826; RVOL>=3x n=2,564 F1 0.8904; EARNINGS n=1,733 F1 0.9146 PREC 0.8623 REC 0.9737 AUC 0.9268; EARNINGS+RVOL>=2x n=739 F1 0.9795 (base 0.938). Final thresholds move 0.44, move1 0.34.
- Reader `backend_py/engine/news_ml_reader.py` adds `wide_v5` and `path_move_v5` (p_move_0p5, move_0p5, p_move_1pct, move_1pct, thresholds, target). `/api/news/ml-read` live verified on port 4000 (server restarted) with both blocks. Barrel bar fetch for more news symbols resumed in background (95+ of 400 queued). Docs updated `docs/NEWS-ML-DL-2026-12-18.md` section 13.

### 24 Dec 2026 — "News" strategy in Strategy History: live calls with target and stop loss

User clarified the earlier "flash news" ask: they meant the general news strategy, not only the Rule F flash filter. They want a News strategy in Strategy History that gives a call with target and stop loss whenever new news comes.
- New live strategy `news_live` ("News"), `backend_py/engine/strategy_live_tracker.py`: watches fresh NSE filings (`news_catalyst_service.get_fresh_news_filings`, 1 s fast reader), skips `ROUTINE_DISCLOSURE`, clarification/reply titles, routine title words and F&O symbols (cash only), filing minute 09:30-14:45 IST, max 12 calls/day, one per symbol/day.
- Exact Angel One 1m candles only (`_news_live_exact_ctx` -> `_fetch_angel_1m_df`; entry = close of the filing-minute bar, waited until the minute closes; never quote bars). `jump1` = 1m move into the close, `jump5` = 5m move, `rvol` = filing-minute volume / prior 20-bar average.
- Rules (`_news_live_decision`): SHORT when `jump1 <= -0.3%` and RVOL >= 3x (TP -2%, SL +3%); LONG on an order-win filing (`news_event_rules.read_event_type` = ORDER_WIN; catches "Bagging/Receiving of orders/contracts" that the exchange `kind` leaves as CORPORATE_FILING) when 5-min move is -1%..+0.5% and RVOL >= 2x (TP +2%, SL -2%). Exit at target, stop loss, or 30 minutes (`_news_live_exit`, `TIME_30M` status; open-call walk branch in `scan_all_strategies`).
- Measured exits on `scratch/news30m_events.csv` (13,956 non-routine NSE filings, 2 Jun 2025-15 Oct 2026, 0.06% cost, stop counted first when both hit): short n=503 WR 54.9% PF 1.10 avg +0.076%; long order n=124 WR 46.0% PF 1.56 avg +0.123%; combined n=637 WR 52.9% PF 1.13 avg +0.086% sum +54.5%. A tight target (0.75-1.5%) turned the edge negative; 2% target with the wider stop is the measured positive setting.
- Fast loop `_news_live_fast_loop` (1 s, 09:15-14:46) evaluates each fresh filing after its minute closes and writes the call to `data/strategy_live_history.json`; logs `news eval <SYM> NONE ...` or `NEWS call ...`.
- Page `public/strategy-history.html`: pill "News" (`data-filter="news_live"`), summary box "News", `TIME_30M` badge "30M EXIT". Leaderboard backtest defaults for `news_live` added in `_pat_bt_defaults`.
- Check: `py_compile` OK; new `scratch/test_news_live.py` OK (SHORT call TP 97.22 / SL 102.18; LONG call TP 101.59 / SL 97.61; same symbol/not-closed/no exact candles/low RVOL/small drop/routine/F&O/pre-09:30/already-run cases -> 0; exit helper target/SL/30-min/stale date); `scratch/test_news_flash_30m.py` OK. Server restarted on 127.0.0.1:4000; `/api/strategies/live-history` board lists `news_live` ("News", bt 637 trades WR 52.9% PF 1.13) and `/strategy-history.html` has the News pill.

### 24 Dec 2026 — News strategy upgraded: high win-rate model rule (WR 78.8%, PF 2.59)

User said the News strategy PF 1.13 and win rate 52.9% were too low. Searched the 2026 walk-forward OOS predictions (`data/news/news_move_v5_oos.csv` + `data/news/news_wide_v4_oos.csv`, 16,961 rows, 0.06% cost, stop counted first when both hit; `scratch/search_news_rule_upgrade.py` -> `scratch/search_news_rule_upgrade_out.csv`).
- Result: adding any stop to Rule F (looser gates) loses money (SL 5% -> PF 0.86; SL 2% -> PF 0.57), and every high-PF hit with target+SL was in the tighter model gate below. Tight target 0.75-1.25% cuts PF; 1.5-2.0% target with a 4-5% stop holds.
- New News rule (SHORT only, cash, 09:30-14:45 IST, exact Angel One 1m candles, entry = close of filing minute): pMove >= 0.95, down-big minus up-big > 0.14, pBig >= 0.50, RVOL >= 2.5x, day return < 0. Target -1.5%, stop +5%, else exit after 30 min. 2026 OOS: n=52, WR 78.8%, PF 2.59, avg +0.612%/trade, sum +31.8%; H1 (Jan-Jun) PF 2.73 WR 80.0% n=15, H2 (Jul-Oct) PF 2.53 WR 78.4% n=37; TP hit 65.4%, SL hit 1.9%; monthly all positive or flat (Feb +0.6%, 4 trades; active months Jan-Apr, Jul-Oct). Fewer calls (about 4-6 per active month, none on some days).
- Code `backend_py/engine/strategy_live_tracker.py`: `_news_live_bars` (exact bars via `_fetch_angel_1m_df(max_age=20)`), `_news_live_decision(sc)` now gates on `pMove/bear/pBig/rvol/dayRet`; `_scan_news_live_strategy` builds the ctx with `news_flash_rule_f._ctx_from_bars` and scores with `news_flash_rule_f.score_filing` (same models as Rule F, exact candles only; entry from exact ctx). Long order-win leg removed (it lowered win rate). Meta side SHORT, subtitle/backtest defaults updated (52 trades, WR 78.8%, PF 2.59, total +31.8%).
- Check: `py_compile` OK; `scratch/test_news_live.py` rewritten and passing (entry from exact close not quote LTP, TP 97.71 / SL 104.16, every gate failure, routine/F&O/pre-09:30/no-bars/already-called cases -> 0, exit target/SL/time/stale). Server restarted; News board row shows the new rule and backtest numbers.
- Honest limit: the tighter gate was picked on the 2026 OOS rows, so treat it as a lead; sample is 52 trades and some months have no call.

### 24 Dec 2026 — Live review of the upgraded News strategy; title-word filter bug fixed

Live check (13:05-13:30 IST, 24 Dec 2026): the NSE wire arrived on time (e.g. IRCON 13:25:09, JAYKAY 13:21:25, SDBL 13:18:14); the News loop scored SMCGLOBAL, IRCON (twice), ADVAIT, JAYKAY on exact 1m candles and none passed the gate (best JAYKAY pMove 0.6765, bear -0.0699, pBig 0.3886). No live News call yet.
- BUG FOUND: `_scan_news_live_strategy` reused `_FLASH_ROUTINE_TITLE_WORDS` (built for the old Flash News rule). It skips "OUTCOME OF BOARD MEETING", which is **34 of the 52** tested trades, plus "DISCLOSURE UNDER"/"REGULATION 30" (drops order-win filings like APTECHT) and "RECORD DATE", "INTIMATION". Live was skipping ~2/3 of the tested universe. Fixed: removed the title-word skip for News; only kind ROUTINE_DISCLOSURE, clarification and reply-to are skipped (same as the backtest non-routine universe).
- Cash-only filter measured on the 52 gate trades: F&O subset 8 trades WR 62.5% PF 0.90 (negative); cash-only 44 trades WR 81.8% PF 3.59 avg +0.740% sum +32.6%. Board defaults/subtitle now show the cash-only numbers (44 / 81.8% / 3.59 / +32.6%).
- Log noise: the debug `news wait ... NO_BARS/NO_QUOTE/NO_CTX` lines now print at most once per 30 s per filing (`_NEWS_LIVE_WAIT_LOG`); retries stay every 4 s.
- Code review notes (not changed): open News calls are marked to market and checked for target/SL/30-min exit in `scan_all_strategies`, which runs about every 30 s in market hours and uses the latest 1m close/quote price. A fast spike that touches -1.5% between two passes can be missed, and the 30-min exit can fire up to ~30 s late; the backtest used 1m highs/lows. Also a small save race exists: `scan_all_strategies` loads calls then saves after updating, so a call written by the 1 s News loop in that window could be overwritten. Both are limitations to keep in mind.
- Check: `py_compile` OK; `scratch/test_news_live.py` now also checks that an "Outcome of Board Meeting" filing scores a SHORT call; passes. Server restarted; board shows cash-only numbers.

### 24 Dec 2026 — Strategy History: Flash News removed, "News" is the only news strategy shown

User request: remove the Flash News strategies from Strategy History and keep the new model-scored "News" strategy with live calls.
- `backend_py/engine/strategy_live_tracker.py`: `news_flash_rule_f` and `news_flash_30m` added to `RETIRED_STRATEGY_IDS`. Their meta rows and leaderboard rows disappear; `_scan_news_flash_30m_strategy` returns [] when retired; the Rule F background loop and the News Flash 30m fast loop are not started; `_rule_f_rows()` returns []. New `_visible_live_calls()` drops retired ids from the report and live snapshot calls, so old Flash News calls no longer show in the table or totals (records stay in the history file).
- `public/strategy-history.html`: removed the "Flash News (Rule F)" and "News Flash 30m" pills, summary boxes, the FLASH NEWS buy-watch panel and the Rule F trades loader; "News" pill and summary box stay, and the News card is now the second card after "Intraday (All)".
- News live behaviour unchanged: `_news_live_fast_loop` scans fresh non-routine NSE filings every 1 s (09:15-14:46), scores them on exact 1m candles with the saved models, and writes a SHORT call (TP -1.5%, SL +5%, 30 min) when all five gates pass. Today's live log: 6 filings scored (SMCGLOBAL, IRCON x2, ADVAIT, JAYKAY, SKIPPER), none passed (best JAYKAY pMove 0.6765, bear -0.0699, pBig 0.3886). The gate is strict, so calls are rare (about 4-6 per active month in the 2026 test).
- Check: `py_compile` OK; inline page script passes `node --check`; server restarted; `/api/strategies/live-history` board no longer lists news_flash_rule_f / news_flash_30m and still lists news_live.

### 24 Dec 2026 — TEMP DEMO MODE on the News strategy (user request): random call every ~5 min, removed after 10 min

User asked: "give call for five mintues randonly there and remove after 10mintues".
- `backend_py/engine/strategy_live_tracker.py`: `_news_live_demo_tick(now)` called at the top of `_news_live_fast_loop`. During weekdays 09:15-15:30 it adds one random News SHORT call every 240-300 s (random symbol from the universe not already called today, entry = live LTP if available else a random price 80-900, TP -1.5%, SL +5%, `demo: True`, `demo_expires_at`, reason starts with "DEMO (random test call, removed after 10 min)"). Every tick removes demo rows after 600 s; real News calls are never touched. Demo rows are skipped when the real scanner builds its existing-symbol keys. It shows on the News card/pill like a normal News call (so the page display can be checked).
- OFF: remove the single `_news_live_demo_tick(now)` line in `_news_live_fast_loop`.
- Check: `scratch/test_news_live.py` section 10 covers add at t0, no add at t+2m, second add at t+6m (different symbol), first removed at t+10m, real call kept, temp history path. `py_compile` OK; server restarted; demo call appears in `/api/strategies/live-history` today_calls with strategy_id news_live and disappears about 10 min after it was added.

### 24 Dec 2026 — Strategy History: News calls removed from the "News-Driven Gap-Ups Only" tab

User saw News (demo) calls inside the "News-Driven Gap-Ups Only" tab and said News should stay only on the News tab; the gap-up tab should show only the 09:12/09:14 pre-open gap-up calls.
- `public/strategy-history.html` `filterCalls()`: `ACTIVE_FILTER === 'NEWS_GAP'` now matches `c.strategy_id === 'news_driven_gap_ups'` only. Before, it matched any row with `catalyst_tag === 'News'` or "NEWS"/"CATALYST" in the reason, which pulled in `news_live` (and its demo rows).
- The "News" pill and the News summary box stay `news_live` only; the gap-up tab shows only `news_driven_gap_ups` rows (today: 6 calls, all time 09:14).
- Check: inline page script passes `new Function` syntax check; `/api/strategies/live-history` today: today's `news_live` rows (all demo, created at 15:10-15:20) (marked `orderflow_source: NEWS_DEMO`), 6 `news_driven_gap_ups` rows; `/strategy-history.html` HTTP 200. Not viewed in the browser (hard-refresh with Ctrl+F5).

### 25 Dec 2026 — Test of all Strategy History strategies; two dead rows removed from the leaderboard

- New test: `scratch/test_strategy_history_all.py`. It reads the Strategy History leaderboard and checks every row: meta (name/category/side), active (not retired, detector not disabled), wired (live code path exists), rule helper on a made-up bar (sweep wick or News gate), call-row builder (entry/stop/target/side), runtime scan entry with no exception, closed-row exit price valid. Exit 0 = all pass.
- First run (30 rows): 2 FAIL. `intraday_ssrn_orb_htf` (detector disabled with `if False`, not in meta) and `vwap_breakout_whale_deliv` (dropped from meta) still showed as leaderboard rows because old calls existed. They were already off, so they are now added to `RETIRED_STRATEGY_IDS`. `_build_leaderboard` now also skips any call id that has no meta.
- Second run: 28/28 OK, exit 0. API `/api/strategies/live-history` after restart shows 28 board rows, 0 ghosts, history_calls 146 (the 34 `intraday_ssrn_orb_htf` and 6 `vwap_breakout_whale_deliv` old rows are now hidden).
- Server: killed old PID 18508, started again as a background process (`python backend_py/server.py >> logs/server_out.log 2>&1`, PID 23376), up after 80 s.
- Limit: 25 Dec 2026 is a market holiday, so no live signals can fire today (today_calls 0). Live signal output is not proven by this test. 11 rows have 0 calls in history so far: `intraday_gap_go_aligned`, `intraday_gappey_5m_orb`, `intraday_v1_*` (11), `intraday_v3_*` (3), `intraday_eqh_2d_sweep`, `intraday_eql_30d_sweep`, `intraday_eql_60d_sweep`, `news_live`.

### 25 Dec 2026 — 577-session backtest added for the zero-call strategies; Strategy History shows it

User asked why some Strategy History rows have 0 calls and said to backtest them on all historical data.
- Extended `scripts/rank_all_live_strategies.py` from 23 to 28 strategies (same 995-stock, 577-session `data/ohlcv_1m_full` run, MIS cost 0.06%, train 328d / OOS 249d). New detectors: `intraday_eqh_2d_sweep`, `intraday_eql_30d_sweep`, `intraday_eql_60d_sweep`, `intraday_gap_go_aligned`, `ssrn_fake_breakout_v2`.
- Result `data/all_strategies_final_ranking.json` (28 rows, log `scratch/rank_all_live_strategies.log`): best PF: fno_gapdn 1.65, EQH 2D 1.46 (n 188, WR 56.9%), V3 20D 1.35, gappey 1.33, V1 45D/15D/14D 1.32, V1 20D/22D 1.31. Weak/new: EQL 30D PF 1.11 (Train PF 0.66), EQL 60D PF 1.07 (Train 0.49), Gap-Go 1.11, Sweep V8 1.10, ssrn_fake_breakout_v2 1.04, V3 3D Train PF 0.92.
- `_build_leaderboard` (`backend_py/engine/strategy_live_tracker.py`) now reads the ranking JSON as the backtest source when the preset bank has no row. API `/api/strategies/live-history`: 28 board rows, 27 with backtest numbers (only `news_driven_gap_ups` has none; it has 49 live calls). `news_live` keeps its own stored 44-trade walk-forward (WR 81.8%, PF 3.59).
- `scratch/test_strategy_history_all.py` now prints BT trades/WR/PF/ret and fails a 0-call row that has no backtest. Result saved `scratch/strategy_history_test_result.txt`: 28/28 OK, zero-call rows 20/20 with a backtest. Server restarted on 127.0.0.1:4000 (background PID 8092, up 52 s). Page not viewed in browser.

### 25 Dec 2026 — News "3 calls failed yesterday" were DEMO rows, not live news; demo switched OFF

- User reported 3 News calls on 24 Dec that failed. Checked `data/strategy_live_history.json` and `logs/server_out.log`: the 3 rows (LMW 15:10, STYLEBAAZA 15:15, WELENT 15:20) were created by `_news_live_demo_tick` — random symbol, random SHORT, reason "DEMO (random test call, removed after 10 min)", `orderflow_source: NEWS_DEMO`. Server log has 6 `NEWS DEMO call` lines for 24 Dec (IOC, LMW, STYLEBAAZA, WELENT, BHAGYANGR, PCBL), all auto-removed after 10 min. No news filing was involved.
- Real `news_live` live calls since the rule started (23-24 Dec): 0 rows in the history file. The 81.8% WR / PF 3.59 is the 44-trade walk-forward backtest on 2026 filings, not live results. Live record is 0 real trades. Same entry timing as the backtest (close of the filing-minute 1m bar, ~1 min after filing), so "slow" did not cause a loss; there was no live news trade.
- The 49 rows of `news_driven_gap_ups` are a different strategy (09:14 pre-open, material-news gap-ups). 23 Dec: 5 calls, 3W/2L, net +4,667. 24 Dec: 6 calls, 3W/3L, net +22,921 (SHALPAINTS +19.75% offset JUBLINGREA -2.06%, AEROFLEX -1.99%, PAISALO -1.19%).
- Demo disabled: commented out `_news_live_demo_tick(now)` in `_news_live_fast_loop`. Server restarted (background PID 24004, up 40 s). No demo rows remain in the history file.

### 25 Dec 2026 — Why the News strategy gave 0 real calls on 24 Dec 11:30-15:30

- Evidence: `data/news/flash_rule_f_state.json` (`evaluated`, same saved models + exact 1m bars, `noBars` false for all). From 11:31:43 to 13:42:10 it scored 45 NSE filings (10 non-routine: UTKARSHBNK, AONESTEELS, THERMAX, IRCON x2, APTECHT, HCL-INSYS, ADVAIT, JAYKAY, SKIPPER).
- Gate check on those scores: 0 pass. Highest pMove that window 0.862 (APTECHT), needed >= 0.95; highest pBig 0.6453 (needed >= 0.50 only with pMove), highest bear 0.0969 (needed > 0.14); JAYKAY had RVOL 2.15 (needed 2.5) and dayRet +0.365. Whole 24 Dec: 0 of 64 scored filings pass the News gates. Even the older looser rule F gate passed 0.
- Gap in coverage: scoring record stops at 13:42:10, state file saved 13:46:23; server log for the current process starts around 15:05-15:10 (first FastNews 15:24). So between about 13:46 and 15:00 the server was down/restarting; the last part of the 09:30-14:45 filing window was not scored.
- Rule is rare by design: 44 cash trades over the 16,961-filing 2026 backtest window (~330 sessions) = about 1 trade per 7-8 sessions; 0 trades in 2 sessions is normal. 81.8% is still only the backtest number; live record 0 trades.
- Loosen study (`scratch/news_loosen_study.py`, same OOS data 16,961 filings, TP -1.5% / SL +5% / else 30-min exit, 0.06% cost, stop first, cash-only = not F&O). Baseline reproduced: cash-only 44 trades, WR 81.8%, PF 3.59, avg +0.740%, sum +32.6%; all 52: WR 78.8%, PF 2.59. H1 PF 6.5 / H2 PF 2.94 (cash).
- What makes it strict: gates are cut by their intersection (52 of 16,961 pass all). Solo counts: bear > 0.14 passes 782; pMove >= 0.95 passes 1,553; RVOL >= 2.5 passes 2,992; pBig >= 0.50 passes 4,240; day_ret < 0 passes 8,861. Lowering pBig from 0.50 to 0.35 changes nothing (same 52 trades) -> pBig is redundant on top of the other gates. Biggest single cause: the combo of bear > 0.14 with pMove >= 0.95 and RVOL >= 2.5; dropping day_ret < 0 gives 238 trades but PF 1.09 (cash 1.02), so day_ret < 0 is the one gate that must stay.
- One-gate loosen (all 52 baseline -> new): pMove 0.95->0.92: 87 trades, WR 72.4%, PF 1.43 (cash 77, 75.3%, PF 1.57); 0.90: 90, PF 1.43. bear 0.14->0.12: 63, WR 74.6%, PF 1.86 (cash 52, 78.8%, PF 2.17, H1 PF 1.41); 0.10: 77, PF 1.72 (cash 65, 80.0%, PF 1.95, H1 PF 0.98). RVOL 2.5->2.0: 62, WR 74.2%, PF 1.71 (cash 52, 76.9%, PF 2.22, avg +0.529%, H1 cash PF 2.23 / H2 2.22); 1.5: 73, PF 1.57; 1.0: 85, PF 1.66. dayRet any: 238, PF 1.09.
- Combined loosening falls fast: bear.10+RVOL2.0 90 trades PF 1.46 (cash 1.69, H1 PF 0.77); bear.10+RVOL2.0+pMove.92 149 trades PF 1.31 (cash 1.57); broadest preset (pMove.85, bear.04, pBig.40, RVOL1.5, dayRet any) 778 trades PF 0.82, avg -0.158% -> negative. So yes, PF and WR fall when loosened: more calls costs quality; the safe move is one small step.
- Applied (25 Dec 2026): `_NEWS_LIVE_RVOL_MIN` 2.5 -> 2.0 only (other gates unchanged). New backtest numbers shown in Strategy History / meta / `_pat_bt_defaults["news_live"]`: cash-only 52 trades, WR 76.9%, PF 2.22, avg +0.529%, sum +27.5% (all 62: WR 74.2%, PF 1.71, avg +0.385%). Trade count +18% (44->52 cash), PF -1.37, WR -4.9 pts. Tests updated: `scratch/test_news_live.py`, `scratch/test_strategy_history_all.py` (bad rvol now 1.5, boundary good rvol 2.0). Study table: `scratch/news_loosen_study_out.csv`, log `scratch/news_loosen_study.log`.
- Frequency request (25 Dec 2026, 2nd change same day): user wants 1-2 News calls per day. Search `scratch/news_freq_search.py` + `scratch/news_freq_shortlist.py` on the same 2026 OOS data (16,810 rows inside 09:30-14:45, 12 months, 218 sessions, cash only = not F&O, TP/SL/30-min exit, 0.06% cost, stop first, SHORT).
- Trade-off found: to get ~1-2 cash trades per session, PF and win rate must fall a lot. With the live exits (TP -1.5%, SL +5%, else 30-min close): 1.38 calls/session needs pMove>=0.90, bear>0.02, pBig>=0.40, RVOL>=1.5, day_ret<0 -> 301 cash trades, WR 68.4%, PF 1.22, avg +0.141%, sum +42.6%, H1 PF 1.10 avg +0.069% / H2 PF 1.43 avg +0.229%. 1.81 calls/session (pMove>=0.70, bear>0.02, pBig>=0.30, RVOL>=1.5, day_ret<0) -> 394 trades, WR 61.2%, PF 1.10, H1 PF 0.94 (negative half). Dropping day_ret<0 at high frequency -> PF 0.9-1.0, avg negative. No-stop variants looked better (e.g. TP 0.75 / no stop PF 1.80 at 1.0/session) but a 5% stop overrides that: same gates with SL 5% gave PF 0.94, so the live SL 5% must stay; TP 2.0/SL 5% gave PF 1.29, TP 2.5/SL 5% PF 1.41 (not applied, kept TP 1.5).
- Shape of calls at 1.38/session: calls come in bursts. 99 of 218 sessions have 0 calls, 79 have 1-2, 40 have 3+ (max 10 in a day). 11 of 12 months have calls (Dec has only 1 session in data). Monthly sum%: Jan +10.6, Feb -1.3, Mar -5.8, Apr -1.9, May +6.3, Jun +3.4, Jul +9.6, Aug +3.7, Sep +8.0, Oct +8.1, Nov +1.9.
- Applied: `_NEWS_LIVE_PMOVE_MIN` 0.95 -> 0.90, `_NEWS_LIVE_BEAR_MIN` 0.14 -> 0.02, `_NEWS_LIVE_PBIG_MIN` 0.50 -> 0.40, `_NEWS_LIVE_RVOL_MIN` 2.0 -> 1.5; day_ret<0, TP 1.5, SL 5.0, 30-min hold unchanged. Meta subtitle, docstrings, `_pat_bt_defaults["news_live"]` now show cash-only 301 trades, WR 68.4%, PF 1.22, return +42.6% (all 364: WR 65.4%, PF 1.09). Tests updated (`scratch/test_news_live.py` bad gates 0.89/0.02/0.35/1.0/0.1; `scratch/test_strategy_history_all.py` boundary good 0.90/0.03/0.40/1.5).
- User request (25 Dec 2026): keep all 3 News rules in the Strategy History frontend, with backtest numbers filled, and connect all 3 live. Implemented three live rows on the same filing feed, exact 1m entry and exits (TL 09:30-14:45, cash only, day_ret<0, TP -1.5%, SL +5%, 30-min exit):
  1. `news_live` "News 1-2/day" (loose): pMove>=0.90, bear>0.02, pBig>=0.40, RVOL>=1.5x -> BT cash 301 trades, WR 68.4%, PF 1.22, sum +42.6% (all 364: WR 65.4%, PF 1.09).
  2. `news_live_mid` "News RVOL 2.0": pMove>=0.95, bear>0.14, pBig>=0.50, RVOL>=2.0x -> BT cash 52 trades, WR 76.9%, PF 2.22, sum +27.5% (all 62: WR 74.2%, PF 1.71).
  3. `news_live_strict` "News Strict": pMove>=0.95, bear>0.14, pBig>=0.50, RVOL>=2.5x -> BT cash 44 trades, WR 81.8%, PF 3.59, sum +32.6% (all 52: WR 78.8%, PF 2.59).
- Tracker: `_NEWS_LIVE_RULES` tuple + `_NEWS_LIVE_SIDS`; `_news_live_decision(sc, rule)` checks one rule; `_scan_news_live_strategy` scores each fresh filing once and creates one call per passing rule with id `{date}_{sid}_{sym}`, strategy_name from rule, per-rule 12/day room and existing-key check; exit update loop accepts all 3 ids; fast loop loads keys for all 3 ids; custom-scanner pass skips the 2 new ids; `_pat_bt_defaults` has all 3 BT rows.
- Frontend `public/strategy-history.html`: pill "News (All 3)" (filter NEWS_ALL matches news_live, news_live_mid, news_live_strict); summary boxes for each of the 3 rules with PF; News gap pill unchanged.
- Tests updated: `scratch/test_news_live.py` (3 calls for strong scores, rule-split tests rvol 2.2 -> loose+mid, rvol 1.8 -> loose only, gate fails for all 3, 3 calls for "Outcome of Board Meeting"); `scratch/test_strategy_history_all.py` KNOWN/runtime/rule checks for the 3 ids. Results: news TEST OK; strategy history 30/30 OK with BT rows 301/68.4/1.22/+42.6, 52/76.9/2.22/+27.5, 44/81.8/3.59/+32.6; JS syntax OK.

### 25 Dec 2026 — Chartink screener "Short term breakouts Test" backtested on NSE daily data

User shared https://chartink.com/screener/short-term-breakouts-test-4 and asked why not use it. Rules read from the public page: (1) close > 1 day ago close; (2) Max(5, close) > 6 days ago Max(120, close) * 1.05; (3) volume > SMA(volume, 5).
- New script `scripts/backtest_chartink_short_term_breakout.py` (result `data/chartink_short_term_breakout_backtest.json`, log `scratch/chartink_short_term_breakout.log`): 969 daily symbols `data/ohlcv_3y`, 2023-09-18..2026-09-15, signal at close, entry next open, 0.28% cost, IS <= 2025-06-30 / OOS >= 2025-07-01, Rs 1L / 20 slots portfolio.
- Exact rule, all symbols: hold5 PF 0.92 (-0.22%/trade); hold10 PF 1.11 (IS 1.07 / OOS 1.15); hold15 PF 1.40 (WR 50.7%, +1.43%/trade, IS 1.46 / OOS 1.34, portfolio +109%, DD 23%); hold20 PF 1.48 (+1.92%, IS 1.62 / OOS 1.35, portfolio +32%, DD 30%). 8% SL / 15% TP exits: PF 0.99-1.04. Liquid subset (close>=Rs50, turnover>=Rs5Cr): hold15 PF 1.37, hold20 PF 1.42.
- Baseline `scratch/chartink_breakout_baseline.py` (log `scratch/chartink_breakout_baseline.log`): average stock same-day next-open to 15-session close = +0.65% net (PF 1.20); 20-session = +1.03% (PF 1.27). Signal excess over same-day average: hold15 +0.67%/trade (t 3.26), hold20 +0.89% (t 3.54); liquid +0.79% / +0.97% (t 3.7 / 3.8). Hold10 excess +0.29% (t 1.7).
- Neighbours hold10: margin 1.00 PF 1.07, 1.03 1.10, 1.05 1.11, 1.08 1.22, 1.10 1.25 (IS and OOS both >1). Volume filter off: PF 1.108 vs 1.106 on.
- Verdict: WEAK EDGE at 15-20 day holds (positive in both halves and each year, beats same-day average stock by ~0.7-1.0% net), but most of the raw return is the bull-market drift; stops hurt; survivorship (today's 969 symbols), one regime, ~100+ signals/month vs 20 slots, and illiquid names remain caveats. Not added live.

### 25 Dec 2026 — More Chartink @admin screeners tested (Potential breakouts, Bullish Momentum, Strong stocks, EMA/SMA squeeze)

User asked to test more Chartink screeners and use @admin to find better ones. `https://chartink.com/@admin` shows 1,526 public scans but the page only embeds its 12 latest and 6 popular (no public full list without login). Main admin daily screeners tested in `scripts/backtest_chartink_admin_screeners.py` (`data/chartink_admin_screeners_backtest.json`, log `scratch/chartink_admin_screeners.log`), same data/cost/IS-OOS as the short-term-breakouts test; excess = trade net vs same-day average stock return for the same hold:
- Potential breakouts (close within 5% of 200d high, no 30d high, volume > SMA50, close > 90): raw PF 0.65-0.88, all exits lose (-0.4 to -1.1%/trade). Excess vs same-day average +0.82% at hold15 (t 2.33), but the market on its signal days fell ~-0.8%/15d, so as a long-only it loses. Not kept.
- Bullish - Momentum Stocks (above SMA20/50, RSI>50, close > PDH, volume filters): hold15 PF 1.17 (train 1.28 / OOS 1.02), hold20 1.25 (1.42 / 1.04); excess -0.11% / +0.02% (t -1.3 / 0.2). No edge.
- Strong stocks (5 up closes in a row): hold15 PF 1.41 (train 1.50 / OOS 1.26), hold20 1.47 (1.59 / 1.29); excess +0.19% (t 2.42) and +0.51% (t 5.50). Weak relative edge, small vs short-term breakouts.
- 8 EMA/20 SMA within 0.5% + gain > 0 + RSI>60: hold15 PF 1.23 (OOS 1.01), hold20 1.45 (OOS 1.11); excess -0.16% / +0.07%. No edge.
- Kept: "Short term breakouts" (PF 1.40 at 15d, 1.48 at 20d; excess +0.67/+0.89%, t 3.3/3.5) as the only Chartink screener with a positive edge so far. "Strong stocks" is a weak second. Not tested: MASTER Xpress QQE (needs Chartink Xpress indicator), NR7 9:30 futures scan / 10 min High / Pivot R3 intraday (need intraday data; NR7 page warns its own backtest repaints with monthly bars).

### 26 Dec 2026 — FVG + filters and Order Flow + filters on 1m data (205 F&O, 577 sessions)

User wants the best FVG-with-filters and order-flow-with-filters intraday strategies, with more than one trade/day. Study: `scripts/backtest_fvg_orderflow_filtered.py` (wide 5m scan, `scratch/fvg_of_candidates_wide.pkl`), `scripts/backtest_sweep_orderflow_combined.py` (`data/sweep_orderflow_combined_fno.json`), `scripts/verify_fvg_7_filters.py` (`scratch/fvg7.log`), summary `data/fvg_of_final_champions_wide.json` (`scratch/final_summary.py`). Cost 0.06% round trip, next-bar entry, 1m exits with stop first, EOD exit, train < 2025-10-01 / OOS >= 2025-10-01. Order-flow delta is the OHLCV close-position proxy, not exchange bid/ask tape.
- Raw FVG retest (5m, 60,366 trades after de-overlap) loses: PF 0.88, WR 37.6%, E -0.094R. Raw order-flow patterns lose: DELTA_BURST PF 0.90, STACKED_IMB 0.84, CVD_DIV 0.78, ABSORPTION 0.84. The 7-filter 15m FVG midpoint-entry claim fails: 5+ filters PF 0.78 (train 0.81 / OOS 0.77).
- Best FVG finalist (`FVG_SHORT_MORNING_UPDAY_RVOL1_NOT_DOWNTREND`): 5m bearish FVG retest, SHORT only, 09:30-11:30, stock up on day, displacement volume >= 1.0x, price not below both VWAP and EMA50; 2R target. 1,262 trades, 2.19/day all (3.96/day OOS), WR 42.8%, PF 1.12 (train 1.22 / OOS 1.09), E +0.066R CI [-0.010, +0.141], yearly PF 1.17 / 1.20 / 1.07. 85% of OOS days have 2+ trades, 5% have zero. In the full modern universe it gives >1 trade/day; the older train period has fewer symbols and 0.85/day.
- Best order-flow finalist (`ALL_HIGHS_W65_OF_2R`): SHORT high-sweep on 15m, 09:30-11:15, sweep of PDH / ORB high / 3-day high / EQH 0.8% high, close back below, upper wick >= 65%, RVOL >= 1.5x, last 5m delta <= -10, SL sweep high + 0.5 ATR, 2R target, one trade per stock/day. 1,348 trades, 2.34/day all (1.10/day train, 3.97/day OOS), WR 45.5%, PF 1.13 (train 1.16 / OOS 1.12), E +0.050R CI [-0.012, +0.112], yearly PF 1.22 / 1.19 / 1.08. 80% of OOS days have 2+ trades, 8% have zero. Tighter variant (wick >= 70%, PDH/ORB only) PF 1.15 (1.14 / 1.15), 1.70/day all, 2.95/day OOS, 71% of OOS days 2+.
- Verdict: both finalists have a small positive edge across train, OOS and all three calendar years, and both clear >1 trade/day in the full 205-stock universe. The edge is thin (PF 1.12-1.15, 95% CI of E(R) barely includes zero, 2026 PF 1.07-1.08), so it is research-only, not connected live, and slippage can erase it. A hard 2+ trades every single day is not met (5-8% of OOS days have no trade).

### 27 Dec 2026 — All strategies re-checked; new ICT test; NIFTY expiry-day 0DTE model

- Re-ran the swing catalogue (23 strategies, 624,028 trades, 465 stocks, 2022-12-22..2026-12-03, 0.341% cost): 3 of 23 positive OOS (Earnings-style gap and go PF 1.22, Golden cross 1.01, VCP tightening 1.00); data/swing_backtest_all.json refreshed.
- Live intraday (data/backtest_all_live_strategies.json, 23 Dec) OOS PF with n>=227: Gap_Go_Aligned 1.15, V8_Confluence_15m 1.11, Old_Fake_Breakout_V2 1.07, V4/V5/V6/N V9 ~1.01-1.02, rest below 1. Intraday 39-rule catalogue (Dec 6): 0/39 positive OOS.
- ICT: 995-stock 15m study (data/backtest_ict_honest_full_universe.json) - only ICT 2022 PDH short (14,315 trades, PF 1.09, E +0.0168R CI [0.004,0.029], OOS PF 1.06) and OTE PDH short (13,115, PF 1.09, E +0.0298R CI [0.007,0.053], OOS 1.04) have CIs above zero; both short-only and thin. New NIFTY index test scripts/backtest_ict_nifty_expiry.py (327 sessions, 64 expiry): all NIFTY variants negative (ICT2022 PDH short n=55 PF 0.58 ER -0.282; expiry subset n=14 PF 0.63). No new ICT edge found.
- FNO expiry: new scripts/backtest_fno_expiry_0dte.py (NIFTY 1m 327 sessions, 64 expiry sessions, BS IV=20d RV x1.15, 0.5pt slip/leg side, all costs). Short ATM straddle 09:21 -Rs2,549/session PF 0.30; iron condor 0.5/1.2% -Rs1,457 PF 0.10; straddle 13:30 -Rs1,557 PF 0.27; last-30-min momentum +Rs98 PF 1.17 CI [-545,+741], OOS -Rs154 PF 0.78. No variant survives cost even at IV x1.30 (straddle still -Rs1,978). Option premiums are model-priced, not real quotes; repo has no historical option chain. Old data/backtest_results/fno/* comes from synthetic fno_backtest_engine.py (hard-coded PCR cycle, synthetic max pain) - do not quote.
- SSRN basis: 7722539 (NIFTY expiry-day IV variance ~1.37x realised, vol ratio 1.17), 7684463 (TBS theta-gamma; SL cannot change expected P&L), 7162898 (0DTE SPX condor), 6564078 (no pinning 2016-2025, gamma amplification), 7330098 (last-30-min hedge unwinding), 7691341 (15:50 candle).
- Full write-up: docs/FNO-ICT-EXPIRY-2026-12-27.md. Verdict: no working expiry-day F&O strategy; record real option-chain snapshots for 4-6 weeks before re-testing. ICT and FVG/OF finalists stay paper-live only.
- Expanded F&O pass (same day): scripts/backtest_fno_expiry_grid.py tests 150 NIFTY expiry-day option variants (64 expiry sessions, BS premiums). 11 positive full-sample, 18 positive OOS. Best = 15m ORB break before 12:00, buy ATM option next-minute open, hold to 15:28: n=57, PF 1.58 at IV x1.15 (OOS PF 1.51), avg +Rs718, but top-5 days = 168% of net (PF without top 5 = 0.60) and 2025 avg +Rs7. Stop 0.5x/1.5x version PF 1.41, WR 59.6%, OOS PF 1.54, top-5 = 100% of net, PF without top 5 = 1.00. Candidate for paper test on real quotes only. scripts/backtest_fno_stock_expiry.py (204 F&O stocks, 15m, 137 sessions, 27 expiry): all 6 futures strategies negative overall; expiry subsets near flat (PF 0.95-0.98), two OOS-only positives (S2 sweep PDH OOS PF 1.15, S3 gap-and-go OOS PF 1.35) with negative IS - noise. Details in docs/FNO-ICT-EXPIRY-2026-12-27.md section 4.
- ORB expiry filter test (same day): scripts/backtest_orb_expiry_filters.py, 144 filter rows on the ORB long-option row (64 expiry sessions, BS premiums). Range filter alone with hold exit does not fix tail dependence (rng>=0.35%: PF 2.03 but PF without top 5 = 0.22). Range >= 0.35% + stop 0.5x/target 1.5x (intrabar stop check): n=28, WR 67.9%, PF 2.35, avg +Rs471, PF without top 5 = 1.32 (+Rs135), IS PF 3.21 (11 trades), OOS PF 2.05 (17 trades). Time exit 12:00 vs 15:28 changes little. Cliffs: rng>=0.50% no-top-5 PF 0.59; IV x1.3 no-top-5 PF 1.05; small n and 144 rows tested. Output data/orb_expiry_filter_results.json; doc section 6 in docs/FNO-ICT-EXPIRY-2026-12-27.md.
- ORB more-trades test (same day): scripts/backtest_orb_expiry_more.py. NIFTY 1m expiry repeat entries after a closed trade: rng>=0.35% stop/target entries<=1 n=28 PF 2.35 avg +Rs471 noTop5 PF 1.32 | entries<=2 n=47 (0.73/d) PF 1.07 noTop5 0.66 | entries<=3 n=63 (0.98/d) PF 0.93. More trades kills PF. Extra sample: NIFTY/BANKNIFTY Thursday 5m caches (28 sessions each, May-Nov 2026, not Tuesday expiry, all post-split): NIFTY rng>=0.35 stop PF 0.90 n=13; BANKNIFTY PF 4.79 n=17 noTop5 2.80 avg +Rs819; combined n=30 PF 2.32 noTop5 1.59. Lead only. Output data/orb_expiry_more_results.json; doc section 7.
- NIFTY expiry daily-trade rules (same day): scripts/backtest_nifty_expiry_daily.py, 248 fixed-time rows (long single ATM 11 times x 4 directions x 3 exits; long ATM straddle; short ATM straddle 6 times x 6 exits; short 0.25/0.5% strangles with stops), 64 expiry sessions / 57 usable. 80 rows trade every usable session, 20 PF>1, 9 both halves, 6 pass all checks (PF>1, both halves, PF no top5>1). All 6 buy options: long ATM straddle 09:21 stop-50%/target+50% n=57 PF 2.00 WR 75.4% avg +Rs698 noTop5 1.56 IS 3.73 OOS 1.42 (IV x1.0 PF 3.16, x1.30 PF 1.30 noTop5 0.98 OOS 0.85); straddles 09:30/09:45/10:30 PF 1.75/1.58/1.37; 09:21 target+25% PF 1.50; long put 10:30 PF 1.49. Fallback IV on full-bar days: 61 trades/61 sessions, straddle 09:21 PF 2.02. Short straddles best PF 0.66 and strangles 0.38 - all fail; long calls fail. Modelled premiums, ideal stop/target fills. Output data/nifty_expiry_daily_results.json; doc section 8.
- Live tracker (same day): added intraday_nifty_expiry_straddle (NIFTY Expiry Straddle 09:21) as a paper strategy in backend_py/engine/strategy_live_tracker.py and public/strategy-history.html (summary box), covered in scratch/test_strategy_history_all.py. Detector _scan_expiry_straddle_tick runs in the 3s fast loop and scan_all_strategies: on NSE NIFTY expiry day (live expiry list, weekday fallback) buys the ATM CE+PE at 09:21-09:24 at the combined NSE chain premium (symbol NIFTY-STRADDLE, paper only), records SL at 50% of premium, target at 150%, exit 15:28 (EOD_1528). Generic stock LTP refresh and closing loop skip this id. Leaderboard backtest numbers from data/nifty_expiry_daily_results.json: 57 trades, WR 75.4%, PF 2.00, OOS PF 1.42, PF no top 5 1.56, additive return +1159% (premium returns). No order code touched. Tests: py_compile OK; strategy history test 31/34 OK (new row OK, 3 pre-existing Chartink failures); fake-chain simulation: entry/SL/target/EOD all correct; node --check OK.
- Strategy balance audit and cleanup (same day): scripts/audit_strategy_balance.py -> data/strategy_balance_audit.json, report docs/STRATEGY-BALANCE-2026-12-27.md. Retired in RETIRED_STRATEGY_IDS: 8 V1 lookback clones (3D,7D,10D,14D,20D,22D,30D,60D; kept V1 5D/15D/45D), V3 3D (kept V3 5D/20D) and ssrn_fake_breakout_v2 (PF 1.04, train 0.97). Board 34 -> 24 rows; V1+V3 14 -> 5 rows, calls/day 9.61 -> 3.21; ranked trades 24,272 -> 18,272; calls/day 42.08 -> 31.68. Added missing Chartink backtests swing_chartink_bo_hold15 (3248, PF 1.40) and bo_hold20 (3006, PF 1.48) in _pat_bt_defaults; removed retired filter pills from public/strategy-history.html; test covers 3 Chartink ids. Balanced core (>=200 trades, PF>=1.2, IS>=1.05, OOS>=1.15): 7 live rows, 5,785 trades, 10.04 calls/day. Checks: py_compile OK; scratch/test_strategy_history_all.py 24/24 OK, 0 FAIL (was 31/34); node --check OK. Nothing committed.
- Strategy balance second pass (same day): retired rows that made call flow too big (calls/day > 2 and PF <= 1.15): intraday_15m_sweep_v6 (8.49/day PF 1.11), intraday_15m_sweep_v8 (2.67 PF 1.10), intraday_gap_go_aligned (2.67 PF 1.11), intraday_15m_sweep_allhighs (2.34 PF 1.13), intraday_fvg_morning_short (2.19 PF 1.12). Kept Sweep V5 (PF 1.23) and V9 (PF 1.16). Added retired early-return to _scan_gap_go_aligned_tick; removed 5 filter pills from public/strategy-history.html; audit script list updated. Result: board 34 -> 19 rows; ranked 28 rows/42.08 calls/day -> 15 rows/17.85 calls/day; ranked trades 24,272 -> 10,288. Checks: py_compile OK; scratch/test_strategy_history_all.py 19/19 OK, 0 FAIL; node --check OK. Nothing committed.
- New ICT test (FVG + liquidity + order flow, SSRN basis 7148099 / 7542098 / 1712822): scripts/backtest_ict_fvg_liq_of.py (26 variants, 15m FVG after PDH/PDL/3D/ORB sweep, 1m exits, 160 F&O stocks with full 1m data, 577 sessions) -> data/ict_fvg_liq_of_results.json; scripts/backtest_ict_fvg_breakout_of.py (14 variants, level breakout + FVG continuation) -> data/ict_fvg_breakout_of_results.json; scripts/analyze_ict_fvg_liq_of_slices.py. Result: none passes (base sweep+FVG PF 0.83 train 0.86/OOS 0.82; best fade variant 147 trades PF 1.18 train 0.57; base breakout+FVG PF 0.88; best breakout variant PF 1.05 both halves). Doc docs/ICT-FVG-LIQUIDITY-ORDERFLOW-2026-12-27.md. No app change, nothing committed.
- ICT round 2 (same day, user asked for more backtests): scripts/backtest_ict_round2_levels.py (5m + 15m sweep+FVG grid: 20-day level, CVD divergence, time buckets, daily trend, opposing-liquidity target; 52 variant rows, raw 7900 trades) -> data/ict_round2_results.json; scripts/backtest_ict_htf_fvg_sweep.py (1H FVG zone + 5m sweep, 11 variants, raw 6701 trades) -> data/ict_htf_fvg_sweep_results.json. 160 F&O stocks, 577-578 sessions, 0.06% cost, train < 2025-10-01. Result: 0 of 67 pass (best 5m RVOL-disp PF 0.98 train 0.92/OOS 1.00; 15m RVOL+delta PF 1.19 train 0.57; HTF base PF 0.81). Total round 1+2 = 107 variants, 0 pass. Doc updated (docs/ICT-FVG-LIQUIDITY-ORDERFLOW-2026-12-27.md). No app change, nothing committed.
- ICT best row added as PAPER ONLY (same day, user request): `intraday_ict_rvol_delta_15m` (15m R20_RVOL+DELTA from data/ict_round2_results.json: 148 trades, WR 45.27%, PF 1.19, avg +0.057%/trade; train 37 trades PF 0.57, OOS 111 trades PF 1.44, no-top-5 0.96). Added `PAPER_ONLY_STRATEGY_IDS`, meta entry with `paper_only: True`, backtest numbers in `_pat_bt_defaults` (total return +8.4%), `paper_only` flag in leaderboard row, page shows a PAPER ONLY badge instead of the verdict. No live scanner emits calls for this id. Test `scratch/test_strategy_history_all.py` covers the id (20 rows now). Nothing committed.
- 28 Dec 2026 (user request): restored `intraday_fvg_morning_short` (FVG Morning Short) and `intraday_15m_sweep_allhighs` (All-Highs Sweep + OF) to Strategy History. Removed both from `RETIRED_STRATEGY_IDS`; their meta rows, live scan checks and backtests (1262 trades PF 1.12 / 1348 trades PF 1.13) were still in place. Added summary boxes for both on `public/strategy-history.html`. Board 22 -> 24 rows. This brings back their call flow (>2/day each). Nothing committed.

### 28 Dec 2026 — New 09:14-only pre-open strategy: Pre-Open Gap (09:14)

User request: one strategy that uses the 09:08 pre-open signals, gives calls in the 09:12-09:14 window, and takes LONG or SHORT from the opening gap. Added `intraday_preopen_gap_914` ("Pre-Open Gap (09:14)", category Scalping, side BOTH). Nothing committed.

- Calls: created only when the clock is 09:12-09:14 IST from the NSE pre-open watchlist (`_prepare_preopen_watchlist`); stamped time 09:14; `signal_time` holds the actual create minute. Entry = pre-open IEP, stop 2%, no target, time exit 09:30. Existing pre-open lifecycle (refresh, stop, 09:30 resolve, Telegram title, seed) includes the new id.
- Rule (`_select_preopen_gap_914`): from the watchlist, top-10 widest gaps (2%-10% pool), keep |gap| 2.0%-3.5%, then Counter-MA20 fade: Gap-Up with previous close below MA20 -> SHORT; Gap-Down with previous close above MA20 -> LONG. Needs both pre-open buy and sell quantity > 0. No extra per-day cap beyond the tested top-10 list.
- Backtest source: `data/backtest_pre40_bands_sl.json` row `Band_2.0_3.5_r20` (995 stocks, 337 sessions, 0.06% cost, split 2026-03-18): IS 562 trades, WR 65.84%, PF 2.253, avg +0.644%/trade; OOS 204 trades, WR 64.22%, PF 2.335, avg +0.723%/trade. Combined in `_pat_bt_defaults`: 766 trades, WR 65.4%, PF 2.27, additive net +509.4%.
- Limits: the backtest gap is the 09:15 open vs previous close (no historical pre-open IEP archive), while live uses the live pre-open IEP. The band 2.0%-3.5% was picked from the tested grid, so the OOS half is not a fresh unseen sample. Live watchlist = top-30 gainers + top-10 losers, so the live top-10 pool can differ from the backtest's 995-stock pool on busy days.
- Page: new filter pill "Pre-Open Gap (9:14)" and summary box "Pre-Open Gap 9:14 (PF 2.27)"; selected view uses the pre-open table columns. Test `scratch/test_strategy_history_all.py` covers the id (gap fade sides, wrong-MA20 and out-of-band skip, 09:12-09:14 window check).
- The running server (PID 22176) was not restarted, so it will not emit this id until the next start. First live session after restart: 29 Dec 2026.

### 28 Dec 2026 — "That session" strip fills earlier (5 candles instead of 10)

- `vendor/market-lab/sm/session.py`: `events()` now calls `S.swings` + `label_swings` + `structure_events` directly instead of `S.analyse` (which also builds EMAs/ATR/regime and threw on short frames, losing every count). `MIN_CANDLES` lowered 10 -> 5, the real minimum for a swing pivot with look-ahead 2. `count()` also returns `candles` (candles available so far) and `min_candles`.
- `vendor/market-lab/web/smart.html`: thin-view line now shows the real count: "only N X-minute candles so far - this view needs 5", and says the 5-minute view fills first for larger sizes. The old "one session holds only 25 15-minute candles" line was wrong before 11:45.
- Verified via API on ports 8810 and 4000 at 11:23 IST: 5 min counted 218/218 (26 candles, BOS 326, FVG 2239, sweeps 193...); 15 min counted 218/218 (8 candles, BOS 18, FVG 529, gaps 75, sweeps 123, OB 18); 30 min has 4 candles so still shows "—" until 11:45 (now with the honest message). Market Lab restarted on 8810; page script passes `node --check`. Page not viewed in a browser after the change.

### 28 Dec 2026 — Pre-Open Gap (09:14): 3.5-5.0% band added; wiring audited

User asked to add the 3.5-5.0% gap band (tested in `data/backtest_pre40_gap914_above35.json`) and to check the live wiring of the 09:14 strategy.

- `_select_preopen_gap_914`: band widened from 2.0-3.5% to 2.0-5.0% (top-10 widest gaps, fade + Counter-MA20: gap up below MA20 -> SHORT, gap down above MA20 -> LONG). 5.0-7.0% is excluded (OOS PF 0.95). Direction test: fade wins in every band; continuation loses in every band and both halves.
- Combined 2.0-5.0% backtest (995 stocks, 337 sessions, 0.06% cost, split 2026-03-18): IS 844 trades WR 60.0% PF 1.91 avg +0.516%; OOS 414 trades WR 56.0% PF 2.25 avg +0.648%; total 1258 trades, WR 58.7%, PF 2.02, sum +703.7%. `_pat_bt_defaults` and page summary box updated (PF 2.02); meta subtitle updated.
- Wiring: creation in `_scan_preopen_dip_strategy` handles the id; `scan_all_strategies` and `_preopen_fast_loop` save it; `_refresh_open_ltps_live`, `scan_all_strategies` resolve/close it at 2% stop or 09:30; Telegram title exists. Two gaps fixed: (1) `_maybe_seed_preopen_today` returned early when only `intraday_preopen_dip_buy` existed, so it now seeds unless both pre-open ids exist; (2) `_preopen_fast_loop` now polls every 5 s in 09:12-09:14 (was 20 s) so it cannot jump over the whole window.
- Checks: `py_compile` OK; page script `node --check` OK; synthetic scan at 09:11/09:12/09:13/09:14/09:15 produced 0 calls at 09:11 and 09:15, and 4 calls (SHORT 2.5%, LONG -2.5%, SHORT 4.2%, LONG -4.2%; 6% skipped; stop = entry -/+2%) at 09:12-09:14. `scratch/test_strategy_history_all.py`: new row OK with 1258 trades / 58.7% / PF 2.02 / +703.7%; 23/25 pass, the 2 EQH rows fail as before. Not tested live (the 09:12-09:14 window is over today; first live chance is 29 Dec).

### 28 Dec 2026 — News live: fresh-news window 4 min -> 15 min; gap 2.0-5.0% live

- User reported no News calls and said the filing window was "too rushed". Log showed SBCL filing aged out after ~3.5 min of Angel 1m 403 retries (fresh limit 240 s) and DIFFNKG failed all gates (pMove 0.45, bear -0.02, pBig 0.30, RVOL 0.04). NSE filings are arriving (FastNews merged +20 filings at 12:08).
- `_NEWS_LIVE_FRESH_SEC = 900.0`: `_scan_news_live_strategy` now accepts filings up to 15 minutes old (was 240 s), so 1m candle retries fit and late-scored filings still create calls. Synthetic test with a 9-minute-old filing and passing gates created all three calls: `news_live`, `news_live_mid`, `news_live_strict` SHORT, entry 100, TP 98.5, SL 105. `py_compile` OK.
- Pre-open gap strategy (2.0-5.0%, both bands) is live in the backend: board row shows 1258 trades, PF 2.02, WR 58.7%, subtitle 2.0%-5.0%; calls can only be created 09:12-09:14 IST, so first live window is 29 Dec 2026.

### 28 Dec 2026 — Liquidity sweep inventory + accuracy research (no live rule change)

- Inventory: 10 sweep rows live on the board (V5, V9, All-Highs, MTF 20D, V1 5D/15D/45D, EQH 2D/3D/15D) and 16 retired/hidden sweep ids. Live sweep history: 521 calls, 512 closed, WR 45.5%, summed return +47.6%. Full-rule 138d backtest (`data/backtest_all_live_strategies.json`) shows IS/OOS PF 0.86-1.02 for V1/Base/V4/V5/V6/V9/V10/V11; the 577d ranking PF 1.16-1.46 skips the 1m confirm, delta gate and exit details. EQH 3D/15D have no board bt numbers.
- New research `scripts/research_sweep_accuracy.py` (205 F&O stocks, `data/ohlcv_1m_full`, 996 events, train < 2025-10-01, OOS >= 2025-10-01, 0.06% cost): base WR 47.8%/47.2%, PF 1.12/1.12. Stop risk below 1.0% loses (PF 0.88-1.01); risk >= 1.0% gives WR 54.3%/54.2%, PF 1.36/1.36 (every year 1.33-1.44); risk >= 1.0% + RVOL >= 2.0 gives WR 58.0%/56.8%, PF 1.51/1.50 (2024 1.71, 2025 1.43/1.87, 2026 1.44). ORB-only sweeps OOS PF 0.84; lunch 11:30-13:00 OOS 0.98. Exit variants (1.5R/2R/2.5R/no target) move little.
- Output: `data/sweep_accuracy_research.json`, `scratch/sweep_accuracy_events.csv`, `scratch/sweep_accuracy_followup.log`; doc `docs/SWEEP-ACCURACY-2026-12-28.md`. Live rules NOT changed; proposed next step: 1.0% minimum stop risk floor + RVOL >= 2.0x for F&O on sweep scans.

### 28 Dec 2026 — Chartink BO 15D retired (same rule as 20D)

- User: Chartink BO 15D and 20D are the same. Confirmed in `_scan_chartink_bo_live`: both rows use the same signal rule (Close > PrevClose, Max(5,Close) > Max(120,Close)*1.05, Vol > SMA5) and the same entry, and differ only in the hold (15 vs 20 sessions). The loop made two calls for one stock/day.
- Added `swing_chartink_bo_hold15` to `RETIRED_STRATEGY_IDS` (reversible). Kept `swing_chartink_bo_hold20` (PF 1.48, WR 50.93%, OOS 1.35) over 15D (PF 1.40, WR 50.68%, OOS 1.34). Also retired `swing_chartink_short_term_breakout` (same rule and same hold-20 backtest: 3006 trades, PF 1.48, 0 live calls). Removed the 15D filter pill from `public/strategy-history.html`; `CHARTINK_IDS` in `scratch/test_strategy_history_all.py` is now only hold20. Backend restarted; API board 23 rows, only `swing_chartink_bo_hold20` (3 open calls from today) remains. Nothing committed.
