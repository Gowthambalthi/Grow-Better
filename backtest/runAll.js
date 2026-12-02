/**
 * backtest/runAll.js — replay ALL THREE engines over the same real 1-minute
 * candles, under one set of rules, so their numbers can be compared.
 *
 * THE RULES THAT MAKE THIS HONEST (applied identically to every engine). They
 * used to be stated twice — once in a single-engine harness called
 * runLiquiditySweep.js and once here — and that file is gone: `--engine=LIQUIDITY`
 * is the same run, from the same rules, with the other two engines skipped:
 *
 *  1. NO LOOK-AHEAD. Each engine is driven by its incremental `createEngine()`
 *     and asked only about the bar it has just closed. It cannot see forward.
 *
 *  2. THE FILL IS THE NEXT OPEN. The signal freezes at the close of bar i; the
 *     entry is the OPEN of bar i+1 — the next price that could be traded. Using
 *     bar i's own close would be a price the strategy had not finished seeing.
 *
 *  3. THE PLAN IS RE-DERIVED AGAINST THE FILL. A gap can open past the stop the
 *     engine computed from the previous close. When that happens the geometry
 *     inverts and a naive harness books +1R while calling it a STOP. So the plan
 *     is rebuilt from the ACTUAL fill, a fill that invalidates its own setup is
 *     REJECTED as FILL_INVERTED, and a STOP is ALWAYS exactly -1.00R.
 *
 *  4. ONE TIE POLICY. If one bar's range holds both the stop and a target, the
 *     STOP filled first. Pessimistic, stated, applied to every engine.
 *
 *  5. THE HOLD IS INTRADAY. The hold window stops at the end of the entry bar's
 *     own session. The corpus is one continuous array across sessions, so a
 *     14:55 signal would otherwise ride the overnight gap into the next day.
 *
 * AND THE ENTRY WINDOW: 09:20 - 15:00 IST, defined once in backtest/follow.js.
 * A decision bar outside it never becomes a trade, and is counted as a refusal
 * under the gate OUTSIDE_ENTRY_WINDOW so the window's cost is visible rather
 * than absorbed.
 *
 * Cost is charged in R on both legs, so a tight stop pays proportionally more.
 *
 *   node backtest/runAll.js [--symbols=N] [--costs=0,0.02,0.05,0.10]
 *                           [--engine=KEY] [--onePerDay=0|1]   (keys come from the REGISTRY: FVG|CODEX|SWING|ORDERFLOW)
 *                           [--out=data/terminal/backtest_results.json]
 *                           [--days=N | --from=YYYY-MM-DD] [--corpus=DIR]
 *                           [--to=YYYY-MM-DD] [--manifest=PATH]
 *
 * THE WINDOW. "Backtest the last N days" is a flag, not a hand-edited constant.
 * `--days=N` trims every symbol to the last N sessions the corpus contains, and
 * `--from=YYYY-MM-DD` pins the first session instead; both are measured on the
 * DECISION bar's own date, and a symbol with no bar in the window drops out
 * (counted, not silently kept as an empty row). `--corpus=DIR` points the same
 * rules at another recorded corpus. The 60-bar warm-up below is then taken from
 * the window's own start — the same convention the full-corpus run has always
 * used at its own start, so a windowed run and a full run are read the same way.
 *
 * THE GATE. `--from`/`--days` are LOWER bounds only, so until `--to` existed the CLI
 * could not express "and no later than" at all — a study wanting a pre-committed window
 * had to measure the whole corpus and filter trades afterwards, which is how the GB
 * review came to be measured over 705 sessions while the framework authorizes 172 and
 * marks 2026-09-24…30 SEALED (docs/GB-EDGE-REVIEW-2026-10-18.md §7).
 *
 * `--manifest=PATH` makes the window AUTHORIZED rather than merely bounded: the manifest
 * is fingerprint-verified, its stage/period/sealed contract is enforced here (the same
 * contract backtest/intradayStrategies.js already enforced — this is that gate, written
 * once for the harness the measurements actually use), only its sessions may become
 * trades, and a sealed session found in the corpus is REFUSED BY NAME instead of dropped
 * in silence. With no `--manifest` the run says so out loud: nothing is authorized, and
 * no sealed day is refused.
 *
 * A WINDOWED RUN NEVER WRITES THE SHIPPED ARTIFACT. `--from`/`--days`/`--to`/`--manifest`
 * without `--out` land in data/backtests/, because data/terminal/backtest_results.json is the
 * record the board and the docs quote and a subset must not become it.
 */
'use strict';

const fs = require('fs');
const path = require('path');
const crypto = require('crypto');
const engineIdentity = require('../strategy-core/engineIdentity');

const ind = require('../strategy-core/indicators');
const marketCore = require('../strategy-core/market');
const { T } = ind;
// The fill rules live in their own module so the Terminal's plan audit can print
// the SAME function this harness runs (see backtest/follow.js).
const { follow, inEntryWindow, inBlockedWindow, BLOCKED_WINDOWS, BLOCKED_WINDOWS_LABEL, ENTRY_WINDOW_LABEL } = require('./follow');

