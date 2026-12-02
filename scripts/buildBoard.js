/**
 * scripts/buildBoard.js — build the Board snapshot the page reads.
 *
 * The old Board was fed by a five-second poll of /api/gb/movers, a live tick
 * board that no longer exists. This rebuilds the same page from what is actually
 * on disk today, and it is explicit about which number came from where:
 *
 *   COUNTERS   data/universe_filtered.json  (the evening scan's own counts)
 *              data/angel_volume_block.json (the 1-minute-volume block ledger)
 *              — tracked, blocked and OK are READ, never re-derived, so the
 *                button and the list under it cannot disagree.
 *
 *   SESSION    the corpus is NOT one day: most files end 2026-09-30, some end
 *              earlier. The board is built for the LATEST day the corpus
 *              actually contains, and a file that ends before it is counted as
 *              STALE rather than folded into the session. A name with no
 *              candles for the day is not a quiet name, it is a missing one.
 *
 *   CALLS      a replay of the THREE engines over that session, using the same
 *              createEngine() the backtest uses. One call per engine per symbol:
 *              an engine that keeps refusing on every bar is still ONE verdict,
 *              so a refusal is recorded once and an acceptance ends that
 *              engine's read for the symbol. An engine that refuses prints as
 *              WATCH with its gate; a name nothing fired on prints QUIET. No
 *              direction is ever invented for a symbol no engine spoke about.
 *
 *   RULES      data/terminal/backtest_results.json — each engine's measured NET
 *              profit factor. The rule the page states ("only a rule whose tuned
 *              NET PF clears 1.5 may speak") is applied here, on the server, so
 *              the page cannot show a call from a rule that has not earned one.
 *
 *              WIDENED: a verdict may also name a direction when the POSITIVE /
 *              NEGATIVE LEDGER (strategy-core/strategyLedger.js) measures its
 *              deciding strategy NET POSITIVE (net PF > 1 after the stated cost).
 *              The deciding strategy is the verdict's SETUP when the ledger
 *              classifies it, else its ENGINE. The strict 1.5 gate is unchanged
 *              and still speaks; every row now carries the ledger id and PF that
 *              allowed it, so a direction is never printed without its reason.
 *
 *   SUB-MINUTE the 10s/15s/20s/30s ROC columns cannot be computed from
 *              1-minute candles and are emitted as unavailable WITH a reason.
 *              The recorded corpus has no tick tape; claiming a 10-second return
 *              from a one-minute bar would be a fabrication.
 *
 *   node scripts/buildBoard.js [--limit=N] [--sessions=2] [--out=data/terminal/board.json]
 */
'use strict';

const fs = require('fs');
const path = require('path');

const ind = require('../strategy-core/indicators');
const { T } = ind;
const audit = require('../strategy-core/audit');
const fill = require('../backtest/follow');
// THE ENGINE REGISTRY and THE TRADE ACCOUNTING are imported, not restated. This
// file used to carry its own ENGINE list, its own hold caps and its own
// perfMetrics() — and its copy of the profit factor was already wrong (it
// reported GROSS as NET). One list, one accounting, in strategy-core/engines.js
// and backtest/metrics.js.
const { ENGINES, MAX_HOLD, catalogue, frameLabel, measuredRules, MIN_TRADES_FOR_SAMPLE, COST_LADDER_PCT, costLadderOf } = require('../strategy-core/engines');
const { metrics } = require('../backtest/metrics');

const ROOT = path.resolve(__dirname, '..');
const CORPUS = path.join(ROOT, 'data', 'ohlcv_1m');

const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };
const LIMIT = Number(arg('limit', 0)) || 0;
const SESSIONS = Number(arg('sessions', 2)) || 2;
// The HISTORY panel answers "how is each engine doing", which the last session
// alone cannot: a session is a handful of trades. So the same engine pass runs
// over this many recent sessions and every accepted signal is followed forward.
const PERF_SESSIONS = Number(arg('perfSessions', 5)) || 5;
// The most rows the page's single table will carry. See the sort in `main()`.
const ROW_CAP = 900;
const PERF_COST_PCT = 0.05;
// The hold caps come from the ONE registry (strategy-core/engines.js), so this
// panel and the harness cannot follow the same signal for different lengths.
// Rule 5 ends every hold at its own session close either way.
const ENTRY_WINDOW_LABEL = fill.ENTRY_WINDOW_LABEL;
const { inEntryWindow, inBlockedWindow, BLOCKED_WINDOWS, BLOCKED_WINDOWS_LABEL } = fill;
const OUT = arg('out', path.join('data', 'terminal', 'board.json'));

const readJson = (p, dflt) => { try { return JSON.parse(fs.readFileSync(p, 'utf8')); } catch (_) { return dflt; } };
const dayOfBar = (b) => String(b[T.TIME]).slice(0, 10);

/**
 * What actually happened to each engine's accepted signals, under the SAME fill
 * rules the backtest uses (backtest/follow.js) and measured by the SAME
 * accounting (backtest/metrics.js). Cost is charged in R at the 0.05% round trip,
 * so a tight stop pays proportionally more — the same convention as the harness,
 * which is what makes the two panels comparable at all.
 *
 * A signal on the very last bar of the corpus has no next bar to fill at, so
 * `follow()` returns null and it is dropped with NO_FILL. Everything else now
 * RESOLVES: rule 5 marks a hold that outlives its session flat (SESSION_END)
 * instead of riding the overnight gap, so "not enough candles left" is no longer
 * a hole in the record.
 */
function perfMetrics(trades) {
  const m = metrics(trades, PERF_COST_PCT);
  if (!m.trades) m.note = 'no resolved trades in this window';
  return m;
}

/**
 * THE SAME TRADES AT A LADDER OF FRICTIONS — the live record's own break-even cost.
 *
 * `window` answers "how did the last N sessions do at 0.05%\". It cannot answer "would those same
 * trades still have paid at a dearer broker", which is the question that separates an edge from a
 * measurement artefact. The trades already carry entry and stop, and `backtest/metrics.js` charges
 * cost in R off that geometry, so re-pricing them is exact and costs no extra engine pass.
 */
function perfLadder(trades) {
  if (!Array.isArray(trades) || !trades.length) return null;
  const rows = COST_LADDER_PCT.map((c) => {
    const m = metrics(trades, c);
    return {
      costPct: c, trades: m.trades || 0,
      netPF: m.netPF == null ? null : m.netPF,
      netR: m.netR == null ? null : m.netR,
      expectancyR: m.expectancyR == null ? null : m.expectancyR,
    };
  });
  return costLadderOf({ costLadder: rows });
}

