'use strict';

/**
 * backtest/printCalls.js — the individual CALLS, not the summary.
 *
 * Prints one row per trade the engine actually generated: company, decision day, entry day,
 * entry price, stop, target, where it exited and why. The point is to let a human look at the
 * names and see WHERE the logic is wrong — immediate stop-outs, stalled trades that never
 * move, targets that were never reachable.
 *
 * It also flags `LOOKAHEAD` on any row that only exists because the engine's score gate read
 * the next session's close (v2 does this). Those rows are marked, not hidden: they are the
 * calls the engine "would have made" with tomorrow's newspaper.
 *
 * USAGE
 *   node backtest/printCalls.js                  # 2026 calls, honest only
 *   node backtest/printCalls.js --year=2026 --all
 *   node backtest/printCalls.js --year=2025 --limit=40
 */

const fs = require('fs');
const path = require('path');
const S = require('./resistanceBreakoutStudy');

const ROOT = path.resolve(__dirname, '..');
const DAILY_DIR = path.join(ROOT, 'data', 'ohlcv_3y');
const UNIVERSE = path.join(ROOT, 'data', 'universe_filtered.json');

const argv = process.argv.slice(2);
const arg = (n, d) => {
  const hit = argv.find((a) => a.startsWith('--' + n + '='));
  return hit ? hit.split('=').slice(1).join('=') : d;
};

const YEAR = String(arg('year', '2026'));
const LIMIT = Number(arg('limit', 60)) || 60;
const SHOW_ALL = argv.includes('--all');
const TARGET = String(arg('target', 'R2'));
const OUT_MD = path.join(ROOT, 'data', 'backtests', 'breakout_calls_' + YEAR + '.md');
const OUT_CSV = path.join(ROOT, 'data', 'backtests', 'breakout_calls_' + YEAR + '.csv');

const f = (x, d = 2) => (Number.isFinite(x) ? x.toFixed(d) : '—');
const pad = (s, w) => String(s).padStart(w);
const lpad = (s, w) => String(s).padEnd(w);

// ---------------------------------------------------------------------------
const uni = JSON.parse(fs.readFileSync(UNIVERSE, 'utf8')).stocks.map((s) => s.symbol);
const data = [];
for (const symbol of uni) {
  const s = S.readSessions(path.join(DAILY_DIR, symbol + '.json'));
  if (s) data.push({ symbol, bars: S.enrich(s) });
}

const run = S.runWith('code', data, TARGET, {});
let trades = run.trades;
if (!SHOW_ALL) trades = trades.filter((t) => !t.lookahead);
trades = trades.filter((t) => t.entryDay.startsWith(YEAR));
trades.sort((a, b) => (a.entryDay < b.entryDay ? -1 : a.entryDay > b.entryDay ? 1 : 0));

/** why the trade went the way it did, in words a reader can act on */
function diagnosis(t) {
  if (t.outcome === 'STOP') {
    if (t.sessionsHeld <= 2) return 'stopped almost immediately — bought the top of the bar';
    if (t.sessionsHeld <= 5) return 'stopped within a week — no follow-through';
    return 'stopped later — drifted down into the stop';
  }
  if (t.outcome === 'TARGET') return 'reached target';
  if (t.outcome === 'TIME') {
    if (t.netR > 0.2) return 'time exit, small win — never reached target';
    if (t.netR > -0.2) return 'time exit, flat — went nowhere';
    return 'time exit, loss — stalled then bled';
  }
  return t.outcome;
}

function tableHeader() {
  return '  ' + lpad('company', 13) + lpad('decision', 12) + lpad('entry', 12) +
    pad('buy', 9) + pad('stop', 9) + pad('target', 9) + pad('exit', 9) +
    pad('days', 5) + pad('risk%', 7) + pad('R', 8) + '  why';
}

function tableRow(t, flag) {
  const d = diagnosis(t);
  return '  ' + lpad(t.symbol, 13) + lpad(t.decisionDay, 12) + lpad(t.entryDay, 12) +
    pad(f(t.entryPx), 9) + pad(f(t.stopPx), 9) + pad(f(t.targetPx), 9) + pad(f(t.exitPx), 9) +
    pad(t.sessionsHeld, 5) + pad(f(t.riskPct, 1), 7) + pad(f(t.netR, 2), 8) +
    '  ' + d + (flag ? '   [LOOKAHEAD]' : '');
}

// ---------------------------------------------------------------------------
const lines = [];
const say = (s = '') => { lines.push(s); console.log(s); };

