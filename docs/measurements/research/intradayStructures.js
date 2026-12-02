'use strict';

/**
 * research/intradayStructures.js — READ-ONLY setup discovery on the 1-minute corpus.
 *
 * NOT a strategy. It classifies each moment by the shape of the preceding path
 * (context → setup → trigger) and measures what price did next, so structures can
 * be ranked by evidence. It uses the SAME outcome tracker and SAME cost model.
 * No orders, no scores, no indicator voting.
 *
 * Higher-timeframe CONTEXT is computed as rolling windows over 1m closes
 * (15-bar ≈ 15m, 60-bar ≈ 60m), so there is no separate aggregation to drift.
 * NOTE: the corpus has no sub-minute data, so the tightest available trigger is
 * 1m; the 10s/20s trigger layer exists only in the four tick tapes.
 *
 * Five explicit archetypes:
 *   I1 TREND_PULLBACK_CONTINUATION  context trend → controlled pullback → re-acceleration
 *   I2 EXTENSION_REVERSAL           context trend → large extension → deceleration → reversal
 *   I3 COMPRESSION_EXPANSION        tight range → expansion bar → breakout
 *   I4 FAILED_BREAKOUT_REVERSAL     new 20-bar extreme → fails back through it
 *   I5 EXTENDED_NO_CHASE            aligned extended move at the extreme (CHASE control)
 *
 * All thresholds are PRE-DECLARED and fixed. Nothing is tuned here.
 */

const fs = require('fs');
const path = require('path');

const { createOutcomeTracker } = require('../strategies/roc/outcomeTracker');
const { setupStats, byHour } = require('./structureMetrics');

const LABEL = 'SETUP STRUCTURE STUDY — INTRADAY (READ-ONLY)';
const EVIDENCE = '1m CORPUS (145 sessions) — NOT Phase 5A independent validation';

const K = Object.freeze({
  WARMUP: 65,
  CTX_BARS: 15, CTX_MIN: 0.30,          // context trend (15m) minimum
  EXT_BARS: 15, EXT_MIN: 1.00,          // big extension (15m)
  TRIG_BARS: 3,                          // setup/trigger window
  PULL_MIN: 0.10,                        // minimum pullback
  COMP_LOOK: 15, COMP_BASE: 45, COMP_RATIO: 0.5, COMP_MAX: 0.90,   // compression range %
  BREAK_LOOK: 15, EXPAND_MULT: 1.5,      // expansion bar vs average bar range
  FAIL_LOOK: 20, FAIL_RECENT: 3, FAIL_MIN: 0.20,
  AT_EXTREME_PCT: 0.10,
  COOLDOWN_BARS: 5,                      // per symbol, per archetype
});

const ARCH = ['I1_TREND_PULLBACK_CONTINUATION', 'I2_EXTENSION_REVERSAL', 'I3_COMPRESSION_EXPANSION', 'I4_FAILED_BREAKOUT_REVERSAL', 'I5_EXTENDED_NO_CHASE'];

const ROOT = path.resolve(__dirname, '..');
const CORPUS = path.join(ROOT, 'data', 'ohlcv_1m');
const TERMINAL_DIR = path.join(ROOT, 'data', 'terminal');

const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };

const OUTCOME = { horizonsMs: [300000, 900000, 1800000, 3600000], primaryHorizonMs: 1800000, riskPct: 0.20, costPct: 0.05, maxHoldMs: 3600000, targetR: 1.0 };

function pct(a, b) { return ((a / b) - 1) * 100; }
function istToMs(s) {
  const y = +s.slice(0, 4), m = +s.slice(5, 7), d = +s.slice(8, 10);
  const H = +s.slice(11, 13), M = +s.slice(14, 16);
  return Date.UTC(y, m - 1, d, H, M) - 330 * 60000;
}
function maxRange(highs, lows, i, n) {
  let hi = -Infinity, lo = Infinity;
  for (let k = i - n + 1; k <= i; k++) { if (k < 0) continue; if (highs[k] > hi) hi = highs[k]; if (lows[k] < lo) lo = lows[k]; }
  return { hi, lo, range: hi - lo };
}