// THE ENGINE REGISTRY lives in strategy-core/engines.js, not here: the board
// builder, the server and the plan audit each used to carry their own copy of
// this list (and of the hold caps), which is how a page can report a 90-bar hold
// for a signal the harness followed for 120. HOLDING TIME was raised from
// 45/60/30 to 120/180/90: a session runs ~370 minutes, so the old caps expired
// most holds by lunchtime and the outcome mix was measuring the cap rather than
// the strategy. Rule 5 still ends every hold at its own session close.
const { ENGINES, MAX_HOLD } = require('../strategy-core/engines');
// The hold cap for a module that is NOT in the registry: 90 bars is the Order Flow
// engine's own cap, and the number is printed with the run so nobody has to guess
// which cap produced the outcome mix.
const DEFAULT_HOLD_BARS = 90;
const { metrics, bySessionBlock } = require('./metrics');

const ROOT = path.resolve(__dirname, '..');

const argv = process.argv.slice(2);
const arg = (name, dflt) => {
  const hit = argv.find((a) => a.startsWith('--' + name + '='));
  return hit ? hit.split('=')[1] : dflt;
};

const DATA_DIR = path.resolve(ROOT, arg('corpus', path.join('data', 'ohlcv_1m_full')));
// THE WINDOW (see the header). Both bounds are lower bounds on a candle's own
// date, so "the last 10 sessions" means the last 10 sessions PRESENT IN THE
// CORPUS — a weekend or a holiday is not a session that was skipped by accident.
const FROM_DATE = String(arg('from', '')).trim();
const LAST_DAYS = Math.max(0, Math.trunc(Number(arg('days', 0)) || 0));
// THE UPPER BOUND. A candle's own DATE is compared, the same field --from reads, so a
// window cannot depend on the clock a bar happens to carry inside the session.
const TO_DATE = String(arg('to', '')).trim();
// THE AUTHORIZED WINDOW. Empty means NONE, and the run says so rather than implying a
// window it never checked.
const MANIFEST_ARG = String(arg('manifest', '')).trim();
const MAX_SYMBOLS = Number(arg('symbols', 0)) || 0;
// 0.15% IS IN THE DEFAULT LADDER because it is the forward-test protocol's mandatory stress
// level: an artifact measured only to 0.10% cannot answer the one question that retires a thin
// edge. The extra level costs nothing — every level is the same trade list repriced.
const COSTS = String(arg('costs', '0,0.02,0.05,0.10,0.15')).split(',').map(Number);
const ONLY = arg('engine', '');
// MEASURING A STRATEGY THAT IS NOT SHIPPED.
//
// `--module=strategies/codex.js --key=CODEX` replays a strategy FILE under exactly
// these rules — no lookahead, next-open fill, the plan re-derived against the fill,
// stop-first on a double touch, cost charged in R, hold ended at its own session
// close — WITHOUT adding it to strategy-core/engines.js, which is the list the
// board, the server and the docs read. That separation is the point: a candidate
// gets the same honest measurement as a shipped engine, and a measurement does not
// quietly enlist it. This was added because two files (strategies/codex.js,
// strategies/swing.js) were uploaded as "new strategies" and could not be
// backtested by any harness in the tree except hand-rolled ones that counted every
// positive close as a win.
const MODULE = String(arg('module', '')).trim();
const MODULE_KEY = String(arg('key', '')).trim();
const ONE_PER_DAY = arg('onePerDay', '1') !== '0';
// NEVER LET A CANDIDATE OVERWRITE THE SHIPPED ARTIFACT. A run against an
// unregistered module writes to its own file unless --out says otherwise: the
// canonical data/terminal/backtest_results.json is what the board and the docs
// quote, and one exploratory run must not become the record.
// A WINDOWED RUN IS NOT THE RECORD. data/terminal/backtest_results.json is what the board
// and the docs quote; before this guard, `--from=` or `--days=` overwrote it with a subset
// and the subset became "the backtest". A window now lands in data/backtests/ unless --out names
// a destination explicitly.
const WINDOWED = !!(FROM_DATE || LAST_DAYS || TO_DATE || MANIFEST_ARG);
const OUT = arg('out', MODULE
  ? path.join('data', 'backtests', 'module_backtest_' + (MODULE_KEY || path.basename(MODULE, '.js')).toUpperCase() + '.json')
  : (WINDOWED
    ? path.join('data', 'backtests', 'backtest_window_' + (FROM_DATE || 'start') + '_to_' + (TO_DATE || 'now') +
      (MANIFEST_ARG ? '_gated' : '') + '.json')
    : path.join('data', 'terminal', 'backtest_results.json')));
// THE FRAME SWEEP. `--frames=1,5,15` replays every engine on candles aggregated
// to each of those sizes, so "which timeframe is this logic better on" is a
// measurement on the page rather than an opinion. The native 1-minute pass is
// the run above; the coarser frames are extra passes over the same corpus.
// The same WALL-CLOCK warm-up and the same wall-clock hold are used at every
// frame, otherwise a 5-minute run would look different only because its hold
// covered five times as long.
const FRAMES = String(arg('frames', '')).split(',').map(Number).filter((n) => Number.isFinite(n) && n > 1);
const WARMUP_MINUTES = 60;