say('='.repeat(126));
say('BREAKOUT CALLS — ' + YEAR + (SHOW_ALL ? ' (including lookahead rows)' : ' (honest: lookahead rows removed)'));
say('  engine   strategies/mine/resistanceBreakoutStrategy.js   target ' + TARGET + '   cost 41.56 bps');
say('  corpus   ' + data.length + ' NSE symbols, daily');
say('  entry    next session open after the signal bar closes    stop = engine\'s own (candle low / 1 ATR)');
say('='.repeat(126));

const wins = trades.filter((t) => t.netR > 0).length;
const stops = trades.filter((t) => t.outcome === 'STOP').length;
const targets = trades.filter((t) => t.outcome === 'TARGET').length;
const times = trades.filter((t) => t.outcome === 'TIME').length;
say('');
say('  ' + trades.length + ' calls in ' + YEAR + '   ·   ' + wins + ' profitable (' +
  f(trades.length ? wins / trades.length * 100 : 0, 1) + '%)   ·   ' +
  stops + ' stopped   ·   ' + targets + ' hit target   ·   ' + times + ' timed out');

// ---- the most recent calls, so the logic can be checked against the chart ----
const recent = trades.slice(-LIMIT);
say('');
say('THE MOST RECENT ' + recent.length + ' CALLS');
say(tableHeader());
for (const t of recent) say(tableRow(t, t.lookahead));

// ---- fastest failures: this is where the entry logic shows its flaw ----
const fastFail = trades.filter((t) => t.outcome === 'STOP' && t.sessionsHeld <= 3)
  .sort((a, b) => a.sessionsHeld - b.sessionsHeld).slice(0, 15);
if (fastFail.length) {
  say('');
  say('STOPPED WITHIN 3 SESSIONS — the entry is buying the top of the breakout bar');
  say(tableHeader());
  for (const t of fastFail) say(tableRow(t, t.lookahead));
}

// ---- stalled: never reached anything ----
const stalled = trades.filter((t) => t.outcome === 'TIME' && t.netR > -0.2 && t.netR < 0.2).slice(0, 15);
if (stalled.length) {
  say('');
  say('WENT NOWHERE FOR THE WHOLE HOLD — the breakout had no follow-through at all');
  say(tableHeader());
  for (const t of stalled) say(tableRow(t, t.lookahead));
}

// ---- worst and best ----
const worst = [...trades].sort((a, b) => a.netR - b.netR).slice(0, 12);
const best = [...trades].sort((a, b) => b.netR - a.netR).slice(0, 12);
say('');
say('WORST 12');
say(tableHeader());
for (const t of worst) say(tableRow(t, t.lookahead));
say('');
say('BEST 12');
say(tableHeader());
for (const t of best) say(tableRow(t, t.lookahead));

// ---- what the failures have in common ----
say('');
say('WHAT THE FAILURES SHARE');
const byHeld = {};
for (const t of trades) {
  const b = t.sessionsHeld <= 2 ? '1-2 sessions' : t.sessionsHeld <= 5 ? '3-5' :
    t.sessionsHeld <= 10 ? '6-10' : t.sessionsHeld <= 20 ? '11-20' : '21-30';
  byHeld[b] = byHeld[b] || { n: 0, r: 0, wins: 0 };
  byHeld[b].n += 1;
  byHeld[b].r += t.netR;
  if (t.netR > 0) byHeld[b].wins += 1;
}
say('  ' + lpad('held', 14) + pad('calls', 7) + pad('win%', 8) + pad('total R', 10) + pad('avg R', 9));
for (const k of ['1-2 sessions', '3-5', '6-10', '11-20', '21-30']) {
  const v = byHeld[k];
  if (!v) continue;
  say('  ' + lpad(k, 14) + pad(v.n, 7) + pad(f(v.wins / v.n * 100, 1), 8) +
    pad(f(v.r, 1), 10) + pad(f(v.r / v.n, 3), 9));
}

// ---- CSV for spreadsheet inspection ----
const csv = ['symbol,decision_day,entry_day,entry,stop,target,exit,outcome,sessions_held,risk_pct,net_R,lookahead'];
for (const t of trades) {
  csv.push([t.symbol, t.decisionDay, t.entryDay, f(t.entryPx), f(t.stopPx), f(t.targetPx),
    f(t.exitPx), t.outcome, t.sessionsHeld, f(t.riskPct, 2), f(t.netR, 3), t.lookahead ? 'yes' : 'no'].join(','));
}
fs.mkdirSync(path.dirname(OUT_CSV), { recursive: true });
fs.writeFileSync(OUT_CSV, csv.join('\n'));
fs.writeFileSync(OUT_MD, '# Breakout calls — ' + YEAR + '\n\n```\n' + lines.join('\n') + '\n```\n');
say('');
say('  written: ' + path.relative(ROOT, OUT_CSV) + '  (' + trades.length + ' rows)');
say('  written: ' + path.relative(ROOT, OUT_MD));
