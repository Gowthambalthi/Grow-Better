# Run doc — OpenAlgo dev server

## Reproduce uncommitted artifacts
- No env copying needed: this thread runs in the main checkout (`C:\Users\goutham\openalgo`), where `.env` already exists (gitignored). In a fresh worktree, copy `.env` from the main checkout first.
- Dependencies: `npm install` if `node_modules` is missing.

## Run the server
- Entry: `node Server.js`. Port comes from `process.env.PORT` → `.env` (`PORT=4000`) → fallback 4000. **Note:** `.env` already sets `PORT=4000`; do NOT set `PORT=0` in the environment (earlier sessions did, making the server bind a random port).
- **Port is wherever it was last started — 4200 in some sessions, 4000 in the 24-Sep sentiment session (`netstat -ano | grep 0.0.0.0:4000` to confirm).** A long-lived browser tab at the old 4000 origin kept serving its own cached page after code changes, so every UI fix looked like a rollback. Running on a fresh origin forces a clean load; a new origin is the reliable way to show the user current UI.
- Start detached (PowerShell, stdout/stderr to SEPARATE files — PS fails if both share a path):
  ```
  powershell -NoProfile -Command '$env:PORT="4200"; (Start-Process -FilePath "node.exe" -ArgumentList "Server.js" -RedirectStandardOutput "<log>" -RedirectStandardError "<log>.err" -WindowStyle Hidden -PassThru).Id'
  ```
- Use single quotes around the whole -Command so bash does not expand `$env:PORT`.

## Your Positions — HOLD / SELL panel
- The Terminal's first section answers "hold or sell?" for the user's OWN live Angel book: `GET /api/gb/positions` (add `?force=1` to refetch).
- Judgement lives in `common/market/positionAdvisor.js` (pure logic — positions come from the broker, evidence from the scan/calls/tick board). Server.js does the fetch and the notify loop; the UI only renders.
- Exit alerts: a 60s timer inside Server.js (market hours only) pushes in-app notifications and a Telegram alert via `notificationService.sendAlert` on verdict CHANGES — a new position (either verdict), an exit signal, or an exit clearing. Plain HOLDs stay silent. Deduped in `data/position_advice_state.json` (resets daily).
- To re-test the alert path without spamming: temporarily rename that state file — the next pass treats every position as NEW and fires once per position.
- Positions come from `/rest/.../getPosition` (intraday/MIS, netqty<0 = short) plus holdings; both need a live Angel session, so with no session the panel reads "Angel One not connected".

### Every position gets an AGREED exit — `common/market/positionExitPlan.js`
- **The gap this closes:** `t1`/`t2` came only from OUR call record, so a position the engine did not open was managed on a stop alone — verified live (`KALYANKJIL t1 null t2 null`). A stop with no target caps the loss and leaves the exit to be improvised under stress.
- Order of operations in `refreshPositionAdvice`: **exit plans are built BEFORE `buildAdvice`**, because the advice reads them for targets (and for the stop when we have no call on that side). `GET /api/gb/exit-plans` reads them on their own.
- **The stop is identified, not invented** — same `stopLevels.identifyStop` machinery the entry uses (3-bar micro swing / VWAP / 10-bar swing / Camarilla / session extreme / ATR), plus two guards: it is pushed out if it sits inside one 5m candle (`minStopCandleMult` 0.45), and capped/floored into the 0.20–1.2% band.
- **Targets adapt to how far the candles actually move.** The average range of the recent COMPLETED 5m and 15m candles is measured as a % of price and the widest sets a bucket: **>=2% → target 2.0%**, **>=1.2% → 1.5%**, **>=0.7% → 1.0%**. Below that the stock is quiet, so the target is the **15m swing, else the 5m swing**, else a 0.6% floor — a quiet stock is not going to travel a round percentage, and aiming at one parks the trade in the never-reached bucket the ledger measured at 84–93%. Verified live on two real positions: `JSWINFRA` (15m range 1.85%) got T1 +1.5% / T2 +3%; `KALYANKJIL` (15m 0.20%, no swing readable) got T1 +0.6% / T2 +1.2% off VWAP.
- **The plan is KEPT and managed, not re-derived every minute.** The stop only ever moves TOWARD price: T1 reached → stop to break-even (`trail: breakeven`), T2 reached → stop to T1 (`trail: at-t1`). A target is extended ONCE if the candles grow materially longer (>=1.4x) before T1 is hit. A plan that merely re-reads the same levels raises no event, so there is no alert spam — verified: second pass produced **0** events.
- **Delivery is tracked on the plan (`notified`), and the alert is NOT gated on the refresh's `notify` flag.** That flag is intent; this is the exit. A plan created on a silent pass used to have its event dropped — the stop existed on disk and the user was never told. Now a silent pass carries the message forward, and `markNotified` is called only AFTER dispatch, so a send that never happened is retried. Verified: create → carried → 0 after marking.
- Phone alert (`kind: 'EXITPLAN'`, exempt from the entry cooldown and the daily cap like `POSITION`/`REPORT`, keyed by revision) carries the whole exit in one message: entry, STOP with risk %, T1, T2 with %, R:R (and "thin" when the target barely pays for the risk), the target basis and the stop basis. Verified SENT for both live positions.
- UI: the positions table has **Stop / R:R / T1 / T2** columns with the plan basis in the tooltip, the percentages beside each level, a `thin` flag, and `BE` / `@T1` markers once the stop has trailed. 16 columns, 0 header/cell mismatch.

## Phone alerts
- One gate for everything that reaches the phone: `common/notifications/phoneAlert.js` → `notificationService.sendAlert` (Telegram today; WhatsApp when its keys are set).
- What sends: new BUY call (`CALL`, with stop/T1/T2/risk), call closed (`EXIT` — stop hit / target 2 / back to break-even / time exit), fresh 10s bursts on the signals board (`SIGNAL`, best 5 per scan, |10s| >= 0.15%), sudden surges and dead-volume revivals (`STRONG_BUY`), position HOLD/SELL verdicts (`POSITION`), the agreed stop+targets for every position (`EXITPLAN`), and the 15:15 day report (`REPORT`).
- Rate limiting: one entry alert per symbol per 20 min (shared across CALL/SIGNAL/STRONG_BUY), max 80 entry alerts/day, only 09:00–15:40 IST. EXIT, POSITION and REPORT are exempt — an exit held back by a cooldown is the one failure that costs money. Tune in `ENTRY_COOLDOWN_MS` / `SOFT_CAP_PER_DAY`.
- Inspect it: `GET /api/gb/phone-alerts` → `{ status, recent }` (status has inWindow, sentToday, suppressedToday, failedToday, lastSent, lastError). Log: `data/phone_alerts_log.json`, state: `data/phone_alerts_state.json` (both gitignored). UI shows the same strip in the Your Positions header plus a Test button (`POST /api/gb/phone-alerts/test`).
- "No alert arrived" triage: check the log — `sent:false, why:"cooldown…"` means it was deliberately held; `sent:false, error:"…"` is a transport failure (usually the bot token or chat id in `data/notification_settings.json`).

## Watchlist (user-built)
- `GET /api/gb/watch` (rows enriched on read from the signals board, tick board and position advice), `POST /api/gb/watch {symbol}` to add, `POST /api/gb/watch/remove {symbol}` to drop.
- Store: `data/user_watchlist.json` (gitignored, user state — never rebuilt by a scan). Logic in `common/market/userWatchlist.js`.
- Membership: every live position is added automatically as `POSITION` when `refreshPositionAdvice` runs (only with a broker session, so a disconnect cannot wipe the flags). Anything else is added by hand with the ☆ next to a symbol in Your Positions / Live Movers / Intraday Signals.
- Removing a HELD position MUTES it (`muted: true`) instead of deleting, so the next position sync cannot put it straight back. The tombstone is forgotten when the position closes, so re-buying the name watches it again.
- UI: WATCHLIST tab (`#gbWatchWrap`), refreshed with the positions panel every 15s. `window.gbStar(sym)` renders the ☆/★ and reads `window.gbWatchSet`; a click repaints all tables immediately, not on their next poll.

## Stop losses — identified, never a flat percentage
- One module decides every stop in the app: `common/market/stopLevels.js` → `identifyStop({ side, ltp, bars, dayLow, dayHigh, cam, opts })`. It accepts either a 1m bar array or a `fetchIntradaySeries` result.
- Candidates in priority order (tightest structure first): 3-bar micro swing → VWAP → 10-bar swing → Camarilla S3/R3 → session low/high → ATR band (0.6× ATR14). The first whose distance from entry sits in the risk band wins; the band is 0.2%–0.8% (1.6% for `SWING-SUITABLE` calls). Tune in `DEFAULTS` at the top of the module.
- If nothing lands in the band the basis SAYS which case it is (`levels too tight … floor`, `nearest structure … capped at 0.8%`, `no level readable … guard`). A stop is never silently invented.
- Stops are stored on each call as `stopLoss` + `stopBasis` (the sentence) + `stopLevel` (the level name) + `stopLevels` (all candidates). The Terminal shows the level in the calls table's Stop column and as a tooltip; the positions table shows the basis as a tooltip plus the live % to the stop.
- Ask for any stock's identified stop: `GET /api/gb/stop?symbol=RELIANCE&side=LONG|SHORT[&ltp=…]` → `{ stop, riskPct, level, basis, candidates }`.
- Positions: `refreshPositionAdvice` in Server.js prefetches 1m bars for the names actually held and passes them as `ctx.bars`, so a position with no same-side call still gets a structural stop instead of the raw session extreme.
- History note: every call before this change carried a flat `stopBasis: cap0.6pct` (0.6% below entry, no level) — the candle branch in the old code tested `c.series.length` on an object, so it never ran. `data/live_calls.json` shows 108 of 119 calls that way; calls created after the change carry `stopLevel`.

## Entry rules — the fast windows must not fight the slow ones
- `rocSignal` in `common/market/liveCallEngine.js` refuses a 10s burst buy when the 5m/15m are falling (`roc5 <= -0.35` or `roc15 <= -0.70`, constants `AGAINST_5` / `AGAINST_15`) — a pop inside a sell-off is a bounce, not a turn — and mirrors it for a 10s drop inside a strong rise. The 30s window must also agree with the 10s.
- Two further confirmations apply to a fast entry even though it skips the slow REST gates: volume-at-price is not HEAVY-TOP, and the buyer structure is not `BIG SELLING` for a buy / `BIG BUYERS HOLDING` for a short. Both become a WAIT with the reason spelled out on the row (`veto` in `scanSignals`).
- Worked example: QPOWER, 15m `-0.81%` with a `+0.44%` 10s burst that used to print BUY, is now WAIT with "bounce inside a sell-off". It later fails the 5m/15m and shorts as a breakdown instead.

## One-press orders (⚡BUY / ⚡SHORT)
- UI: the Order column in Intraday Signals, Closed / Calls and the Watchlist calls `window.gbQuick(sym, side)`. No form, no typing — the press is the order. The result (or the refusal) renders in a toast that also shows the sizing arithmetic.
- `POST /api/gb/quickbuy { symbol, side, dry?, product? }` → confidence → risk budget → quantity, then entry MARKET order and an immediate SL-M stop order placed at the broker, then a LIMIT target at T1. Everything is logged to `data/quick_orders.json`.
- Sizing lives in `common/market/quickOrder.js`: confidence 0-1 from engine score, buyer/seller structure, MTF candle agreement, the fast windows, big-player flow and volume; risk = 0.25%-0.75% of capital by confidence; position ceiling 10%-40% of capital by confidence; quantity rounded down. On a small account the ceiling is what binds — the response says so via `cappedBy`.
- Capital comes from Angel RMS (`availablecash`) — never a guess. No session or no capital => no size, and the order is refused rather than guessed.
- Outside market hours, or with `dry: true`, the endpoint returns the plan and places nothing. A failed stop leg returns `unprotected: true` and raises a phone alert telling the user to place a stop manually.
- The stop is the engine's identified level (see below) whenever there is no same-side call to borrow it from.

## GTT auto-setup (the "clean setup" entry)
- `common/market/gttSetup.js`: a setup with confidence >= `GTT_MIN_CONFIDENCE` (0.60) is placed as a broker-side **SINGLE GTT** — trigger 0.05% through the entry, limit 0.10% past it, `timeperiod: 1` day — instead of a market order. Below the threshold the order goes in at market as before. Force either with `mode: 'gtt' | 'market'`.
- The rule sits at the broker and shows in the Angel One app; `data/gtt_pending.json` remembers the identified stop/targets.
- `protectFilledGtts()` runs on the same 60s timer as the position advice: once the position appears, the SL-M stop and the target limit go in on those levels and the record is cleared. A failed stop leg raises a phone alert saying the position is UNPROTECTED. Records that never filled are dropped the next day.
- Routes: `GET /api/gb/gtt` (rules + pending), `POST /api/gb/gtt/protect` (run the protection pass now — a no-op with nothing pending), `POST /api/gb/gtt/probe` (create an invalid rule on purpose; a rejection proves the path, nothing is created).
- `angelone/gtt.js` treats BOTH `{status:false}` and `{success:false}` as failures — checking only the first made a hard GTT error look like an empty rule list.

## BLOCKER: Angel rejects every order from this machine (AG7002)
- `GET /api/gb/angel-ip-check` reports it: reads (RMS funds, positions, order book, trade book, GTT rule list) all answer, but **order placement and GTT create are refused**: "49.238.33.189 is not a registered IP, please check your registered IP."
- Consequence: the one-press ⚡BUY / ⚡SHORT and the GTT setup **cannot place anything** until the public IP of whichever machine runs Node is registered against the API key (SmartAPI dashboard -> My Apps -> IP registration / static IP). The quickbuy response adds that instruction to `notes` automatically when it sees the IP error.
- Reads working is why the rest of the app looks healthy — do not mistake it for placement working.

## Watchlist -> the Angel One feed
- `tickBoard.loadUniverse()` merges `userWatchlist.list()` into the live subscription pool, so a starred name always has ticks even when it sits outside the top-300 liquidity pool (pool 300 -> 301 on add, back to 300 on remove).
- Angel One's SmartAPI has NO watchlist API — there is no endpoint to read or write the watchlist in the Angel One app (checked the docs SPA bundle and the community forum). Anything claiming to sync the broker-app watchlist is not real; do not invent one.

## Session brakes — daily loss limit + opening window
- `common/market/riskGuard.js` is the ONLY brake, and it is enforced in the engine, not the UI: `rocSignal` consults `state()` before promoting any BUY/SHORT. The Terminal strip is just the readout.
- **Daily loss limit**: 3% of the day's capital, floored at ₹500 (`DEFAULTS` in the module). Capital comes from Angel RMS; until the broker reports it the limit is sized from `fallbackCapitalInr` and `limitSource` says so out loud. On breach every directional call comes back `WATCH` with `riskMuted: true` and the reason on the row. A brake, not a lock — `POST /api/gb/risk/reset` releases it for the day and records `manualResetAt`.
- **Opening window**: 09:15–09:20 IST, weekdays only. A directional call there must clear ONE MORE independent reading (`openingWindowExtraVotes`) because the pre-open auction is still washing out. Boundary verified: 09:14 false, 09:15–09:19 true, 09:20 false, Sunday false.
- **P&L is only what can be proven**: unrealised from the live broker positions (the same `pnlAmt` the positions panel shows), realised from orders THIS app placed and closed (`data/quick_orders.json`). A trade made and closed by hand in the broker app is not included, and `sources.limitation` says so rather than implying the total is complete.
- Wired: `refreshPositionAdvice` (Server.js) calls `notePositions({ rows, capital })`; `GET /api/gb/risk` (add `?refresh=1` to pull funds from Angel first), `POST /api/gb/risk/reset`. State `data/session_risk_state.json`, optional override `data/risk_settings.json`. UI: `#gbRiskStrip` above every Terminal section, amber when the limit was hit but released by hand, with a release button that only appears while it is actually holding calls back.
- Verified end to end: brake on => a 7/7-confluence name is held at `WATCH` (`riskMuted`); released => the same row is `BUY`.

## The board's cross-examination — 12 readings, `MIN_CONFLUENCE = 7`
- A directional call is not promoted on one reading. `confluence()` in `liveCallEngine.js` builds up to **12 independent votes** and `MIN_CONFLUENCE` requires a majority with slack; below it the row is downgraded to `WATCH` and NAMES the votes that disagreed. A missing reading is left OUT of the total rather than counted as agreement.
- The votes: 5m/15m ROC · the 10/20/30s windows · volume · order flow (buy:sell from the tick board) · VWAP side · VWAP stack · room left in the day range · index regime (Nifty) · **POC side** · **value area** · **flow delta** · **camarilla zone**.
- **Order flow at price (POC / value area / flow delta)** — `pocEngine.profileFromBars` builds the session volume profile; `pocVotes()` returns three votes because they answer three different questions: the price level buyers defend (POC), whether price has left the 70% value area, and who is doing the lifting right now (flow delta, the share of session volume closing in the upper half of its bar). `vel` is the bar-to-bar volume rate.
- **Camarilla** — prior-session S3/R3 from `common/market/camarilla.js`. Only the validated read earns a vote: a long confirmed by a trend day ABOVE R3, a short BELOW S3. Being merely on the wrong side of the range does not.
- **Order-flow veto (hard, not a vote)** — a call whose session tape leans the other way by ≥25% of volume is not a setup: it returns `WATCH` with `flowAgainst` and a reason quoting the delta, POC and value area. Milder disagreement stays a vote.
- All four of these appear as columns on the Terminal signals table (POC / VA low / VA high / Delta / Cam) so the confirmation the engine used is visible rather than implied.

## Signal ledger — measuring the board against itself
- `common/market/signalLedger.js` records every directional or downgraded signal with its full snapshot (status, confluence AND its individual votes, roc1/3/5/15, s10/20/30, volX, volRoc, VWAP side/stack, range position, structure, the identified plan) and later scores it against the 1m bars at +1/+5/+15 min: the move, MFE/MAE, whether the plan's target or stop was touched first, and the R multiple.
- **Only 09:15–15:00 IST on weekdays is recorded.** A post-close scan would write rows that can never score — and worse, seed the flip cooldown so the next morning's first signal reads as a flip.
- `GET /api/gb/signal-ledger` => `{ total, scored, unreliable, unscored, bySignal, byLabel, byConfluence, byFastVsSlow, byConfirmation, byExitRule, byTimeExit, recent }`. `byFastVsSlow` is the QPOWER question made answerable: does "slow frames one way, 10s the other" predict the loss? `POST /api/gb/signal-ledger/score` runs a pass now instead of waiting for the engine's throttle.
- **`byExitRule` / `byTimeExit` — added because the level race alone lies.** The outcome races the SAME stop against 1R / 2R / 4R (`R_RACE`), so exit rules can be compared off identical entries. Measured on the live board: **84–92% of trades reach NEITHER a target nor the stop inside the 20-minute scoring window**, and the plan's 2R target was hit first 3% of the time. So a "win rate" quoted off the 2R race is describing the target's distance, not the setups. `byTimeExit` is the honest number — hold a fixed age and close at market (m1/m5/m15 win %, average move, best, worst). `POST /api/gb/signal-ledger/rerace` re-measures already-scored rows that predate the multi-target race (bounded passes, `rerace: false` opts a single score pass out).
- **`byConfirmation` — does each confirmation actually pay?** Every confluence vote is counted twice, once when it AGREED with the call and once when it disagreed, and the two avg R are put side by side. This is what distinguishes a confirmation from decoration. Current reading off the live history (small n, mostly pre-gating — treat as a hypothesis, not a verdict): **volume carries real edge** (+0.24R agreeing vs −0.12R disagreeing), **camarilla is right-signed** (+0.02 vs −0.07), while **POC side shows no measurable edge, and `flow delta` currently reads INVERTED** (disagreeing scored better). Rows record the raw `poc` / `vaLow` / `vaHigh` / `flowBias` / `camZone` alongside `confluence.parts` so this can be re-queried directly rather than only through the vote labels.
- Rows whose recorded LTP and first bar disagree by more than `MAX_ENTRY_GAP_PCT` (2%) are stamped `outcome.unreliable` with a note and EXCLUDED from every statistic — a wrong entry otherwise manufactures enormous fake wins (a 17% "move" was produced from a stale entry during testing). The rows stay on disk so they are not re-fetched forever; the UI status line reports how many were excluded.
- UI: the `📊 Measure` button beside Rescan toggles the panel (seven tables: time exit, exit rule, confirmation edge, then by signal / by reason / by confluence / fast-vs-slow). The ⟳ Score now button scores new rows and then backfills the exit-rule race so the comparison is not starting from zero. Verified live: 4,729 scored of 13,211, 9 excluded as incoherent, 29-column signals table with 0 header/cell mismatch.
- The ledger is empty on a fresh session BY DESIGN — it fills from the next 09:15 outward. Do not read an empty ledger as broken.