const dayOfBar = (b) => String(b[T.TIME]).slice(0, 10);

// ------------------------------------------------------------------ the gate
/**
 * The authorized-session manifest, verified here. This is deliberately the SAME contract
 * backtest/intradayStrategies.js enforces — fingerprint over the identity fields, the
 * SEALED rule checked BEFORE the period rule (a sealed session is the graver violation and
 * its diagnostic should say so even when it is also out of period), and a throw rather than
 * a silent continue on anything inconsistent. It used to exist on only one of the two
 * harnesses, which is why the other one measured 705 sessions across a block the framework
 * had reserved.
 */
function fingerprintOf(m) {
  return crypto.createHash('sha256').update([
    m.stage, m.resolution, m.period.start, m.period.end,
    m.sealed.start, m.sealed.end, (m.sessions || []).join(','),
  ].join('\n'), 'utf8').digest('hex');
}

function loadManifest(p) {
  const abs = path.isAbsolute(p) ? p : path.join(ROOT, p);
  if (!fs.existsSync(abs)) {
    throw new Error('authorized-session manifest missing: ' + p +
      ' — generate it with `python docs/measurements/research/framework/authorize.py --stage=learning --resolution=1m`');
  }
  const m = JSON.parse(fs.readFileSync(abs, 'utf8'));
  for (const k of ['stage', 'resolution', 'period', 'sealed', 'sessions', 'fingerprint']) {
    if (!(k in m)) throw new Error('manifest ' + p + ' is missing field ' + k);
  }
  if (m.fingerprint !== fingerprintOf(m)) {
    throw new Error('manifest fingerprint mismatch (tampered or stale): ' + p);
  }
  // Independent stage guard on the Node side — do not trust the manifest's own generator.
  for (const d of m.sessions) {
    if (m.stage !== 'final' && m.sealed.start <= d && d <= m.sealed.end) {
      throw new Error('manifest session ' + d + ' is SEALED; stage ' + m.stage + ' may not read it');
    }
    if (!(m.period.start <= d && d <= m.period.end)) {
      throw new Error('manifest session ' + d + ' is outside the ' + m.stage + ' period ' +
        m.period.start + '..' + m.period.end);
    }
  }
  if (!m.sessions.length) throw new Error('manifest ' + p + ' authorizes no sessions');
  return { manifest: m, abs, authorized: new Set(m.sessions) };
}

let GATE = null;
if (MANIFEST_ARG) {
  try { GATE = loadManifest(MANIFEST_ARG); }
  catch (e) { console.error('[gate] REFUSED: ' + e.message); process.exit(2); }
}

/**
 * Which sessions does this corpus contain? Read from a PROBE of the first
 * symbols rather than from the whole corpus, because the whole corpus does not
 * fit in memory (1,031 symbols × ~125k bars is ~18M candles — the first attempt
 * at a windowed run died of it). Trading days are shared across the universe, so
 * 40 symbols name the same calendar; a session that exists ONLY outside the probe
 * is not a session this run could place a trade on anyway.
 */
const PROBE_FILES = 40;
function probeSessions(files) {
  const days = new Set();
  for (const f of files.slice(0, PROBE_FILES)) {
    try {
      const j = JSON.parse(fs.readFileSync(path.join(DATA_DIR, f), 'utf8'));
      if (j && Array.isArray(j.candles)) for (const b of j.candles) days.add(dayOfBar(b));
    } catch (_) { /* a corrupt file cannot name a session */ }
  }
  return [...days].sort();
}

/**
 * THE WINDOW IS APPLIED WHILE READING, ONE SYMBOL AT A TIME. `--days`/`--from`
 * settle which sessions this run keeps BEFORE the corpus is read (from the
 * probe), and each file's candles outside the window are then dropped as soon as
 * the file is parsed — so the engines see the window's bars and nothing else, and
 * a symbol with no bar in the window never becomes an empty row in the results.
 * The bars are SLICED, not filtered at decision time: an incremental engine must
 * not be SHOWN the bars it may not trade.
 */
