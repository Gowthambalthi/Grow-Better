'use strict';

/**
 * research/i1Stages.js — READ-ONLY stage-2 diagnosis of I1_TREND_PULLBACK_CONTINUATION.
 *
 * NOT a strategy, NOT an optimizer. Follows ONE setup through
 *     CONTEXT → IMPULSE → CONTROLLED PULLBACK → RE-ACCELERATION → ENTRY
 * and measures forward expectancy at each stage, then conditionally on the
 * structural features that define a good pullback (depth, duration, orderliness,
 * distance from the prior extreme, re-acceleration, entry delay, volatility).
 *
 * 1m bars are CONTEXT/SETUP evidence only. The corpus has no sub-minute data, so
 * the 10s/20s trigger layer is NOT claimed to be validated here. This tool instead
 * measures what a sub-minute trigger would have to accomplish.
 *
 *   node research/i1Stages.js [--symbols=N] [--out=...]
 */

const fs = require('fs');
const path = require('path');

const { createOutcomeTracker } = require('../strategies/roc/outcomeTracker');
const { setupStats, byHour } = require('./structureMetrics');

const LABEL = 'I1 STAGE-2 DIAGNOSIS — INTRADAY (READ-ONLY)';
const EVIDENCE = '1m CORPUS (145 sessions) — NOT Phase 5A independent validation';

const K = Object.freeze({
  WARMUP: 65,
  CTX_BARS: 15, CTX_MIN: 0.30,
  TRIG_BARS: 3, PULL_MIN: 0.10,
  CHASE_DIST: 0.10,        // "too late": entry within this % of the prior extreme
  SMALL_IMPULSE: 0.30,
  FALSE_ADV_5B: 0.30,      // immediate 5-bar adverse move that marks a false start
  VOL_LOOK: 20,
  COOLDOWN_BARS: 5,
});

const OUTCOME = { horizonsMs: [60000, 300000, 900000, 1800000, 3600000], primaryHorizonMs: 1800000, riskPct: 0.20, costPct: 0.05, maxHoldMs: 3600000, targetR: 1.0 };

const BUCKETS = Object.freeze({
  impulseSize: [0.30, 0.50, 1.00, 2.00],
  pullbackDepth: [0.10, 0.20, 0.40, 0.80],
  pullbackBars: [1, 2, 4, 8],
  distExtreme: [0.00, 0.10, 0.30, 0.70],
  reAccel: [0.00, 0.05, 0.15, 0.40],
  entryDelayBars: [1, 2, 4, 8],
  volPct: [0.05, 0.10, 0.20, 0.50],
});

const ROOT = path.resolve(__dirname, '..');
const CORPUS = path.join(ROOT, 'data', 'ohlcv_1m');
const TERMINAL_DIR = path.join(ROOT, 'data', 'terminal');
const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };

function pct(a, b) { return ((a / b) - 1) * 100; }
function istToMs(s) { return Date.UTC(+s.slice(0, 4), +s.slice(5, 7) - 1, +s.slice(8, 10), +s.slice(11, 13), +s.slice(14, 16)) - 330 * 60000; }
function bucketOf(edges, v) { const a = Math.abs(Number(v) || 0); for (let i = edges.length - 1; i >= 0; i--) if (a >= edges[i]) return 'ge' + edges[i]; return 'lt' + edges[0]; }
function settleSymbol(tr, symbol) { const list = tr.pending.get(symbol); if (!list) return; for (const p of list.slice()) tr.observe(symbol, p.entry, p.entryTs + tr.config.maxHoldMs + 1); }