/**
 * WHICH LOGIC NEEDS WHICH TIMEFRAME, AND WHICH TIMEFRAME IT WAS BETTER ON.
 *
 * Two different questions, kept apart:
 *   REQUIRED  — which candles the setup's own logic reads (strategy-core/engines.js)
 *   MEASURED  — the same logic replayed on 1m / 5m / 15m candles
 *               (backtest/runAll.js --frames)
 * A frame is only called "best" when it has enough trades to mean anything, and
 * when none does the field says so instead of pointing at the least-bad number.
 */
function timeframeBlock(backtest) {
  const frameKeys = backtest && backtest.byFrame ? Object.keys(backtest.byFrame[Object.keys(backtest.byFrame)[0]] || {}) : [];
  return {
    note: 'An engine is not "a timeframe" — a SETUP is. Fair Value Gaps only exist on an'
      + ' aggregated frame, so FG01 reads 5-minute candles and FG02 reads 15-minute ones; the sweep'
      + ' and the order-flow proxy decide on single 1-minute bars. The measured column is the same'
      + ' logic replayed on candles of that size, at the 0.05% cost the rest of the page uses.',
    requiredFrames: catalogue(),
    measuredFrames: frameKeys,
    engines: ENGINES.map((e) => {
      const bt = backtest && backtest.engines ? backtest.engines[e.key] : null;
      const per = (backtest && backtest.byFrame ? backtest.byFrame[e.key] : null) || {};
      const rows = Object.keys(per).sort((a, b) => Number(a) - Number(b)).map((f) => Object.assign(
        { frameMinutes: Number(f), frameLabel: frameLabel(Number(f)) }, per[f]
      ));
      const eligible = rows.filter((r) => r.trades >= MIN_TRADES_WARN && r.netPF != null);
      const best = eligible.length
        ? eligible.reduce((a, b) => (b.netPF > a.netPF ? b : a))
        : null;
      return {
        engine: e.key,
        name: e.mod.name,
        maxHoldBars: e.maxHoldBars,
        setups: e.setups.map((s) => ({
          setup: s.setup, label: s.label, frameMinutes: s.frameMinutes,
          frameLabel: frameLabel(s.frameMinutes), frames: s.frames, needs: s.needs,
          // the setup's own record on the NATIVE 1-minute feed, which is where
          // FG01-vs-FG02 and OF01-vs-OF02 are answered
          setupRecord: bt && bt.bySetup && bt.bySetup[s.setup] ? {
            trades: bt.bySetup[s.setup].trades,
            netPF: bt.bySetup[s.setup].netPF,
            winPct: bt.bySetup[s.setup].winPct,
            netR: bt.bySetup[s.setup].netR,
          } : null,
        })),
        byFrame: rows,
        bestFrame: best ? { frameMinutes: best.frameMinutes, frameLabel: best.frameLabel, netPF: best.netPF, trades: best.trades } : null,
        bestFrameWhy: best
          ? ('the only frame with at least ' + MIN_TRADES_WARN + ' trades whose measured net profit factor was the highest of them')
          : ('no frame reached ' + MIN_TRADES_WARN + ' trades, so no frame is called better — the counts are printed instead'),
      };
    }),
  };
}

function rowMetrics(dayBars, prevSessionClose, lastBar) {
  const entry = lastBar[T.CLOSE];
  const vwap = ind.vwap(dayBars);
  const poc = ind.poc(dayBars);
  const dayHigh = ind.highest(dayBars, dayBars.length);
  const dayLow = ind.lowest(dayBars, dayBars.length);
  const rocN = (n) => (dayBars.length > n ? ((entry / dayBars[dayBars.length - 1 - n][T.CLOSE]) - 1) * 100 : null);
  return {
    ltp: entry,
    vol1m: lastBar[T.VOLUME],
    volRatio: ind.volumeRatio(dayBars.slice(-21), 20),
    vwap, vwapDistPct: vwap ? ((entry / vwap) - 1) * 100 : null,
    poc, pocDistPct: poc ? ((entry / poc) - 1) * 100 : null,
    dayHigh, dayLow,
    rangePosPct: (dayHigh > dayLow) ? ((entry - dayLow) / (dayHigh - dayLow)) * 100 : null,
    changePct: prevSessionClose ? ((entry / prevSessionClose) - 1) * 100 : null,
    roc: { '1min': rocN(1), '3min': rocN(3), '5min': rocN(5) },
    flows: {
      bigBuyers: null,
      reason: 'best-five depth carries no executed aggressor side — not measurable from candles',
    },
  };
}

/**
 * The page's headline rule, applied on the SERVER so the page cannot contradict
 * it: only a rule whose measured NET profit factor clears 1.5 may put a
 * DIRECTION on the board. A silent rule's acceptance still shows — the engine
 * did fire, and hiding that would be its own distortion — but as a WATCH gated
 * `RULE_SILENT`, never as a BUY or a SHORT.
 *
 * THE THRESHOLD IS THE USER'S, NOT MINE. It is "NET PF clears 1.5", full stop.
 * A 30-trade floor tried on its own was wrong for this page: it silenced all
 * three engines and blanked the board, which is me substituting my own rule for
 * the one the page states.
 *
 * BUT "PASSES THE VALIDATION GATE" (the user's standing rule: no LIVE CALL until
 * a setup passes the predefined gate) KEEPS A SAMPLE FLOOR. A PF of 1.51 measured
 * on 22 trades is not a validated edge — the Order Flow walk-forward showed the
 * same rule at fold 4 losing (PF 0.19) on the most recent sessions — so a sample
 * under `MIN_TRADES_WARN` does NOT speak. That is why the floor is here as a
 * REQUIRED TOO, not as a replacement: clear 1.5 AND carry a real sample. A thin
 * rule still shows as WATCH, so nothing is hidden — it just does not put a
 * direction on the board on an unvalidated number.
 */
// THE FLOOR LIVES IN THE REGISTRY now, because the server computes the same rule
// from the same artifact (see measuredRules). Two copies of 30 is two chances for
// the page and the snapshot to disagree about what counts as a real sample.
const MIN_TRADES_WARN = MIN_TRADES_FOR_SAMPLE;

/**
 * A refusal only becomes a WATCH if it happened within this many bars of the
 * session close. A gate that fired at 09:40 and nothing since is not what the
 * engine is saying now.
 */
const WATCH_BARS = 15;

/** Built once and reused — the codebook is printed from the live functions. */
const CODEBOOK = audit.codebook();