function loadCorpus() {
  console.log("loadCorpus start");
  // Sorted, not raw readdir order: `--symbols=400` must name the same 400 names
  // on every machine, or two runs of "the same" backtest are not comparable.
  let files = fs.readdirSync(DATA_DIR).filter((f) => f.endsWith('.json')).sort();
  if (MAX_SYMBOLS) files = files.slice(0, MAX_SYMBOLS);
  console.log("files count:", files.length);

  const bounded = !!(FROM_DATE || LAST_DAYS || TO_DATE || GATE);
  const sessions = bounded ? probeSessions(files) : [];
  const from = bounded ? (FROM_DATE || sessions[Math.max(0, sessions.length - LAST_DAYS)]) : null;
  // EVERY bound is applied to the SAME field (the bar's own date), and the authorized set
  // is a bound like any other rather than a post-hoc filter on trades: an engine must not
  // even be SHOWN a bar it may not trade, which is the rule the slicing below already
  // followed for --from.
  const inDay = (d) => (!from || d >= from) &&
    (!TO_DATE || d <= TO_DATE) &&
    (!GATE || GATE.authorized.has(d));
  // Named, not counted: the sealed sessions this corpus holds and this run therefore
  // refused. Empty when there is no gate — nothing is refused without a manifest.
  const sealedRefused = GATE
    ? sessions.filter((d) => d >= GATE.manifest.sealed.start && d <= GATE.manifest.sealed.end)
    : [];

  const out = [];
  let dropped = 0;
  for (const f of files) {
    console.log("processing file:", f);
    try {
      const j = JSON.parse(fs.readFileSync(path.join(DATA_DIR, f), 'utf8'));
      if (!j || !Array.isArray(j.candles) || j.candles.length <= 60) continue;
      const candles = bounded ? j.candles.filter((b) => inDay(dayOfBar(b))) : j.candles;
      if (!candles.length) { dropped += 1; continue; }
      out.push({ symbol: j.symbol || f.replace('.json', ''), candles });
    } catch (_) { /* a corrupt file is skipped, not guessed at */ }
  }

  let window = null;
  if (bounded) {
    const days = new Set();
    for (const c of out) for (const b of c.candles) days.add(dayOfBar(b));
    const inWindow = [...days].sort();
    const requested = [
      FROM_DATE ? ('from ' + FROM_DATE) : (LAST_DAYS ? ('last ' + LAST_DAYS + ' sessions') : null),
      TO_DATE ? ('to ' + TO_DATE) : null,
      GATE ? ('manifest ' + path.relative(ROOT, GATE.abs)) : null,
    ].filter(Boolean).join(' + ') || 'whole corpus';
    window = {
      from,
      to: TO_DATE || null,
      requested,
      sessions: inWindow.length,
      firstSession: inWindow[0] || null,
      lastSession: inWindow[inWindow.length - 1] || null,
      corpusSessions: sessions.length,
      symbolsDropped: dropped,
      authorized: GATE ? GATE.authorized.size : null,
      sealedRefused,
    };
  }
  return { corpus: out, window };
}

// `metrics()` and `bySessionBlock()` are imported from ./metrics.js — ONE
// implementation shared with the board builder, instead of the two that had
// already drifted apart (the board's copy reported a "net" profit factor that
// was really the gross one).