function main() {
  const files = fs.readdirSync(CORPUS).filter((f) => f.endsWith('.json'));
  const use = arg('symbols', null) ? files.slice(0, Number(arg('symbols'))) : files;

  const stages = { CONTEXT: [], PULLBACK: [], ENTRY: [] };
  const flags = {};
  for (const k of Object.keys(stages)) flags[k] = new Map();
  const stageRows = {};
  for (const k of Object.keys(stages)) stageRows[k] = [];

  const perDay = {};
  const funnel = { contexts: 0, pullbacks: 0, entries: 0, contextFailed: 0 };
  let symbolSessions = 0, bars = 0, symbolsUsed = 0;
  const sessions = new Set();

  for (const f of use) {
    let j; try { j = JSON.parse(fs.readFileSync(path.join(CORPUS, f), 'utf8')); } catch (_) { continue; }
    const candles = j.candles || [];
    if (candles.length < K.WARMUP) continue;
    symbolsUsed += 1;

    let curDay = null, c = [], h = [], l = [], ts = [];
    const flush = () => {
      if (!c.length) return;
      symbolSessions += 1; sessions.add(curDay);
      // FRESH per-session state and trackers — a symbol-session is an independent
      // observation. The per-symbol cooldown, the episode context and the outcome
      // must not cross the session boundary (the cooldown previously did: its key
      // omitted the day, so a late entry blocked the next session's open).
      const trackers = {};
      for (const k of Object.keys(stages)) trackers[k] = createOutcomeTracker(OUTCOME);
      let lastEntryTs = null;
      let ctx = null;   // { dir, ts, barIndex }
      for (let i = K.WARMUP; i < c.length; i++) {
        bars += 1;
        for (const k of Object.keys(stages)) trackers[k].observe(f, c[i], ts[i]);

        const p = c[i];
        const ret3 = pct(p, c[i - K.TRIG_BARS]);
        const ret5 = pct(p, c[i - 5]);
        const ret15 = pct(p, c[i - K.CTX_BARS]);
        const ret60 = pct(p, c[i - 60]);
        const prior3 = pct(c[i - K.TRIG_BARS], c[i - 2 * K.TRIG_BARS]);
        const upCtx = ret15 >= K.CTX_MIN && ret60 > 0;
        const dnCtx = ret15 <= -K.CTX_MIN && ret60 < 0;

        // distance from the prior extreme over the context window
        let hi = -Infinity, lo = Infinity;
        for (let k = Math.max(0, i - 60 + 1); k <= i; k++) { if (c[k] > hi) hi = c[k]; if (c[k] < lo) lo = c[k]; }
        const distFromHigh = pct(p, hi);
        const distFromLow = pct(p, lo);

        if (ctx == null) {
          if (upCtx || dnCtx) {
            ctx = { dir: upCtx ? 'UP' : 'DOWN', ts: ts[i], i };
            funnel.contexts += 1;
            const direction = upCtx ? 'BUY' : 'SELL';
            const key = f + '|' + ts[i];
            trackers.CONTEXT.register({ label: LABEL, hypothesis: 'REVERSAL', symbol: f, ts: ts[i], time: null, ltp: p, direction, display: direction === 'BUY' ? '🟢 BUY' : '🔴 SELL', roc10: ret3, roc20: ret15 });
            flags.CONTEXT.set(key, { impulseSize: Math.abs(ret15), direction, distExtreme: upCtx ? Math.abs(distFromHigh) : Math.abs(distFromLow), day: curDay });
          }
        } else {
          const dir = ctx.dir;
          const pullStart = dir === 'UP' ? (ret3 <= -K.PULL_MIN && ret5 < 0) : (ret3 >= K.PULL_MIN && ret5 > 0);
          if (ctx.pull == null && pullStart) {
            ctx.pull = { ts: ts[i], i, depth: Math.abs(ret3) };
            funnel.pullbacks += 1;
            const direction = dir === 'UP' ? 'BUY' : 'SELL';
            const key = f + '|' + ts[i];
            trackers.PULLBACK.register({ label: LABEL, hypothesis: 'REVERSAL', symbol: f, ts: ts[i], time: null, ltp: p, direction, display: direction === 'BUY' ? '🟢 BUY' : '🔴 SELL', roc10: ret3, roc20: ret15 });
            flags.PULLBACK.set(key, { pullbackDepth: Math.abs(ret3), impulseSize: Math.abs(ret15), direction, distExtreme: dir === 'UP' ? Math.abs(distFromHigh) : Math.abs(distFromLow), day: curDay });
          }

          const reaccel = dir === 'UP' ? (ret3 > prior3) : (ret3 < prior3);
          const entry = ctx.pull != null && reaccel && (dir === 'UP' ? ret3 > 0 : ret3 < 0);
          if (entry) {
            if (!(lastEntryTs != null && ts[i] - lastEntryTs < K.COOLDOWN_BARS * 60000)) {
              lastEntryTs = ts[i];
              // orderliness: worst single-bar adverse move during the pullback vs average bar
              let avgBar = 0, n = 0;
              for (let k = Math.max(0, i - K.VOL_LOOK); k < i; k++) { avgBar += (h[k] - l[k]); n += 1; }
              avgBar = n ? avgBar / n : 0;
              let worst = 0;
              for (let k = Math.max(0, ctx.pull.i); k <= i; k++) { const r = c[k] - c[k - 1]; if (r < worst) worst = r; }
              const volPct = avgBar / p * 100;
              const feat = {
                impulseSize: Math.abs(ret15),
                pullbackDepth: ctx.pull.depth,
                pullbackBars: i - ctx.pull.i,
                distExtreme: dir === 'UP' ? Math.abs(distFromHigh) : Math.abs(distFromLow),
                reAccel: Math.abs(ret3 - prior3),
                entryDelayBars: i - ctx.i,
                orderly: worst >= -1.5 * avgBar,
                volPct,
                direction: dir === 'UP' ? 'BUY' : 'SELL',
                day: curDay,
              };
              const direction = feat.direction;
              const key = f + '|' + ts[i];
              trackers.ENTRY.register({ label: LABEL, hypothesis: 'REVERSAL', symbol: f, ts: ts[i], time: null, ltp: p, direction, display: direction === 'BUY' ? '🟢 BUY' : '🔴 SELL', roc10: ret3, roc20: ret15 });
              flags.ENTRY.set(key, feat);
              funnel.entries += 1;
              perDay[curDay] = (perDay[curDay] || 0) + 1;
            }
            ctx = null;
          } else if (!(upCtx || dnCtx) || (dir === 'UP' ? !upCtx : !dnCtx)) {
            funnel.contextFailed += 1;
            ctx = null;
          }
        }
      }
      for (const k of Object.keys(stages)) settleSymbol(trackers[k], f);
      for (const k of Object.keys(stages)) for (const o of trackers[k].finalized) stageRows[k].push(Object.assign({}, o, flags[k].get(o.symbol + '|' + o.ts) || {}));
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

  // Deterministic row order (ts, then symbol) so every reported number is invariant
  // to the order files/sessions are processed in.
  for (const k of Object.keys(stages)) stageRows[k].sort((a, b) => a.ts - b.ts || (a.symbol < b.symbol ? -1 : a.symbol > b.symbol ? 1 : 0));
  const rowsOf = (k) => stageRows[k];
  const stageStats = {};
  for (const k of Object.keys(stages)) {
    const s = setupStats(rowsOf(k), OUTCOME);
    s.byHour = byHour(rowsOf(k));
    stageStats[k] = s;
  }

  const entries = rowsOf('ENTRY');
  const classes = { GOOD: [], TOO_LATE: [], TOO_SMALL: [], FALSE: [] };
  for (const r of entries) {
    const imm5 = r.movesByHorizon ? r.movesByHorizon[300000] : null;
    if ((r.distExtreme || 0) < K.CHASE_DIST) classes.TOO_LATE.push(r);
    else if ((r.impulseSize || 0) < K.SMALL_IMPULSE || (r.pullbackDepth || 0) < K.PULL_MIN) classes.TOO_SMALL.push(r);
    else if (imm5 != null && imm5 <= -K.FALSE_ADV_5B) classes.FALSE.push(r);
    else classes.GOOD.push(r);
  }
  const classStats = {};
  for (const k of Object.keys(classes)) classStats[k] = setupStats(classes[k], OUTCOME);

  const cond = {};
  for (const feat of Object.keys(BUCKETS)) {
    cond[feat] = {};
    for (const r of entries) {
      const b = bucketOf(BUCKETS[feat], r[feat]);
      if (!cond[feat][b]) cond[feat][b] = [];
      cond[feat][b].push(r);
    }
    for (const b of Object.keys(cond[feat])) cond[feat][b] = shortStat(cond[feat][b]);
  }
  const orderlySplit = { orderly: shortStat(entries.filter((r) => r.orderly)), violent: shortStat(entries.filter((r) => !r.orderly)) };
  const dirSplit = { long: shortStat(entries.filter((r) => r.direction === 'BUY')), short: shortStat(entries.filter((r) => r.direction === 'SELL')) };
  const oneBar = meanMove(entries, 60000), fiveBar = meanMove(entries, 300000);

  // per-day breakdown for the single-day-dependency gate
  const byDayStages = {};
  for (const k of Object.keys(stages)) {
    const g = {};
    for (const r of rowsOf(k)) { const d = r.day || '?'; (g[d] = g[d] || []).push(r); }
    byDayStages[k] = Object.fromEntries(Object.entries(g).sort().map(([d, rs]) => [d, shortStat(rs)]));
  }

  const report = {
    generatedAt: new Date().toISOString(), label: LABEL, evidence: EVIDENCE, readOnly: true,
    data: { symbols: symbolsUsed, symbolSessions, bars, sessions: sessions.size, perDay },
    constants: K, outcome: OUTCOME, funnel,
    stageStats: Object.fromEntries(Object.entries(stageStats).map(([k, v]) => [k, pick(v)])),
    classStats: Object.fromEntries(Object.entries(classStats).map(([k, v]) => [k, pick(v)])),
    conditional: cond, orderlySplit, dirSplit, byDayStages,
    triggerRequirement: { oneBarForwardPct: oneBar, fiveBarForwardPct: fiveBar, costPct: OUTCOME.costPct },
    leakageNote: 'FALSE and GOOD are separated using the post-entry 5-bar move, so they identify a management/invalidation need, not an entry rule.',
  };
  const outAbs = path.resolve(arg('out', path.join(TERMINAL_DIR, 'i1-stage-diagnosis.json')));
  fs.mkdirSync(path.dirname(outAbs), { recursive: true });
  fs.writeFileSync(outAbs, JSON.stringify(report, null, 2));

  console.log('');
  console.log('=== ' + LABEL + ' ===');
  console.log('symbols ' + symbolsUsed + ' · symbol-sessions ' + symbolSessions + ' · bars ' + bars + ' · sessions ' + sessions.size);
  console.log('funnel:', JSON.stringify(funnel));
  console.log('');
  console.log('  STAGE forward expectancy (same setups):');
  console.log('    stage      n       win%    grossPF  netPF   expR    netExpR   1m move   5m move');
  for (const k of ['CONTEXT', 'PULLBACK', 'ENTRY']) {
    const s = stageStats[k];
    console.log('    ' + k.padEnd(9) + String(s.trades).padStart(6) + '  ' + fpct(s.winRate).padStart(6) + '  ' + fpf(s.grossPF).padStart(6) + '  ' + fpf(s.netPF).padStart(6) + '  ' + fnum(s.expectancyR).padStart(7) + '  ' + fnum(s.netExpectancyR).padStart(7) + '  ' + fnum(meanMove(rowsOf(k), 60000), 4).padStart(7) + '  ' + fnum(meanMove(rowsOf(k), 300000), 4).padStart(7));
  }
  console.log('');
  console.log('  CLASSIFICATION of ENTRY (n share win% grossPF netPF expR netExpR):');
  const tot = entries.length;
  for (const k of Object.keys(classes)) {
    const s = classStats[k];
    console.log('    ' + k.padEnd(10) + String(s.trades).padStart(6) + ' ' + fpct(tot ? s.trades / tot : null).padStart(6) + ' ' + fpct(s.winRate).padStart(6) + ' ' + fpf(s.grossPF).padStart(6) + ' ' + fpf(s.netPF).padStart(6) + ' ' + fnum(s.expectancyR).padStart(7) + ' ' + fnum(s.netExpectancyR).padStart(7));
  }
  console.log('');
  console.log('  CONDITIONAL netExpR at ENTRY (n / netExpR):');
  for (const feat of Object.keys(BUCKETS)) {
    console.log('    ' + feat.padEnd(14) + Object.keys(cond[feat]).sort().map((b) => b + ': ' + cond[feat][b].n + '/' + fnum(cond[feat][b].netExpectancyR)).join('  '));
  }
  console.log('');
  console.log('  orderly pullback: n=' + orderlySplit.orderly.n + ' netExpR ' + fnum(orderlySplit.orderly.netExpectancyR) +
    ' | violent: n=' + orderlySplit.violent.n + ' netExpR ' + fnum(orderlySplit.violent.netExpectancyR));
  console.log('  long: n=' + dirSplit.long.n + ' netExpR ' + fnum(dirSplit.long.netExpectancyR) +
    ' | short: n=' + dirSplit.short.n + ' netExpR ' + fnum(dirSplit.short.netExpectancyR));
  console.log('  trigger requirement: mean 1m forward ' + fnum(oneBar, 4) + '% · mean 5m forward ' + fnum(fiveBar, 4) + '% · cost ' + OUTCOME.costPct + '%');
  console.log('');
  console.log('  PER-DAY netExpR (single-day-dependency gate):');
  for (const k of Object.keys(byDayStages)) {
    const ds = Object.keys(byDayStages[k]);
    const show = ds.length > 8 ? ds.filter((_, idx) => idx % Math.ceil(ds.length / 8) === 0) : ds;
    console.log('    ' + k.padEnd(10) + show.map((d) => d.slice(5) + ': ' + byDayStages[k][d].n + '/' + fnum(byDayStages[k][d].netExpectancyR)).join('  '));
  }
  console.log('');
  console.log('written: ' + path.relative(ROOT, outAbs));
  return report;
}

function shortStat(rows) { return { n: rows.length, winRate: rows.length ? rows.filter((r) => r.win).length / rows.length : null, expectancyR: rows.length ? rows.reduce((s, r) => s + r.r, 0) / rows.length : null, netExpectancyR: rows.length ? rows.reduce((s, r) => s + r.netR, 0) / rows.length : null }; }
function pick(s) { return { trades: s.trades, winRate: s.winRate, grossPF: s.grossPF, netPF: s.netPF, expectancyR: s.expectancyR, netExpectancyR: s.netExpectancyR, avgMFE: s.avgMFE, avgMAE: s.avgMAE, maxAdversePct: s.maxAdversePct, maxDrawdownRPerTrade: s.maxDrawdownRPerTrade, lateShare: s.lateShare, setupFrequencyPerSymbolSession: s.setupFrequencyPerSymbolSession }; }
function meanMove(rows, ms) { const v = rows.map((r) => r.movesByHorizon && r.movesByHorizon[ms]).filter((x) => x != null && isFinite(x)); return v.length ? v.reduce((s, x) => s + x, 0) / v.length : null; }
function fnum(x, d) { return x == null ? 'n/a' : Number(x).toFixed(d == null ? 3 : d); }
function fpct(x) { return x == null ? 'n/a' : (x * 100).toFixed(1) + '%'; }
function fpf(x) { return x == null ? 'n/a' : (isFinite(x) ? x.toFixed(2) : 'inf'); }

if (require.main === module) { try { main(); } catch (e) { console.error(e); process.exit(1); } }
module.exports = { main, LABEL, K };