function detect(c, h, l, i) {
  const p = c[i];
  const ret3 = pct(p, c[i - K.TRIG_BARS]);
  const ret5 = pct(p, c[i - 5]);
  const ret15 = pct(p, c[i - K.CTX_BARS]);
  const ret60 = pct(p, c[i - 60]);
  const prior3 = pct(c[i - K.TRIG_BARS], c[i - 2 * K.TRIG_BARS]);
  const rComp = maxRange(h, l, i, K.COMP_LOOK);
  const rBase = maxRange(h, l, i, K.COMP_BASE);
  const rCompPct = rComp.range / p * 100;
  const rBasePct = rBase.range / p * 100;
  const range15 = maxRange(h, l, i, K.COMP_LOOK);
  const box = maxRange(h, l, i - 1, K.BREAK_LOOK);
  const barRange = h[i] - l[i];
  const avgBar = maxRange(h, l, i, K.COMP_LOOK).range / K.COMP_LOOK;
  const out = [];

  // ---------------- I1 TREND_PULLBACK_CONTINUATION ----------------
  if (ret15 >= K.CTX_MIN && ret60 > 0 && ret3 <= -K.PULL_MIN && ret5 < 0 && ret3 > prior3) {
    out.push({ arch: ARCH[0], direction: 'BUY', late: nearExtreme(c, i, p, 60, 'up'), note: 'up context, controlled pullback, re-accelerating', roc10: ret3, roc20: ret15 });
  } else if (ret15 <= -K.CTX_MIN && ret60 < 0 && ret3 >= K.PULL_MIN && ret5 > 0 && ret3 < prior3) {
    out.push({ arch: ARCH[0], direction: 'SELL', late: nearExtreme(c, i, p, 60, 'down'), note: 'down context, controlled pullback, re-accelerating', roc10: ret3, roc20: ret15 });
  }

  // ---------------- I2 EXTENSION_REVERSAL ----------------
  if (ret15 >= K.EXT_MIN && prior3 > 0 && ret3 < prior3 && ret3 <= 0) {
    out.push({ arch: ARCH[1], direction: 'SELL', late: Math.abs(ret3) >= 0.5 * Math.abs(ret15), note: 'large up extension decelerating, short return turned down', roc10: ret3, roc20: ret15 });
  } else if (ret15 <= -K.EXT_MIN && prior3 < 0 && ret3 > prior3 && ret3 >= 0) {
    out.push({ arch: ARCH[1], direction: 'BUY', late: Math.abs(ret3) >= 0.5 * Math.abs(ret15), note: 'large down extension decelerating, short return turned up', roc10: ret3, roc20: ret15 });
  }

  // ---------------- I3 COMPRESSION_EXPANSION ----------------
  if (rCompPct <= K.COMP_RATIO * rBasePct && rCompPct <= K.COMP_MAX && i >= K.COMP_BASE) {
    const brokeUp = p > box.hi && barRange >= K.EXPAND_MULT * avgBar;
    const brokeDn = p < box.lo && barRange >= K.EXPAND_MULT * avgBar;
    if (brokeUp) out.push({ arch: ARCH[2], direction: 'BUY', late: pct(p, box.hi) >= 2 * K.COMP_MAX, note: 'tight range then upward expansion above the box', roc10: ret3, roc20: ret15 });
    else if (brokeDn) out.push({ arch: ARCH[2], direction: 'SELL', late: pct(p, box.lo) <= -2 * K.COMP_MAX, note: 'tight range then downward expansion below the box', roc10: ret3, roc20: ret15 });
  }

  // ---------------- I4 FAILED_BREAKOUT_REVERSAL ----------------
  if (i >= K.FAIL_LOOK) {
    let hi = -Infinity, hiAt = -1, lo = Infinity, loAt = -1;
    for (let k = i - K.FAIL_LOOK + 1; k <= i; k++) { if (c[k] > hi) { hi = c[k]; hiAt = k; } if (c[k] < lo) { lo = c[k]; loAt = k; } }
    const recentHigh = (i - hiAt) < K.FAIL_RECENT;
    const recentLow = (i - loAt) < K.FAIL_RECENT;
    if (recentHigh && pct(p, hi) <= -K.FAIL_MIN) {
      out.push({ arch: ARCH[3], direction: 'SELL', late: pct(p, hi) <= -2 * K.FAIL_MIN, note: 'new 20-bar high failed back below it', roc10: ret3, roc20: ret15 });
    } else if (recentLow && pct(p, lo) >= K.FAIL_MIN) {
      out.push({ arch: ARCH[3], direction: 'BUY', late: pct(p, lo) >= 2 * K.FAIL_MIN, note: 'new 20-bar low failed back above it', roc10: ret3, roc20: ret15 });
    }
  }

  // ---------------- I5 EXTENDED_NO_CHASE (control) ----------------
  if (ret15 >= K.EXT_MIN && ret5 > 0 && ret60 > 0 && nearExtreme(c, i, p, 60, 'up')) {
    out.push({ arch: ARCH[4], direction: 'BUY', late: true, note: 'aligned up move already at the 60-bar extreme (chase)', roc10: ret3, roc20: ret15 });
  } else if (ret15 <= -K.EXT_MIN && ret5 < 0 && ret60 < 0 && nearExtreme(c, i, p, 60, 'down')) {
    out.push({ arch: ARCH[4], direction: 'SELL', late: true, note: 'aligned down move already at the 60-bar extreme (chase)', roc10: ret3, roc20: ret15 });
  }

  return out;
}