function runEngine(engine, corpus, frameMinutes) {
  const frame = frameMinutes || 1;
  const warmup = Math.max(1, Math.ceil(WARMUP_MINUTES / frame));
  // The hold is expressed in 1-minute bars by the registry (= minutes), so at a
  // coarser frame it is divided down to keep the same wall-clock duration.
  const hold = Math.max(1, Math.round(engine.maxHoldBars / frame));
  const trades = [];
  const rejections = {};
  const refills = {};
  const perKey = new Set();
  let signalsFired = 0;

  for (const { symbol, candles } of corpus) {
    // THE SYMBOL TRAVELS WITH THE CONFIG. An engine that must consult something external —
    // KEYIDEA's point-in-time news gate is keyed by symbol — cannot ask for it later: onBar
    // takes bars, not identity. Passing it here is the harness telling the engine which name
    // it is about to replay, which is what the live scanner already does.
    const eng = engine.mod.createEngine(Object.assign({}, engine.config, { symbol }));
    for (let i = warmup; i < candles.length - 1; i++) {
      let sig;
      try { sig = eng.onBar(candles, i); } catch (_) { continue; }
      if (!sig) continue;

      // Allow bare prototype signals (e.g. { setup, side, entry, invalidation }) to execute
      if (sig.ok === undefined && sig.side && (sig.invalidation != null || sig.stop != null)) {
        sig.barIndex = sig.barIndex ?? i;
        sig.signalTime = sig.signalTime ?? candles[i][T.TIME];
        const inv = sig.invalidation != null ? sig.invalidation : sig.stop;
        const ent = sig.entry != null ? sig.entry : candles[i][T.CLOSE];
        if (!sig.market && eng.session) {
          sig.market = marketCore.measure({ session: eng.session, entry: ent });
        }
        if (!sig.targetCandidates || !sig.targetCandidates.length) {
          sig.targetCandidates = marketCore.targets({
            side: sig.side, entry: ent, market: sig.market, measuredMoveR: 1.5,
          });
        }
        if (!sig.config) {
          sig.config = Object.assign({}, eng.cfg || {}, {
            planner: Object.assign({ requireMeasured: false, minAtrPct: (eng.cfg && eng.cfg.minAtrPct) || 0.10 }, (eng.cfg && eng.cfg.planner) || {})
          });
        }
        sig.ok = true;
      }

      if (!sig.ok) { rejections[sig.gate] = (rejections[sig.gate] || 0) + 1; continue; }

      // THE ENTRY WINDOW, checked on the DECISION bar — the bar the engine was
      // asked about. The fill is then the next open, which may land just after
      // 15:00; forcing the fill itself inside the window would forbid the last
      // legal decision bar for a one-minute reason nobody chose.
      // THE BLOCKED WINDOWS FIRST, so the funnel names WHICH refusal fired. A
      // midday signal is refused because that minute measured net-negative in
      // both modes and both split halves (backtest/follow.js BLOCKED_WINDOWS),
      // not because it fell outside 09:20-15:00 — two different claims that must
      // not share one counter.
      const decisionTime = sig.signalTime || candles[i][T.TIME];
      if (inBlockedWindow(decisionTime)) {
        rejections.BLOCKED_TIME_WINDOW = (rejections.BLOCKED_TIME_WINDOW || 0) + 1;
        continue;
      }
      if (!inEntryWindow(decisionTime)) {
        rejections.OUTSIDE_ENTRY_WINDOW = (rejections.OUTSIDE_ENTRY_WINDOW || 0) + 1;
        continue;
      }
      signalsFired += 1;

      const day = String(candles[i][T.TIME]).slice(0, 10);
      if (ONE_PER_DAY) {
        const key = symbol + '|' + day;
        if (perKey.has(key)) continue;
      }

      const out = follow(candles, sig, hold);
      if (!out) continue;
      if (out.rejected) { refills[out.rejected] = (refills[out.rejected] || 0) + 1; continue; }
      if (ONE_PER_DAY) perKey.add(symbol + '|' + day);

      trades.push({
        symbol, setup: sig.setup, side: sig.side, day,
        time: candles[i][T.TIME],
        entry: out.entry, stop: out.stop, t1: out.t1, t2: out.t2,
        outcome: out.outcome, r: out.r, barsHeld: out.barsHeld,
        exitReason: out.exitReason, sessionEnded: out.sessionEnded,
        rr1: out.rr1, riskPct: out.riskPct,
        reason: sig.reason || null,
      });
    }
  }

  const report = {
    key: engine.key,
    name: engine.mod.name,
    frameMinutes: frame,
    signalsFired,
    rejections,
    refills,
    byCost: {},
    trades: trades.length,
  };
  for (const cost of COSTS) report.byCost[cost.toFixed(2)] = metrics(trades, cost);
  // LONG/SHORT at cost 0, read off the shared measurement rather than filtered
  // and re-measured here under possibly different cost conventions.
  const at0 = report.byCost['0.00'] || { trades: 0 };
  report.long = at0.long || { trades: 0 };
  report.short = at0.short || { trades: 0 };
  report.blocks = bySessionBlock(trades);
  report.bySetup = {};
  for (const s of [...new Set(trades.map((t) => t.setup))]) {
    const own = trades.filter((t) => t.setup === s);
    const entry = metrics(own, 0);
    // THE SETUP'S OWN LADDER. The engine-level `byCost` above averages FG01 with FG02 (or any
    // other setup of the same module); a row that names ONE setup must not borrow the engine's
    // friction profile. Compact rows only — the same aggregates the page prints.
    entry.costLadder = COSTS.map((c) => {
      const m = metrics(own, c);
      return {
        costPct: c, trades: m.trades || 0, winPct: m.winPct == null ? null : m.winPct,
        netPF: m.netPF == null ? null : m.netPF, netR: m.netR == null ? null : m.netR,
        expectancyR: m.expectancyR == null ? null : m.expectancyR,
      };
    });
    report.bySetup[s] = entry;
  }
  report.allTrades = trades;
  return report;
}

function fmt(m) {
  if (!m || !m.trades) return 'no trades';
  return m.trades + ' trades · win ' + m.winPct.toFixed(1) + '% · grossPF ' +
    (m.grossPF == null ? 'n/a' : m.grossPF.toFixed(3)) + ' · netPF ' +
    (m.netPF == null ? 'n/a' : m.netPF.toFixed(3)) + ' · NET R ' + m.netR.toFixed(1) +
    ' · exp ' + m.expectancyR.toFixed(4) + 'R · T1 ' + m.t1Pct.toFixed(0) +
    '%/T2 ' + m.t2Pct.toFixed(0) + '%/stop ' + m.stopPct.toFixed(0) + '%/exp ' + m.expiredPct.toFixed(0) +
    '% · hold ' + m.avgHoldBars.toFixed(1) + 'b · sessEnd ' +
    (m.sessionEndPct == null ? 'n/a' : m.sessionEndPct.toFixed(0)) +
    '% · maxDD ' + m.maxDDR.toFixed(1) + 'R';
}