function statusFor(sig, barsSinceEnd, speaking) {
  // A signal on a bar outside the entry window may not put a direction on the
  // board, for the same reason the backtest cannot enter there: there is either
  // no opening range yet or no session left to resolve in.
  if (sig.entryWindowOk === false) return 'WATCH';
  if (sig.ok && speaking) return sig.side === 'LONG' ? 'BUY' : 'SHORT';
  if (sig.ok && !speaking) return 'WATCH';
  if (barsSinceEnd > 30) return 'LATE';
  return 'WATCH';
}

function main() {
  const t0 = Date.now();
  const universe = readJson(path.join(ROOT, 'data', 'universe_filtered.json'), null);
  const block = readJson(path.join(ROOT, 'data', 'angel_volume_block.json'), null);
  const backtest = readJson(path.join(ROOT, 'data', 'terminal', 'backtest_results.json'), null);

  // Read the measured record FIRST: the calls below are filtered by it. The rule
  // arithmetic is the REGISTRY's (measuredRules), not this script's, so the
  // snapshot and the live catalogue cannot state different numbers.
  const rules = measuredRules(backtest);
  const speakingByEngine = {};
  for (const r of rules) speakingByEngine[r.engine] = r.speak;

  // ============================ THE POSITIVE GATE ============================
  // THE BOARD'S DIRECTION RULE, WIDENED TO THE LEDGER'S POSITIVE SIDE — ON
  // INSTRUCTION. Until now a rule could put a direction on the board only by
  // clearing the STRICT speak gate (net PF >= 1.5 AND >= 30 resolved trades),
  // which is why the board stood at ZERO BUY/SHORT: none of the three engines
  // reaches 1.5 on a real sample. The ledger measures the same strategies at a
  // DIFFERENT, looser line — POSITIVE = net PF strictly > 1 after the stated
  // round-trip cost — and it is that side which may now name a direction. The
  // strict gate is NOT deleted: it still speaks, and a positive-but-thin rule
  // states on its own row WHY it is speaking rather than being silently promoted.
  //
  // WHICH ID DECIDES: a verdict's SETUP if the ledger classifies that setup, else
  // its ENGINE. The setup is the rule that actually fired, so it is the specific
  // answer — FVG is positive at 1.012 but its FG02 setup is not, and an FG02 call
  // must not borrow its parent's sign to put a direction on the board.
  let ledgerById = {};
  let ledgerInfo = null;
  try {
    const { build: buildLedger } = require(path.join(ROOT, 'strategy-core', 'strategyLedger.js'));
    const L = buildLedger();
    for (const e of L.entries) ledgerById[e.id] = e;
    ledgerInfo = {
      total: L.summary.total, positive: L.summary.positive, negative: L.summary.negative,
      positiveIds: L.summary.positiveIds, rule: L.rule,
    };
  } catch (e) {
    ledgerInfo = { error: e.message };
  }
  function ledgerIdFor(sig) {
    if (sig && sig.setup && ledgerById[sig.setup]) return sig.setup;
    if (sig && sig.engine && ledgerById[sig.engine]) return sig.engine;
    return null;
  }
  function ledgerEntryFor(sig) {
    const id = ledgerIdFor(sig);
    return id ? ledgerById[id] : null;
  }
  function isPositive(sig) {
    const e = ledgerEntryFor(sig);
    return !!(e && e.classification === 'positive');
  }
  /** MAY THIS VERDICT NAME A DIRECTION? The strict speak gate, or the ledger's positive side. */
  function mayName(sig) {
    if (!sig) return false;
    if (speakingByEngine[sig.engine]) return true;
    return isPositive(sig);
  }

  const tracked = (universe && universe.universe) || 0;

  // THE BLOCK SET, HONOURED AS THE LEDGER ITSELF DEFINES IT — THE FROZEN-COUNTER
  // BUG. Every entry carries an `until` date: the last day the block is in force.
  // This script was ignoring it, so it treated all 2,483 symbols in the file as
  // blocked — and that file is dated 2026-09-29, with EVERY window ending by
  // 2026-10-03. "blocked 2,483 / not blocked 451" was therefore a number built
  // entirely from expired blocks, which is why it stood still for days.
  //
  // A block is IN FORCE when its window has not ended, OR when its reason is
  // STRUCTURAL. `below-price`, `no-movement` and `out-of-vol-band` are not an
  // absence of activity that a new session can clear, so they stay out — the
  // same distinction the evening scan draws when it reviews the ledger
  // (scripts/eveningScan.js step 3). Everything else is cleared at its `until`.
  const STRUCTURAL_BLOCK_REASONS = new Set(['below-price', 'no-movement', 'out-of-vol-band']);
  // The TRADING day is the IST day, not the UTC one: at 06:00 UTC the IST date is
  // already the next one, and a block expiring "2026-10-03" must not still bind
  // on the 4th because a UTC clock had not yet rolled over.
  const todayISO = new Date(Date.now() + 330 * 60000).toISOString().slice(0, 10);
  const blockSymbolsAll = block && block.symbols ? block.symbols : {};
  const blockSymbols = {};
  let blockExpired = 0;
  const blockExpiredReason = {};
  for (const sym of Object.keys(blockSymbolsAll)) {
    const info = blockSymbolsAll[sym] || {};
    const reason = info.reason || 'unstated';
    const until = info.until ? String(info.until) : null;
    const inForce = STRUCTURAL_BLOCK_REASONS.has(reason) || !until || until >= todayISO;
    if (inForce) {
      blockSymbols[sym] = info;
    } else {
      blockExpired++;
      blockExpiredReason[reason] = (blockExpiredReason[reason] || 0) + 1;
    }
  }
  const blockedList = Object.keys(blockSymbols);
  const blockSet = new Set(blockedList);
  const blockedReason = {};
  for (const s of blockedList) {
    const r = blockSymbols[s].reason || 'unstated';
    blockedReason[r] = (blockedReason[r] || 0) + 1;
  }

  // ---------------------------------------------------------------- THE OK UNIVERSE, AS A LIST
  // `notBlocked` has always been a COUNTER (`tracked - blocked`), and the live tick capture needs
  // NAMES: it armed `board.rows` instead — the rows this board DISPLAYS — which on 2026-10-18 was
  // three symbols, 136 with the f1 universe added, while the counter said 2,017. A rare rule pays
  // for that mistake directly: GB01 measures 1 call per 1,022 symbol-days, so a 136-name tape makes
  // its tier-2 row empty for a week at a time for reasons that look exactly like a broken feed.
  //
  // WHICH NAMES, and why not `tracked - blocked`: the 2,934-symbol pool is a COUNT from
  // data/universe_filtered.json, and that file lists only the names it PASSED (stocks, 1,006 of
  // them) — the other 1,927 are rejected for price/volume/liquidity and are not tradeable by any
  // rule that reads the tape. So the list is the passed set, minus the blocks in force, which is
  // the intersection that actually exists. The difference from the counter is stated in the payload
  // rather than hidden: `okSymbolsSource.poolNotBlocked` carries the old number beside it.
  // 1,000 IS THE WEBSOCKET CEILING, NOT A DASHBOARD NUMBER. The capture subscribes from
  // `universe.okSymbols` (plus the 500-name priority file), and this cap was 900 — so even
  // after the evening scan and the capture limit were raised to 1,000, the board still
  // handed over only 900 names. data/universe_filtered.json currently carries 1,006 passed
  // symbols, which is what this now lets through (Angel allows 1,000 per connection; the
  // capture reserves the boot/index tokens from that budget — see armCapture).
  const OK_CAP = Math.max(1, Number(process.env.GB_OK_SYMBOLS_CAP) || 1000);
  const passedSymbols = (universe && Array.isArray(universe.stocks))
    ? universe.stocks.map((s) => String((s && s.symbol) || '').replace(/-EQ$/i, '').toUpperCase()).filter(Boolean)
    : [];
  const okAll = [...new Set(passedSymbols.filter((s) => !blockSet.has(s)))].sort();
  const okSymbols = okAll.slice(0, OK_CAP);

  let files = [];
  try { files = fs.readdirSync(CORPUS).filter((f) => f.endsWith('.json')); } catch (_) { files = []; }
  files.sort();
  if (LIMIT) files = files.slice(0, LIMIT);

  const LOAD_SESSIONS = Math.max(SESSIONS, PERF_SESSIONS);

  /** Keep only the last `keepDays` sessions of a candle array.
   *
   * THE MEMORY BUG THIS FIXES. Phase 1 used to push `j.candles` — the symbol's
   * ENTIRE history — for all 1,028 names and hold it all at once. At ~200k 1-minute
   * bars per symbol that is ~200M bars resident simultaneously: Node died with
   * 'JavaScript heap out of memory' even at a 6 GB heap, and the Rescan route
   * spawns this script with stdio ignored, so the crash was invisible and the page
   * simply kept serving the previous snapshot forever.
   *
   * Nothing downstream needs more than the window: the board reads the latest
   * session, and the live record follows LOAD_SESSIONS of them. One extra session
   * is kept so `prevSessionClose` still has a bar to read. */
  function tailSessions(candles, keepDays) {
    let seen = 0;
    let cur = null;
    for (let i = candles.length - 1; i >= 0; i--) {
      const d = dayOfBar(candles[i]);
      if (d !== cur) { seen++; cur = d; }
      if (seen > keepDays) return candles.slice(i + 1);
    }
    return candles;
  }

  // ---- phase 1: load, and find the day the board is actually for -----------
  const loaded = [];
  const dayCount = {};
  const KEEP_DAYS = LOAD_SESSIONS + 1;
  for (const f of files) {
    const j = readJson(path.join(CORPUS, f), null);
    if (!j || !Array.isArray(j.candles) || j.candles.length < 61) continue;
    const last = dayOfBar(j.candles[j.candles.length - 1]);
    dayCount[last] = (dayCount[last] || 0) + 1;
    loaded.push({ symbol: j.symbol || f.replace('.json', ''), candles: tailSessions(j.candles, KEEP_DAYS), lastDay: last });
  }
  const session = Object.keys(dayCount).sort().pop() || null;

  // ---- phase 2: replay only the names that HAVE that session ---------------
  const rows = [];
  const calls = [];
  let scanned = 0, stale = 0;

  // THE LIVE RECORD, per engine. One pass over the same bars feeds both panels:
  // the last session decides what the Board shows NOW, and every accepted signal
  // in the window is followed forward to answer "how is this engine doing".
  const perfTrades = {};
  const perfSkipped = {};
  for (const e of ENGINES) {
    perfTrades[e.key] = [];
    perfSkipped[e.key] = {};
  }
  const perDaySeen = new Set();

  for (const { symbol, candles, lastDay } of loaded) {
    if (lastDay !== session) { stale++; continue; }

    let start = 0;
    const seenDays = new Set();
    for (let i = candles.length - 1; i >= 0; i--) {
      const d = dayOfBar(candles[i]);
      if (!seenDays.has(d)) { if (seenDays.size >= LOAD_SESSIONS) { start = i + 1; break; } seenDays.add(d); }
      start = i;
    }
    const bars = candles.slice(start);
    if (bars.length < 61) { stale++; continue; }
    scanned++;

    const firstSessionIndex = bars.length - bars.filter((b) => dayOfBar(b) === session).length;
    const dayBars = bars.slice(firstSessionIndex);
    let prevSessionClose = null;
    for (let i = firstSessionIndex - 1; i >= 0; i--) { prevSessionClose = bars[i][T.CLOSE]; break; }

    // ONE verdict per engine per symbol, and it has to be a CURRENT one.
    //
    // An acceptance anywhere in the session is the engine's call for the day and
    // is kept. A refusal is only kept when it is RECENT (inside WATCH_BARS of the
    // close): a gate that fired at 09:40 and nothing since is not what the engine
    // is saying now, and treating it as a call is how the first build of this
    // snapshot ended up showing a WATCH on all 221 names and no QUIET at all.
    const fired = [];
    for (const e of ENGINES) {
      const eng = e.mod.createEngine();
      const acceptedAll = [];       // every acceptance in the window: for the record
      let lastRefusal = null;       // the last refusal ON THE BOARD'S SESSION
      for (let i = 60; i < bars.length; i++) {
        let sig;
        try { sig = eng.onBar(bars, i); } catch (_) { continue; }
        if (!sig) continue;
        if (sig.ok) { acceptedAll.push(sig); continue; }
        // only a refusal on the board's own session can become a WATCH
        if (i >= firstSessionIndex) lastRefusal = sig;
      }

      // the Board's verdict: the LATEST acceptance on the session, or a recent refusal
      const onSession = acceptedAll.filter((s) => s.barIndex >= firstSessionIndex);
      const keepAccepted = onSession.length ? onSession[onSession.length - 1] : null;
      const recent = lastRefusal && (bars.length - 1 - lastRefusal.barIndex) <= WATCH_BARS;
      const verdict = keepAccepted || (recent ? lastRefusal : null);
      if (verdict) {
        verdict.symbol = symbol; verdict.engineKey = e.key;
        // Recorded on the verdict itself so the board, not just the harness,
        // knows which signals the 09:20-15:00 entry window would have refused.
        verdict.entryWindowOk = inEntryWindow(verdict.signalTime);
        fired.push(verdict);
      }

      // the RECORD: follow every acceptance forward under the backtest's rules
      for (const sig of acceptedAll) {
        const day = String(sig.signalTime).slice(0, 10);
        const dayKey = e.key + '|' + symbol + '|' + day;
        // THE ENTRY WINDOW, the same one the harness applies, checked on the
        // DECISION bar. The old NO_ROOM drop is gone: rule 5 now RESOLVES a hold
        // at its session close, so "not enough candles left" is an outcome
        // (SESSION_END), not a hole in the record. Only a signal on the very last
        // bar of the corpus still has nowhere to go, and follow() returns null.
        // BLOCKED WINDOWS before the window itself: a midday signal is refused
        // because that minute measured net-negative (backtest/follow.js), which
        // is a different claim than "outside 09:20-15:00" and gets its own counter.
        if (inBlockedWindow(sig.signalTime)) {
          perfSkipped[e.key].BLOCKED_TIME_WINDOW = (perfSkipped[e.key].BLOCKED_TIME_WINDOW || 0) + 1;
          continue;
        }
        if (!inEntryWindow(sig.signalTime)) {
          perfSkipped[e.key].OUTSIDE_ENTRY_WINDOW = (perfSkipped[e.key].OUTSIDE_ENTRY_WINDOW || 0) + 1;
          continue;
        }
        if (perDaySeen.has(dayKey)) { perfSkipped[e.key].DUPLICATE_DAY = (perfSkipped[e.key].DUPLICATE_DAY || 0) + 1; continue; }
        const hold = MAX_HOLD[e.key] || 120;
        const out = fill.follow(bars, sig, hold);
        if (!out || out.rejected) {
          const k = out && out.rejected ? out.rejected : 'NO_FILL';
          perfSkipped[e.key][k] = (perfSkipped[e.key][k] || 0) + 1;
          continue;
        }
        perDaySeen.add(dayKey);
        perfTrades[e.key].push(Object.assign({ side: sig.side, day, symbol }, out));
      }
    }

    const lastBar = bars[bars.length - 1];
    const m = rowMetrics(dayBars, prevSessionClose, lastBar);
    const accepted = fired.filter((s) => s.ok && s.entryWindowOk !== false && mayName(s));
    const best = accepted[0] || fired[0] || null;
    const bestEntry = best ? ledgerEntryFor(best) : null;

    rows.push({
      symbol,
      price: m.ltp,
      changePct: m.changePct,
      vol1m: m.vol1m,
      volRatio: m.volRatio,
      vwap: m.vwap, vwapDistPct: m.vwapDistPct,
      poc: m.poc, pocDistPct: m.pocDistPct,
      rangePosPct: m.rangePosPct,
      roc: m.roc,
      flows: m.flows,
      signal: best
        ? (best.ok && best.entryWindowOk !== false && mayName(best)
          ? (best.side === 'LONG' ? 'BUY' : 'SHORT') : 'WATCH')
        : 'QUIET',
      engine: best ? best.engine : null,
      setup: best ? best.setup : null,
      gate: best && !best.ok ? best.gate : null,
      blocked: blockSet.has(symbol),
      // WHY it is blocked, per row. The counters above give the ledger totals;
      // a single table needs the reason beside the name, or the blocked rows are
      // a wall of BLK tags with no explanation.      blockReason: blockSet.has(symbol) ? (blockSymbols[symbol].reason || 'unstated') : null,
      lastBarTime: lastBar[T.TIME],
      // THE VERDICT THIS ROW NAMES — the one behind its Call and Engine · Setup
      // cells. The row's DETAIL opens on exactly this verdict (the plan below is
      // re-derived from it too), so a row and its working can never end up
      // describing two different verdicts.
      setupId: best ? [best.engine, symbol, best.setup, best.signalTime].filter(Boolean).join('|') : null,
      // THE LEDGER VERDICT BEHIND THIS ROW — the deciding strategy (its setup,
      // else its engine) and whether the ledger measures it NET POSITIVE. This is
      // what lets the row name a direction (mayName) and what the table prints
      // beside the Call, so "why is this a BUY?" has an answer on the row itself.
      ledgerId: bestEntry ? bestEntry.id : null,
      positive: !!(bestEntry && bestEntry.classification === 'positive'),
      netR: bestEntry && bestEntry.netR != null ? bestEntry.netR : null,
      netPF: bestEntry && bestEntry.netPF != null ? bestEntry.netPF : null,
    });

    for (const sig of fired) {
      const barsSinceEnd = bars.length - 1 - sig.barIndex;
      const speaking = !!speakingByEngine[sig.engine];   // the STRICT gate (>= 1.5 & >= 30)
      const entry = ledgerEntryFor(sig);
      const names = mayName(sig);                        // the ledger's POSITIVE side is enough
      const rule = rules.find((r) => r.engine === sig.engine);
      const outsideWindow = sig.entryWindowOk === false;
      const inBlocked = outsideWindow && inBlockedWindow(sig.signalTime);
      const silentButFired = sig.ok && !names;
      const gate = inBlocked ? 'BLOCKED_TIME_WINDOW'
        : outsideWindow ? 'OUTSIDE_ENTRY_WINDOW'
        : (silentButFired ? 'RULE_SILENT' : (sig.ok ? null : sig.gate));
      const reason = (sig.reason || (sig.reject ? sig.reject : [])).slice();
      if (inBlocked) {
        reason.unshift('BLOCKED TIME WINDOW — this decision bar is stamped ' +
          sig.signalTime + ', inside ' + (BLOCKED_WINDOWS_LABEL || 'a blocked window') +
          '. The recorded corpus loses in this window in both one-per-day modes and both split halves at 0.05% cost, ' +
          'so the entry is refused here even though the bar is inside the entry window. It is shown, not hidden: the engine did fire.');
      } else if (outsideWindow) {
        reason.unshift('OUTSIDE THE ENTRY WINDOW — this decision bar is stamped ' +
          sig.signalTime + ', and the system only ENTERS between ' + ENTRY_WINDOW_LABEL +
          '. It is shown, not hidden: the engine did fire.');
      }
      if (silentButFired) {
        reason.unshift('RULE SILENT — measured NET PF ' +
          (rule && rule.netPF != null ? rule.netPF.toFixed(3) : 'unmeasured') +
          (rule && rule.thin ? ' on only ' + rule.trades + ' trades' : '') +
          ' — the engine fired, but this rule is neither POSITIVE in the ledger nor past the strict speak gate, so it may not put a direction on the board');
      }
      // SPEAKING ON THE LEDGER'S POSITIVE SIDE, NOT ON THE STRICTER GATE. Said in
      // full on the row because a direction that appears without its reason is
      // exactly what the speak gate existed to prevent.
      if (sig.ok && names && !speaking) {
        reason.unshift('POSITIVE — the ledger measures ' + (entry ? entry.id : sig.engine) +
          ' at NET ' + (entry && entry.netR != null
            ? ((entry.netR > 0 ? '+' : '') + entry.netR.toFixed(3) + 'R')
            : 'PF ' + (entry && entry.netPF != null ? entry.netPF.toFixed(3) : 'unmeasured')) +
          ' after cost (> 0), so it MAY put a direction on the board; it has not cleared the stricter speak gate (>= 1.5 and >= ' +
          MIN_TRADES_WARN + ' trades)');
      }

      // EVERYTHING THE AUDIT NEEDS TO RECOMPUTE THE PLAN. Without `market` and
      // `targetCandidates` the Terminal can only reprint the engine's numbers,
      // which is exactly the thing a plan detail is supposed to make checkable.
      // A UNIQUE id, built here rather than trusted from the engine. The engines
      // key their own ids on `bar.symbol`, and the corpus candles do not carry a
      // symbol per bar — they never had to, because nothing looked them up. The
      // first build produced `SWEEP--2026-09-30-2302.30`, with the symbol missing
      // and only the level price separating two different stocks. The Terminal
      // resolves a plan BY this id, so a collision would open the wrong plan.
      const setupId = [sig.engine, symbol, sig.setup, sig.signalTime].filter(Boolean).join('|');

      const call = {
        symbol,
        setupId,
        engineSetupId: sig.setupId || null,
        engine: sig.engine,
        setup: sig.setup,
        side: sig.side,
        status: statusFor(sig, barsSinceEnd, names),
        ok: !!sig.ok,
        speaking,
        names,
        ledgerId: entry ? entry.id : null,
        positive: !!(entry && entry.classification === 'positive'),
        netR: entry && entry.netR != null ? entry.netR : null,
        netPF: entry && entry.netPF != null ? entry.netPF : null,
        gate,
        ltp: sig.market ? sig.market.ltp : sig.entry,
        entry: sig.entry != null ? sig.entry : (sig.plan ? sig.plan.entry : null),
        stop: sig.stop != null ? sig.stop : null,
        t1: sig.t1 != null ? sig.t1 : null,
        t2: sig.t2 != null ? sig.t2 : null,
        rr1: sig.rr1 != null ? sig.rr1 : null,
        riskPct: sig.riskPct != null ? sig.riskPct : null,
        signalTime: sig.signalTime,
        barIndex: sig.barIndex,
        barsAgo: barsSinceEnd,
        confidence: sig.ok && sig.rr1 != null ? Math.max(0, Math.min(100, Math.round(sig.rr1 * 40))) : null,
        reason,
        // the raw material the audit recomputes from
        market: sig.market || null,
        setupData: sig.setupData || null,
        targetCandidates: sig.targetCandidates || [],
        invalidationForFill: sig.invalidationForFill != null ? sig.invalidationForFill : null,
        stopBasis: sig.stopBasis || null,
        targetBasis: sig.targetBasis || null,
        config: sig.config ? { planner: sig.config.planner || {}, maxHoldBars: sig.config.maxHoldBars || null } : null,
      };
      // NOTE: the full working is NOT baked in here. It is computed on demand by
      // `GET /api/terminal/plan/:setupId`, because a snapshot that carries an
      // audit per call is ~865KB and this page polls. The call carries the RAW
      // MATERIAL the audit recomputes from (market, setupData, targets,
      // invalidation), which is small and is what makes the audit possible.
      calls.push(call);
    }
  }

  // WHAT THE TABLE KEEPS. A call must never be dropped by the row cap — it is
  // the thing the page exists to show — so the order is: anything with a signal,
  // then blocked names (their ledger is half the board's story), then the rest by
  // activity. The cap is set above the number of names the corpus can replay, so
  // in practice it bounds a pathological corpus rather than the real one.
  const rank = (r) => (r.status === 'QUIET' ? (r.blocked ? 1 : 2) : 0);
  rows.sort((a, b) => {
    if (rank(a) !== rank(b)) return rank(a) - rank(b);
    return (b.volRatio || 0) - (a.volRatio || 0);
  });
  rows.length = Math.min(rows.length, ROW_CAP);

  calls.sort((a, b) => {
    if (a.ok !== b.ok) return a.ok ? -1 : 1;
    return a.barsAgo - b.barsAgo;
  });
  const callsCapped = calls.slice(0, 120);

  // ============================ THE ROW'S OWN PLAN ============================
  // WHY THIS EXISTS. Levels reached the page only inside `calls`, and only the
  // calls that fit in the snapshot travelled — so ENTRY / STOP / T1 / T2 / R:R
  // printed "—" on 733 of the board's 854 rows. The numbers were never missing:
  // a verdict the engine REFUSED carries no `entry`/`stop` of its own, but it does
  // carry the raw material (`market`, `invalidation`, `targetCandidates`) the
  // planners work from, and `planAudit()` re-derives the whole plan from exactly
  // that. So the row's plan is computed HERE, by the same planner functions the
  // audit uses — not estimated, not smoothed over, and stored as numbers only,
  // because the audit itself is served on demand one symbol at a time.
  //
  // A name no rule fired on at all has no market snapshot, no invalidation and no
  // candidate levels, so it gets no plan and its row says so.
  //
  // The verdict used is the row's OWN (`r.setupId`, written where the row was
  // built), never an "accepted" one picked per symbol: the row already prints one
  // engine and setup, and deriving levels from a different verdict would make the
  // numbers disagree with the name beside them.
  const callById = new Map();
  for (const c of calls) callById.set(c.setupId, c);
  let plansDerived = 0;
  let plansSkipped = 0;
  for (const r of rows) {
    const c = r.setupId ? callById.get(r.setupId) : null;
    if (!c) continue;
    let pa = null;
    try { pa = audit.planAudit(c); } catch (_) { pa = null; }
    if (!pa || !pa.stop || pa.stop.stop == null) continue;

    // A PLAN IS ONLY CARRIED WHEN ITS GEOMETRY HOLDS. 168 of the refused verdicts
    // carry an invalidation and target candidates on the SAME side of the entry —
    // a setup that is not tradeable in either direction. The engine refused it,
    // and re-deriving from its raw material yields a stop on the WRONG SIDE: a
    // LONG with its stop above its entry. Printing that would be worse than
    // printing nothing, so those rows keep "—" and carry the reason. The raw
    // numbers are still in the detail sheet, beside the refusal itself.
    const stopOk = pa.side === 'LONG' ? pa.stop.stop < pa.entry : pa.stop.stop > pa.entry;
    const t1ForSide = pa.targets ? pa.targets.t1 : null;
    const t1Ok = t1ForSide == null ? true : (pa.side === 'LONG' ? t1ForSide > pa.entry : t1ForSide < pa.entry);
    if (!stopOk || !t1Ok) {
      r.planNote = 'refused — the invalidation and the targets sit on the same side of the entry, ' +
        'so there is no stop or target to print. Open DETAIL for the raw numbers and the refusal.';
      plansSkipped++;
      continue;
    }

    r.plan = {
      entry: pa.entry,
      stop: pa.stop.stop,
      t1: pa.targets ? pa.targets.t1 : null,
      t2: pa.targets ? pa.targets.t2 : null,
      rr: pa.rewardRisk ? pa.rewardRisk.rr1 : null,
      riskPct: pa.stop.riskPct != null ? pa.stop.riskPct : null,
      side: pa.side,
      ok: !!c.ok,
      engine: c.engine || null,
      setup: c.setup || null,
      gate: c.gate || null,
      signalTime: c.signalTime || null,
      barsAgo: c.barsAgo,
      setupId: c.setupId || null,
      // WHETHER THIS ROW (and its levels) is one of the calls the snapshot's own
      // `calls` array carries. Only that flag decides whether the row is labelled
      // a call or engine working — never the presence of numbers.
      isCall: false,
    };
    plansDerived++;
  }
  const cappedIds = new Set(callsCapped.map((c) => c.setupId));
  for (const r of rows) {
    if (r.plan) r.plan.isCall = cappedIds.has(r.plan.setupId);
  }

  const indexRow = rows.find((r) => /^(NIFTY|NIFTY50|NIFTY_50)$/i.test(r.symbol));

  const snapshot = {
    builtAt: new Date().toISOString(),
    buildMs: Date.now() - t0,
    feed: {
      mode: 'RECORDED',
      note: 'Served from the recorded 1-minute corpus. Live Angel streaming is a separate feed and is not attached to this page yet.',
      lastSession: session,
      lastBarTime: session ? session + ' 15:29' : null,
    },
    universe: {
      tracked,
      pool: tracked,
      scanned,
      // HOW MANY OF THEM THE TABLE ACTUALLY HOLDS. The counters above count the
      // whole scan; the table below holds this many rows. Saying so is the
      // difference between a filter that looks broken and a filter that works.
      rowsShown: rows.length,
      rowsCap: ROW_CAP,
      stale,
      blocked: blockedList.length,
      blockedReason,
      notBlocked: Math.max(0, tracked - blockedList.length),
      // THE SAME THING AS A LIST, which is what a subscriber needs. Capped, and the cap is named.
      okSymbols,
      okSymbolsSource: {
        file: passedSymbols.length ? 'data/universe_filtered.json' : null,
        passed: passedSymbols.length,
        afterBlocks: okAll.length,
        cap: OK_CAP,
        emitted: okSymbols.length,
        poolNotBlocked: Math.max(0, tracked - blockedList.length),
        note: 'the pool count (notBlocked) has no symbol list behind it: universe_filtered.json carries only the names it PASSED, so this list is passed minus the blocks in force',
      },
      // HOW MANY ENTRIES THE BLOCK FILE HOLDS THAT ARE NO LONGER IN FORCE. Shown
      // so "blocked" can never be silently inflated by a stale ledger again.
      blockedEntriesInFile: Object.keys(blockSymbolsAll).length,
      blockExpired,
      blockExpiredReason,
      blockStructuralReasons: ['below-price', 'no-movement', 'out-of-vol-band'],
      source: universe ? universe.generatedAt : null,
      blockSource: block ? block.updatedAt : null,
      blockRule: block ? block.rule : null,
      sessionDayCount: dayCount,
    },
    index: indexRow ? { symbol: indexRow.symbol, ltp: indexRow.price, changePct: indexRow.changePct } : null,
    horizons: ['1min', '3min', '5min'],
    horizonsUnavailable: {
      list: ['10s', '15s', '20s', '30s'],
      reason: 'sub-minute returns need the live tick tape; the recorded corpus is 1-minute only',
    },
    rows,
    calls: callsCapped,
    // EVERY FIRED VERDICT, RAW MATERIAL INCLUDED, so the page can open the full
    // audit for a name whose call the display cap dropped. This is NOT sent to the
    // browser: GET /api/terminal/board strips it before responding, because the
    // page polls that route and an audit per call is what the split exists to
    // avoid. It is read on demand, one symbol at a time, by
    // GET /api/terminal/plan/by-symbol/:symbol.
    callsAll: calls,
    callsTotal: calls.length,
    watchBars: WATCH_BARS,
    // THE ENTRY WINDOW travels with the snapshot so the page can state the rule
    // it was built under instead of the reader having to trust it.
    entryWindow: {
      label: ENTRY_WINDOW_LABEL,
      fromMinute: fill.ENTRY_WINDOW.fromMinute,
      toMinute: fill.ENTRY_WINDOW.toMinute,
      checkedOn: 'decision bar',
      note: 'the backtest and this record both enter only on decision bars inside the window; holds still resolve into 15:00-15:30',
      // THE MEASURED BLOCKED WINDOWS travel with the rule, so the page can say
      // WHICH minutes inside the window are refused and on what evidence.
      blockedWindows: BLOCKED_WINDOWS,
      blockedLabel: BLOCKED_WINDOWS_LABEL,
      blockedNote: 'measured 2026-10-16 (docs/measurements/scratch/time_buckets_2026-10-16.md): net-negative in both one-per-day modes and both split halves at 0.05% cost',
    },
    // WHICH TIMEFRAME EACH LOGIC READS, and which one it did better on. Both
    // answers travel together so the page cannot show one without the other.
    timeframes: timeframeBlock(backtest),
    maxHoldBars: MAX_HOLD,
    // HOW EACH ENGINE IS DOING. Measured, not asserted: every accepted signal in
    // the window followed forward under the backtest's own fill rules. `today` is
    // thinner than `window` by construction — a trade entered near the close has
    // no room left to resolve, and those are dropped rather than marked flat.
    performance: {
      window: {
        sessions: PERF_SESSIONS,
        from: Object.values(perfTrades).flat().map((t) => t.day).sort()[0] || null,
        to: session,
        costPct: PERF_COST_PCT,
        symbols: scanned,
      },
      engines: ENGINES.map((e) => {
        const all = perfTrades[e.key];
        return {
          engine: e.key,
          name: e.mod.name,
          setups: e.setups.map((s) => s.setup),
          // WHICH CANDLE EACH SETUP'S LOGIC READS, carried into the snapshot so
          // the page can state the requirement rather than imply that every
          // engine runs on the same timeframe.
          timeframes: e.setups.map((s) => ({
            setup: s.setup,
            label: s.label,
            frameMinutes: s.frameMinutes,
            frameLabel: frameLabel(s.frameMinutes),
            frames: s.frames,
            needs: s.needs,
          })),
          maxHoldBars: e.maxHoldBars,
          window: Object.assign(perfMetrics(all), { costLadder: perfLadder(all) }),
          today: perfMetrics(all.filter((t) => t.day === session)),
          skipped: perfSkipped[e.key],
          lastTrades: all.slice(-4).reverse().map((t) => ({
            symbol: t.symbol, day: t.day, side: t.side, outcome: t.outcome,
            r: t.r, barsHeld: t.barsHeld, entry: t.entry, stop: t.stop, t1: t.t1,
          })),
        };
      }),
    },
    // HOW THE BACKTEST WAS RUN travels with the snapshot (rules, corpus, costs,
    // per-engine measurements). The CODE behind it is served by
    // `GET /api/terminal/method`, so the polling payload stays small.
    method: (() => { const m = audit.backtestMethod(backtest, CODEBOOK); m.code = null; return m; })(),
    codeEndpoint: '/api/terminal/method',
    planEndpoint: '/api/terminal/plan/:setupId',
    callsMaySpeak: calls.filter((c) => c.status === 'BUY' || c.status === 'SHORT').length,
    callsFired: calls.filter((c) => c.ok).length,
    speakRule: { minNetPF: 1.5, thinBelowTrades: MIN_TRADES_WARN, costPct: 0.05 },
    // THE RULE THAT LETS A DIRECTION ONTO THE BOARD, stated as the page reads it:
    // the strict speak gate OR the ledger's POSITIVE side. Printed so a row that
    // says BUY can always be traced to the gate that permitted it.
    directionRule: {
      byLedgerPositive: true,
      positiveAbovePF: 1,
      strictSpeakNetPF: 1.5,
      strictSpeakMinTrades: MIN_TRADES_WARN,
      costPct: 0.05,
    },
    ledger: ledgerInfo,
    rules,
    backtest: backtest ? {
      generatedAt: backtest.generatedAt,
      corpus: backtest.corpus,
      costs: backtest.costs,
    } : null,
  };

  const outAbs = path.isAbsolute(OUT) ? OUT : path.join(ROOT, OUT);
  fs.mkdirSync(path.dirname(outAbs), { recursive: true });
  fs.writeFileSync(outAbs, JSON.stringify(snapshot));

  // STORE THE LEDGER DAY. The board is built once per session (and on demand by
  // the page's Rescan), so this is the natural write point for the positive /
  // negative history: rebuilding the board stores one row for the day. It is
  // idempotent by date and a no-op when nothing moved, so a rebuild loop does
  // not grow the file.
  let ledgerLine = '';
  try {
    const { build: buildLedger, recordDay: recordLedgerDay } = require(path.join(ROOT, 'strategy-core', 'strategyLedger.js'));
    const recorded = recordLedgerDay(buildLedger());
    const day = (recorded.days || []).slice(-1)[0] || {};
    ledgerLine = '  ledger           : ' + ((day.counts || {}).positive || 0) + ' positive · ' +
      ((day.counts || {}).negative || 0) + ' negative · ' + (recorded.days || []).length + ' day(s) stored';
  } catch (e) {
    ledgerLine = '  ledger           : FAILED — ' + e.message;
  }

  console.log('board built in ' + (snapshot.buildMs / 1000).toFixed(1) + 's');
  console.log('  session          : ' + session + '  (' + scanned + ' replayed, ' + stale + ' stale)');
  console.log('  universe         : tracked ' + tracked + ' · blocked ' + blockedList.length + ' · OK ' + snapshot.universe.notBlocked +
    (blockExpired ? '   [block ledger holds ' + Object.keys(blockSymbolsAll).length + ' entries; ' + blockExpired + ' EXPIRED (until < ' + todayISO + ') and are NOT counted as blocked]' : ''));
  console.log('  calls            : ' + calls.length + ' (' + calls.filter((c) => c.ok).length + ' fired, ' +
    calls.filter((c) => c.status === 'BUY' || c.status === 'SHORT').length + ' may name a direction, ' +
    calls.filter((c) => c.positive).length + ' on a POSITIVE strategy)');
  if (ledgerInfo && !ledgerInfo.error) {
    console.log('  direction gate   : ledger POSITIVE (net PF > 1) OR strict speak (PF >= 1.5 & >= ' +
      MIN_TRADES_WARN + ' trades) — positive ids: ' + (ledgerInfo.positiveIds || []).join(', '));
  }
  console.log('  rows with a plan : ' + plansDerived + ' of ' + rows.length +
    ' — levels re-derived by the planners for every row whose engine fired, refused or not' +
    (plansSkipped ? ' (' + plansSkipped + ' refused with incoherent geometry, left blank with a reason)' : ''));
  console.log('  live record      : ' + ENGINES.map((e) => {
    const m = perfMetrics(perfTrades[e.key]);
    return e.key + ' ' + (m.trades || 0) + 't netR ' + (m.netR == null ? 'n/a' : m.netR.toFixed(1)) +
      (m.winPct == null ? '' : ' win ' + m.winPct.toFixed(1) + '%');
  }).join(' | '));
  console.log('  rules            : ' + rules.map((r) => r.engine + ' netPF ' +
    (r.netPF == null ? 'n/a' : r.netPF.toFixed(3)) + ' on ' + r.trades + ' trades' +
    (r.thin ? ' (THIN)' : '') + (r.speak ? ' SPEAKS' : ' silent')).join(' | '));
  console.log('  written          : ' + path.relative(ROOT, outAbs));
  if (ledgerLine) console.log(ledgerLine);
}

main();