function nearExtreme(c, i, p, n, side) {
  let hi = -Infinity, lo = Infinity;
  for (let k = Math.max(0, i - n + 1); k <= i; k++) { if (c[k] > hi) hi = c[k]; if (c[k] < lo) lo = c[k]; }
  if (side === 'up') return pct(p, hi) >= -K.AT_EXTREME_PCT;
  return pct(p, lo) <= K.AT_EXTREME_PCT;
}

function settleSymbol(tracker, symbol) {
  const list = tracker.pending.get(symbol);
  if (!list) return;
  for (const p of list.slice()) tracker.observe(symbol, p.entry, p.entryTs + tracker.config.maxHoldMs + 1);
}

function main() {
  const files = fs.readdirSync(CORPUS).filter((f) => f.endsWith('.json'));
  const limit = arg('symbols', null) ? Number(arg('symbols')) : files.length;
  const use = files.slice(0, limit);

  const trackers = {};
  const flags = {};
  const perDayFires = {};
  for (const a of ARCH) { trackers[a] = createOutcomeTracker(OUTCOME); flags[a] = new Map(); perDayFires[a] = {}; }

  let symbolSessions = 0, barsScanned = 0, symbolsUsed = 0;
  const sessionsSeen = new Set();
  const cd = new Map();   // f|archetype -> last entry ts

  for (const f of use) {
    let j;
    try { j = JSON.parse(fs.readFileSync(path.join(CORPUS, f), 'utf8')); } catch (_) { continue; }
    const candles = j.candles || [];
    if (candles.length < K.WARMUP) continue;
    symbolsUsed += 1;

    // split into sessions (no cross-day holds / no cross-day state)
    let curDay = null, c = [], h = [], l = [], ts = [];
    const flush = () => {
      if (!c.length) return;
      symbolSessions += 1;
      sessionsSeen.add(curDay);
      const fire = {};
      for (let i = K.WARMUP; i < c.length; i++) {
        barsScanned += 1;
        for (const a of ARCH) trackers[a].observe(f, c[i], ts[i]);
        for (const hit of detect(c, h, l, i)) {
          const key = hit.arch;
          // per symbol, per archetype cooldown so one structure episode is one entry
          const cdk = f + '|' + key;
          const lastTs = cd.get(cdk);
          if (lastTs != null && ts[i] - lastTs < K.COOLDOWN_BARS * 60000) continue;
          cd.set(cdk, ts[i]);
          fire[key] = (fire[key] || 0) + 1;
          trackers[key].register({
            label: LABEL, hypothesis: 'REVERSAL', symbol: f, ts: ts[i], time: null,
            ltp: c[i], direction: hit.direction,
            display: hit.direction === 'BUY' ? '🟢 BUY' : '🔴 SELL',
            roc10: hit.roc10, roc20: hit.roc20,
          });
          flags[key].set(f + '|' + ts[i], { late: hit.late === true, note: hit.note });
          perDayFires[key][curDay] = (perDayFires[key][curDay] || 0) + 1;
        }
      }
      for (const a of ARCH) settleSymbol(trackers[a], f);
      c = []; h = []; l = []; ts = [];
    };

    for (const bar of candles) {
      const day = String(bar[0]).slice(0, 10);
      if (curDay != null && day !== curDay) flush();
      curDay = day;
      c.push(bar[4]); h.push(bar[2]); l.push(bar[3]); ts.push(istToMs(bar[0]));
    }
    flush();
  }

  const sessions = sessionsSeen.size;
  const results = {};
  for (const a of ARCH) {
    const rows = trackers[a].finalized.map((o) => Object.assign({}, o, flags[a].get(o.symbol + '|' + o.ts) || {}));
    const st = setupStats(rows, OUTCOME);
    st.perSession = perDayFires[a];
    st.byHour = byHour(rows);
    st.setupFrequencyPerSymbolSession = symbolSessions ? rows.length / symbolSessions : null;
    results[a] = st;
  }
  const ranked = ARCH.slice().sort((a, b) => (results[b].netExpectancyR || -9) - (results[a].netExpectancyR || -9));

  console.log('');
  console.log('=== ' + LABEL + ' ===');
  console.log('evidence : ' + EVIDENCE);
  console.log('symbols  : ' + symbolsUsed + ' · symbol-sessions ' + symbolSessions + ' · 1m bars scanned ' + barsScanned);
  console.log('sessions : ' + sessions + ' distinct');
  console.log('outcome  : risk ' + OUTCOME.riskPct + '% · cost ' + OUTCOME.costPct + '% · horizons 5m/15m/30m/60m');
  console.log('');
  console.log('  archetype                        trades   win%   grossPF  netPF   expR    netExpR  maxDD    late%   freq/ss');
  for (const a of ranked) {
    const r = results[a];
    console.log('  ' + a.padEnd(31) + String(r.trades).padStart(7) + '  ' + fpct(r.winRate).padStart(6) +
      '  ' + fpf(r.grossPF).padStart(6) + '  ' + fpf(r.netPF).padStart(6) +
      '  ' + fnum(r.expectancyR).padStart(7) + '  ' + fnum(r.netExpectancyR).padStart(7) +
      '  ' + fnum(r.maxDrawdownR, 0).padStart(7) + '  ' + fpct(r.lateShare).padStart(5) +
      '  ' + fnum(r.setupFrequencyPerSymbolSession, 3).padStart(7));
  }

  const outAbs = path.resolve(arg('out', path.join(TERMINAL_DIR, 'setup-study-intraday.json')));
  fs.mkdirSync(path.dirname(outAbs), { recursive: true });
  fs.writeFileSync(outAbs, JSON.stringify({
    generatedAt: new Date().toISOString(),
    label: LABEL, evidence: EVIDENCE, readOnly: true,
    data: { kind: '1m-bars', symbols: symbolsUsed, symbolSessions, barsScanned, sessions },
    constants: K, outcome: OUTCOME, results, ranked,
  }, null, 2));
  console.log('');
  console.log('written: ' + path.relative(ROOT, outAbs));
  return { results, ranked };
}

function fnum(x, d) { return x == null ? 'n/a' : Number(x).toFixed(d == null ? 3 : d); }
function fpct(x) { return x == null ? 'n/a' : (x * 100).toFixed(1) + '%'; }
function fpf(x) { return x == null ? 'n/a' : (isFinite(x) ? x.toFixed(2) : 'inf'); }

if (require.main === module) { try { main(); } catch (e) { console.error(e); process.exit(1); } }

module.exports = { main, detect, ARCH, K, LABEL };