## ONE-PRESS ORDERS — floors, lots, and the intraday-only rule
- **HARD FLOORS (`quickOrder.DEFAULTS`): `minQty = 16` shares and `minNotionalInr = 5000`.** They are absolute and OUTRANK the confidence-based sizing: a size that comes out smaller is lifted to the floor, and the response lists exactly which floor bound it. A ₹2,000 position costs more in brokerage and slippage than a 1% move on it returns, so this is a cost floor as much as a preference. Verified live on VMM: `sized to 1` → **50 shares = ₹5,079.50**, with floors `["minimum 16 shares (sized to 1)", "minimum order value ₹5000 needs 50 shares at 101.59"]`.
- **A trade the floors make unaffordable is REFUSED, not shrunk below them.** The refusal names the gap and what to change: *"a position this size needs ₹5,079.5 but the broker reports ₹143.98 free. The floors (min 16 shares / ₹5000) will not be broken to fit — lower them in settings, add funds, or raise allowLeverageMult."* Honest consequence on this account: a ₹5,000 floor against ~₹8,672 free means **one trade is ~58% of capital** (the confidence position cap is overridden by the floor). `allowLeverageMult` exists for exactly that; it is `1` by default because MIS margin varies per stock and should be a checked number, not an assumed one.
- **CHANGE THE LOTS, per order.** `POST /api/gb/quickbuy { lots: N }` overrides the sized quantity, and the floors still apply to the override (a manual `lots: 5` becomes 16, and says so). In the UI the result toast carries a **lots box + Re-size + Place with these lots**; a `lots` in settings pre-fills every box and is applied server-side (`size()` reads it), so the button, the API and any script all size the same.
- **Settings: `GET`/`POST /api/gb/order-settings`** → `data/quick_order_settings.json` (`minQty`, `minNotionalInr`, `allowLeverageMult`, `lots`). Read on every call, so an edit applies to the next press with no restart; a blank field means "use the documented default" (sent as null so the value can be unpinned rather than frozen). UI: the **ORDER SIZE** bar above the Terminal tabs, with the effect in force spelled out.
- **AUTO-BUY IS INTRADAY ONLY.** A delivery/CNC position is a decision to own the stock — not something a single press on a live scanner should do, since the scanner's evidence is about the next few minutes. A non-intraday request comes back as a **plan** (`autoBlocked: true`, `autoAllowed: false`, *"auto-buy is intraday-only, this is DELIVERY"*) with the size, stop and targets worked out, and places nothing. Verified both ways. `{ auto: false }` forces plan-only for intraday too.
- **Bug found while testing — a zero balance was treated as a balance.** Angel's RMS returns `availablecash: 0` when the funds view is empty or rate-limited, and `0` is not `null`, so the remembered-capital fallback never ran and every order failed with the misleading *"no capital available from the broker to size against"* while `notes` stayed empty. Non-positive readings are now treated as unreadable and fall through to the remembered figure, and the response says so: `notes: ["Angel RMS reported 0 — treated as unreadable", "Angel RMS did not answer — sizing against the ₹143.979 read earlier today, not a live balance"]`.
- **The remembered capital is kept fresh.** `riskGuard` stores `capitalLatest` + `capitalAt` on every successful read, kept separate from `capital` (the day's baseline the loss limit is sized from) — the limit must not drift when funds move mid-session, but sizing must use cash that is actually there. `capitalLatest` is preferred for order sizing and the note reports its age.
- ⚠️ **Current live blocker:** Angel's RMS is returning 0 and the last good read was ₹143.98, so with the ₹5,000 floor the app correctly refuses every entry. That is a funds/endpoint problem to fix, not a sizing one — the app is refusing rather than placing something unfundable.

## TOMORROW'S LIST, BUILT TONIGHT — `common/market/eodScan.js` + `scripts/runEodScan.js`
- **The failure it exists to prevent.** The morning list is made from yesterday's CLOSED structure: the quality filter, the engine scores, and the base list. All three used to be produced by whatever ran first that MORNING. On 22-Sep the 09:02 engine scan ran against a dead feed, wrote `scanned: 0`, and the board had nothing to read on the one morning it mattered — while the universe filter was five days old and the daily candles stopped at **16–18 Sep**. Nothing errored: a script that SKIPS everything looks exactly like a script that found nothing to do.
- **The chain, at 18:00 IST on weekdays** (`CFG.afterMin`, once per evening, `shouldRun()`):
  1. `fetchUniverseOhlcv.js --stale` — refresh the daily candles
  2. `fetchUniverseOhlcv15m.js --stale` — refresh the 15m candles
  3. `filterUniverse.js` — the liquidity/quality gate
  4. `scoreEngines.js` — the base-list quality gate
  5. **FREEZE the base list for the NEXT TRADING DAY** into `data/eod_scan.json`
- **`--stale` is what makes steps 1–2 a refresh instead of a no-op.** Both fetchers skipped any file that already existed with candles, and both had a HARDCODED `TO_DATE` (`2026-09-15` / `2026-09-17`). So the daily run skipped all 2,933 files, reported `skipped valid: 2933`, exited 0 — and the history silently stopped advancing. `--stale` skips a file only when its newest candle already reaches the target date; `TO_DATE` now defaults to **today in IST** (rolling), `FROM_DATE` to a year back, and `STALE_BEFORE` can pin the bar. Checked before the fix: **2,933 of 2,933 files were behind**, newest candles bunched at 16–18 Sep.
- **The freeze is the load-bearing part.** The list is stamped with the date it is FOR, and `preopenPicks.build()` reads it FIRST — but **only for the matching date**. `frozenBase()` returns null for today (today was already decided this morning) and null for a date it was not built for, so Monday's list can never be silently served on Tuesday. Fallback order is: frozen-for-today → live `engine_scores.json` → plain filtered universe.
- **An empty step is a FAILED step, never a result.** If the filter emits an empty universe or the scorer emits nothing, the step is marked not-ok, the run is marked not-ok, and the **previous good base is carried forward** — publishing an empty list for tomorrow is worse than serving yesterday's, which at least is real. `CFG.minBase = 20`.
- **Runs as a SEPARATE DETACHED PROCESS.** The chain shells out to the two fetchers, the filter and the scorer, and the fetch steps are synchronous — running it inside Server.js would block the event loop for minutes and stall every live route. The server only DECIDES the job is due (5-minute check) and spawns `scripts/runEodScan.js`; `POST /api/gb/eod/run` does the same on demand.
- **A skip-fetch run does not spend the evening slot.** `record.fetched` records whether the candles were actually advanced, and `shouldRun()` returns `due` while the refresh is still owed — otherwise a manual test run would silently consume the one thing the job exists to do. Verified: after a `--force --skip-fetch` run, `shouldRun()` reported *"prepared 2026-09-23 without refreshing the candles — the evening refresh is still owed"*.
- **Phone report** (`kind: 'REPORT'`, one per run): whether it is OK, the counts (candidates / universe / scored), the source, the top ten of tomorrow's list, and any step that failed. **AWAITED before `process.exit`** — an un-awaited send is killed on the next line, which is exactly how the first version of the runner printed a clean summary and told the phone nothing.
- Routes: `GET /api/gb/eod` (due? what did last night produce), `POST /api/gb/eod/run`. UI: the **TOMORROW strip** at the top of the MORNING LIST tab — date, candidate count, universe/score counts, whether the candles were refreshed, when it ran, and a ⟳ Build now button. Amber when the candles were not refreshed or the base is not for a future date; red when the run failed.
- Verified live: chain ran in **4–5s**, `universe 998 · scored 998 · base 347` for **2026-09-23** (the scorer had been producing **0**), report **SENT**, and the strip reads `for 2026-09-23 · 347 candidates (universe 998, scored 998) · candles NOT refreshed · ran 10:38 am`.

## The MORNING LIST (pre-open picks) — and the data trap it exists inside
- `common/market/preopenPicks.js`. Built against one specific failure: buying the top movers at 09:15 and watching them give it all back by 09:25. Three phases, all IST weekdays: **night-before** (base list from yesterday's closed structure), **pre-open 09:00–09:15** (read the indicative price + the pre-open order book), **confirm 09:21–09:25** (the pick must still hold its pre-open price or it is dropped by name as FADED).
- Routes: `GET /api/gb/preopen`, `POST /api/gb/preopen/sweep`, `POST /api/gb/preopen/confirm`. UI: the **MORNING LIST** tab (second in the Terminal), with a ⚡ button per row. Scheduler in Server.js sweeps automatically at 09:08–09:14 and confirms at 09:21–09:25, then pushes ONE phone alert (`kind: 'REPORT'`, exempt from the entry cooldown) with only the names that survived.

### THE TRAP, verified live on 22-Sep — do not remove the `certified` gate
- Before the exchange publishes the indicative price (which happened at **09:09:39** today, not 09:08), Angel's REST quote still reports the **PREVIOUS session**: `ltp` = yesterday's close and `exchTradeTime` = yesterday's last trade. `percentChange` is then **YESTERDAY'S move measured against a stale `close`**, NOT today's pre-open gap.
- Measured proof, same symbols 40 seconds apart:
  | | 09:09:27 (before publication) | 09:09:47 (after) |
  |---|---|---|
  | APLAPOLLO | ltp 2181.1, −3.92%, trade 21-Sep 15:59 | ltp 2180.9, **−0.01%**, trade 22-Sep 09:09:39 |
  | UPL | ltp 559.9, −3.47% | ltp 559.25, **−0.12%** |
  | HDFCBANK | ltp 739.5, +1.16% | ltp 738.85, **−0.09%** |
- Read without the gate, the board served **307 “actionable” names that were simply YESTERDAY'S movers** (APLAPOLLO −3.92%, UPL −3.47%, PIRAMALFIN −3.47%) — i.e. it automated the exact mistake the module was written to prevent. With the gate: **965 of 983 certified, 33 actionable**, and a completely different list.
- The gate is `Row.certified`, computed in `readQuote` from `exchTradeTime`. **Angel writes `DD-Mon-YYYY` ("22-Sep-2026"), not `DD-MM-YYYY`** — comparing against the numeric form never matched, which made every row look uncertified and silently rejected a hundred live reads. Both spellings are accepted now; the unit cases are in the module comment.
- The pre-open **book is live even while the price is not** (buy/sell qty updated every 15s from 09:06). It is surfaced in the `why` text during that window but never promotes a side on its own — a one-sided book is reported as "no read", because "sell qty 0" at 08:52 means no sellers have arrived, not infinite demand.

### Base list must not depend on the day's scan
- The base comes from `data/engine_scores.json`, but a scan that runs while the feed is down legitimately writes **zero** results — which happened at 09:02 today and left the morning list with nothing to read. When the scored list has fewer than 20 candidates the base **falls back to `data/universe_filtered.txt`** (998 liquid names) and then `nse_universe_3000.txt`, and the fallback reads the WHOLE list rather than the first N — an alphabetical slice would only ever see A–C names.
- A full sweep of ~1000 names is ~30–45s (50 tokens per quote call, 1.1s between batches).

## "Intraday signals not working" — the three causes, all fixed 22-Sep
Diagnosed live at 09:25–09:43 while the market was open. The board was **empty**, then showed **995 rows all reading "no data"**. Three separate faults stacked, and each one alone was enough to stop it:

1. **No candidates.** `data/universe_filtered.json` was overwritten at 09:02 with `passed: 0` by a morning filter run that could not read its inputs, and `data/engine_scores.json` then scored 0 stocks. `scanSignals` takes its candidate list from engine_scores, so it returned 0 signals — and 0 is a *valid* answer, so nothing errored and nothing logged. The file is repaired from git (broken copy kept at `.freebuff/universe_filtered.broken-22sep.json`) and three guards now exist:
   - `filterUniverse.js` REFUSES to overwrite a good universe with an empty run (writes the rejections only).
   - `scoreEngines.js` treats a fresh-but-empty filtered list as **failed**, not as a result, and regenerates; if that still yields nothing it falls back to `universe_filtered.txt`.
   - `scanSignals` falls back to `universe_filtered.txt` → `nse_universe_3000.txt` when the scored list is empty, and logs which it used.
2. **The 20-bar floor.** `fetchIntradaySeries` demanded ≥20 one-minute bars, but the new session only has a handful during its first ~20 minutes — so it returned `null` for **every** symbol from 09:15 to ~09:35, which is exactly when the board matters. `computeRoc` and `velocityScore` had the same floor internally, which is why the board showed 995 rows of "no data" once candidates worked. Now: series floor 3 bars (marked `shortHistory`), `computeRoc` floor 6, `velocityScore` floor 6, and `roc15` stays `null` until it can actually be computed (the signal logic reads a null long window as "not yet up", never as permission to fire).
3. **The forming bar's zero volume.** The newest 1-minute bar is still forming and is routinely at 0 volume when read, so `volRoc` computed as `-100%` on row after row. The engine reads ≤-50% as "volume collapsing" and downgrades to WATCH — one artefact was enough to hold back **every BUY** on the board. `volRoc` now measures the last bar that actually traded (exposed as `volumeLastBarForming`).

Also removed: `liveStockQuoteService.js` defined `fetchIntradaySeries` **twice** (identical), with a duplicate `module.exports`. The second copy silently won, so an edit to the first changed nothing — worth remembering when a fix appears to do nothing. Backup at `.freebuff/liveStockQuoteService.bak.js`.

Verified after the fixes: 994 rows, **990 with a real read**, `volRoc` present on 962 rows with **zero** `-100` artefacts, and 5 actionable SHORT calls at 5/5 confluence with the WATCH rows naming the vote that failed.

## The 09:20 HARD CUT — pre-open is not an intraday source (22-Sep)
- `preopenPicks.afterCut()`: weekdays at/after 09:20 IST the module refuses `sweep()`, `confirm()` only runs 09:20-09:25, and `get()` reports `stopped: true`.
- The UI collapses the Morning-list panel to a one-liner pointing at the Intraday Signals board. The list returns at 09:00 next session.
- GOTCHA fixed: `get()` used `Object.assign(base, cached)` so the cached file's stale `phase` overwrote the live `phase()`. Live values must be assigned AFTER the spread.

## Second stall (22-Sep ~13:50-14:10) — two more root causes, both fixed
1. **No TTL on the instrument master.** `angelInstruments.refresh()` downloaded the FULL scrip master (~29s) on EVERY `fetchAngelQuotes` call, and `scanForNewCalls` fetched quotes per-symbol (~700×) → a 25-minute scan. Fixed: 6h TTL in `refresh(force)` + scanForNewCalls now pre-fetches all candidate quotes in ~14 batched calls of 50 tokens.
2. **TOTP login collision.** Angel rejects a second login with the same TOTP code (403). `tickBoard.start()` did its own `angelAuth.login()` at every retry, colliding with the REST session → WS feed died at startup. Fixed: tickBoard now reuses `liveQuoteEngine.getAngelSession()` (exported) and only falls back to a fresh login.
3. **`tickBoard.buildBoard()` treated as a promise** — it's synchronous; `await …catch()` threw `catch is not a function` on every tick, killing scanMovers→trackCalls (exit tracking!) after signals. Found by the new throttled tick-error log. Fixed with a try/catch sync call.
- After all three: signals refresh every ~60-100s, 295 rows carry live 10s/20s/30s windows, WS subscribed 300 tokens, no tick errors.
- Diagnose this shape fast: single quote took 26s → instrument-master re-download; login OK then instant 403 → TOTP collision.

## Board stall diagnosis path (22-Sep 12:30-13:35) — three stacked faults
1. `tick()` had NO overlap guard: setInterval(5s) + slow ticks stacked concurrent Angel calls → rate-limit storm → heavy scan starved → board stale. Fixed with `state._tickRunning` single-flight in `liveCallEngine.tick`.
2. Angel REST 403 (expired JWT) made every `fetchLiveStockQuote` burn a 5s timeout before Yahoo — ~700 quotes ≈ 7 min of timeout tax per scan. Fixed with the `_angelBreaker` circuit breaker in `liveStockQuoteService` (3 fails → skip Angel 10 min + drop the dead cached session so the next attempt relogins).
3. The tick's outer `catch (_) {}` swallowed every error in silence. Now logs once per 5 min (`[engine] tick error`).
- The signals board shows a red "DATA STALE — last update X min ago" banner when `live_signals.json` is >3 min old, so a dead feed can no longer pose as "No signals yet".
- Honest cadence note: a full heavy chain (scanForNewCalls + scanSignals, ~1000 names × 2) takes 4-7 min in-server. That is the current refresh rate, not a bug.

## Evening summary — stops & booked profit are NOT instant (22-Sep)
- `EXIT` and `EXITPLAN` phone alerts are **queued** (`data/phone_digest.json`), not sent — an exit is a result, not an action. The alert log records them as `queued for evening summary (N queued)`.
- At **15:45 IST** one `📋 EVENING SUMMARY` message delivers everything queued, then clears the queue. Fired from the engine tick via `phoneAlert.maybeSendDigest()` (runs every tick, once-per-day guarded by `digestSentFor` in the state file).
- BUY/SHORT/STRONG_BUY/POSITION/SIGNAL alerts still go out instantly — only results are digested.
- Verified end-to-end: EXIT → queued, EXITPLAN → queued, forced-time digest → SENT with all 3 events, then queue cleared.

## Angel WebSocket 429 — do not restart the server in a loop
- The tick board (which feeds the 10s/20s/30s columns) subscribes fine — `resolved 300/301 symbols`, `subscribed 301 tokens` — but the handshake itself is rejected: `WS ERROR: Unexpected server response: 429`, then `Auto-reconnecting in 600s`.
- Angel rate-limits WS **connections**. Every server restart opens new sockets, and repeated restarts during a session push the limit up until connects fail outright. A burst of restarts while fixing the signals board caused exactly this.
- So: when the 10s/20s/30s columns are `-` and `/api/gb/movers` reports `stocks: 0` with `feedDead: 0`, check the log for 429 before touching anything. The board auto-reconnects after its backoff; restarting only extends it.

## Identifying the running version
- The build chip is gone (it was rolled back with the rest): `GET /api/gb/build` returns 404 and the page prints no `build <sha>` stamp. Check the checkout instead with `git log -1 --format=%h`, then reload - if the Terminal still shows a panel the current commit removed, that tab is stale.
- The auto-reload guard is gone too, so a long-lived tab keeps its own DOM and its own JS. After a code change, close the tab and reopen it, or hard-refresh (`Ctrl+Shift+R`).
- Tick-dependent UI: the ROC 10s/20s/30s columns and the 10-second BUY/SHORT rule read the Angel tick board (`data/live_tick_movers.json`). When the feed is dark (`/api/gb/movers` returns `stocks: 0`, Angel login 403), those cells render `-` and no fast signal can fire. That is the feed, not the UI.

## Entry Signal Overhaul (24-Sep)
- `liveCallEngine.js`: camarilla `[object Object]` fix (object rendered as zone/R3/S3), float prices `.toFixed(2)` in alert messages, spaced-stock exclusion (`spacedStock`: ≥⅓ of the last 30 1-min bars dead-volume → excluded from today's scans), candle gate on call creation (near 2m/3m/5m candles all DOWN → no BUY), stop-out re-entry cooldown (45 min after an SL close blocks re-entry on that symbol), SIGNAL push tier (`strong` flag = confluence ≥2/3 + volume not collapsing; plain bursts dashboard-only).
- `phoneAlert.js`: SIGNAL kind without `strong: true` is dashboard-only — the concrete 9:15–9:30 flood fix. CALL/EXIT/POSITION/REPORT unchanged.
- `quickOrder.js`: zero/invalid targets recomputed from entry−stop risk (the AEROFLEX T1 0 bug); `enforceConfidence` gate blocks AUTO orders below 55% confidence — returned as a plan, nothing placed. Manual/dry/delivery plans are NOT blocked.
- `Server.js`: quickbuy recomputes zero T1/T2 from the call record; passes `enforceConfidence: willAutoPlace` so only genuine auto-placements are gated.
- `public/index.html`: movers panel reuses `gbSigStaleBanner()` so a stuck feed never looks like a quiet market.

## Tick feed watchdog (24-Sep) — the "10s/20s/30s suddenly stopped" fix
- Root cause: `angelone/marketFeed.js` auto-reconnects with the SAME captured session forever. If Angel invalidates that JWT mid-session (3h expiry, TOTP login collision), every reconnect fails silently and the board keeps building empty — no error, no recovery, columns dead until a manual restart.
- Fix: 30s watchdog in `tickBoard.js`. During market hours, no tick for 90s → logs `[tickBoard] WATCHDOG: no ticks for Ns...`, stops sockets, calls the new `liveQuoteEngine.invalidateAngelSession()` (forces a fresh TOTP login shared by WS + REST), waits 5s, restarts. Max 3 restarts/hour (rolling) so a live 429 throttle is never hammered. `start()` stamps `lastTickAt` so the watchdog can't false-fire on boot.

## Overtrading caps (24-Sep) — 198 calls/day → 35
- `liveCallEngine.js`: `MAX_CALLS_PER_DAY = 35` hard cap enforced at the top of the creation loop (logged when hit); `MAX_CALLS_PER_TICK` 8 → 2; `MIN_CALL_GAP_MIN` 30 → 45; SIGNAL burst alerts 5 → 2 per scan.
- `phoneAlert.js`: `SOFT_CAP_PER_DAY` 200 → 60 (entry-style Telegram alerts).
- History: 108 calls 21-Sep, 198 on 22-Sep, 123 on 23-Sep — all well past the 30-40 the user wants.

## Terminal UI cleanup (24-Sep)
- `public/index.html` style layer: sticky uppercase headers (11px), 7px/8px padding, zebra rows + hover, tabular-nums for aligned prices, slim scrollbars, unified tab-pill and status-strip styling, P&L cards forced to stack above the calls table (fixed merged-markup glitch), stop column gets a `·` separator before the stop basis.
- Theme safety: light theme previously rendered dark hardcoded `#161b22` headers with dark text (unreadable). Light theme now uses `#f6f8fb` header / `#1a2230` rows; dark unchanged. Verified both themes via computed styles.
- Signals table still scrolls horizontally (29 columns ≈ 2,360px in a 1,449px viewport) — by design; the slim scrollbar + sticky header make it navigable. A column-show/hide toggle would be the next improvement if wanted.

## ORB + Gap-Hold confluence votes (24-Sep, from the intraday-strategies playbook)
- `liveCallEngine.js` computeRoc: `openRange` = 09:15-09:30 first-15-min high/low from 1-min bars; breakout ABOVE/BELOW/INSIDE; confirmed = clears the edge by >=0.05% with opening-window volume >=1x day average (fakeout filter). `gapHold` = today open vs yesterday close; <0.5% = NO-GAP (left out); UNFILLED supports continuation, FILLED = opening move lacked conviction.
- `confluence()` now 12 votes: `opening range` (yes = direction-matched volume-confirmed breakout; no = broken against; left out = INSIDE) and `gap hold` (yes = unfilled gap in trade direction; no = filled; left out = NO-GAP).
- Board rows carry `orbTxt`/`gapTxt`; signals table has ORB + Gap columns with tooltips.
- Unit-tested with synthetic bars: breakout-above confirmed w/ volume, gap-up unfilled votes yes for BUY, filled gap votes no, INSIDE left out, NO-GAP left out.

## Terminal restructure per user spec (24-Sep evening)
- Swing trades REMOVED from the engine: no call is ever tagged SWING-SUITABLE, all calls go to Telegram with stops/targets, risk cap fixed at 0.8%, SWING pill removed from the calls panel. (User: "remove swing trade as now, we make work later on them".)
- Watchlist tab + section removed from the Terminal entirely.
- ALL-view priority = DOM order: Morning list → Your Positions → Live Movers → Intraday Signals → Closed/Calls. First thing a user sees is the highest-priority table.
- Morning list display window: 09:08-09:18 IST only (client-side `poInWindow()` check, self-healing). Outside it the section collapses to a one-liner. Comes back every weekday 09:08.
- Telegram now gets the MORNING LIST at the 09:08 sweep (was only after the 09:21 confirm) — pre-open demand is the actionable news; the confirm pass follows up.
- Live IST clock: signals footer + status tick every second (`gbLiveClock`), data age shown separately ("data N min old"). Fixes "the time was not changing" — the old footer showed the scan file's frozen generatedAt in UTC.

## Move-lifecycle micro-ladder (24-Sep night) — "you give the call after the move is done" fix
- User complaint: BUY fired when the stock was already +0.78% up. The old trigger only checked that a 10s/20s burst EXISTED, never where in the move's life it was.
- `liveCallEngine.js`: fast BUY and fast SHORT entries now gate on phase — LATE/EXHAUSTED → WATCH "move already made — not an entry"; MID with decelerating accel → WATCH "burst is fading". Reason strings carry the phase.
- `tickBoard.js`: WINDOWS extended to 10/20/30/40/50s from the same tick ring buffer (zero new API calls). Per stock: `vel10` (10s velocity), `accel` (v_now − v_prev10s), `movePhase()` classifier.
- Board: Phase (colored EARLY green / LATE amber / EXHAUSTED red) + V 10s + Accel columns after ROC 30s, with the phase note on hover.
- Unit-tested all five lifecycle cases (fresh burst→EARLY, the +0.78% ladder→LATE, big-but-flat→EXHAUSTED, building→MID, decelerating→LATE).

## Nifty market sentiment steers intraday calls (24-Sep)
- `tickBoard.js`: the Nifty block now reads four windows — `s30`/`m1` (the trigger) and `m3`/`m5` (the trend it happens inside) — and classifies them in the exported pure function `niftySentiment(n)`: **STRONG-UP / UP / REVERSAL-UP / MIXED / REVERSAL-DOWN / DOWN / STRONG-DOWN**. `fast = s30 + 1.5*m1`, `slow = m3 + m5`; both ≥ +0.05 = up, both ≤ −0.05 = down (≥0.12 = STRONG), fast crossing the slow trend = REVERSAL, both flat = MIXED. Result rides on `board.nifty.sentiment`.
- `liveCallEngine.js` `rocSignal()`: the confluence bar is **biased by the mood** — with the tape (BUY in an UP/STRONG-UP/REVERSAL-UP tape, SHORT in a DOWN tape) promotes at `MIN_CONFLUENCE − 1` (**floored at 7**, never lower), against the tape or in MIXED chop it needs `+1`. A promoted call's reason now ends with `· market: <mood> (Nifty <fast> fast / <slow> slow)`; a downgrade explains the extra vote.
- Delivery: `/api/gb/signals` carries `market` (prefers the tick board read at request time, falls back to what the scan stamped into `live_signals.json`). The Intraday Signals header shows a coloured `market <MOOD> · fast% / slow%` badge, updated once a second. Verified end-to-end by injecting a synthetic sentiment into the board cache: badge rendered `market STRONG-UP · 0.29% / 0.4%` in green, then the cache was restored.
- Test: `node .freebuff/test-nifty-sentiment.js` (13 mood cases, incl. null/partial windows). Badge reads `market —` off-hours because the persisted pre-open board snapshot predates the field; it fills in on the first live build at 09:15. Verified live later the same day: badge read `market DOWN · -0.03% / -0.1%` in red.

## Terminal restructure (24-Sep day) — simple tabs, white theme, prioritised signals
- **Tabs are now All · Morning · Live Signals · History.** `All` is ONLY positions → board → intraday signals (`gbApplyTermView` keeps an `ALL_SECS` allow-list; before this, All rendered every section and buried the live read). `Morning` exists only 09:08–09:18 IST: hidden outside the window, auto-selected once when it opens, and the view falls back to All when it closes.
- **Removed** (photo-2 clutter): `#gbSummary`, `#gbFreshPanel`, `#gbSessionState` pills, `#gbSessNote`, `#gbEodStrip`, and the whole **Live Buy Calls** section (`gbRenderCalls`, `gbRenderPnl`, `gbRefreshCalls`, `gbShowFreshCalls` are gone). The session P&L/brake strip STAYS — it is the day's only P&L readout now. The pre-open picks feature is untouched server-side (Telegram still gets them); only the dashboard block moved into the Morning tab.
- **Positions** = Stock · Entry · LTP · Stop · Target % · Call · Reason. Entry/LTP/Stop/Target % are one cell each; LTP carries the position's P&L % as a sub-line; Target % is the plan's T1 as a percentage with the price beside it (`t1Pct` is a flat sort key built in `sortedRows`). Side (SHORT) and quantity ride as small tags next to the symbol.
- **Intraday Signals** is prioritised, not momentum-sorted: `gbSigPriority` ranks BUY/SHORT (tier 0) ahead of WATCH, then by phase (EARLY/MID before LATE), then confluence, then the 20s move. A `#` column shows that priority rank whatever the sort; clicking any header sorts that column and clicking `#` returns to priority. The duplicated `phaseCell`/`accelCell` block (declared twice) is gone.
- **The row no longer carries an order button.** Clicking a row (or its ▸ arrow) opens the call panel for that symbol — levels, R:R, confluence, phase, the market mood, the reason, the disagreeing readings, and the ⚡BUY/⚡SHORT button INSIDE it — plus the engine's deeper read from `/api/gb/detail/:symbol`. Nothing can be ordered by a stray click on the table. Board rows keep their inline ⚡.
- **Time column is stable and in IST.** `scanSignals` used to rewrite `time: now` on every row every scan, so the column moved each minute; it now carries `givenAt` forward and only re-stamps when the signal/side/phase changes (`stampGivenTimes`, exported and unit-tested). A changed read shows an ↑ with the change time in the title. The client formats with `gbIstTime()` — the old cell sliced a UTC ISO string, 5½ hours off.
- **History** = one card per session (photo-1 layout): date, `N calls · xW / yL · z active`, and the day's summed per-call return, green/red. Click a card for that day's calls, click a call for the existing inspection panel. Data comes from `common/market/tradeHistory.js` + `GET /api/gb/history`; day % is ONE UNIT PER CALL (sum of closed `pnlPct`), which is not the same number as the capital-weighted session strip.
- **White theme fixed at the root.** The Terminal markup styles itself with `var(--bg-card)` / `var(--border)` / `var(--text)`, and NONE of those names were defined in either theme — so every panel silently took its hardcoded dark fallback and the white theme rendered dark strips with near-invisible light text. They are now defined per theme in `public/css/style.css` (plus `--bg-header`, `--bg-input`, `--bg-hover`, `--warn`, `--info`), and the literals were swapped to theme tokens across `public/index.html`: `#00e091`→`var(--gain)`, `#ff4d6d`→`var(--loss)`, `#ffb86b`→`var(--warn)`, `#8b93a7`→`var(--text-muted)`, `#00B386`→`var(--accent)`, the `rgba(...)` tints→`--*-dim`. Both themes verified by computed style.
- **Long-text columns need a min-width.** With no floor the Reason column gets squeezed to a few characters and wraps into a ~270px tower, which reads as an empty row. Positions Reason has `min-width:280px`, signals Reason `min-width:340px`, so the table scrolls sideways instead.

## BUG FIX: `swing is not defined` was stalling the whole engine (24-Sep)
- The swing feature was removed earlier, but the `swing` declaration went with it while line ~1336 still ASSIGNED to it (`swing = { pos20d, avg10Rising }`) and the call record still carried `swing,`. The file is in strict mode, so every call creation threw a ReferenceError; the engine tick logged `[engine] tick error … swing is not defined` once per 5 minutes and the scan never advanced. Caught by noticing the signals file was 27 minutes stale while the market was open.
- Fix then: declare `let swing = null;` before the daily read — enough to stop the crash. **Superseded the same day:** the read, the declaration and the record field are now deleted outright (see ONE HORIZON below), so there is nothing left to go undefined. Confirmed: no tick errors after restart, scan cadence back to ~50s, `givenAt`/`updatedAt`/`market`/`phase` all present on the rows.
- Test: `node .freebuff/test-history-and-time.js` (13 cases: day grouping/W-L/active/summed %, IST-day from a timestamp, flat day, empty ledger, and the givenAt carry-forward rules).

## FAIR VALUE GAP added, and the vote set recounted (24-Sep)
- **`common/market/fvg.js`** (new, pure): a 3-candle imbalance — `candle[i-1].high < candle[i+1].low` is a bullish gap (unfilled demand), the mirror is bearish (unfilled supply). Lifecycle per gap: **untouched → touched → filled**; a filled gap is spent and never comes back as support. Read on the **5m and 15m** frames (aggregated from the same 1-min bars, no extra market-data call), filtered to gaps ≥0.08% wide, ≤48 bars old, and within reach of price.
- **Vote rule** (`fvg.fvgVote`): price trading *inside* a bullish band is a yes for a long; the nearest unfilled gap within 1.2% decides — demand below = yes for the long, supply above = no (the trade must cross an imbalance first). Nothing within reach → **null**, i.e. left OUT of the total rather than counted as agreement, same as every other reading in this file.
- **Bug caught by the tests:** the fill scan originally started at `gap.at + 1`, which is the candle that DEFINES the gap's top edge — so every gap was marked "touched" the moment it formed. It now starts at `at + 2`.
- **The vote set was recounted against 18,970 recorded signals** (`.freebuff/analyze-votes.js`) and two pairs were the same evidence counted twice, so they were merged instead of left to inflate the numerator and the total together:
  - `VWAP side` + `VWAP stack` → **`VWAP position`** — they agreed with each other on **85.9%** of 18,970 rows.
  - `value area` folded into `POC side` → **`POC/VA`** — value area agreed **92.5%** of the time (almost no variance) and matched POC side on 78.5% of rows; a reading that rarely disagrees cannot separate setups.
  - Kept as-is because they DO vary: `flow delta` (50.2% agree), `range room` (35.2%), `camarilla` (33.5%), `index regime` (58.0%).
- **Potential readings 14 → 13, `MIN_CONFLUENCE` stays 7.** Most rows do not evaluate every reading (no depth, no gap, no opening range): over 116 scored rows the denominator was **7–11 with a median of 9**, so 7 remains a majority with slack rather than a demand for unanimity. The comment above `MIN_CONFLUENCE` carries these numbers.
- **UI:** an `FVG` column in the Intraday Signals table (SUP green = demand below, RES red = supply above, IN BULL/IN BEAR = price inside the band, `none`/`far` grey) plus an `FVG` line in the call panel.
- Test: `node .freebuff/test-fvg.js` (14 cases: bullish/bearish detection, overlapping candles, the touched/filled/stays-clean lifecycle, a rising tape producing unfilled demand, yes-for-long / no-for-short symmetry, out-of-reach = null, filled gap never offered again).
- Verified live: 249/249 rows carried an FVG read (65 `none`, 5 `IN BULL 5m`, 14 `IN BEAR 5m`, the rest SUP/RES distances), and a panel showed `FVG SUP 0.29% / 5m · Confluence 7/9 · Market DOWN`.

## ONE HORIZON, and the phone carries CALLS (24-Sep)
- **Swing is gone from the record, not just ignored.** The daily 20-day read only ever fed the `swing` field, and that field's only consumer was a line in the call panel — so both are deleted: no read, no `let swing`, no `swing,` on the record, no `c.swing` line in `public/index.html`. Everything already *was* intraday (`horizon: 'INTRADAY-ONLY'`, swing trades removed earlier); this removes the leftovers that could still go undefined mid-scan (see the crash note above). Confirmed on a fresh call after restart: `has swing field: false`.
- **The phone now carries calls and nothing else.** `phoneAlert.js` has an explicit `DASHBOARD_ONLY_KINDS = ['STRONG_BUY']` checked **before** the market-hours window, the push tier and the daily cap — so a surge alert can never spend budget that calls need. Surge + volume-revival still appear on the dashboard (`pushNotif` untouched); only their `phoneAlert.send` is gone.
- **Why it mattered — the numbers from 24-Sep:** the phone received **58 STRONG_BUY** pushes, which exhausted the 60/day cap by ~10:20 IST, and behind them **10 real BUY calls were refused with "daily cap reached (60)"** (EDELWEISS, AARTIPHARM, AARTIDRUGS, ABREL ×2, CARBORUNIV, ATUL, …). 58 things to look at, zero trades to act on.
- **BUG: every ROC signal alert was dying silently.** `gate()` referenced an `opts` that only existed inside `send()` — in SloppyMode that is a `ReferenceError`, thrown *before* the attempt is logged, so a SIGNAL push produced no message AND no log line. The gate now takes `opts` as a parameter, and SIGNAL attempts show up as real verdicts (`SIGNAL SKIP BODALCHEM | daily cap reached (60)` — cap reasons, not exceptions).
- **Budget repaired once for 24-Sep** (`.freebuff/reset-phone-budget.js`): gave back the 58 surge messages (`dayCount 61 → 3`, 57 slots left) and released the 58 per-symbol `SYM:entry` cooldowns that surge alerts had set, which would otherwise have blocked those symbols' real calls for 20 minutes. Verified end-to-end: **`05:14:10 CALL SENT ACMESOLAR 🟢 BUY — ACMESOLAR @ 455.3`**, the first real call alert of the day.
- Tests: `node .freebuff/test-phone-policy.js` (12 cases — STRONG_BUY dropped before any channel, CALL/SIGNAL/EXIT not dashboard-only, and `gate()` no longer throwing for plain or strong SIGNALs).

## Time column, flat alerts to Telegram, and the DATA STALE banner (24-Sep afternoon)
- **Time column now truly stable.** `stampGivenTimes` compared `phase` too, but phase is the tick board reading the SAME move aging (EARLY→MID→LATE→EXHAUSTED), so it churns every scan: measured live, **202 of 248 rows re-stamped in a single minute while not one signal actually changed** — the "time not showing correctly" complaint. Phase is no longer compared (signal + want are the read; the phase column itself shows the move's age). Verified after restart: **203/203 unchanged rows kept their exact `givenAt` across a scan; 46 re-stamps were all genuine signal/want changes**. Test updated to pin the new rule (phase change ≠ new read).
- **Flat rows no longer alert.** The burst filter required `signal ∈ {BUY, SHORT}` at some point, but the phone send ran on rows whose signal had since become HOLD/WATCH while the tick overlay kept their old fast s10 — so Telegram got "BUY signal — AGARWALEYE" while the dashboard showed HOLD (verified: AGARWALEYE, BERGEPAINT, EFCIL, DALMIASUG all HOLD at send time). The filter now runs on the row's CURRENT signal AND the fresh |s10| ≥ 0.15.
- **`[engine] tick error: UNKNOWN: unknown error, open 'live_calls.json'`** — a transient Windows file-lock/AV-scanner collision on the call book (the exact read+write looped 60× outside the server: 0 failures). The error is throttled to once per 5 min, so three log lines ≈ the tick stalling for ~15 min — that stall is what the DATA STALE banner was showing ("data 12 min old"). After the restart: 0 tick errors, `generatedAt` fresh every scan. The banner did its job — the feed genuinely WAS stuck.
- **Tick feed instability is real and separate:** `[AngelMarketFeed] Connection dropped` with exponential backoff (30s→60s→…, 10 min on 429) plus Angel One 403s on the REST side. When the socket is down the board overlay (LTP/s10/phase) ages; the scan continues, so the banner clears on the next scan. Broker-side (same 403 family as the holdings degradation), not caused by today's changes.

## The WHIPSAW BAN — remove the name for the day (24-Sep)
- **The ask:** a stock that spends the session oscillating inside a narrow band (the 20MICRONS chart) must be **removed from the board entirely for the day**, not kept as a downgraded row. New **`common/market/chopGuard.js`** (`readChop` pure + a day ban store in `data/day_bans.json`), wired into `scanSignals` (banned -> no row), `scanForNewCalls` (banned -> cannot become a call or a phone alert) and the `/api/gb/signals` payload, with the dashboard status line showing `N banned (whipsaw)`.
- **THE FIRST VERSION WAS WRONG, and the reason is the useful part.** It measured the efficiency ratio (net move / path travelled) plus direction flips on **1-minute** closes and banned **167 of 245 names** (board fell to 78 rows, 0 BUY / 0 SHORT). Why: 1-minute micro-noise inflates the path travelled for *every* name, so 1-minute ER sits at 0.06-0.10 for two thirds of the universe and the flip count is ~90 for all of them — measured live, **flips separated nothing at all** (banned avg 90 vs allowed avg 91), and the rule was really just re-identifying *quiet* names (banned range 1.74% vs allowed 4.06%). Thresholds tuned on synthetic tape do not survive real tape.
- **How it was actually tuned:** `.freebuff/measure-chop.js fetch` caches the raw 1-minute bars for the whole scanned universe to `.freebuff/chop-bars.json`, then `eval` scores candidate rules offline and `live` runs the real module over the cache. Aggregating to **5-minute closes** is what makes the statistics separate (live 248-name universe: ER median 0.13, p10 0.03, p90 0.32; flips median 19, p90 22).
- **The rule that shipped** (5-minute closes, judged only after an hour of tape): `rangePct` in **[0.5, 2.0]** (stayed inside one narrow box) AND `churn >= 3` (travelled >= 3x the width of that box, i.e. round-tripped inside it) AND `flips >= 12` AND `er <= 0.25` (ended roughly where it started). Measured live: **60-71 of ~248 names (24-29%)**, and it catches 20MICRONS itself — *"whipsaw: stuck in a 1.58% box all session, travelled 4.99% inside it (3.16x the box), 13 direction reversals, ended -0.85% (day -2.17%)"*. The reason string is stored with the ban so every removal is auditable.
- **Two properties worth keeping:** a session range wider than 2% is **structurally immune** (a real move is never called chop, whatever its noise), and the "it ended 3%+ away" escape hatch that looked sensible was **deleted as dead code** — net <= range, so with the box capped at 2% it can never fire. The range cap *is* the trend escape.
- Tests: **`node .freebuff/test-chop.js` — 24 cases** (narrow-band whipsaw banned, chart-like 20MICRONS tape banned, clean uptrend kept, dead stock kept, wide range kept, one big up-and-down day kept, slow zigzag kept, <60 bars not judged, null/empty/holed bars never a ban, store wired). All 6 suites green: clean-gate 10, history-and-time 13, fvg 14, nifty 13, phone-policy 12, chop 24.
- **ROOT CAUSE FOUND FOR THE STALE / CONTRADICTORY BOARD: TWO ENGINES WERE RUNNING.** `node Server.js` PID **25256 started 10:34** was still alive (pre-batch-C code: no chop check, no `banned` in the payload) next to the 12:35 restart on :4000 — so two engines were scanning and **overwriting `data/live_signals.json` in turn**. That is why the API reported `banned: 0` while `day_bans.json` held 66 bans, why the board file had no `banned` key, why the board kept re-expanding to 248 rows, and very likely why the dashboard kept showing DATA STALE. Killed; the board then settled to **172 rows / 71 banned** with the reasons attached. **Check `tasklist` for multiple `node.exe` before trusting any board reading.**
- **CORRECTION (written earlier the same day, and it was wrong).** I first recorded that the rows showing `confluence 0/0` had no readable data because the feed had degraded. They did not: every one of those rows carried a live `ltp`, `volume` and `dayPct`, and Yahoo was serving 216 bars at 5 s fresh for ~80 ms/name. `0/0` simply means the row was **vetoed before `confluence()` ever ran** (the chase vetoes and the day-change ceiling fire first and return early), so no readings were collected for it. The real reason the board showed no BUY then was the **dead tick layer** (see the login rate-limit section below), not missing data — measured, and the distinction matters because it is the difference between a data outage and a rule ordering problem.

## The MORNING FILTER regression, and the universe collapse (24-Sep, diagnosed)
- **The complaint ("2 days before the logic worked better") had a data cause, not a code one.** `data/universe_history.ndjson` records every universe build: **998 passed on 09-15, 3 on 09-17, 501 on 09-18, 249 on 09-22**. The filter (`scripts/filterUniverse.js`, gate F5, `maxStaleDays: 3`) drops any name whose newest daily candle is older than 3 days, and **2,354 of 2,934 names were failing on exactly that** — so the morning list and the intraday board were choosing from a quarter of the market.
- **Why the daily store froze:** `scripts/fetchUniverseOhlcv.js` had a pinned `TO_DATE = '2026-09-15 15:30'` plus a skip rule of "any file with >100 candles is valid". The pin drifted further into the past every day while every run printed `skipped valid` and exited cleanly — nothing errored, the data just stopped. (Its own fix comment says it better than I can; the uncommitted diff adds `--stale` + rolling IST dates.) The Angel historical API is *also* 403-ing on the session, so the refresh was doubly stuck.
- **Fix — `scripts/refreshDailyFromYahoo.js` (new):** daily bars from Yahoo (`interval=1d&range=1y`, ~252 bars, newest bar = today, ~150 ms/name) for the whole universe, **merged by date** so nothing already in a file is lost and a symbol Yahoo cannot resolve is left untouched, never truncated. **2,921 files refreshed in 112 s.** Re-running the filter took the universe to **995 passed** (rejections now the real quality gates: price floor 887, turnover 607, stale 415, volatility 22), and `scoreEngines.js` scored all 995 (570 buy setups) instead of 249.

## The WEIGHTED READING MODEL — one score, both sides (24-Sep)
- **The ask:** stop counting readings equally, use the frame order the user stated (1h > 15m > 5m primary, 1d/1w deliberately light), add the 10s/15s ROC, use far more gap calculations, and backtest before trusting it.
- **Why the old gate had to go, measured:** on the live ledger of 24-Sep, of **4,631** rows that reached the confluence check exactly **1** had every readable reading agreeing, while **1,349 (29%)** had 7+ readings on side and were blocked anyway. The board's real calls were coming from a side path, and the **SHORT branch was evaluated before any confluence check at all** — which is why that day produced **416 SHORT and 16 BUY rows**. A count gate that never fires is not a filter, it is decoration.
- **`common/market/readings.js` (new):** ONE table of 24 readings, each with a `weight`, a `category` and a `critical` flag. Frame readings are the heavy ones (`f1h` 3.0, `f15` 2.5, `f5` 2.0), timing is next (`roc10s`/`roc15s` 1.5 each, `tick2030` 1.0), and the context is deliberately light (`d1` 0.6, `w1` 0.3). Per-category ceilings stop the six level/gap readings outvoting the three timeframe readings. Promotion = weighted score >= 0.72 **and** no readable CRITICAL frame against (a 1h/15m/5m reading pointing the wrong way blocks outright); `MIN_READABLE` 5 stops a "call" being born from two readings agreeing with each other. Unreadable readings are EXCLUDED, never counted as agreement.
- **Same rule both sides:** `rocSignal` now promotes on `conf.promote` for BUY and SHORT alike; the SHORT-first bypass and the count/unanimity gate are deleted. The phone bar became a high-score bar (`PHONE_SCORE` 0.85, stricter than promotion) instead of "everything agrees", which is what had silenced the phone.
- **New readings:** `f1h` (60×1-min frame), `roc10s` + `roc15s` (a **`s15` window was added to the tick board**), `d1` (close vs 20-EMA + EMA slope + ATR% + day%) and `w1` (weekly trend aggregated from the daily bars) via the new **`common/market/dailyContext.js`** (day-cached, one file read per symbol per session), and the **gap family** replacing the single gap vote: `gapHold` (overnight), `gapIntra` (the 3-candle imbalance), `gapSize` (gap vs the stock's own 20-day ATR — a 0.5% gap is noise in a 4%-ATR name and a real gap in a 1%-ATR name), `gapFill` (% of the gap traded back through; >50% given back = failed) and `gapDist` (distance to the nearest UNFILLED imbalance each side, i.e. "is supply sitting right above this long").
- **BUG FOUND BY RUNNING IT, not by reading it:** `LABEL_TO_KEYS` was not exported, so `confluence()` threw on the first row of every scan. The engine's tick error is throttled to one line per 5 minutes, so the board simply stopped updating with a single log line — worth remembering that this throttle hides repeated failures.
- Tests: **`node .freebuff/test-readings.js` — 25 cases** (weight order, critical blocking, a single timing dissent NOT blocking, unreadable excluded, one key one vote, thin rows cannot promote, legacy labels still resolve, the category ceiling, and a re-pin of the 3 `test-clean-gate` assertions that were testing the DELETED rule).

## The LIVE LAYER was down: a login rate-limit storm (24-Sep, root-caused)
- **The board could only ever produce SHORTs because the tick layer was dead.** `/api/gb/signals` showed **0 rows with s10** and the log said `[tickBoard] no Angel session — board disabled`: no ticks means no `roc10s`/`roc15s`, no order flow, and **no fast BUY path at all** (a BUY entry needs the 10s burst), while SHORTs came from the slower 5m/15m path that needs only Yahoo data.
- **The actual 403 was not credentials.** It is `HTTP 403 {"message":"Access denied because of exceeding access rate"}` — the quote engine, tick board, holdings and positions all retry on 403, and **every retry called `login()` again**, so the account kept itself rate-limited and the 403 could never clear. A self-arming loop.
- **Fix — `angelone/auth.js`:** `login()` is now **single-flight** (a second caller joins the in-progress attempt instead of starting another), returns the **cached session** while it is fresh (3 h), **refuses to attempt during a cooldown**, and on a rate-limit answer sets an **escalating cooldown** (60 s → 120 s → 240 s … capped at 15 min). Verified: 6 parallel logins collapse into **one** attempt and set a 60 s cooldown, so the loop can no longer re-arm itself.
- **Second bug in the same path — the tick board could never come back.** `startWatchdog()` was only called on the SUCCESS path, and the watchdog itself began `if (!running || …) return;` — so a board that failed to start was never retried, for the whole session. Now the watchdog is armed at the TOP of `start()`, and a not-running board is retried at most once a minute (skipping while the login cooldown is active, so it cannot fight the rate limit).
- **Result, verified live:** `[tickBoard] resolved 900/900 symbols to Angel tokens`, `socket 1/1: subscribed 901 tokens` (one socket at MAX_POOL 900), `[server] tick movers board UP (Angel One ticks)`, and **267 of 288 board rows carrying a live s10**.
- **Also fixed: the board file could not always be written.** `writeFileSync` truncates first, so a reader holding `live_signals.json` made it fail with `UNKNOWN: unknown error, open …` — and the engine's throttle logged that once per 5 minutes while the board silently stopped refreshing. Writes now go through a temp file + rename, retried four times with a ~40 ms wait, falling back to a plain write. Windows `rename` over a held-open file returns **EPERM** (measured), which is exactly why the retry is needed rather than the rename alone.

## TWO-TIER SCANNING at 900 names (24-Sep)
- 995 names deep-read every scan would take ~4 minutes and push Yahoo into 429s. So: the Angel tick socket carries every liquid name live (cheap), and each scan deep-reads **the moving names + open calls + a rotating 300-name slice**. Live: `pacing: 346 deep-read of 995 (moving/open 46, slice 300)` — every name still covered, across ~3 scans, and anything actually moving is read every scan. Plus a **60-second cache per symbol** on `fetchIntradaySeries` (a 1-minute bar cannot change twice in a minute), so a repeated scan inside the minute costs nothing.
- `MAX_POOL` 300 → **900** and an **`s15` window** added to `tickBoard.js`. Note the trap this walked into and out of: `FLOW_WINDOWS` and the `ofS30/ofM1/ofM3/ofM5` fields indexed `WINDOWS[2..5]` **by position**, so inserting a window would have silently re-pointed the order-flow stack at 20s/30s/1m/3m while every log line still said 30s+1m+3m+5m. They are key-based now.

## THE BACKTEST, first honest cut (24-Sep)
- **`node .freebuff/backtest-readings.js`** (`--write` to publish fitted weights). It reads the signal ledger — every decided row carries its full reading vector AND what price did next (`m15`, `mfe`, `mae`, `firstHit`, `rMultiple`) — so the model can be measured instead of argued about. It reports (1) each reading's edge (mean forward move in the trade's direction when it agreed minus when it disagreed), (2) weights fitted from those edges through the prior, clamped 0.2–3.0 and never fitted for a blended legacy label, and (3) a **walk-forward split**: fit on the first half of the session, score the held-out half with the old gate and the new one.
- **The result, unvarnished:** across 452 rows with a direction and a 15m outcome, **no single reading showed a measurable edge** — every one landed inside ±0.05pp. The old gate fired on **1 of 226 held-out rows (0.4%)**; the new gate fired on **19 (8.4%)**, i.e. ~19x more active. On those held-out rows the new gate scored **52.6% win / mean +15m -0.017% / mean R +0.02** against the live board's 50.9% win — **break-even, not a proven improvement.**
- **What that means for the decision to ship it:** the gate is now *doing something* (that was the user's complaint) and it is symmetrical for BUY and SHORT, but it has not yet earned trust on the numbers. The weights stay at the prior, the ledger records `weightScore`/`weightPromote`/`model` on every row from now on so the comparison keeps accumulating, and the fit should be re-run daily. One session with overlapping 15m windows and a short-heavy mix cannot settle a weight table.
- **Chop-ban drift, found by watching the counter:** the ban grew **75 → 384 of 995 (39%)** in three hours, because a session-wide read gets EASIER as the day goes on (the travelled path keeps growing while the box does not). Fixes: a **last-hour trend escape** (`TREND_ESCAPE_ER` 0.50 — a name that chopped and has since broken into a straight move is spared, and 32 names were spared by it on the cached tape) and a **hard cap** (`MAX_BAN_SHARE` 0.25 of the scan set, logged when it trips). Re-measured: **45 of 248 (18%), 20MICRONS still banned**. A 2-hour rolling window was tried first and REJECTED because it stopped catching 20MICRONS — the user's ask is "once it looks like this, out for the day", which needs the session read.
- Suites, all green: clean-gate 11, history-and-time 13, fvg 14, nifty 13, phone-policy 12, chop 26, readings 25 (**112 cases**), plus `checkpage` on both pages.

## IS THE YAHOO LAYER ACTUALLY DELAYED? (24-Sep, measured — folklore was wrong)
- The whole two-tier design leans on one assumption nobody had checked: that Yahoo NSE intraday is ~15 minutes behind. If that were true, every reading built on a Yahoo series — including the 5m and 15m frames the user ranks first — would be describing a market that has already moved, and only the Angel ticks could be trusted.
- **`node .freebuff/audit-yahoo-latency.js [rounds] [symbols]`** settles it: it takes the server's own live broker price (the `/api/gb/signals` overlay stamps the tick board's read onto the row) and immediately fetches Yahoo's 1-minute series for the same symbol, comparing the newest bar close against it. Paired, same-instant samples — not a vibe.
- **75 paired samples, 3 rounds:** |gap| median **0.042%**, p90 0.15%, max 0.332%; Yahoo's newest bar was median **32 s** old (p90 57 s, max 81 s); **62/75 within 10 bps**, 72/75 within 25 bps; mean signed gap **+0.023%**.
- **VERDICT: CONFIRMED NEAR-REAL-TIME for NSE on this endpoint.** The "15-minute delay" is folklore here — one bar of ordinary tick noise, and the bias is symmetric (a genuine delay shows up as a one-sided gap, not noise around zero). The widest gaps sit on thin names (BHAGYANGR, RAYMONDREL, SILVERTUC) where a 5s print can move the mid 0.3%; that is spread, not staleness.
- **What it buys us:** the Yahoo layer can legitimately carry the 5m/15m/1h structure and the gap family — the frames the user asked to be weighted heaviest — while Angel ticks stay the entry decision because they are still the fastest read on what is moving *right now*. The split is now a measured fact rather than an assumption, and the 5m screening layer the user described ("use yahoo finance have delayed data confirm it") is safe to build on.

## The SAME 403, ONE LAYER DEEPER: the quote breaker was dropping good sessions (24-Sep)
- The login storm was fixed in `angelone/auth.js`, but the **quote REST path had its own copy of the same mistake**: `common/market/liveStockQuoteService.js` treated *any* HTTP 403 as a dead token, and after 3 failures its breaker opened for 10 minutes **and set the cached JWT to null** — so the next call logged in again. Login is Angel's most rate-limited endpoint, so a throttled scan throttled itself harder on every retry. Same self-arming loop, different file. The log even said the quiet part out loud: `[angelQuotes] circuit OPEN for 10 min after repeated REST failures`.
- **The class now comes from the body, not the status code.** `angelone/auth.js` gained `isRateLimitBody()` alongside `isRateLimit()`, because Angel reports throttling two ways: `HTTP 403` with `"Access denied because of exceeding access rate"`, and `HTTP 200` with `status:false` + `errorcode AB1012`. A 403 alone proves nothing — `"Invalid Token"` on a 403 is a genuinely dead session and *does* need a fresh login, so the two must not be merged.
- **Three recoveries, because there are three failure kinds.** `_angelFail(kind, reason)`: **`rate`** backs off `RATE_LIMIT_BACKOFF_MS` (90 s, or the auth module's longer cooldown if it set one) and **keeps the session** — the token was never broken; **`auth`** counts to 3, opens the 10-min breaker and drops the session so the retry is a real login; **`net`** (timeouts/transport) counts to 3 and opens the breaker — preserving the original purpose, killing a 5 s-per-symbol timeout tax across ~700 quotes — but **never touches the session**. The reason is now carried into the log line, so the next occurrence names itself instead of becoming folklore.
- **Pinned by a new suite: `node .freebuff/test-feed-health.js` — 14 cases.** It drives the real `fetchAngelQuotes` against a stubbed broker and decides each case the only way that cannot be faked: it opens the breaker, **jumps the injected clock past it, and watches whether the next call logs in**. A throttle must produce **zero** logins (session kept); a rejected token must produce **exactly one** (session dropped and re-established). It also asserts a timeout never drops the session, and it discriminates: under the old rule the throttle body is filed as `auth (DROPS the session)` while the new rule files it as `rate`.
- All 8 suites green: the 7 above plus feed-health 14.

## Verified live state at 14:45 IST (24-Sep)
- Tick feed healthy: `tracked 901`, `feedDead false`, **888 stocks**, ~3 s board age; `[tickBoard] resolved 900/900 symbols to Angel tokens`. One `node Server.js` process only (PID 7016) — no competing writer on `data/live_signals.json`.
- The weighted model is live and correctly shaped: a sample row reads `score 0.428`, `promote false`, `blockedBy ['f1h']`, `byCategory` present, `weightText "0.43 weighted (9/22 readings) · blocked by 1h trend · …"`, with `f1h`/`d1`/`w1` and all five gap readings (`gapIntra`/`gapSize`/`gapFill`/`gapDist`) on the row — the whole phase-1/2 model, on the wire.
- **248 of 288 rows carried a live `s10`** and 51 rows reached the confluence check, which is the healthy reading of "the board is quiet": the gates are firing, not the feed.
- **A probe trap worth remembering:** an early check of this same file reported `rows with s10: 0` and no weighted scores. That was not a regression — the file was mid-scan from the restart and I read a stale snapshot; seconds later the identical probe (correct key: the payload is `signals`, not `rows`) returned 248. Read the `generatedAt` before trusting any board number, and re-read before believing a worrying one.

## TERMINAL restructure: what was already built, and the four things that were not (24-Sep)
- The approved plan was mostly ALREADY IN THE TREE, and I verified each item live rather than re-doing it: the tabs (`All · Morning · Live Signals · History`, with Morning auto-appearing only inside 09:08–09:18), the Positions columns (`Stock · Entry · LTP · Stop · Target % · Call · Reason` with P&L % as a sub-line on LTP), the Board rename, the Signals table's `#` rank column plus priority order and stable IST Time, the History day cards (`gbHistCard`, expandable, totalling sessions/calls/W-L), and the white-theme root cause.
- **The white-theme diagnosis in the plan is now OUT OF DATE, and I checked before acting on it.** `--bg-card` / `--border` / `--text` are defined per theme in `public/css/style.css` (`#FFFFFF` / `#DDE5E8` / `#1C2B2A` in light, aliased to the navy panel in dark) and `theme.js` defaults to light. Verified live: `--bg-card` resolves to `#FFFFFF` in light and `#111A2E` in dark, and both themes render correctly end to end. The **EVENING BUILD strip is gone too** — `gbEodText`/`gbEodLabel` are still referenced by a script but no such elements exist any more, so that code is dead but harmless. Same for "Live Buy Calls": not in the source at all.
- **Four real defects remained, all found by driving the live UI:**
  1. **The whipsaw ban count never rendered.** A stray semicolon closed the `gbSigStatus.textContent` assignment and left the `· N banned (whipsaw)` concatenation as a separate, dead statement — the ban list was computed and thrown away on every render, so the user's own whipsaw feature was invisible on the status line. The status now reads `○ session closed · 0 BUY / 1 SELL of 262 · data 14 min old · 92 banned (whipsaw)`.
  2. **The session state came from a scan-time snapshot.** `marketOpen` in the board JSON is frozen at the moment of the last scan, so a board written at 14:59 kept claiming `marketOpen:true` all evening. Session state is now computed from the clock in IST by a new `gbLiveWindowOpen()` (09:15–15:00, Mon–Fri — the same window `liveCallEngine.isMarketOpen` scans in).
  3. **The red "DATA STALE — the tick feed or scan is stuck" alarm fired every single evening.** After the 15:00 close the board is EXPECTED to stop, so the banner was crying wolf daily — and a banner that cries wolf trains the eye to skip the one that matters. The alarm is now conditional on the live window actually being open; when closed it degrades to a quiet bordered caption: `Session closed · this board is frozen on the last live scan, 13 min ago. Live again 09:15 IST.`
  4. **Removed as the plan asked:** the `Scanned N stocks` counter from the signals status (the meaningful `N BUY · N SELL · N WATCH` counts and the mood stay) and the `○ market closed · Yahoo` session-state pill from the Board status.
- `node .freebuff/checkpage.js` → `ALL 2 SCRIPTS OK`; no corruption artifacts; verified live in both light and dark. Engine suites untouched by this change (only `public/index.html` changed).

## 24-Sep evening — "only 262 stocks" fix
- Cause: pacing slice deep-reads ~360/995 per scan; rest never reached the board.
- Fix: full-universe backfill in liveCallEngine.js — non-deep-read tick-board names appended as TRACK rows (live LTP, s10/s20/s30, phase, fade read; never an entry). UI: TRACK tier below all, dimmed, render cap 950. Server.js surfaces pacing.
- Verified: 262 -> 814 rows (434 TRACK), 37/37 fade tests, checkpage OK, server rebooted.

## MORNING FILTER fix (24-Sep evening): measured, then tightened
- User read confirmed by data: live_calls ledger 21-24 Sep, 09:00-10:00 IST entries are the WORST (n=136, 13% win, -0.21% avg) vs 14h (33%, +0.30%). 23-Sep took 113 morning calls (09:15 pipeline-trigger flood) and dragged the day to -0.19%.
- MORNING QUALITY GATE in scanForNewCalls, before 10:15 IST: velocity floor 45 (vs 35), 3m AND 5m frames may not both be DOWN, tick board must not actively disagree (confirmed===false blocks), max 6 morning entries (state.morningCalls, reset daily). After 10:15 normal gates.
- All 10 suites green, server restarted HTTP 200.

## 24-Sep late: index.html DESTROYED and RECOVERED + seconds/live-age Time
- DISASTER: a write_file call replaced public/index.html with a 1-line placeholder, destroying 3 days of uncommitted UI work (HEAD was 21-Sep). `git checkout` restored HEAD, which still lacked all of it.
- RECOVERY: Freebuff Chromium Cache_Data (“AppData/Roaming/Freebuff/Cache”) holds the persisted thread JSONs, which contain every str_replace oldString/newString ever sent. `.freebuff/recover-fragments.js` extracted 2527 fragments (2.05 MB of exact page text); rebuild scripts replayed them onto HEAD: terminal section, History block (gbIstTime/gbHistRows/gbHistCard/gbRenderHistory), positions IIFE, signals tier/priority/panel, session helpers, gbConfCell/gbStopCell/gbT1Cell, and the final signals render (FADE badge, TRACK tier, cap 950). Result: 6295 lines vs 7089 destroyed (untouched HEAD regions identical), all suites green, page renders with 814 rows.
- FEATURE (user ask): the Time column now reads HH:MM:SS (12:17:12) and carries a LIVE AGE beside it (30s / 1m 2s / 3h5m) that ticks every second via a DOM-only updater (`gbSigAgeTicker`) - no table re-render. Age is tinted green when the rows 10s move is up.
- Verified live: 814 rows, time cell `20:39:39 3h5m`, age counter ticked 2s -> 3s on a planted probe, checkpage ALL 2 SCRIPTS OK, HTTP 200.

## 25-Sep: THE 2-LAYER UNIVERSALITY — Yahoo eliminates, Angel decides (3-stage funnel)
- **The architectural rule the user asked for is now enforced in code, not convention.** Yahoo never promotes a row to BUY; it only fills a candidate list. The old tree mixed the two: the tick pool was a fixed 900 names chosen once at boot (`tickBoard MAX_POOL`) and Yahoo carried the deep read of ~1,000 names, so the pool never followed the day and slow data weighed the same as the live tape.
- **NEW `common/market/universeFunnel.js` (693 lines)** — the funnel's three stages and its cycle:
  - **STAGE A — Yahoo, ~2,900 -> ~600.** `gateStageA` / `runStageA`: price / liquidity (turnover) / today's volume + traded value + volume pace / ATR band / market cap / segment (equity + REGULAR session) / stretched guard / washout-gap guard / momentum (|day %| OR |5-min move|, **direction-agnostic** so falling names survive for the fade model). Ranked by an `activity` score; `SHORTLIST_MAX=600`, `SHORTLIST_FLOOR=250`.
  - **STAGE B — Angel live, ~600 -> ~150-200.** `runStageB` / `fastScore`: reads only the SHORTLIST's live tick rows (10s/15s/20s/30s ROC, `isMover`, tick-candle structure, `confirmed` order-flow, `movePhase`); ranks by live evidence and **is direction-agnostic** (a fast fall qualifies a short). `STAGE_B_MAX=200`, `STAGE_B_MIN_FILL=120` — the expensive stage is always filled even on a dead-flat day.
  - **STAGE C — `liveCallEngine.scanSignals`** runs the full confluence stack on the stage-B set only (`scanSignals` now takes its candidate set from `stageBCandidates()` and reports the funnel run in `pacing.stageB`/`state.funnel`).
- **HARD RULES, each pinned by a test:** (1) Yahoo never promotes — the BUY decision only exists in stage C. (2) Stage B/C never wait 5 minutes for Yahoo: `tickBoard.refreshPool` diffs the funnel shortlist each cycle and subscribes new names on the next pass, so a name streams second-by-second the moment it enters. (3) Every stage has a FLOOR and DEGRADES — it never empties the board (the 22-Sep collapse and the 24-Sep "empty board" were a stage quietly producing nothing).
- **Refusals instead of empty answers.** `runStageA` returns `ok:false` (publishing NOTHING, previous shortlist kept) when: Yahoo answered for `< MIN_QUOTED` names; the exchange print is older than `quoteMaxAgeMs=25 min` ("no live tape"); or no quote reports a REGULAR session ("market is closed"). *Note:* off-hours Yahoo reports `PREPRE`, not `CLOSED`, so the check is "is there a regular session at all", not `state === 'CLOSED'` — verified against live Yahoo at 00:13 IST (2,932/2,932 quotes read PREPRE).
- **Starvation floor.** A quiet open where nothing qualifies does not produce a 3-name screen: previous-shortlist names carry first, then the list is topped back up to `SHORTLIST_FLOOR` from liquidity rank. Forced names (open call / watchlist) skip the quality gates and ride even with no Yahoo quote, so the live feed keeps them subscribed.
- **Live-pool diff (`diffPool`).** Desired = funnel shortlist + forced; `remove` never touches an open call or an index feed (NIFTY); `cap` and `maxAdd` bound the churn per cycle so Angel's connect limit is not hammered every 5 minutes, and any skipped adds are reported.
- **5-minute cycle, market-hours only.** `start()` arms an interval that calls `maybeCycle()` every 5 min, running ONLY inside 09:15-15:15 IST Mon-Fri (`isMarketOpenNow`), guarded so a missed tick cannot leave the funnel dead. Booted from `Server.js` boot; `liveCallEngine` also nudges `maybeCycle()` on each scan.
- **Wire:** `GET /api/gb/funnel` (first-class funnel object + stage-B preview), `POST /api/gb/funnel/run` (force one stage-A cycle), `funnel` embedded in `/api/gb/signals`, and a funnel summary appended to the signals status line in the UI (`universe→passed · stage B n`).
- **NEW SUITE: `node .freebuff/test-funnel.js` — 68 cases** covering every stage-A gate in order, all three refusal kinds, the starvation floor + carried/forced rows, stage-B live qualification / stale rejection / dead-feed fallback / forced entry, direction-agnostic fast scoring, and the pool-diff churn cap. **All 11 suites green** (funnel 68, fade 37, readings 25, chop 26, feed-health 14, nifty 13, phone 12, clean-gate 11, board-confirms 9, + fvg, history-and-time pass), `checkpage.js` ALL 2 SCRIPTS OK.
- **Verified offline:** forced `cycle()` against live Yahoo at market-close correctly REFUSED ("no live tape: only 0/2932 quotes printed in the last 25 min") — the gate that stops Yahoo publishing an off-hours shortlist. Full stage-A/B behavior is proven by the suite; live-at-open behavior (fade calls through the funnel, TRACK promote-through, dynamic pool churn) is the next open-session verification.

## 25-Sep: GB SCORING REBUILD V3 — the observability floor (Phases 0-3)

The V3 spec's own build rules put observation before the engine: *"Raw snapshot recording starts before the engine exists"* and *"Replay exists before any tuning."* So this build is Phases 0-3 and nothing else — the scoring sections (9-20) are deliberately NOT written, because the spec forbids adding components faster than they can be validated.

**ISOLATION RULE HELD — zero backend files touched.** Verified by mtime: every file under `common/`, plus `Server.js` and `public/index.html`, was last written at 00:01-00:29 during the funnel work; the V3 build began at 07:26 and wrote only new paths. A test also asserts the adapter subtree contains no write call at all (`writeFile`/`appendFile`/`*Sync`). The only writes anywhere in V3 go to `data/v2_sessions` (the recorder's own directory).

### What was built (all new files)
- **`gb_scoring_v2/config/index.js`** — the one versioned config with a **stable hash** (spec rule 5). Keys are sorted before serialization because a hash that moves when nobody changed a value invalidates every logged outcome citing it. Carries all 13 gate definitions, the 58-point group ledger (Appendix A: momentum 15, flow 16, RS 4, location 10, trend 8, RSI 5), the primary-metric declaration, episode/outcome/cost config, retention, and the `deferred`/`removed` lists. **Every number is marked a placeholder; `weightsLocked:false` and `validation.locked:false`** — the spec forbids fixing weights or the metric before replay.
- **`adapter/provenance.js`** — OBSERVED / DERIVED / INFERRED / VERIFY / UNKNOWN. A registry maps GB's real fields to tags, with the measured evidence inline (`bid`, `ask`, `rsi1m`, `adx` are UNKNOWN *because 0/814 rows carry them*). Unregistered fields default to UNKNOWN, never to a clean tag.
- **`adapter/snapshot.js`** — the Section 6.1 normalized snapshot (identity/price/flow/location/structure/context/reference), with **explicit null and a `missing[]` array** (rule 3) and a coverage share per group.
- **`adapter/index.js`** — the **read-only** reader. A separate process would have been the only alternative, because the isolation rule forbids an in-process hook. Also exposes `feedCensus`, `forcedSymbols` and `provenanceSummary`.
- **`recorder/index.js`** — append-only JSONL, one file per IST session day, batched async appends, **bounded queue that drops-and-counts rather than ever applying back-pressure** ("recording never slows the live path"), retention, and a torn-tail-tolerant reader.
- **`baseline.js`**, **`verify-feed.js`**, **`record-session.js`** (`--once` / `--watch` / `--sessions` / `--prune`), **`replay/index.js`**, **`v3.js`** (entry + honest phase status), **`.freebuff/test-scoring-v2.js` (115 cases)**.

### Phase 0 result — the old engine's baseline (the reason V3 exists)
814 rows = 380 deep + 434 track-only. **`score: min 2 · p25 9 · median 11 · p75 12 · p90 12 · max 12`** — the old score is saturated at its ceiling, with 272 of 380 rows in one 5-point bucket. That compressed range *is* the separation problem the spec describes; a score with p90 == max cannot rank. Signals: `LATE 23 · WATCH 92 · HOLD 247 · WAIT 15 · SHORT 1 · BUY 1 · EXIT 1`; engines: `TREND 276`, then SUPPORT BOUNCE 39 / PULLBACK 46. Written to `data/v2_sessions/baseline_2026-09-25.json`.

### Phase 1 result — the checklist, answered honestly (7 questions)
- **Spread gate CANNOT run: 0/814 rows carry bid, ask or spread.** No depth levels at all -> `GATE_SPREAD` is un-runnable, and the outcome simulator must fall back to last price +/- a spread *estimate*, so slippage stays a parameter.
- **Latency gate CANNOT run: there is no `exchangeTs` anywhere.** GB stamps the scan (`givenAt`), not the print. `GATE_LATENCY` is un-runnable.
- **NO aggressor flag.** 380/814 snapshots are **inferred-only directional flow** — i.e. *every* deep row. This is the spec's central caution made numeric.
- **`rawBuyQty` stays tagged VERIFY**: the spec warns total buy/sell QUANTITY may be *resting* order quantity, not executed. It cannot silently become order value.
- **3m frames DO exist** (`m1,m2,m3,m5,m15,m30`) -> the spec's optional structural input can be included rather than deferred.
- **ADX, RSI, beta, sector map, circuit bands, surveillance, event calendar: all absent.** Marked OPEN with the exact thing to check, not guessed.
- Subscription limits: not answerable from data — flagged OPEN (the same caution raised for the funnel's 600-name shortlist).

### A real modelling bug this work caught
`flowProvenance` first reported **0** inferred-only rows because a *derived magnitude* field (`volumeRatio`) was breaking the check. Volume says HOW MUCH traded, not WHICH SIDE pushed — treating it as flow-direction evidence is a category error, and it hid the fact that all directional flow on the board is inferred. Flow is now split into DIRECTIONAL (buyValue/sellValue/netOrderValue/delta/pressure) and MAGNITUDE (volume/volumeRatio/volumeRoc); a magnitude-only block is reported as `hasNoDirectional`, which is a different fact from inferred flow.

### Verified
- **`node .freebuff/test-scoring-v2.js` — 115 cases green.** Covers: hash stability + key-order independence, the null-vs-zero distinction (a real 0% ROC stays 0; a missing field is null AND listed), one-sided qty never manufacturing a 100% imbalance, queue bounding + drop counting, torn-tail tolerance, replay determinism and snapshot round-trip, the tuning/unseen date split, and that **unknown gate input caps at WATCH rather than silently passing**.
- **Replay consistency on a real session: OK** — 2 records, **6512 fields compared, 0 mismatches**, config hash matches.
- **All 12 suites green** (scoring-v2 115, funnel 68, fade 37, readings 25, chop 26, feed-health 14, nifty 13, phone 12, clean-gate 11, board-confirms 9, + fvg, history-and-time). `checkpage.js` ALL 2 SCRIPTS OK.
- Recorder proven against live data: `record-session.js --once` wrote 814 rows / 814 snapshots to `data/v2_sessions/raw_2026-09-25.jsonl` with config hash `18df83d6f5ee`.

### Note on the superseded draft
The root of `gb_scoring_v2/` already held an earlier draft (`config.js`, `index.js`, `infrastructure/recorder.js`, `stage_a_yahoo/`, `stage_b_angel/`, `stage_c_scoring/`) — a mock demo with a hardcoded RELIANCE universe and a `demo()` that fabricates ticks. It is unreferenced by the backend. It was **left untouched rather than deleted** (it is untracked, so deleting it would be irreversible). Consequence: Node resolves its `config.js` before the new `config/index.js`, so every V3 require uses an explicit `config/index` path — noted in the code at each site. `v3.js` is the V3 entry rather than `index.js` for the same reason.

## 25-Sep: the 2-LAYER FUNNEL SPEC re-audited — two real gaps closed, two discoveries

The 2-layer (Yahoo eliminator / Angel live) architecture was **already built** on 24-25 Sep (`common/market/universeFunnel.js`, 693 -> 726 lines). Rather than rebuild it, the spec was re-read line by line against the code, requirement by requirement. Most of it mapped 1:1 -- Yahoo = stage A eliminator (~2,932 -> capped 600), Angel = stage B live filter (600 -> <=200, min-fill 120), stage C = the full GB read; 5-min cycle; dynamic shortlist with a subscription diff; "Yahoo decides nothing" enforced by stage C being the only BUY path. **Two real gaps surfaced.**

**GAP 1 — the spec's "Market Cap" filter was captured but never enforced.** `gateStageA` recorded `marketCap` on the row and nothing gated on it, and `CONFIG` had no `minMarketCapCap`-style floor. Now added: `minMarketCapCr: 500`, checked inside the non-forced quality set. MEASURED IMPACT, stated honestly: it removes **1 name of 995 (0.1%)** -- because the pre-existing screen (Rs 5 Cr turnover, ATR band, price floor) had already taken the micro-cap tail. So the gate is correct and cheap but currently close to a no-op; if the cap filter is meant to *bite*, the lever is the floor, not the gate (p10 of the quality set is ~Rs 2,344 Cr, so 500 Cr sits well below the 10th percentile). An UNKNOWN cap PASSES on purpose: this is a screening eliminator, and dropping a name we could not measure is the "stage quietly producing nothing" failure the funnel exists to prevent.

**GAP 2 — a silent-zero in the quote capture.** `moversBoard` stored `marketCap: Number(x.marketCap) || 0`, which turns "the feed did not tell us" into a real zero -- so a missing cap and a Rs 1 company became the same value, and the new gate could not tell them apart. Now null-safe, with a non-positive cap stored as null. This is the same rule the V3 spec states for the snapshot layer, applied one layer up.

**DISCOVERY 1 — Yahoo declares its own delay, and it is 15 minutes.** The quote carries `exchangeDataDelayedBy`, and it read **15** on every probe and every batch (5 symbols and 967 symbols alike). That quantifies the spec's own caution ("Yahoo can be delayed") as a number instead of folklore, and it is now recorded on every published shortlist as `delayedBy`. **This sits in tension with the earlier bar-age measurement in this log** (median Yahoo intraday bar age ~32s, median gap 0.042%). The two are different endpoints -- the *quote* API declares a 15-min delayed feed, while the *chart* API's bars looked near-real-time. They must not be conflated, and it is a genuine open question rather than a resolved one. Either way the architecture is unaffected: stage A only eliminates, and entry timing is Angel's.

**DISCOVERY 2 — bid/ask and an exchange print time DO exist, but only while quoted.** `bid`, `ask`, `bidSize`, `askSize`, `regularMarketTime` are all in the Yahoo quote response. Probed outside the session they came back **0/0** -- so a screening-grade spread is available while the market is quoted, and a 0 there means "not quoted right now", not "a zero-width market". `moversBoard` now stores a 0 bid/ask as null so it can never reach spread arithmetic as a number, and the shortlist row carries a screening `spreadPct`. This **corrects the V3 Phase 1 report**, which had recorded bid/ask and exchange timestamps as simply ABSENT: they are absent from the *GB tick payload* but present on the *Yahoo screening quote*. `verify-feed.js` now carries the corrected answer plus the measured delay, and the distinction between "unavailable" and "available but delayed" is explicit.

**Verified:** all **12 suites green** (funnel **78**, +10 new cases: the cap gate fires below the floor and does NOT fire on unknown or on a literal 0; `delayedBy` is reported as 15 when given and null -- not 0 -- when absent; scoring-v2 **120**). `checkpage.js` OK. Server restarted, `universe funnel armed`, HTTP 200, `/api/gb/funnel` responding. Data measured: cap returned for **967/995 (97.2%)** of the quality set, caps p10/p50/p90 = Rs 2,344 / 11,884 / 108,648 Cr.

## 25-Sep: V3 PHASE 4 — THE GATES (+ a mis-calibrated spec threshold)

Phase 4 done-when: *"All gates implemented with reason codes; unknown-input capping verified."* New file `gb_scoring_v2/gates/index.js` plus `.freebuff/test-gates-v3.js` (88 cases). Isolation intact: only new files under `gb_scoring_v2/`.

**All 13 gates from Section 8, in the spec's cheapest-first order**, each returning a `GATE_*` code: data, latency, liquidity, exclusion, priceBand, spread, time, warmup, event, cost, direction, conflict, market. A BLOCK short-circuits (verified: a data block stops after ONE gate) and `runGates` takes no score argument at all, so "gates outrank score" is architectural rather than a promise in a comment.

**THE THREE-AND-A-HALF OUTCOME MODEL.** The spec names three outcomes (BLOCK / cap-at-WATCH / pass). Taken literally it is unsatisfiable, because Phase 1 measured that this feed has **no bid/ask, no exchange timestamp, no ADX, no RSI, no circuit band, no surveillance feed and no event calendar** -- so GATE_SPREAD and GATE_LATENCY would cap EVERY candidate forever and the engine could never emit a SIGNAL. A fourth state is therefore explicit and LOUD: **NOT-RUNNABLE**, for a gate whose input SOURCE does not exist. It is distinct from a row-level unknown (which caps at WATCH, exactly as the spec says), it names the missing source, and it is written into `risks[]` as `RISK_GATE_NOT_RUN` -- so it is counted and auditable, which is the opposite of silently passing. `warmup` follows the same logic in the spec's own words ("indicator marked unknown"): it MARKS rsi1m/5m/15m and adx as unknown and does not cap, because capping on indicators that do not exist anywhere would cap everything.

**A REAL BUG THE SUITE CAUGHT:** the exclusion gate capped every row on "surveillance status unknown", which alone was enough to make SIGNAL unreachable while looking like a sensible safety check. That is now the same source-level NOT-RUNNABLE treatment.

**A CONFLICT INSIDE THE SPEC, RESOLVED AND DOCUMENTED.** Section 8's general rule is *"unknown gate input caps the status at WATCH ... it does not silently pass"*, but its gate TABLE lists **BLOCK** for liquidity. Both cannot hold. Resolved in favour of the general rule: a MEASURED failure blocks (a value we read and found below the floor), an UNKNOWN caps at WATCH. Reason: blocking on absence REMOVES a candidate for a reason that cannot be named, and the Section 21.4 blocked audit would then be dominated by "the reference file did not cover this symbol" instead of "this name is illiquid" -- a gate nobody can tune from its own audit. Nothing is silently passed.

**CROSS-SOURCE ENRICHMENT (read-only) made the liquidity gate runnable.** The tick row has the LIVE evidence but never the static facts. The adapter now merges `universe_filtered.json` (close, atrPct, avgTurnoverCr, **avgVol20**, volBand) and `universe_shortlist.json` (marketCap, spreadPct, delayedBy) into each snapshot's reference block, keeps turnover in RUPEES (the shortlist speaks in Cr and is converted, not silently mixed), and puts the delayed screening fields in a SEPARATE `snapshot.screening` block so a 15-minute-delayed source can never be mistaken for entry-grade evidence. Turnover and avgVol20 went from 0% to fully populated for the deep rows.

### FINDING: the spec's 20-day volume floor is mis-calibrated against the universe it claims to inherit
Section 8 lists the liquidity gate as *"Close > Rs 100; 20D avg volume > **8 lakh**; turnover > Rs 5 crore/day; market cap > Rs 500 crore; ATR14% between 1.5% and 6% (**existing GB starting values**)"*. The GB value is checkable, and the measured distribution of the 995-name quality set says otherwise:

```
avgVol20 (shares), n=995:  min 3,406 | p10 78,861 | p25 207,375 | p50 539,530 | p90 3,886,328 | max 47,414,366
below 8,00,000 (the spec's floor): 617  (62.0% of the universe)
below 3,00,000 (GB's actual floor): 345
```

**The MEDIAN name in GB's own quality set (5,39,530) is BELOW the spec's 8-lakh floor.** Applied as written, the gate blocked **224 of the 380 deep rows** and 62% of the universe -- so "existing GB starting values" is wrong for this one number: GB's own floor is 3,00,000, not 8,00,000.

**DECIDED (25-Sep, user's call): align with GB's existing 3,00,000**, which is what the spec says these thresholds ARE. The measured basis is recorded in the config comment, and `GB_GATE_MIN_AVGVOL20=800000` restores the spec's literal number in one env var. Effect on the live audit: deep-row blocks fell **334 -> 302** and the liquidity reason count fell **478 -> 278**.

### A second real bug, surfaced by applying the floor: the conflict gate was blocking 86% of depth
With `GATE_LIQUIDITY` relaxed, `GATE_CONFLICT` became the top blocker at **326 of 380 deep rows**. Two faults: the magnitude guard was dead code (a `strong` array computed and never used), and the three groups were compared on RAW scales -- momentum in % ROC, flow in [-1,+1], location as a VWAP distance -- so a difference of `+0.001%` against `-0.001` counted as "strong opposition". Momentum and location are now mapped to a bounded [-1,+1] conviction (0.5% average ROC = full, 0.5% from VWAP = full) and **both** sides must clear the threshold.

Re-measured after the fix, on the same 380 deep rows: **246 had an opposing group pair available to trigger on, but in 243 of them the weaker side was below 0.25** -- one strong read against a negligible one, which is noise, not conflict. Only 3 were borderline (0.25-0.5) and **none cleared 0.5**. So the gate blocks 0 here and that is a discrimination, not an inert gate: it had 246 chances to fire and correctly dismissed 243 as noise. Threshold stays at the spec's 0.5 placeholder pending replay data.

### Verified
- **`.freebuff/test-gates-v3.js` — 88 cases green.** Covers: all 13 gates present with codes, cheapest-first short-circuit, every BLOCK path with its code, row-level unknown caps at WATCH and never passes, source-level absence reports NOT-RUNNABLE with its source, warmup marks instead of capping, the coverage cap, direction-aligned blocking (the same bearish evidence blocks LONG and does not block SHORT), gates-outrank-score by structural inspection, cross-source enrichment, and that an unknown is never mistaken for a known-bad.
- **All 13 suites green** (gates-v3 88, scoring-v2 120, funnel 78, fade 37, readings 25, chop 26, feed-health 14, nifty 13, phone 12, clean-gate 11, board-confirms 9, + fvg, history-and-time). `checkpage.js` ALL 2 SCRIPTS OK.
- **Live gate audit, final (814 rows):** ALL `WATCH 529 / BLOCKED 285`; DEEP (380) `WATCH 241 / BLOCKED 139`; the ONLY deep blocker is `GATE_LIQUIDITY 278`. Not-runnable: `GATE_LATENCY 814` (every row), `GATE_PRICE_BAND/SPREAD/EVENT/COST 330`, `GATE_EXCLUDED 156`. NOTE this audit runs with `direction=null`, so the market and direction gates cannot pass yet and nothing reaches PASS -- it is a mechanism check, not a verdict on candidates.
- **The config-hash rule is now demonstrably load-bearing.** Changing the volume floor moved the hash `18df83d6f5ee -> f9b4616aa3b5`, and replay reports it: `config hashes seen: 18df83d6f5ee  current: f9b4616aa3b5`. The one recorded session was captured under the OLD config, so it is tuning data for that config only and cannot be silently mixed with results computed under the new one. That is exactly what rule 5 is for.

## 25-Sep: BACKTESTING THE GATE LOGIC — and the finding that stops it

Asked to backtest the gate logic, so `gb_scoring_v2/backtest.js` replays every `data/signal_ledger.json` row through the SAME snapshot normalizer the live path uses, runs the Phase 4 gates, and compares forward outcomes by gate verdict. `.freebuff/test-backtest.js` (48 cases) pins the harness. **The harness works. The data cannot answer the question — and the reason is not sample size.**

**The two data sources, measured:**
| source | outcome data | snapshot fields |
|---|---|---|
| `signal_ledger.json` | 10,508 rows, **1 session** (24-Sep), 400 episodes with a RESOLVED numeric outcome (4.9%) | full (ltp, roc1/5/15, s10/20/30, flowBias, vwap, poc, vaLow/High, volX) |
| `live_calls.json` | 495 calls with realized `pnlPct` across ~6 sessions | **ZERO** (no roc, no vwap, no flow) |

So the ledger is the only store where the gates can be replayed against outcomes, and the calls file has the outcomes but nothing to replay.

**THE BLOCKER IS SELECTION BIAS, NOT SAMPLE SIZE.** Outcomes exist for **1 of 8 labels**:
```
volume-collapse      4515 episodes     0 resolved  (0%)
edge-too-small       1370 episodes     0 resolved  (0%)
low-confluence       1178 episodes     0 resolved  (0%)
(none)                496 episodes     0 resolved  (0%)
aligned               414 episodes   400 resolved  (97%)   <- the old engine's accepted bucket
order-flow-against     63 episodes     0 resolved  (0%)
conflict               42 episodes     0 resolved  (0%)
flip-cooldown          11 episodes     0 resolved  (0%)
```
The outcome writer only ever followed up on rows the old engine had already ACCEPTED. So "did the gates block the losers?" is **unanswerable**: the blocked rows have no outcome to be losers with. **More sessions will not fix this** -- it is a recording-coverage defect, not a duration problem, and it is precisely the failure the spec's Section 23 anticipates ("log every candidate, including WATCH and BLOCKED"). The fix is to record outcomes for BLOCKED/WATCH candidates, not to wait.

The harness therefore leads its report with the sufficiency and bias warnings, before any number, and a test asserts that ordering holds. The numbers it does print are a mechanism check only -- and they show **no usable separation** anyway: `not-blocked` (259 resolved) mean m5 -0.030% / hit 37.8% / mean r -0.057 versus `BLOCKED:GATE_LIQUIDITY` (141 resolved) mean m5 -0.021% / hit 34.8% / mean r -0.112. Worse on r-multiple, better on m5 -- inconsistent, and off 400 single-session rows that are all from the same accepted bucket.

Why each gate could not be evaluated on this data is printed explicitly: liquidity (no ATR%/20d volume/market cap), spread, latency, priceBand, event, cost, exclusion. That list is the spec's Phase 1 answer meeting the historical store, and it is the honest scope of the harness until outcomes are recorded for rejected candidates.

## 25-Sep: V3 PHASE 5 — VOLATILITY-NORMALIZED ROC

Phase 5 done-when: *"Bounded evidence values; 3m included only if already present."* New `gb_scoring_v2/momentum/index.js` + `.freebuff/test-momentum-v3.js` (58 cases).

**Spec 9.1 implemented as written:** `z_h = ROC_h / sigma_h`, `e_h = clip(z_h, -3, +3) / 3`. `sigma_h` comes from ATR14% scaled by a per-horizon fraction (`CONFIG.roc.sigmaFromAtr`), with a placeholder time-of-day factor (larger expected move just after the open and into the close, so the same ROC earns LESS evidence then). An unknown ATR does **not** fall back to a "typical" volatility -- that would silently invent the denominator of every score; it yields `e = null` and a named `missing[]` entry.

**Spec 9.2 implemented as written: "Six ROC readings are not six votes."** A group is NOT the mean of its horizons. It is `bounded(mean(e) * agreement)` where `agreement = |sum e| / sum|e|`. Three horizons that all say +0.4 give **+0.4**; two at +0.4 and one at -0.4 give **+0.044**, because the group does not actually agree. A pair that is perfectly opposed cancels to **0**. Pinned by test: *"two extra agreeing horizons do not inflate beyond the shared read."*

**Acceleration (fast vs structural).** Only meaningful when both groups point the SAME way: fast up + structural down gives **0** with the reason "no coherent acceleration to measure", rather than inventing a number out of disagreement that the direction/conflict gates already report.

**3m IS included, because it is verifiably present** -- measured 380/814 live rows and **all 10,508** ledger rows carry `roc3`. So the spec's optional input is used, in time order (`1m,3m,5m,15m`), rather than deferred.

**TWO REAL BUGS THE SUITE CAUGHT:**
1. **`sigmaFromAtr` had no `3m` entry**, so the 3m reading contributed NOTHING while `threeMinuteIncluded` still reported `true` -- a flag that lied. Both fixed: the config gains `'3m': 0.60`, and the flag now requires that 3m actually contributed to the group (`g.parts.some(p => p.horizon === '3m')`), so a missing sigma can never be invisible again.
2. A test-only normalisation regex (`/\s*\*?\s*/g`) matched the empty string at every character position and injected spaces between letters. Fixed to strip comment markers per line first, then collapse whitespace.

**Phase 5 emits EVIDENCE ONLY.** No points leave the module: Section 17's ranges (fast 0-6, structural 0-6, acceleration 0-3) belong to Phase 11, and the spec's own update is explicit that components produce normalized evidence first with final weights set after replay. A test asserts the module contains no points/score helper and never reads `CONFIG.score`.

**Live evidence over the real board (814 snapshots, bounded everywhere):**
```
fast       -0.1..0.1:631  -0.5..-0.1:63  0.1..0.5:80  <=-0.5:2  >0.5:2  n/a:36
structural -0.1..0.1:359  -0.5..-0.1:7   0.1..0.5:14  n/a:434
bounded [-1,+1] everywhere: true | 3m contributed on 380 | median fast agreement 1
```
The `n/a` counts line up exactly with the measured feed census (778 rows carry s10/s20/s30; 380 carry roc1/5/15), which is the check that the layer is reading the board it claims to read.

**Also added: `gb_scoring_v2/PLAN.md`** -- the forward plan requested: how the 2-layer plan and V3 meet (V3 *is* stage C), where the news layer belongs (between the two, structured extraction, never an LLM decision), phase status, and one deliberate reordering discussed below.

**Verified:** `test-momentum-v3.js` **58 cases** green; **all 15 suites green**; `checkpage.js` OK.

**Verified:** `test-backtest.js` **48 cases** green (ledger rows replayed through the live normalizer with absent fields staying NULL, direction taken from the ledger's own sign record and never from `outcome.fastDirAtSignal`, 5-minute episode dedup, stats excluding nulls rather than counting them as zero, and the selection-bias check firing). **All 14 suites green**; `checkpage.js` OK.

---

## Candle context + POC/value-area location, and the train/test answer (25-Sep, later)

### The defect the user actually spotted

GB computes candle structure, the **gap between candles** and POC context on every deep row. The V3 adapter was **discarding all of it at the boundary**, so it was never recorded and could never be backtested. Measured proof: `grep -c candlePattern data/v2_sessions/raw_2026-09-25.jsonl` -> **0**, and 0/10,508 ledger rows carry `gap` / `candlePattern` / `candleTrend`.

Field census, measured (live 814 rows / ledger 10,508 rows):

```
gap, gapTxt, candlePattern, candleTrend, candlesAgree, swingAgree, poc, vaLow, vaHigh,
posInRange, volAtPrice, camZone, vwapStack   -> 380/814 live deep rows,  0/10508 ledger
poc, vaLow, vaHigh, vwap, posInRange, vwapStack, posVsPD, camZone, structure -> 10508/10508 ledger
candlePattern: NONE 241 | DOJI 44 | BEAR ENGULF 33 | HAMMER 29 | BULL ENGULF 23 | SHOOTING STAR 10
gap.openPct p25 -1.12  p50 -0.68  p75 -0.19 | fill: FILLED 279 PARTIAL 73 UNFILLED 28
```

So: **POC and the value area are available on 100% of ledger rows** (Phase 9 is fully backtestable), while **candle context exists nowhere historically** (Phase "deferred", not measurable until it is recorded).

### Built

- **`gb_scoring_v2/location/index.js`** (Phase 9). Scores exactly what spec 14 lists -- VWAP position, POC position (normalized by half the value-area width), value-area position, VWAP stack -- combined by the same bounded mean-times-agreement rule as the momentum groups, direction-aligned once. **`camZone` and `posInRange` are carried but NOT scored**, because spec 14 explicitly defers Camarilla scoring; the output says so in `display.note`. Near-level reads become `RISK_LOCATION`, never points.
- **`gb_scoring_v2/candles/index.js`** (spec 17 display-only / 26 deferred). `gapState()` derives FILLED / PARTIAL / UNFILLED from GB's `fillPct`; `gapEvidence()` scales the gap by ATR (`sizeVsAtrX / fullAtrX`) and damps by the unfilled share; `patternEvidence()` reads GB's own label plus the m1..m30 candle trend, agreement-damped. A near unfilled gap is an **obstacle risk**, not evidence. `scored: false`, `points: 0`, and `notRunnable` names what it cannot do (no OHLC on the row -> no body/wick geometry).
- **Adapter**: `snapshot.candles` block added and the location extras carried; provenance registry extended; `missing[]` wired. **`coverage` deliberately unchanged** -- candle context is 0 of the 58 by spec 17.
- **A third real bug fixed.** `gates.readLocation` divided the VWAP distance by `VWAP_FULL_PCT` and then by 100 again, making the read **~200x too small** (a 0.5% move off VWAP read 0.01 instead of 1.0), so location almost never registered as opposing and GATE_CONFLICT / GATE_DIRECTION were quietly weaker than their comments claimed. Gates now delegate to the location module: one reader, one scale.
- **`tune.js`** rewritten for **spec 21.6 incremental validation**: three stages (baseline -> `+location` -> `+candle context`), each standardized on TRAIN only, each with its own null control, plus a **grid ceiling** line that answers "sweep until train hits X%" directly.

### Measured result (symbol split 287/113, time split 324/76, nulls 200)

```
stage                                    train    test  n_tr  nullp95  verdict
baseline (momentum + ROC + flow)         44.8%   42.9%    58    50.0%  within null (noise)
+ location (VWAP / POC / value area)     43.1%   56.5%    58    50.0%  within null (noise)
+ candle context (gap + patterns)        43.1%   56.5%    58    50.0%  within null (noise)
GRID CEILING, any trade count:           train 44.8%  ->  test 42.9%
n=10-only config:                        train 44.8%  ->  test 42.9%
```

The **grid ceiling at any n is ~45%**: on this data no amount of sweeping reaches 80% train, so the request "tune until it gets 80%" cannot terminate honestly. Adding location moved the **held-out** number 42.9% -> 56.5% (n 23, CI 0.37-0.74) while TRAIN went *down* -- so it is a hypothesis, not a validated win, and by the pre-registered rule it is not promotable. Candle context is flat **by recording gap**, not by finding: the row is identical to the stage before it by construction.

### Verified

- `.freebuff/test-location-candles.js` **49 cases** green: POC scored while Camarilla is not, the 200x scale fix, mirror symmetry for SHORT, agreement damping, near-level as risk, gap FILLED/PARTIAL/UNFILLED derivation, filled-gap-carries-no-value, magnet-gap-as-obstacle, zero points by default, the 58-point denominator untouched, and 0/10508 ledger candle coverage asserted from the data itself.
- **All 16 suites green** (gates-v3 88, momentum-v3 58, scoring-v2 120, backtest 48, location-candles 49, funnel 78, fade 37, readings 25, clean-gate 11, chop 26, board-confirms 9, feed-health 14, phone-policy 12, nifty 13, fvg, history-and-time); `checkpage.js` -> ALL 2 SCRIPTS OK.
- **Live wiring proven**: 814 live snapshots -> 380 carry `gap`, 380 carry `pattern`, 380 carry POC; **candle evidence non-null 380** (was 0) and location evidence non-null 380. The recorded snapshot JSON now contains the `candles` block, so the next recorded session can measure the candle stage.

### Open

- Candle context remains **display-only until a recorded session exists** to run spec 21.6 against. The recording fix is in; the measurement is not.
- Grid ceiling ~45% on one biased session means the binding constraint is **labeled data**: 10,108/10,508 ledger rows have no resolved outcome and therefore no held-out value. Recording outcomes for BLOCKED/WATCH candidates (spec 23) is still the critical path.
- `test-gates-v3` passed unchanged after the `readLocation` fix, which means its assertions were not pinning the buggy scale -- worth re-reading that suite for whether it should pin the new one.

---

## Candle SEQUENCE: "how the last candles formed -> what the next candle does" (25-Sep, later still)

### The second complaint, and it was fair

> "i have seen u only using one particular pattern dont use like that use back moreee how the last candles formed next candle which will form use that"

Correct. The first candle module read ONE field -- GB's `candlePattern` string -- for ONE bar. That is not a formation and says nothing about the next bar.

### The data that made this answerable

`data/ohlcv_15m`: **989 symbols, 3,032,586 real 15-minute OHLC bars, 2026-03-12 -> 2026-09-17, ~123 sessions**, every row `[time, open, high, low, close, volume]`. Against the signal ledger's ONE session and 400 biased rows, this is the first dataset in the project that can be split **by time** the way spec 21.5 asks. `data/ohlcv/*.json` is daily (259 bars); `data/ohlcv_1h` is thin (162 bars). 15m is the deep one.

### Built

- **`gb_scoring_v2/candles/sequence.js`**
  - `shape(bar, priorBar)` -- body, both wicks (raw AND as a fraction of range), close position, and **the gap between candles as close-to-open**, which the session-gap module could not see because GB stores only the opening gap.
  - `classifyPattern()` -- the label is DERIVED from OHLC under a documented precedence (DOJI -> MARUBOZU -> HAMMER -> SHOOTING STAR -> ENGULF -> OUTSIDE/INSIDE -> NONE), not read from a vendor string.
  - `sequence()` -- the formation over the last N bars: run length, higher-high/low integrity, range expansion vs the window's own average, position of the last close in the window range, and **the last three labels in order**. The window ends at bar i-1; bar i is never touched.
  - `learn()` / `predict()` -- a conditional next-bar table per signature-backoff level, with a `minSamples` guard that REFUSES rather than opines.
  - `LOOKBACKS = [3, 6, 12, 24]` -- "use back more" is swept, not assumed.
- **`gb_scoring_v2/candle-study.js`** -- splits sessions by DATE (earliest 70% train, latest 30% held out), learns on train, picks the confidence threshold on train, reads TEST once, and prints beside it the **always-majority baseline** and a **shuffled-label null**.
- **`candles/index.js`** gained `sequenceEvidence(bars, {model})` and `lastBarGap(bars)` so the live path can use real bars without the snapshot faking them.
- Config: `candles.geometry` (doji/marubozu/wick/flat-gap thresholds) and `candles.sequence` (lookbacks, minSamples, confidentP, trainFraction).

### TWO MORE REAL BUGS, both the silent-no-op kind

1. `shape()` passed only `upperWickPct`/`lowerWickPct` into `classifyPattern`, which compares `lowerWick`/`upperWick` to the body. Every comparison was `undefined >= n`, so **HAMMER, SHOOTING STAR, BULL ENGULF, BEAR ENGULF, INSIDE BAR and OUTSIDE BAR could never fire** -- only DOJI / MARUBOZU / NONE. Caught by the test suite, not by reading.
2. Same object was keyed `o/h/l/c` while the classifier reads `open/high/low/close`, so every ENGULF and every range-containment test was also dead. `classifyPattern` now refuses a shape whose geometry is not fully present, so a future key mismatch fails loudly instead of yielding a plausible label.

### Measured result, 200 symbols, 613,249 bars, 89 train / 39 held-out sessions

```
lookback  train   TEST   coverage  majority-baseline  lift   null    vs null
3         58.1%   58.4%   38.9%         54.0%         +4.4   53.8%   +4.5
6         58.4%   58.5%   36.8%         54.0%         +4.5   54.6%   +3.9
12        58.5%   58.5%   37.5%         54.0%         +4.5   54.3%   +4.2
24        58.7%   58.5%   36.4%         54.0%         +4.5   54.1%   +4.5
TRAIN window 2026-03-12 -> 2026-07-23   TEST window 2026-07-24 -> 2026-09-17
```

Read this carefully:

- **Train == test (degradation -0.3 to +0.2 points).** The model does NOT overfit across sessions, which is the strongest single fact here.
- **The honest bar is 54.0%, not 46%.** Next-bar-up happens only 46% of the time in this window, so shouting "down" every bar already scores 54.0%. The formation beats that by **~4.5 points**, and beats the shuffled-label null by ~4 points. That is a real edge, and it is not a signal.
- **The edge is one-sided**: down-calls 59.1% accurate, up-calls only 53.3-54.0%.
- **"Use back more" is confirmed but marginal**: 3 -> 24 bars moves TEST accuracy 58.4% -> 58.5% (+0.1 point) and LOWERS coverage. Looking back further did not buy much.
- **80% / 78% is unreachable at useful coverage.** The threshold table shows exactly how to fake it: at `pUp >= 0.65-0.70` train accuracy reads 74-93% on **0.4-1.2% of bars**. That is the overfitting trap the spec's 21.5 warns about, printed rather than hidden.

### Verified

- `.freebuff/test-candle-sequence.js` **36 cases** green: geometry from OHLC, the raw wicks present (regression guard for bug 1), documented precedence with DOJI outranking the wick tests, the window never touching bar i PROVEN by mutating future bars, backoff levels, refusal on a thin bucket, `minSamples` vs measured `pUp`, chronological session split, and the study reporting coverage + majority baseline + null beside accuracy. Plus a guard that a shape missing its geometry keys is refused.
- **All 17 suites green** (gates-v3 88, momentum-v3 58, scoring-v2 120, backtest 48, location-candles 49, candle-sequence 36, funnel 78, fade 37, readings 25, clean-gate 11, chop 26, board-confirms 9, feed-health 14, phone-policy 12, nifty 13, fvg, history-and-time); `checkpage.js` OK.
- Report written to `data/v2_sessions/candle_study_2026-09-25.json`.

### Open

- The study is 15m and production sees 1m bars. The method is timeframe-agnostic; the numbers are not transferable without a 1m run, and the recorder is the path to one.
- The formation is still **display-only / 0 points** per spec 17. At ~4.5 points over a constant it is worth tracking, not worth scoring.
- Next honest step: run the same study on recorded 1m bars once a live session exists, and only then decide whether it earns a small weight at meaningful levels (spec 26's re-entry condition).

---

## The shadow board — making the work VISIBLE (25-Sep, mid-session)

### The complaint

> "i dont see any change frontend it still using old logic"

Correct, and the reason is structural rather than a bug: spec Section 2 puts the new engine in SHADOW MODE ("no edits to existing backend files") and Section 27 puts the side-by-side UI at **Phase 16**, after validation. So `public/index.html` was never going to change. The work was real and completely invisible, which is a bad place for it to be.

### Built: `gb_scoring_v2/ui/build-board.js` -> `gb_scoring_v2/ui/board.html`

A single self-contained HTML page (data inlined, no server, no fetch, **no edits to the live app**). For every row it shows, side by side:

- **old engine** — engine / score / signal / label / phase, i.e. exactly what the live board shows today;
- **V3 gates** — status chip, the gate that fired, reason codes, risks, and the not-runnable list;
- **momentum** — fast / structural / acceleration + the live text;
- **location** — the bounded value, the POC distance, the VWAP distance, VAH/VAL, and each sub-read (POC and the value area are SCORED here, Camarilla is not);
- **candles** — gap direction/size/fill state, the pattern label, the multi-frame candle trend, marked display-only;
- **raw inputs** — ROC set, flow bias, volume x, ATR%, 20d volume, market cap, screening delay, missing-field count.

Clicking a row prepends a detail card titled *"why the two views differ"*.

### What it reports on the live 09:19 scan

```
rows 289 · deep 200 · BLOCKED 233 · WATCH 56 · PASS 0
blockedBy: GATE_LIQUIDITY 231 · GATE_CONFLICT 1 · GATE_DATA 1 · not-blocked 56
top reasons: RISK_LOW_COVERAGE 289 · GATE_LIQUIDITY 259 · GATE_DIRECTION 52 · GATE_MARKET 51 · GATE_CONFLICT 32 · GATE_SPREAD 5
```

And the page states WHY nothing is a SIGNAL, computed from the rows rather than asserted:

1. **The 58-point score is Phase 11 and is not built**, so no row can reach a SIGNAL threshold — only gates and evidence groups exist.
2. **289 / 289 rows are coverage-capped** at WATCH (< 0.5): RSI, ADX, sector return and beta do not exist in this feed (Phase 1), so their groups are empty. This is the real reason the new engine can never signal today, and it is a data problem, not a logic one.
3. **289 / 289 rows carry no trade side** (`want` is null; signals are HOLD/TRACK at 09:19), so GATE_DIRECTION can only cap, never pass.

### Two live findings the board exposed

- **Location reads now have real spread** after the 200x scale fix: raw p50 -0.25, full range -1..+1, buckets `<=-0.99: 26 | neg: 92 | ~0: 14 | pos: 53 | >=0.99: 13`. Before the fix almost every read was ~0, which is why GATE_CONFLICT rarely fired. Only 1 conflict BLOCK now, so the fix did **not** over-block.
- **Candle/gap/ROC fields arrive LATER in the session.** At 09:19: `gap` key present on 200 rows but `gap.openPct` null on all of them; `candleTrend` null on all; `roc1`/`roc5`/`roc15` **absent** (0/289) so the structural momentum group is empty while the fast group covers 288/289. In the 24-Sep post-close file all of those were populated on 380 rows. So the empty candle column is a time-of-session artefact, not a broken pipeline — and it is exactly why the recorder persisting these fields matters.

### Bugs found while making it

- The board printed `undefined —%` for candles because a gap BLOCK can exist while its fields are null (GB allocates the container before it can fill it). The check is now on the VALUE, not the container.
- A comment containing backticks inside the page template literal terminated the whole HTML string and the build failed to parse. Noted in the file so it is not repeated.

### Verified

- Board + payload regenerate cleanly: `node gb_scoring_v2/ui/build-board.js`.
- Rendered and inspected in the preview tab (289 rows, banner, status chips, POC/location values, candle cell).
- **All 17 suites still green**; `checkpage.js` OK. No backend file touched; the live app is unchanged by design.

### Phase 4 frozen — two baselines, aux-pinned (25-Sep, 10:55 IST)

- Gap found and closed: the exact gate/score configuration was only in the JSON, not the
  readable artifact. Now rendered in both: every threshold, the evaluation order, and a
  per-gate-block hash (146450e33074) separate from the whole-config hash (fec6f27db39d).
- Second defect found while re-issuing: the recompute did not reproduce the frozen counts
  (230/59 vs 229/60). Cause measured: the gates read static facts from
  universe_shortlist.json, which GB regenerates every 5 min — 53 of 289 verdicts flip
  without it. Fix: each freeze pins the exact aux rows it used (content-hashed into the
  filename, stored as auxPinned); --check and --reissue re-read the PIN, not the live files.
  --reissue verifies counts reproduce exactly before re-rendering a .rN report; refuses otherwise.
- Baseline 1: scan 09:19 IST, 289 rows (200 deep) — BLOCKED 226 / WATCH 63 / PASS 0.
- Baseline 2: scan 10:23 IST, 593 rows (205 deep, full funnel) — BLOCKED 294 / WATCH 299 / PASS 0.
  Notable: GATE_TIME now passes all 300 reached rows (past the 15-min open window); liquidity
  remains the dominant blocker (293); latency not-runnable on all 593 (no receipt lag in feed).
- 3-lakh volume floor preserved as baseline configuration, not claimed optimal (printed in both files).
- PLAN.md updated: architecture table (Yahoo/Angel/news/V3 with news barred from bypassing gates),
  phase status, and §4b describing both frozen baselines.
- All 18 suites green after fixing one stale assertion (ledger now spans 2 sessions, not 1).

### Shadow board reworked into the trade view (25-Sep, ~11:20 IST)

- Board redesigned around what the user actually wants to see: LEAN arrow column (▲/▼/◆, -100..+100,
  how many of 5 evidence groups contributed), full ROC ladder 10s/20s/30s/1m/3m/5m/15m per row,
  volume+flow (Δ, raw B/S qty, inferred tag), reason-for-lean text, then gates and old engine last.
- Sort dropdown: lean / 30s ROC / 1m ROC / volume / flow / day change / symbol. Blocked rows still
  present (needed for the 21.4 blocked audit) but no longer dominate the default view — default sort
  is lean strength, so the strongest evidence is at the top regardless of gate status.
- Lean is explicitly labeled a DISPLAY read, not a V3 decision: Phase 11 is not built, no BUY exists.
- Detail card now carries the full ladder incl. 15s/60m, buy/sell qty and pressure, INFERRED tag on flow.
- 593 rows verified rendering; suites green.

### News engine + sidebar News page (25-Sep, ~12:40 IST)

**Backend** (gb_scoring_v2/news/index.js, new):
- Fetches 5 free RSS feeds (Moneycontrol x3, ET markets/economy) - no API key.
- Classifies each headline directionally: UP / DOWN / MACRO / EVENT / NEUTRAL, with a
  reason string and importance. Deterministic keyword rules - never an LLM, never a BUY.
- Symbol resolution: Yahoo chart-meta names over the tradable universe (the v7 quote
  endpoint is 401 without a crumb), cached to data/news_symbol_index.json, plus a
  two-token prefix pass so "Ola Electric" finds OLAELEC. Self-heals rate-limit gaps.
- Premarket blast list = symbol-resolved + directional + importance >= 0.55.
**Routes**: GET /api/gb/news (?dir/?symbol/?live=1), POST /api/gb/news/refresh,
POST /api/gb/news/blast (phone blast; force outside 09:00-15:40 only in the 08:30-09:15
premarket window). Server runs a news refresh every 10 minutes, all hours.
**Frontend**: new sidebar item + News page (view-news) with the classified feed, an
intraday "live last 90 min" window, symbol filter and the premarket blast panel.

Bugs found and fixed while building it:
1. The resolver matched ordinary prose - a headline about "global agencies" resolved to
   GLOBAL and "services" to SERVICE-SM. Fixed: index restricted to tradable-universe
   symbols, whole-word name matches, and the bare-symbol pass is case-sensitive so
   "Global"/"Oil" cannot fire (measured: 0 junk hits after).
2. Macro news shipped as a stock arrow ("ADB raised India growth forecast" -> UP).
   Fixed: a directional claim now needs a resolved symbol or an explicit security marker
   (shares/stock/Q1-4/results/promoter).
3. **Pre-existing frontend bug**: the Positions block of index.html lived inside a
   script tag that has a src attribute, so its inline content was IGNORED by every
   browser - window.gbRefreshPositions was never defined and the Positions panel was
   silently dead. Both blocks now have their own plain script tags.
- All 19 suites green (test-news new, 37 cases); checkpage ALL 4 SCRIPTS OK.

### News resolver fix + auto premarket blast (25-Sep, ~13:20 IST)

- Root-caused why a full symbol-index build indexed only 1483 of ~2900 names: the ANGEL
  scrip-master pass stored name = symbol (RELIANCE-EQ | RELIANCE), which marked those
  symbols as "already named" and made the Yahoo pass SKIP them; the index then rejected
  them as unusable. Fixed -> 2751/2934 names (94%). POLICYBZR now resolves (PB Fintech).
- Bulk Yahoo reads are throttled: 4 attempts, query1/query2 host rotation, concurrency 6.
  The index also self-heals ~300 remaining gaps per run instead of caching the hole 24h.
- Auto premarket blast: once per day inside 08:30-09:15 IST, from the symbol-resolved,
  directional, importance>=0.55 list; day guard in data/news_blast_state.json. Intraday
  news deliberately does NOT auto-blast (would burn the phone-alert budget) - it shows on
  the News page with a count badge, and the page button sends on demand.
- Verified live: GET /api/gb/news 200, POST /api/gb/news/refresh 200 (23s), sidebar News
  page active with 107 feed rows, 5 blast rows, badge 5. 19 suites green; ALL 4 SCRIPTS OK.

## V3 columns in the Intraday (ROC) Signals table - "I don't see it" was 3 stacked issues

- The 3 new-engine columns (NEW lean / NEW gates / NEW evidence) WERE live on disk, in the
  /api/gb/v3/board route and the client fetch. They appeared missing for three reasons:
  1. They were the LAST of 38 columns, so off-screen until you scrolled the table right.
  2. An earlier defect had left five cells with an UNTERMINATED style attribute (+ '>' instead
     of + ';">'), so the browser swallowed the following cells into the attribute and every
     column from Delta onward sat under the wrong heading - including these three. Now: 0
     unterminated, 38 cells vs 38 headers.
  3. The static alignment test that guards this had a FALSE POSITIVE: it truncated each cell at
     the first single-quote-concatenation, so correctly-split attributes (style='...' + col +
     ';" title=...>') were flagged. Rewritten to rebuild each cell's static skeleton and require
     balanced quotes before the tag closes; it also fails the true bug pattern by construction.
- MOVED the three columns to directly after Signal (SIG_COLS order is now
  # | Time | Symbol | Signal | NEW lean | NEW gates | NEW evidence | Conf | LTP | ...), so the
  new engine's read is on screen without horizontal scrolling. Position is asserted by the test.
- Live proof (browser + curl): 38 headers, first nine = #, Time, Symbol, Signal, NEW lean,
  NEW gates, NEW evidence, Conf, LTP; 593 rows; header chip = "new engine (shadow): 593 rows
  read - ^ 72 v 158 - 363"; row 1 = SENORES | WATCH | v -46 5/5 | BLOCKED GATE_LIQUIDITY |
  mom -0.18 - loc -0.875 - cnd -0.25.
- TIMING: /api/gb/v3/board answers in 0.39s (211 KB), server caches the payload 20s, client
  polls /api/gb/signals every 15s and refreshes V3 at most every 20s -> first paint ~1-2s after
  load, then a fresh read every 15-20s.
- 20 suites green (incl. the rewritten test-sig-table-align, now with a live-DOM check);
  checkpage ALL 4 SCRIPTS OK. No threshold, weight or volume floor was changed.

## "stuck showing last updated 68 min ago" - TWO silent-freeze bugs, both now fixed

The board was not slow. It had stopped being produced, twice, in two different places, and
neither failure could be seen from anywhere in the system.

### Bug 1 - liveCallEngine: MAX_CALLS_PER_DAY was used but never defined
- ReferenceError thrown inside scanForNewCalls, which sits in the SAME try block as the rest of
  the heavy pass, so scanSignals() and scanMovers() were never reached. live_signals.json froze
  at 10:24 and stayed frozen for 96 min while the feed was alive and healthy.
- Only trace: one log line throttled to once per 5 min: "[engine] tick error ... MAX_CALLS_PER_DAY
  is not defined". `node --check` cannot catch this - it is a runtime ReferenceError, not syntax.
- FIX (a) defined MAX_CALLS_PER_DAY = 40 next to MAX_CALLS_PER_TICK (the per-tick cap alone
  cannot bound a day: 2/tick x ~375 min = 750, against the documented 30-40 target).
- FIX (b) THE STRUCTURAL ONE: the three heavy stages now have their OWN try/catch via
  heavyStageFail(stage, e), which records state.lastStageError. A stage that fails may cost its
  own output; it must never cost the next stage's. That sharing is what turned a one-line
  ReferenceError into a dead signals board.

### Bug 2 - tickBoard: one thin-buffer symbol killed the whole board build
- structureRead() returns { sr: null } when a symbol has fewer than 8 ticks. buildBoard
  dereferenced st.sr.atHigh -> TypeError. The 5s build interval was wrapped in `catch (_) {}`,
  so the throw was invisible AND fatal: buildBoard aborts mid-loop, so the board FILE was never
  written - data/live_tick_movers.json sat at 12:04:45 for 5+ minutes while the websocket was
  live and ticks were flowing. Every reader of that file (the /api/gb/signals fast overlay
  included) served minutes-old data.
- The funnel's pool churn creates these symbols CONSTANTLY: it adds/removes ~30 names per cycle
  and a freshly subscribed token starts with an empty buffer. That is why the freeze appeared
  mid-session and looked random.
- FIX (a) `const sr = st.sr || {}` - guard the read, not the whole build.
- FIX (b) the silent catches now LOG: "board build FAILED" / "board WRITE failed", throttled to
  once per 5 min, plus "board rebuild armed (every 5s)" at boot so a missing timer is visible.
  This is what named the real fault within one restart after 40 min of guessing.
- VERIFIED: board file now rewrites every 5s (12:14:21 -> 12:14:26 -> 12:14:31), zero failures.

### The 10-second update, honestly scoped
- A full scan cannot run every 10s: scanSignals makes one intraday-SERIES REST call PER
  CANDIDATE (~200-600), and Angel is already answering 403 "exceeding access rate". Running it
  6x faster would deepen the rate limit, not freshen the board.
- So freshness is split by clock, and both clocks are now measured and shown separately:
    generatedAt = the last FULL scan (the slow confluence columns, ~60s)
    tickAt/tickAgeMs = the live tick board, rebuilt every 5s from the websocket, which stamps
      LTP / 10s / 20s / 30s / phase / accel at REQUEST time (this overlay already existed).
- Client poll 15s -> 10s. tickAgeMs is computed SERVER-side so a skewed client clock cannot
  misreport feed health.
- STALE BANNER FIXED. It judged liveness by the SCAN only, so it screamed "last update 68 min
  ago" over columns that were seconds fresh - and, worse, would stay silent if the tick feed
  died while the scan happened to be recent. Now: red FEED STALE only when ticks themselves are
  stale; a calm note when ticks are live but the scan is behind; nothing when both are fresh.
- MEASURED: same scan (generatedAt identical), 268 of 547 LTPs moved in 12s purely from the tick
  overlay; tickAgeMs 0.7-4.5s; 545/547 signal symbols present in the tick pool; browser poll
  gaps 10129/10003/9984/10013 ms. Price, 10s/20s/30s and phase are now <=10s old.
- New suite .freebuff/test-liveness-guards.js (26 checks) locks all of this, including a
  GENERALISED check that every tunable ALL_CAPS constant used in liveCallEngine is bound
  somewhere - that is the class of bug MAX_CALLS_PER_DAY belonged to. 21 suites green;
  checkpage ALL 4 SCRIPTS OK. No threshold, weight or volume floor was changed.

## "not anyone showing buy or sell" - the board did not show its OWN open positions

- Report: 0 BUY / 0 SELL of 545 rows while the engine was holding NINE live longs
  (NAZARA 382.95, MFSL 1450.20, GNA 621.40, YASHO 4116.50, AXISBANK 1208.60, DLF 679.00,
  NEOGEN 2381.70, ABREL 1230.40, ...). The 16 entries taken today were real and in the
  book; the BOARD just never said so.
- ROOT CAUSE: the Signal column is the classifier answering "should I enter NOW?". For a
  name the engine ALREADY holds, that question is the wrong one, so the row came out HOLD
  - and if the symbol missed the rotating deep-read slice, the backfill demoted it to
  TRACK ("read pending"). An open long displayed as "read pending". Neither is a lie about
  the scan, but both are a lie about the POSITION, and together they made the board look
  like it never emits a BUY at all.
- FIX: new openCallSide(call) - stop BELOW entry = long, above = short. A held row now emits
  its POSITION SIDE as `signal` (EXIT still wins if the stop is hit), keeps the scan's own
  verdict verbatim in the new `scanSignal` field, and says so in the reason:
  "LIVE BUY from 621.4, stop 619.9 | scan view: HOLD - flat (ROC5 -0.05%)".
  The backfill path can no longer demote a held name: `signal: oc ? openCallSide(oc) : 'TRACK'`.
  The `label` field still groups by the SCAN's view, so the ledger's accounting is unchanged.
- SIDE EFFECT CLOSED: the phone/alert filter is a NEW-ENTRY gate and selects on
  signal === BUY. Labelling held rows BUY would have re-qualified every open position as a
  fresh "all readings agree" buy and re-buzzed the phone for entries already announced.
  Added `&& !r.inPosition`. Verified: 0 errors, no re-alert.
- VERIFIED LIVE: counts buy 9 / sell 0; 9 rows with inPosition, 9 showing BUY; browser
  status bar reads "9 BUY / 0 SELL of 545". ABDL - which was TRACK purely for missing its
  deep-read turn - now shows BUY via the backfill path.
- New INVARIANT in the liveness suite: every open position is shown as BUY/SHORT, and the
  board's BUY+SELL count never exceeds positions actually held (8 vs 8 at check time). That
  is the check that would have caught the original report.

## On "why still the old engine" and the 9 BUYs

- The nine BUYs above are the OLD engine's LIVE POSITIONS surfaced truthfully. Nothing new
  was invented: no threshold, weight or volume floor was touched (per the standing freeze).
- The NEW engine still cannot emit a BUY, and that is a real gap, not a display bug: Phase 11
  (score -> decision -> episodes) is unbuilt, so the V3 columns can only report their gate
  verdict and evidence lean. Phase 4 caps everything at WATCH/BLOCKED by construction.
- The two engines DISAGREE in the open: e.g. ABDL is a live old-engine LONG while the new
  engine reads mom -0.175 / loc -0.75 / cnd -0.158 / SHOOTING STAR - i.e. bearish evidence
  under an open long. That is the shadow layer doing exactly its job, and it is the reason
  Phase 11 has to be built before the new engine can be allowed to decide.
- Browser vs preview: index.html and the .js/.css are already served `no-cache, no-store`,
  so this is not a cache-header problem - the page's DOM is built once on load and the 10s
  polling only re-renders INSIDE it. An already-open tab keeps the old DOM until it is
  reloaded. The preview looked updated because it was navigated programmatically. Hard
  reload (Ctrl+F5) is required after any index.html change.

## "still showing old one" - backgrounded tabs stop polling

- SECOND instance of the same reported symptom, different cause: browsers throttle timers in
  hidden tabs (often to once a minute, sometimes to nothing). The page had NO visibilitychange
  handler, so returning to the tab showed the DOM from whenever it was hidden. The screenshot
  attached by the user read "0 BUY / 0 SELL of 574" at 12:12:17 - the pre-fix payload - while
  the server was already serving 8 BUY.
- FIX: gbCatchUp() on visibilitychange AND focus, so the page refreshes the instant it is
  looked at again instead of waiting for the next tick.
- Status line now NAMES BOTH CLOCKS instead of one ambiguous "data" age:
  "market open - 8 BUY / 0 SELL of 545 - scan <1 min ago - ticks 5s ago - 53 banned - funnel
  2932->600->211". "data 1 min old" was being read as "the board is dead" while the prices
  beside it were seconds fresh.
- Verified live: 8 BUY / 0 SELL, 8 rows in position, all 8 showing BUY; tick age 1.3-3.4s.

## News engine: MANY providers, not one swap

- User asked for a different news API ("use different api ok not this one"), then clarified
  "a lot not only one". Built a PROVIDER REGISTRY rather than a swap.
- RSS: 5 -> 11 feeds. Every candidate was reachability-tested first and only live ones were
  added (et-stocks, bs-markets, bs-companies, livemint-markets, moneycontrol-latest,
  moneycontrol-economy). zeebiz returns 403 and was deliberately NOT added - a dead feed is
  noise in the health report.
- KEYED APIs wired, all five: Finnhub, Marketaux, Alpha Vantage, NewsAPI, GNews. Each is
  DISABLED until its key exists in .env and switches itself on at the next refresh, so adding
  a source later is a KEY, not a code change. Verified: 11/16 enabled now, 0 provider errors,
  and a provider with no key is never treated as active.
- Why this is the right shape: the RSS feeds return free TEXT, which is the entire reason the
  symbol resolver heuristics exist ("Ola Electric" -> OLAELEC, "global agencies" -> GLOBAL).
  Finnhub / Marketaux / Alpha Vantage return news ALREADY TAGGED with tickers; a provider tag
  is authoritative and skips the heuristics entirely. Alpha Vantage and Marketaux also ship a
  sentiment score, which replaces keyword-guessing the direction.
- Provider sentiment integrates as: direction from the score when |score| >= 0.15 AND a symbol
  is attached; confidence = 0.5 + |score| capped at 0.9, so a weak read stays visibly weak.
- CROSS-SOURCE COVERAGE: the same story arrives in different words, so exact-title dedupe
  cannot see it. coverageBoost() groups items by significant-word signature, counts DISTINCT
  providers per story and raises importance (one outlet's item vs four outlets leading is not
  the same evidence). Unit-tested with a synthetic two-source pair. Measured 0 clusters on the
  live run - honest: the mechanism works but these feeds did not overlap in that window.
- MEASURED live refresh: 11 feeds tried, 156 new items, 228 stored, 25 blast rows, 0 provider
  errors, counts UP 20 / DOWN 17 / MACRO 35 / NEUTRAL 155 / EVENT 1, company-resolved 84.
  Refresh takes ~52s because of per-headline Yahoo resolution.
- /api/gb/news now returns providers + providerErrors + feedsTried. The News page meta reads
  "11 RSS + 0/5 APIs" and its tooltip names the source list AND what each dormant API is one
  key away from (e.g. "Finnhub -> FINNHUB_API_KEY").
- The standing constraint held: the news module still contains ZERO occurrences of a trade-call
  direction string, exposes no scoring/decision function, and never requires the gate layer.
  Suite 37 -> 50 checks.
- 21 suites green; checkpage ALL 4 SCRIPTS OK. No threshold, weight or volume floor changed.

## "remove old engine, keep new engine; keep the Telegram ones in that table"

### Phase 11 built: the new engine can finally DECIDE
- NEW gb_scoring_v2/score/index.js. Gates report evidence; this is the only module in V3 allowed
  to say "this is a trade". Three states only: SIGNAL / WATCH / BLOCKED.
- TWO KINDS OF ABSENCE, and this is the whole reason SIGNAL was unreachable before:
    NOT-RUNNABLE  a sensor never fitted (flow, RSI, sector/beta in this feed). Its points leave
                  the DENOMINATOR. You do not refuse a trade because a gauge you never installed
                  reads nothing.
    MISSING       a sensor we OWN that is silent on this row. Its points STAY in the denominator
                  and score zero, so it can only make the engine more cautious.
  Available points therefore = 33 of 58, and the threshold SCALES (required = 34 * 33/58 = 19.3).
  A fixed 34/58 against 33 available points is a machine in which SIGNAL cannot occur.
- THE ENGINE DERIVES ITS OWN SIDE from its own evidence. Measured defect caught by running it:
  direction was read from the OLD engine's row, so any row the old engine had not labelled
  scored ZERO in every group - only 10 of 552 rows scored at all. That was a re-scoring of the
  old engine's opinions, not a shadow read of the market. Now: weighted signed sum of momentum
  (fast+structural), location and candle trend, with an agreement floor - mixed evidence gives
  NO side rather than a coin flip. 124 of 552 rows now score, 118 carry a side.
- NO STOP, NO SIGNAL. This feed carries NO ATR anywhere (checked reference, screening, top level),
  so the stop is STRUCTURAL: the nearest measured level on the losing side (VWAP / value area /
  POC / day extremes / prior close) between 0.15% and 3% away, with the basis NAMED on the plan.
  A row that clears the score but has no usable level drops to WATCH and says why.
- CALIBRATION, RECORDED AND PROVISIONAL. The spec's 34 of 58 required 19.3 against a measured
  MAX of 10.2 over 322 eligible rows -> zero signals, by construction. The bar is now set by a
  RULE: SIGNAL = p97 and WATCH = p85 of the eligible score distribution (p97 8.46, p85 5.49 on
  2026-09-25), which is 14.9 / 9.7 expressed against the full 58. The config keeps the spec
  value, the measurement, the rule and `provisional: true`, and states explicitly that this is
  calibration on the EVIDENCE distribution with NO outcome data used - the standing rule
  against tuning on the current day's outcomes still holds.
- GATES STILL OWN THE VETO: a BLOCKED gate beats even a top score, and the score is still
  reported so the veto is auditable. News still cannot promote anything.

### The table is now the NEW engine's board
- The Signal column IS the new engine's verdict: SIGNAL square-up BUY / SIGNAL square-down SELL /
  WATCH / BLOCKED, coloured by side, header renamed "Signal (new)". The old engine's signal
  survives only as a small "held" tag, because an open position is real money and hiding it
  would be worse than the mixing this replaces.
- THE TELEGRAM CALLS ARE MARKED. data/phone_alerts_state.json keys matching SYMBOL:entry are
  sent to the page as phoneAlerted (day-guarded, so yesterday cannot show as today) and those
  rows carry a phone badge - 21 rows badged at check time. The user's point was that the
  Telegram calls are what work; they are now visible as such instead of being remembered.
- The BUY / SHORT / WATCH filter buttons follow the column they sit above (new engine first,
  old signal still matches so nothing becomes unreachable).
- THE STATUS LINE NOW REPORTS THE ENGINE THAT OWNS THE COLUMN: "new engine 8 SIGNAL (1 buy /
  7 sell) / 321 WATCH / 223 blocked of 552". It used to headline the OLD engine's counts (12
  BUY over a table showing 1), which reads as a contradiction.
- VERIFIED LIVE in the browser: cell tally 1 SIGNAL buy / 7 SIGNAL sell / 321 WATCH / 223
  BLOCKED, matching the status line exactly; phone badges and "held" tags rendering.

### Two regressions the tests caught (both real)
1. LABELLING A HELD POSITION AS BUY POLLUTED THE MEASUREMENT DATASET. signalLedger.shouldRecord
   accepts BUY/SHORT/WATCH/LATE/EXIT; the board's tick-only rows used to arrive as TRACK and were
   skipped, but a held position is now labelled BUY, so 4 tick-only rows (no POC, no value area,
   no depth) entered the ledger as BUYs. They can never be scored, so they would sit unscored
   forever and dilute every measurement - the same argument that already keeps post-close scans
   out. Fixed with an explicit `if (row.tickOnly) return false;`; the 4 rows were pruned with a
   backup at .freebuff/signal_ledger.backup-before-prune.json. Verified live: 0 unscorable rows.
2. THE PHASE 4 FREEZE TEST KEYED ON THE WHOLE-CONFIG HASH, so changing the SCORE thresholds made
   the gates freeze look missing - a false alarm about a block the change cannot touch. It now
   keys on gateConfigHash, which is exactly why the per-block hashes exist.

### Result
- 22 suites green (new test-score-v3.js), checkpage ALL 4 SCRIPTS OK.
- Live new-engine decisions: 7-8 SIGNALs (e.g. MSTCLTD BUY stop 749.05 at prior close;
  VIYASH SELL 12.66/33 stop 244.44 at the value-area low), each with a named stop basis and a
  fixed 2R target. All three states present.
- NOTE FOR THE USER: the new engine's live lean was mostly DOWN (7 sell / 1 buy) while the old
  engine was holding ten longs. That disagreement is now visible in one table, side by side.

## 25-Sep (later): old ROC logic removed, the 10s grid, and the Order-Flow Engine

### 1. The old ROC logic is GONE from every ROC surface
- THE FALLBACK WAS THE BUG. `/api/gb/signals` merged the tick board's fresh read with
  `t.m1 != null ? t.m1 : s.roc1` — so whenever a symbol's tick history did not reach a frame, the
  column kept the ~60s SCAN's number and looked identical to a live one. That is exactly "3m late
  and 15m late". Every ROC field is now tick-only and a missing frame is served as NULL.
- Same fix in build-board.overlayLiveFrames: the slow frames are assigned even when null
  (`r.roc3 = t.m3 == null ? null : t.m3`), because `set()` silently kept the scan value. A null now
  reaches the timing block, so the scorer REFUSES on "no readable frame" instead of scoring a
  minute-old number as live. Also fixed on the watchlist read (`pick(b, s, 'roc1')`).
- Verified live: with the feed idle, 0 of 554 rows show a fast ROC grid value (previously the scan
  fallback would have put a number there).
- The market-open flag on /api/gb/signals was the SCAN's stamp, so it read "market open" at 19:30
  over a frozen board; it is now computed at request time from the same clock the tick board uses.

### 2. ROC 20/30 from a 10-SECOND series, a new value on every 9s read
- tickBoard now keeps `series10`: one price sample per 10-second wall-clock bucket, filled by a 1s
  sampler over every subscribed buffer (regular spacing even on a name that trades once a minute).
- `gridLadder` → ROC(10s) = now vs 1 bucket back, ROC(20s) = 2 buckets, ROC(30s) = 3 buckets, with
  the sample count and span reported. `sampleAnchor` never invents an anchor: a hole wider than one
  bucket + slack (12.5s) reads NULL rather than turning a 20-second frame into a five-minute one.
- A DEAD FEED DOES NOT FILL THE GRID (60s liveness rule), so after the close the columns are blank
  instead of a frozen price reading 0.00% as "flat".
- The page polls /api/gb/signals every 9s (was 10s), the V3 board cache is 9s (was 10s), and the
  status line reports the grid's own age. A 9s poll against a 10s grid guarantees a new value on
  every read.
- `attachFrames(token, arr, ltp, now, row)` now puts every frame on a row in one tested place.

### 3. Order-Flow Engine (the pasted plan, Phases 1-8) as Node modules
`gb_scoring_v2/orderflow/`: tickCapture · footprint · locationEngine · momentumEngine ·
volumeEngine · candleReader · decisionGate · replayLogger · index.
- IT RIDES THE EXISTING SOCKET. tickBoard gained `onTickHook`; a second subscription would cost a
  socket Angel caps at three and the board is already at the cap.
- NO BEST BID/ASK ON THIS FEED. The aggressor classifier uses, in order and REPORTED PER BAR:
  bid/ask when present, else the exchange's own ΔtotalBuy/ΔtotalSell counters, else the tick rule.
- DELTA COLLAPSE: the plan's inequalities written on the CUMULATIVE series mean selling
  ACCELERATING, not "sellers exhausting" as its own comment says. On the PER-BAR series the same
  three-way shape says what the label says, so that is what the gate reads; the literal cumulative
  test is reported as `cumMonotone` rather than silently chosen.
- Camarilla was wrong and is fixed: the first version called the previous day's HIGH "R4", which put
  the top reaction level BELOW R3. R4 > R3 > R2 > R1 > C > S1..S4 is now locked by a test.
- Momentum z-scores ROC(5m)/ROC(15m) over a rolling 50-bar window (`|z| >= 1.5` = huge_move) and
  uses ROC(20s) off the grid as the ONE fast confirmation. It takes the longer of (its own sealed
  bars, the tick board's minute bars) and says which.
- Gate output reports EVERY condition (8 of them) with its value, not a bare yes/no — the input the
  plan's Phase 8 step 2 needs.
- API: /api/gb/orderflow, /status, /replay (?summary=1 gives per-layer firing rates).
- The two table columns OF gate / OF Δ sit next to the V3 columns (table is now 40 columns).

### 3b. First captured session — the checklist, in order (added 2026-09-27)
The engine is armed by `node Server.js` alone: `orderflow.start()` → `capture.start()` + `replay.start()`
+ `tickBoard.onTickHook`, logged as `[orderflow] hooked to the tick board`. There is no enable flag and no
market-hours gate on it — it has to be running BEFORE the first tick, so it is armed at boot and idles
when nothing trades. On Sunday 2026-09-27 `/status` reads `hooked: true · received 0 · stored 0 ·
tokens 0 · lastTickAt null`, which is the correct idle reading, not a fault.

After ~09:20 IST on the first trading day with the server up:
1. `curl -s http://127.0.0.1:4000/api/gb/orderflow/status` — `received` and `stored` climbing and
   `lastTickAt` seconds old (`tickAgeMs` < ~5000). `tokens > 0` proves the board subscribed the live
   socket; `tokens: 0` while ticks are flowing means the CAPTURE is not being fed, so check the board's
   pool/subscription before blaming the engine.
2. `ls -la data/orderflow/` — `ticks-<day>.jsonl` exists and grows (`flushes` > 0, `flushErrors` 0).
3. **The verdict that gates Strategy 1:** `node .freebuff/verify-bqsq.js` (no args — it reads every
   `ticks-*.jsonl`; `--selftest` proves the decider itself, 4/4). It returns TRADED-CUMULATIVE (a real
   footprint → S1 is fundable), RESTING-BOOK (a book imbalance → S1 stays NOT BUILT and must not be
   relabelled), or UNTESTED (too little tape: it wants ≥100 print-ticks on ≥1 symbol with 20+ ticks — a
   half session is enough, a stray tick is not).
4. Only after step 3 clears: `orderflow/history.js` + `footprint.js` rebuild that session and are
   compared against the live rows, and the captured-session count starts accumulating toward a dev/OOS
   split. Until then S1's status is NOT BUILT / NOT TESTED — not "failed".

### 4. Also: the fast frame can now REFUSE a trade
`score.guards.fastOpposePct` (0.15): buying while the 20s grid frame falls is refused, and the
mirror. The slow frames are a minute-scale statement; this is the only guard that speaks for the
last few seconds of tape.

### 5. Verification
- 25 suites green, including two new ones: test-orderflow.js (58 checks, every layer + the gate in
  all five of the plan's shapes) and test-roc-grid.js (51 checks: the grid math, the anchor rules,
  the 9s cadence, the refusal, and the engine end-to-end over a scripted tape).
- Tests now write their tape/replay to GB_ORDERFLOW_DIR (a temp dir), so the session's order-flow
  log stays a record of real bars only.
- Two stale/incorrect assertions in older suites were corrected rather than worked around: an
  anchor value left over from an earlier fixture (expect 115, not 95) and the scan-freshness check,
  which failed every evening on a correct system because the scan is not supposed to run after the
  close. The live frame-movement checks now assert the FROZEN property when there is no live tape
  (no stale frame may be left in a ROC column) instead of failing.
- Page verified live: 40 headers / 40 cells per row, OF gate + OF Δ rendering, status line showing
  "ROC grid: no samples (feed idle or closed)" and the OF counts.
- NOT YET PROVEN, because the market closed before the change: that the grid produces a new ROC
  value every 9s on a live tape, and that the order-flow gate seals bars and issues verdicts from
  real ticks. Both are exercised synthetically; Monday's session is the live test.

## 25-Sep (later) — the Raschke framework, and the backtest that judges it

- `gb_scoring_v2/raschke/indicators.js` + `setups.js`: 15m context → 5m structure (ADX/20 EMA) → 1m
  execution, with three setups: Impulse→Pullback→Re-entry (Holy Grail shape), the Anti, and the
  congestion breakout. Risk is placed before the entry (the swing that invalidates the idea), and a
  setup with no structural stop does not exist. `.freebuff/test-raschke.js`: 30 checks, green.
- `.freebuff/test-backtest-honesty.js` (new, 18 checks): asserts the backtest's assumptions rather
  than its results — next-bar entry, stop-first on ambiguity, cost charged and expressed in R, the
  CI resampling sessions, both engines risked identically, the old engine frozen FROM DISK with its
  sha256 recorded and its edits proven, and the kill criterion read from the hashed config.
- `scripts/fetchOhlcv1m.js` → `data/ohlcv_1m/` : 995 symbols + NIFTY, 7589 one-minute bars, 21
  sessions (2026-08-27 → 2026-09-25). The plan asked for 8-10; the vendor's per-request cap gave 21.
- `gb_scoring_v2/raschke/backtest.js`: the setups replayed bar by bar with honest fills and costs.
- `.freebuff/freeze-old-engine.js` + `.freebuff/frozen/`: the OLD engine replayed from its real code.
  MEASURED correction to the plan: `git show HEAD:common/market/liveCallEngine.js` is a 1067-line
  ancestor with no rocSignal/confluence; the engine in use is the 2709-line working-tree file with
  1740 uncommitted lines against HEAD. Freezing HEAD would have compared against a retired engine.
- `gb_scoring_v2/raschke/headToHead.js`: both engines on identical bars with an identical structural
  risk rule, plus the mechanical K1-K4 verdict.
- Suites: 27/27 green (see .freebuff/suite-run-2.txt), including the 3 new ones.

### Part 1 results (full universe, 21 sessions)

Setups alone: ANTI 45,660 trades gross -0.004R / cost 0.26R / net -0.264R, CI [-0.300,-0.213];
PULLBACK 26,986 gross -0.028R / net -0.280R; CONGESTION 2,019 gross -0.019R / net -0.348R.
Signed market-adjusted +5m: -0.026% / -0.022% / -0.070%. 0-1 positive sessions out of 21.
=> the raw edge at 1-minute frequency is ~zero; cost is the entire result.

Head-to-head (6.66M bars, identical risk rule): NEW mean R -0.325, stop-before-target 59.4%;
OLD mean R -0.279, stop-before-target 49.7%. Overlap 16,495 same-side episodes: -0.0325% both.
K1 PASS, K2 FAIL, K3 NOT EVALUABLE, K4 FAIL (1/21), minSessions PASS => VERDICT FAIL.
Per the pre-registered rule: rehost STOPPED, old engine NOT deleted.
Report: gb_scoring_v2/BACKTEST_REPORT_2026-09-25.md
Retraction: the 25-symbol pilot's "stop >1% is positive" did not survive the full sample.

## Rollback policy — the Terminal is being REMOVED (user instruction, 2026-10-01)

- The instruction, finalised: **remove the Terminal** (frontend + its `/api/gb/*` backend), **remove** all
  external strategies, **remove** Telegram and its buy/sell call sending, **remove** the
  terminal-connected frontend — but **KEEP** how we fetch values and calculate.
- Exact inventory + line numbers: `.freebuff/backup/terminal-2026-10-01/REMOVAL-INVENTORY.md`.
- **Nothing has been deleted yet.** A complete restore archive sits beside it (see below).
- **A 109-entry share of the code is UNTRACKED and can never be recovered from git** —
  `liquiditySweep.js`, `fvg.js`, `stopLevels.js`, `readings.js`, `finalStrategies.js`, `positionAdvisor.js`,
  `signalLedger.js`, `universeFunnel.js`, `phoneAlert.js`, `angelone/gtt.js`, the whole `common/sieve/`,
  plus `docs/`, `pine/`, `test/`. `git clean`, `git checkout` or any rollback that resets the tree will
  erase them permanently. Always `tar xzf untracked-code.tar.gz` before trusting git to restore anything.
- Verified 2026-10-01 18:33 — **nothing has been deleted.** `public/index.html` (9,843 lines, the newest
  and richest revision) still renders the Board; `node Server.js` is live on :4000 and `/health`,
  `/api/gb/live/calls`, `/api/gb/scan` and `/api/gb/signals` (1 MB board) all answer 200, 0 console errors.
- **Safety snapshot, taken before any rollback is attempted:** `.freebuff/backup/terminal-2026-10-01/`
  holds `index.html` (754 KB), `working-tree.patch` (5.1 MB — all 47 modified files; the 500 MB
  `data/hdfc_mutual_funds.db` binary is excluded), and `HEAD.txt` (`319238b0`).
  Restore with `git apply .freebuff/backup/terminal-2026-10-01/working-tree.patch`.
- Revision map for `public/index.html` — which snapshot carries which Terminal sections
  (columns: lines / section tab bar / Watchlist / Live Movers / Calls panel):

  | revision | lines | tabs | Watchlist | Live Movers | Calls panel |
  | --- | --- | --- | --- | --- | --- |
  | working tree (now) | 9843 | gone | gone | yes | yes |
  | `319238b0` HEAD | 5971 | yes | gone | yes | yes |
  | `deb55fcb` "roll back to the 10:29 version" | 5941 | yes | yes | yes | yes |
  | `585fbdae` "ALL / INTRADAY / MOVERS / WATCHLIST / CLOSED" | 5781 | yes | yes | yes | yes |

  The Watchlist section and the section tab bar were dropped by `3e521c13`, `18af6355` and `cbde1149`;
  the working tree is the only revision WITHOUT them, and it is the one being served right now.

---

## THE BOARD PAGE + THE THREE ENGINES (2026-10-02)

### What was asked

> "i want that page in our grow better a new page and it was heart AND I SAID IMPLEMT IT AND DO BACKTEST FOT that 3 stratgeys"

The old GB Terminal **Board** is rebuilt as a new page inside the Grow Better app, and the three
strategy engines are implemented and replayed over the recorded corpus.

### The page

| thing | where |
  |---|---|
  | the page | `public/board.html` (new) |
  | its sidebar entry | `public/index.html`, FIRST `.sidebar-nav` item, an `<a href="/board.html">` |
  | what it reads | `GET /api/terminal/board`, `GET /api/terminal/strategies` |
  | how it rebuilds | `POST /api/terminal/board/scan` → `GET /api/terminal/board/status` |
  | the snapshot builder | `scripts/buildBoard.js` → `data/terminal/board.json` |

It is an ANCHOR, not a `data-nav` button: the app's nav flips a `.view` inside `index.html`, and the
Board is a separate page, so a nav button would blank the screen. It reproduces the reference layout —
POOL / MOVERS / SCANNED-TRACKED / BLOCKED / NOT-BLOCKED counters, the ALL-OK-BLOCKED pills, the
horizon pills, the wide per-symbol table (Price, Δ%, Vol 1m, Vol Ratio, VWAP, VWAP Dist, POC, POC Dist,
Range Pos, ROC, Signal, Engine·Setup, Gate), the "only rules whose tuned NET profit factor clears 1.5 may
speak" panel and the Live Calls + Rules table with ALL/BUY/SHORT/WATCH/LATE.

### What it is honest about

* **Feed is RECORDED, not live.** Angel streaming is not attached to this page yet, and the chip says so.
* **Sub-minute ROC is DISABLED** (10s/15s/20s/30s). It cannot be computed from 1-minute candles, and
  emitting one would be a fabrication. 1min/3min/5min are real.
* **Big Buyers is null.** The broker packet carries resting best-five depth, not executed aggressor side.
* **The corpus is not one day.** Most files end 2026-09-30, some end earlier; the board is built for the
  latest day present and counts the rest as STALE instead of folding them into the session.
* **A refusal is only a WATCH when it is recent** (within 15 bars of the close). Otherwise QUIET. Without
  that rule the first build showed a WATCH on all 221 names and no QUIET at all.

### The three engines

| engine | setups | file | notes |
  |---|---|---|---|
  | LIQUIDITY | LS01 | `strategies/liquiditySweep.js` | v2, pre-existing |
  | FVG | FG01 5m, FG02 15m | `strategies/fvg.js` | new — on-the-clock aggregated frames, gap must be FRESH |
  | ORDERFLOW | OF01 absorption, OF02 breakout | `strategies/orderFlow.js` | new — **OHLCV proxy**, stamped on every signal |

Shared: `strategy-core/indicators.js` (now also `highest`, `lowest`, `avgVolume`, `closeLocation`),
`strategy-core/market.js` (new — ONE market measurement + target pool for all engines, so the planner's
extension gate means the same thing everywhere), `strategy-core/tradePlanner.js` (one owner of entry,
stop, T1, T2, RR).

### The backtest

```bash
node backtest/runAll.js --symbols=300 --costs=0,0.02,0.05,0.10   # npm run backtest
node scripts/buildBoard.js                                       # npm run board
```

`backtest/runAll.js` applies the SAME four rules to all three engines: no look-ahead (index-only reads),
fill at the NEXT bar's open, the plan RE-DERIVED against the actual fill (a fill that inverts its own
setup is REJECTED as `FILL_INVERTED`; a STOP is always exactly −1.00R), and one pessimistic tie policy
(stop wins any bar that touched both). The engine's own planner config is carried through to the fill, so
Order Flow's widened extension gate is not silently re-tightened at entry.

**Read the trade count before any rate in that output.** Six trades is not a sample.

### What the replay measured (2026-10-02, 300 symbols, 2,398,179 one-minute bars)

Net PF is at the 0.05% round-trip cost. "Speaks" = NET PF ≥ 1.5.

| engine | trades | win % | gross PF | net PF @0.05% | NET R | expectancy | max DD | speaks |
  |---|---|---|---|---|---|---|---|---|
  | LIQUIDITY LS01 | 98 | 33.7 | 1.121 | **0.921** | −5.8 | −0.059R | 25.5R | no |
  | FVG FG01 | 15 | 46.7 | 2.940 | **2.514** | +13.4 | +0.896R | 4.5R | yes — 15 trades is THIN |
  | ORDERFLOW OF01+OF02 | 104 | 31.7 | 1.483 | **1.163** | +13.9 | +0.134R | 14.9R | no |

Within ORDER FLOW, the two setups are not the same strategy: OF01 (absorption) 52 trades net PF 1.796
exp +0.49R; OF02 (breakout) 52 trades net PF 1.226 exp +0.17R.

Within LIQUIDITY the direction is not symmetric: **LONG 48 trades −16.2R (exp −0.34R), SHORT 50 trades
+24.0R (exp +0.48R)**. One side of this engine is carrying the whole of it.

All three die at 0.10% cost. Nothing here survives a doubled cost assumption, which matters more than
any of the win rates.

### The fault that dominates the liquidity numbers

LIQUIDITY refused **1,761,644** setups on `EXTENSION` against 440 that got as far as a trade. The
extension gate is doing essentially all of the work, and the LS01 rules as tuned are a near-permanent
refusal. That is a design fault, not caution: the gate is at 1.20%/1.80% on 3m/5m moves, and on 1-minute
bars the setup that reaches a trigger has usually already moved that far. ORDER FLOW hit the same wall
and was fixed the honest way — by widening its OWN planner config and stamping why — which turned 0
trades into 104.

### Verified serving

`board.html` 200 · `/api/terminal/board` 200 · `/api/terminal/strategies` 200 · `/api/terminal/board/status`
200 · the sidebar Board anchor navigates · 121/121 tests pass. Preview ran on :4310 via
`.freebuff/terminal-teardown/serve-preview.js` (no broker login, the live :4000 session untouched).

---

## THE PLAN AUDIT (2026-10-02, after)

> "AND MAKE in that termial plan each and every deatil and if require keep code also in that plan
> then we get any calulations u doing wrong and i want in plan all details code logic and backtest
> and how did backtest"

A plan is a claim about arithmetic, so the Terminal must be able to CHECK one rather than trust it.

### The core idea: the audit cross-checks itself

`strategy-core/audit.js` recomputes the stop, the targets and the R:R from the raw numbers
STEP BY STEP — buffer, raw distance, floor, cap, risk, riskPct, every candidate target with the reason
it was kept or dropped — and then compares its own result FIELD BY FIELD against what
`tradePlanner` actually returned.

    recomputed 213.33615  vs  planner 213.33615  → agrees

A disagreement is returned as `MISMATCH`, and the sheet shows it in red at the top. So a wrong
calculation fails LOUDLY instead of becoming a quieter second opinion. On the probe plan
(`FVG|RITES|FG02|2026-09-30 15:25`) all five fields agree: stop, risk, T1, T2, R:R to T1.

Running the audit over ALL 120 calls: **255 field comparisons AGREE, 0 MISMATCH**, and 69 calls
where the planner itself refuses to re-derive (no opposing structure to target) — consistent with the
69 calls that carry a failing gate. 51 accepted × 5 fields = 255.

**THE AUDIT FOUND A BUG IN THE AUDIT.** The first bulk run reported 8 MISMATCHES, all on LS01 `T2`.
Both sides were `null` — a plan with no second structure has no T2 on either side — and the comparison
was written `(a === b)` for the null case, which is TRUE when both are null, so it flagged agreement as
disagreement. Fixed to `!(a == null && b == null)`: both-null means agree, one-null-versus-a-number is a
real disagreement. The eight were false positives; the planner was right. This is the whole argument for
cross-checking rather than pretty-printing — the check has to be as correct as the thing it checks, and
the only way to find out is to run it over every call and read the disagreements.

### The code shown is the code that ran

The Code tab prints `fn.toString()` of the LIVE function objects — not a copy kept in a document.
A copy drifts; a printed function cannot. This is why the fill rules were extracted from
`backtest/runAll.js` into `backtest/follow.js`: the harness now EXECUTES the same function the audit
DISPLAYS.

### Where it lives

| thing | where |
  |---|---|
  | the audit | `strategy-core/audit.js` (new) |
  | the fill rules, now a module | `backtest/follow.js` (new) |
  | one plan, fully worked | `GET /api/terminal/plan/:setupId` |
  | the whole method | `GET /api/terminal/method` |
  | the sheet | `public/terminal.html` — 5 tabs: Working / Gates / Inputs / Code / Backtest & method |

### The snapshot stays lean

The first attempt baked an audit into every call and board.json hit **865KB** on a page that polls.
The working is now computed per request (it is pure arithmetic), and the snapshot carries only the RAW
MATERIAL the audit needs (`market`, `setupData`, `targetCandidates`, `invalidationForFill`, `config`).
**398KB**, and `method.code` is null in the snapshot because the code is served by its own endpoint.

### Two real defects this found

1. **setupId collision.** Engines key their ids on `bar.symbol`, and corpus candles carry no symbol per
   bar — the first build produced `SWEEP--2026-09-30-2302.30`, symbol missing, only a level price
   separating two different stocks. The Terminal resolves a plan BY that id, so a collision opens the
   WRONG plan. Ids are now built in `scripts/buildBoard.js` as `engine|symbol|setup|signalTime` —
   120 calls, 120 unique ids (verified).
2. **The overlay markup was inside the `<script>` block.** Caught by extracting the script and running
   `node --check` on it. Markup inside a script block is not markup.

### After: the sidebar, the plan detail, and the live record (same day)

> "i see when i open board the side bar is not visble its going off and also i want in board that
> plan and histoty also history it contain three engine names and how it performing on live data"

**1. The Board lost the sidebar.** It was a standalone page with its own `.wrap`, so opening it
stranded the reader — no way back to anything. It now uses the app's own shell
(`.app-shell` → `aside.sidebar` → `.main-col` → `.topbar`) with the SAME rail the rest of Grow
Better uses, Board marked active.

The in-app views are `/#portfolio`, `/#orders`, … and **`public/index.html` now opens the view the
hash names** (`gbOpenHashedView`, by CLICKING the real nav button so the app's own handler runs).
Without that every sidebar link on the Board landed on the dashboard and silently ignored the
request, which reads exactly like a broken sidebar. Verified: `/#orders` → `view-orders` active,
Orders nav active. Writing the hash on every in-app nav click also makes the back button work, which
it never did while nav was a pure class toggle.

**2. The plan detail is now on the Board too.** `public/js/auditSheet.js` is a SELF-MOUNTING module:
it injects its own styles and its own overlay, and binds clicks by delegation on `document`. Neither
page needs any markup for it and script order cannot matter. That is the fix for the earlier bug
where the sheet's markup ended up INSIDE a `<script>` block — a single self-mounting file removes the
whole failure mode. Board: 120 DETAIL buttons, all five tabs render.

NOTE: `terminal.html` still carries its own inline copy of the sheet from the previous step. It is
verified working, so it was left alone rather than re-plumbed mid-session; the two can drift and this
is the one real duplication in the tree.

**3. HISTORY — how each engine is doing, from the recorded sessions.**

One card per engine, read side by side, each keeping three different questions apart: the recent
window, the last session alone, and the measured backtest. Measured with the SAME
`backtest/follow.js` the backtest uses, at the same 0.05% round trip. A signal whose hold window runs
past the end of the data is DROPPED, never marked flat — running out of candles is not an outcome.

| engine | window (last 5 sessions) | last session | backtest (300 symbols) |
  |---|---|---|---|
  | LIQUIDITY LS01 | 54 trades · win 24.1% · **net R −9.5** | 2 trades | net PF 0.921 · silent |
  | FVG FG02 | 8 trades · win 37.5% · **net R +0.9** | 0 trades | net PF 2.514 · SPEAKS (thin) |
  | ORDERFLOW OF01+OF02 | 51 trades · win 19.6% · **net R −13.1** | 3 trades | net PF 1.163 · silent |

**READ THIS BEFORE THE BACKTEST NUMBERS.** On the most recent five recorded sessions all three
engines are around break-even or losing, and the one that "speaks" has eight trades. The 21-session
300-symbol backtest showed ORDER FLOW +13.9R and FVG +13.4R; the recent window does not. That gap is
the honest headline, not a footnote, and it is why the panel is built at all.

`--perfSessions=N` controls the window (default 5). 854 symbols × 5 sessions ≈ 290s, which is why the
Rescan button spawns the build detached instead of blocking a request.

### One thing worth knowing when reading the Gates tab

`3-minute move same direction  1.2350  ≤ 1.2%  pass` is NOT a contradiction. For a SHORT, a POSITIVE
3-minute move is not in the trade's direction, so the gate does not apply. The threshold is printed
alongside the measured value precisely so that reading is checkable instead of mysterious.

## GB01 / GB02 / GB03a on the live board (added 2026-10-18)

- **Where they appear:** the INTRADAY table on `/final` ("TIER 2"). One row per system, named
  `GB01 — 5m FVG Retest`, `GB02 — 15m FVG Retest`, `GB03a — OF03 Exhaustion Reversal`.
- **Who writes the rows:** `strategies/orderflow/liveMinuteEngine.js`. GB03a comes from
  `strategies/orderFlow.js`; GB01/GB02 come from `strategies/fvg/index.js` through
  `strategies/fvg/liveAdapter.js` (closed 1-minute bars only, each fed once, stale answers dropped).
- **Row identity:** the call carries `strategyId` (`FG01` / `FG02` / `ORDERFLOW`), and
  `common/market/callBookHistory.strategyOf` believes it. Without that stamp both FVG systems would
  merge into one row.
- **Expect silence.** Measured base rates (per symbol-day): GB01 1/1,022 canonical (1/660 on the
  live-extension corpus), GB03a 1/2,820, GB02 effectively never (4 trades in 705 sessions). An empty
  TIER 2 is the base rate, not a dead feed — check `/api/final/board` → `liveHeartbeat`, `scanFunnel`, `markToMarket` to tell them apart.
- **Verify the wiring without waiting for a signal:** the dry-run is in the frozen archive now, and
  archive copies are not runnable in place (their relative requires resolve one directory too deep).
  Restore it first, then run it from the repo root:
  `mkdir -p scratch && cp docs/measurements/scratch/gb_live_dryrun.js scratch/` then
  `node scratch/gb_live_dryrun.js --symbols=40` — it replays eight real sessions through
  `scanMinuteTape()` and prints the calls the live book creates.
- **Timestamps matter.** The engines group sessions by the first ten characters of a bar's time, so
  bars must be fed as `YYYY-MM-DD HH:MM` (`istBarTime`). `HH:MM:SS` makes every bar its own session,
  which silently breaks VWAP, the day range, the cooldown and the daily cap.

### Measuring on an AUTHORIZED window (added 2026-10-18)

- `--to=YYYY-MM-DD` is the missing upper bound. `--from`/`--days` were LOWER bounds only, so
  "and no later than" was not expressible — a study wanting a closed window had to measure the whole
  corpus and throw trades away afterwards.
- `--manifest=PATH` makes the window authorized: the fingerprint is verified, stage/period/sealed
  are enforced, only the manifest's sessions can become trades, and a sealed session present in the
  corpus is refused BY NAME. With no manifest the run prints `manifest: NONE`, so a log can be read
  without the shell history.
- A windowed run never writes `data/terminal/backtest_results.json`; it lands in `data/backtests/`
  unless `--out` names a destination. The shipped artifact is the record, not a subset of it.
- Worked example — 100 symbols on the 172 authorized learning sessions, sealed days refused:
  `node --max-old-space-size=6144 backtest/runAll.js --symbols=100 --manifest=docs/measurements/research/framework/manifests/learning_1m.json --from=2025-09-16 --to=2026-05-29 --costs=0,0.05 --out=data/backtests/gb_learning_window.json`
- Pinned by `test/windowGate.test.js`: absent manifest exits 2, tampered manifest exits 2, sealed
  days are named, and the canonical artifact is left byte-identical.
- A subset run (`--symbols=N`, `--engine=KEY`, `--module=`) pointed at the default output now WARNS
  before replacing `data/terminal/backtest_results.json`, naming the engine rows it will leave
  `n/a` and telling you to pass `--out=data/backtests/...`. On 2026-10-18 a `--symbols=100 --engine=FVG` run
  left that file holding `engines:['FVG']`; the board then read ORDERFLOW/CODEX/SWING as
  `netPF n/a on 0 trades` and `test/strategyLedger.test.js` failed (`CODEX netPF must be the
  measured one: null !== 0`). Re-measure the whole record with `node backtest/runAll.js --symbols=100`
  and rebuild with `node scripts/buildBoard.js`.

### GB01 on LIVE DATA (added 2026-10-18)

- **The feed is the capture.** `GB_TICK_CAPTURE` arms it (armed BY DEFAULT: only `=0` disables), its
  rows go to `liveMinuteEngine.onTick`, and that is what fills `symBars` for the minute scan. No
  capture, no live bars.
- **Universe:** the capture reads `board.universe.okSymbols` (published by `scripts/buildBoard.js`,
  capped by `GB_OK_SYMBOLS_CAP`, default 900), plus `backtest/f1/universe.json`, capped by
  `GB_TICK_CAPTURE_LIMIT` (default 500; `0` = no cap). It used to read `board.rows` — the 3 rows the
  board DISPLAYS — so it armed 136 names against a board that approves ~1,000 tradeable ones.
  Startup line states everything: `universe: source … · armed 500 of 907 available (…)`.
- **What Monday will show:** `/api/final/board` → `scanFunnel.fvg` (per-scan delta + `sinceBoot`).
  `sinceBoot.barsFed > 0` means the measured engine is being fed and the empty row is the base rate;
  `barsFed === 0` after the first scan means the wiring or the tape, not the strategy.
  `sinceBoot.refused` names the gate doing the silencing (first gate that refused — the planner stops
  at the first one).
- **Expected rate:** GB01 ~1 per 1,022 symbol-days → ~0.49 calls/day at 500 names (~1 every two
  sessions). GB02 has no authorized-window sample at all; treat any row as an anecdote.
- **Fast checks:** `node scratch/gb_live_dryrun.js` (8 real sessions through the live scan, prints the
  telemetry — restore it from `docs/measurements/scratch/` first, as above),
  `node --test test/fvgLiveWiring.test.js test/captureUniverse.test.js`.

### GB03a short-side gate + side-aware Telegram alerts, 3s apart (2026-10-18)

* `GB03_SIDES=short` (default) — the live scan arms GB03a's measured side only; the other is
  counted in `scanFunnel.gb03.sideRefused`, and `both`/`long` restore the old behaviour.
  Numbers: shorts +19.27R/13 on the 705-session corpus, longs −3.29R/12; in the authorized
  172-session window shorts are breakeven (−0.014R/4) and longs −0.750R/5.
* New-call Telegram messages are built from the call's own side and GB code
  (`newCallTelegramText`, pinned in `test/telegramCalls.test.js`).
* `TELEGRAM_GAP_MS` (default 3000) paces EVERY message through
  `common/notifications/sendPacer.js`; `0` disables it.
* Call-rate arithmetic: 500 names ≈ 0.67 calls/day; ~3/day needs the full ~2,000-name
  universe (`GB_TICK_CAPTURE_LIMIT=0`), at ~1.3GB of tape per session.
* BLOCKER IN THE SHARED CHECKOUT: `strategy-core/engines.js` is 0 bytes (was ~9KB), so the
  server logs `REGISTRY is not iterable` and cannot boot. The `.refine`/`.bak` neighbours are
  stale (11:00 pin, pre-rename keys) and are not a faithful restore.

### Last-10-session backtest, all available stocks (2026-10-18)

* `docs/GB-BACKTEST-LAST10D-2026-10-18.md` — the report; artifacts
  `docs/measurements/scratch/gb_last10d_360.json`, `docs/measurements/scratch/gb_breadth_1030.json`.
* 360 broker-fetched names × the last 10 sessions (10-05..10-16): **4 GB calls** (2 GB01: +7.12R T1
  GALLANTT, −1R GOODLUCK; 2 GB03a: +2.51R SHORT ACMESOLAR, −1R LONG BODALCHEM) → 1 per 900
  symbol-days. ORB01 391 trades −103.9R; SW01 2,247 trades −609.5R.
* 1,017 names × the 6 recorded sessions it holds (3 inside the seal): GB01 3 trades +4.8R,
  GB03a 5 trades +2.7R → 1 per 763 symbol-days, consistent.
* `docs/measurements/scratch/gb_live_backtest.js` gained `--dirs=` (union of corpora), `--engines=`,
  and unwrapping of `{value:[...]}` candle objects.
* Open problems: CODEX `enabled: true` with no `codexRule` bound (arms nothing, mislabelled);
  ORB01/SW01 net-negative at the quoted cost; coverage — the live days exist for only 360 of the
  ~2,000 tracked names.