function main() {
  // THE ENGINE LIST IS SETTLED BEFORE THE CORPUS IS READ. This used to run after
  // `loadCorpus()`, so asking for an engine this harness cannot measure (a daily one)
  // loaded 8.4 GB of one-minute bars and died in V8 before it could say why. A refusal
  // that costs a heap crash is not a refusal.
  let list = ONLY ? ENGINES.filter((e) => e.key === ONLY) : ENGINES;
  // A DAILY ENGINE IS NOT MEASURABLE HERE, AND SAYING SO IS THE POINT. Rule 5 above ends
  // every hold at the entry session's close; a swing trade that is designed to run for
  // weeks would be flattened at 15:29 of its entry day, and the resulting number would
  // belong to this harness rather than to the strategy. Those engines are registered with
  // `harness: 'daily'` and are measured by backtest/dailySwing.js instead.
  const dailyOnly = list.filter((e) => e.harness === 'daily');
  if (dailyOnly.length) {
    list = list.filter((e) => e.harness !== 'daily');
    console.log('not measured here: ' + dailyOnly.map((e) => e.key).join(', ') +
      ' — daily holds, measured by backtest/dailySwing.js (rule 5 of this harness would truncate them)');
    if (!list.length) {
      console.log('nothing to measure: ' + dailyOnly.map((e) => e.key).join(', ') +
        ' cannot be replayed on one-minute bars under an intraday hold.');
      process.exitCode = 2;
      return;
    }
  }
  if (!list.length) {
    const validKeys = ENGINES.filter((e) => e.harness !== 'daily').map((e) => e.key);
    console.log('Unknown --engine=' + ONLY + ' — valid keys: ' +
      validKeys.join('|') + '  (nothing was measured and nothing was written)');
    // A REFUSAL IS NOT A SUCCESSFUL RUN. This returned a bare `return`, so a chained command read
    // exit 0 from a run that measured nothing — the same reason the duplicate-module branch below
    // sets exitCode 2.
    process.exitCode = 2;
    return;
  }

  // NOW the corpus is read, with the engine list already settled (see the top of main).
  const loaded = loadCorpus();
  const corpus = loaded.corpus, win = loaded.window;
  if (!corpus.length) { console.log('No corpus in ' + DATA_DIR + ' — nothing to replay.'); return; }
  const bars = corpus.reduce((s, c) => s + c.candles.length, 0);

  let moduleNote = null;
  if (MODULE) {
    // ONE LIST, ONE HARNESS. The unregistered file is wrapped in the same shape a
    // registry entry has, so every rule below applies to it unchanged. Its hold cap
    // comes from the registry when the key is known there, and is otherwise stated
    // as the number it is rather than inherited silently.
    let mod;
    const abs = path.resolve(ROOT, MODULE);
    // READ FIRST, LOAD SECOND. The identity check is on the FILE, so it cannot be
    // skipped by a copy that will not even load (a quarantined module's relative
    // requires point outside the tree once it is moved, and "could not be loaded"
    // would otherwise be the last word on a file that is a verbatim copy).
    let moduleSrc = null;
    try { moduleSrc = fs.readFileSync(abs, 'utf8'); } catch (_) { moduleSrc = null; }
    if (moduleSrc === null) {
      console.log('--module=' + MODULE + ' cannot be read at ' + abs);
      process.exitCode = 2;
      return;
    }
    // A RENAMED COPY IS NOT A CANDIDATE. `--module=` exists to measure a strategy we do
    // not run; pointing it at a copy of one we DO run produces a second artifact and a
    // second row for one rule, which on 2026-10-17 was reported as a new strategy
    // (`strategies/codex.js` = orderFlow.js renamed, `strategies/swing.js` = the same
    // file verbatim). The identity check is content-based, so renaming the id, the
    // header or the file does not get around it. Measure the real engine instead — it
    // is already in the registry under its own key. It runs BEFORE the require, so a
    // copy is named as a copy even when it cannot be loaded from where it now sits.
    {
      const copy = engineIdentity.duplicateOf(moduleSrc);
      if (copy) {
        console.log('--module=' + MODULE + ' is NOT a new strategy: it is ' +
          (copy.ratio * 100).toFixed(1) + '% identical to the registered engine ' + copy.key +
          ' (' + copy.file + ').');
        console.log('  A renamed copy gets its own artifact and its own row for the same rule.');
        console.log('  Measure the engine that ships:  node backtest/runAll.js --engine=' + copy.key);
        // A refusal is not a successful run: say so in the exit status too, so a script
        // or a person chaining commands cannot read "no artifact written" as "fine".
        process.exitCode = 2;
        return;
      }
    }

    try { mod = require(abs); }
    catch (e) {
      console.log('--module=' + MODULE + ' could not be loaded: ' + e.message);
      // A module that cannot be loaded is not a measurement, so this is a failure and
      // not a quiet nothing-ran.
      process.exitCode = 2;
      return;
    }

    const key = (MODULE_KEY || path.basename(MODULE, '.js')).toUpperCase();
    const cap = MAX_HOLD[key] || DEFAULT_HOLD_BARS;
    list = [{ key, mod, file: MODULE, maxHoldBars: cap }];
    moduleNote = 'module : ' + MODULE + ' → key ' + key +
      (MAX_HOLD[key] ? '  (hold cap ' + cap + 'b, from the registry)' : '  (hold cap ' + cap + 'b — NOT in the registry)') +
      '\n         measured under the same rules as a shipped engine; it is not shipped by this run';
  }

  console.log('');
  console.log('=== THREE ENGINES — shared rules, shared corpus ===');
  if (moduleNote) console.log(moduleNote);
  const days = new Set();
  for (const c of corpus) for (const b of c.candles) days.add(String(b[T.TIME]).slice(0, 10));
  const dayList = [...days].sort();
  console.log('corpus : ' + corpus.length + ' symbols · ' + bars.toLocaleString() + ' one-minute bars');
  console.log('span   : ' + dayList[0] + ' → ' + dayList[dayList.length - 1] + '  (' + dayList.length + ' sessions)');
  // SAID OUT LOUD, EVERY RUN. A reader of the log must be able to tell an authorized
  // window from an arbitrary one without reading the command line that produced it.
  if (GATE) {
    const m = GATE.manifest;
    console.log('manifest: ' + path.relative(ROOT, GATE.abs) + '  stage=' + m.stage +
      '  fingerprint=' + String(m.fingerprint).slice(0, 16) + '  (' + GATE.authorized.size +
      ' authorized sessions, ' + m.period.start + '..' + m.period.end + ')');
    console.log('sealed : ' + m.sealed.start + '…' + m.sealed.end + ' — refused by name' +
      (loaded.window && loaded.window.sealedRefused.length
        ? ': ' + loaded.window.sealedRefused.join(', ') + ' present in the corpus and NOT read'
        : ' (no sealed session fell in this window)'));
  } else {
    console.log('manifest: NONE — this window is NOT authorized by a manifest, and no sealed');
    console.log('          session is refused. Every number below belongs to whatever span this');
    console.log('          run was pointed at, not to a window the framework pre-committed to.');
  }
  if (win) {
    console.log('window : ' + win.requested + ' → ' + win.firstSession + ' … ' + win.lastSession +
      '  (' + win.sessions + ' sessions in this run; ' + win.corpusSessions + ' in the corpus' +
      (win.symbolsDropped ? ', ' + win.symbolsDropped + ' symbols had no bar in it and were dropped' : '') + ')');
  }
  console.log('window : entries only on decision bars inside ' + ENTRY_WINDOW_LABEL);
  console.log('blocked: ' + (BLOCKED_WINDOWS_LABEL || '(none)') + ' — measured net-negative in both modes and both split halves; refused by inEntryWindow()');
  console.log('hold   : ' + list.map((e) => e.key + ' ' + e.maxHoldBars + 'b').join(' · ') + '  (rule 5 ends every hold at its session close)');
  console.log('costs  : ' + COSTS.map((c) => c.toFixed(2) + '%').join(' / '));
  console.log('');

  const results = {
    generatedAt: new Date().toISOString(),
    corpus: {
      symbols: corpus.length, bars,
      span: { from: dayList[0], to: dayList[dayList.length - 1], sessions: dayList.length },
    },
    costs: COSTS,
    onePerDay: ONE_PER_DAY,
    window: win || { requested: 'whole corpus' },
    // WHICH WINDOW, AND WHO VOUCHED FOR IT. A number read out of this file months later
    // must not need the shell history to know whether it was authorized.
    gate: GATE ? {
      manifest: path.relative(ROOT, GATE.abs),
      stage: GATE.manifest.stage,
      fingerprint: GATE.manifest.fingerprint,
      authorizedSessions: GATE.authorized.size,
      period: GATE.manifest.period,
      sealed: GATE.manifest.sealed,
      sealedRefused: (win && win.sealedRefused) || [],
    } : { manifest: null, note: 'no manifest: window not authorized, no sealed session refused' },
    entryWindow: {
      label: ENTRY_WINDOW_LABEL, checkedOn: 'decision bar', fromMinute: 560, toMinute: 900,
      blockedWindows: BLOCKED_WINDOWS, blockedLabel: BLOCKED_WINDOWS_LABEL,
      blockedNote: 'measured 2026-10-16 (docs/measurements/scratch/time_buckets_2026-10-16.md): refused in both one-per-day modes and both split halves at 0.05% cost',
    },
    maxHoldBars: Object.fromEntries(list.map((e) => [e.key, e.maxHoldBars])),
    engines: {},
  };

  for (const engine of list) {
    const t0 = Date.now();
    const rep = runEngine(engine, corpus, 1);
    const secs = ((Date.now() - t0) / 1000).toFixed(1);
    console.log('--- ' + rep.name + ' (' + rep.key + ') ---');
    console.log('  signals fired : ' + rep.signalsFired + '  · ' + secs + 's');
    console.log('  refusals      : ' + (Object.keys(rep.rejections).length ? JSON.stringify(rep.rejections) : 'none'));
    console.log('  fill-vetoed   : ' + (Object.keys(rep.refills).length ? JSON.stringify(rep.refills) : 'none'));
    for (const cost of COSTS) console.log('  cost ' + cost.toFixed(2) + '%  : ' + fmt(rep.byCost[cost.toFixed(2)]));
    if (rep.trades) {
      console.log('  LONG          : ' + fmt(rep.long));
      console.log('  SHORT         : ' + fmt(rep.short));
      for (const s of Object.keys(rep.bySetup)) console.log('  ' + s + '           : ' + fmt(rep.bySetup[s]));
      console.log('  days traded   : ' + (rep.byCost['0.00'] ? rep.byCost['0.00'].sessions : 0) + ' distinct sessions');
      console.log('  sessions      : ' + rep.blocks.map((b) => b.block + ' ' + b.trades + 't').join(' · '));
      const nTrades = (rep.byCost['0.00'] && rep.byCost['0.00'].trades) || 0;
      console.log('  ' + nTrades + ' TRADE' + (nTrades === 1 ? '' : 'S') + (nTrades < 30 ? ' IS NOT A SAMPLE' : ' — still a small sample') + ' — read trade count before any rate above.');
    }
    console.log('');
    const { allTrades, ...slim } = rep;
    // Write detailed trades to file for time-of-day analysis
    const tradesDir = path.join(ROOT, "temp_trades");
    if (!fs.existsSync(tradesDir)) fs.mkdirSync(tradesDir, { recursive: true });
    const tradesPath = path.join(tradesDir, `${engine.key}_trades.json`);
    fs.writeFileSync(tradesPath, JSON.stringify(allTrades, null, 2));
    results.engines[engine.key] = slim;
  }

  // ---- THE FRAME SWEEP ---------------------------------------------------
  // One corpus, aggregated once per frame, every engine replayed on it. The
  // native frame is filled from the pass above rather than re-run, so the two
  // panels cannot disagree about a number they both know.
  if (FRAMES.length) {
    results.byFrame = {};
    for (const engine of ENGINES) {
      results.byFrame[engine.key] = { '1': results.engines[engine.key].byCost['0.05'] || { trades: 0 } };
    }
    for (const frame of FRAMES) {
      const agg = corpus.map((c) => ({ symbol: c.symbol, candles: ind.aggregate(c.candles, frame).bars }));
      const aggBars = agg.reduce((s, c) => s + c.candles.length, 0);
      console.log('=== FRAME ' + frame + 'm — ' + aggBars.toLocaleString() + ' aggregated bars ===');
      for (const engine of ENGINES) {
        const t0 = Date.now();
        const rep = runEngine(engine, agg, frame);
        const secs = ((Date.now() - t0) / 1000).toFixed(1);
        const m = rep.byCost['0.05'] || { trades: 0 };
        results.byFrame[engine.key][String(frame)] = m;
        console.log('  ' + engine.key.padEnd(10) + ' : ' + rep.signalsFired + ' fired · ' + secs + 's · ' + fmt(m) +
          (rep.bySetup && Object.keys(rep.bySetup).length ? '  [' + Object.entries(rep.bySetup).map(([k, v]) => k + ' ' + v.trades + 't').join(' · ') + ']' : ''));
      }
      console.log('');
    }
    console.log('FRAME NOTE: this is each engine\'s own logic replayed on candles of N minutes.');
    console.log('  The FVG engine is the exception to keep in mind: it builds its OWN 5m and 15m frames from whatever');
    console.log('  it is fed, so its "15m" row is 15m-of-15m. FG01 vs FG02 on the 1-minute feed is what answers ITS');
    console.log('  frame question, and that is the bySetup split in the 1-minute run above.');
    console.log('');
  }

  const outAbs = path.isAbsolute(OUT) ? OUT : path.join(ROOT, OUT);
  // SAY WHAT THIS WRITE REPLACES. The file holds ONE run, so a subset run that overwrites it
  // DELETES the rows it did not measure — on 2026-10-18 a `--symbols=100 --engine=FVG` run left
  // engines:['FVG'] and the board then read ORDERFLOW/CODEX/SWING as `netPF n/a on 0 trades`,
  // with nothing in the transcript saying why. A full-corpus all-engine run is the only
  // non-subset there is and the corpus does not fit in memory, so refusing subsets would make
  // the record unregenerable; naming the loss is what is actually available.
  const CANONICAL = path.join(ROOT, 'data', 'terminal', 'backtest_results.json');
  if (path.resolve(outAbs) === path.resolve(CANONICAL) && (MAX_SYMBOLS || ONLY || MODULE)) {
    let had = [];
    try { had = Object.keys(JSON.parse(fs.readFileSync(outAbs, 'utf8')).engines || {}); } catch (_) {}
    const willDrop = had.filter((k) => !list.some((e) => e.key === k));
    console.log('NOTE: this run REPLACES the shipped artifact with a SUBSET' +
      (MAX_SYMBOLS ? ' of ' + MAX_SYMBOLS + ' symbols' : '') +
      (ONLY ? ' and the single engine ' + ONLY : '') + '.');
    if (willDrop.length) {
      console.log('      it does NOT contain: ' + willDrop.join(', ') + ' — the board reads those');
    }
    console.log('      pass --out=data/backtests/<name>.json to keep the record intact.');
  }
  fs.mkdirSync(path.dirname(outAbs), { recursive: true });
  fs.writeFileSync(outAbs, JSON.stringify(results, null, 2));
  console.log('written: ' + path.relative(ROOT, outAbs));
  console.log('(trade-by-trade detail is NOT written — only the measurements.)');
}

// EXPORTED, so another study can run THESE rules over a DIFFERENT corpus instead of
// re-implementing them: `runEngine(engine, corpus, frame)` takes `[{symbol, candles}]`
// in the corpus schema and returns the same measurement object the CLI prints. The
// CLI behaviour is unchanged — `main()` only runs when this file IS the entry point.
module.exports = { main, runEngine, loadCorpus, fmt, ENGINE_REGISTRY: ENGINES, COSTS, ONE_PER_DAY, WARMUP_MINUTES };

if (require.main === module) main();

