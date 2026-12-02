'use strict';

/**
 * scripts/reportBacktests.js — ONE table per engine, and one for the book.
 *
 * WHAT IT READS. Two artifacts, because the two families of strategy are measured
 * by two harnesses and neither may borrow the other's numbers:
 *
 *   data/backtests/overall_120.json        intraday engines, backtest/runAll.js
 *   data/backtests/daily_swing_results.json daily engines, backtest/dailySwing.js
 *
 * WHY A POOLED ROW AT ALL. Per-engine numbers answer "is this engine real"; a
 * pooled row answers "if all of them ran at once, would the book have made money".
 * They are different questions and a page that prints only the first lets a
 * portfolio of losers look like a list of respectable PFs. The pooled figure here
 * is a simple sum of R, costed at the same toll, WITH NO POSITION-SIZE OR
 * CONCURRENCY MODEL — it is the book's total, not a claim about a funded account.
 *
 * USAGE: node scripts/reportBacktests.js [--intraday=path] [--daily=path] [--out=path]
 */

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const argv = process.argv.slice(2);
const arg = (name, dflt) => {
  const hit = argv.find((a) => a.startsWith('--' + name + '='));
  return hit ? hit.split('=')[1] : dflt;
};

const INTRADAY = path.join(ROOT, arg('intraday', 'data/backtests/overall_120.json'));
const DAILY = path.join(ROOT, arg('daily', 'data/backtests/daily_swing_results.json'));
const OUT = path.join(ROOT, arg('out', 'docs/BACKTEST-ALL-ENGINES-2026-10-31.md'));

/** The repo's own rule for a rule that may speak. */
const RULE = { minNetPF: 1.5, minTrades: 30, toll: 12.5 };

const readJson = (p) => {
  try { return JSON.parse(fs.readFileSync(p, 'utf8')); } catch (_) { return null; }
};

const f = (n, dp = 2) => (n == null || !isFinite(n) ? '—' : Number(n).toFixed(dp));

/** `metrics()` inside byCost is keyed by cost with two decimals; find the nearest to the toll. */
function metricsAt(engine, costPct) {
  const keys = Object.keys(engine.byCost || {});
  if (!keys.length) return null;
  let best = keys[0];
  for (const k of keys) if (Math.abs(Number(k) - costPct) < Math.abs(Number(best) - costPct)) best = k;
  return { costPct: Number(best), m: engine.byCost[best] };
}

function verdict(netPF, trades) {
  if (netPF == null || !trades) return 'no trades — nothing proved';
  if (trades < RULE.minTrades) return 'below the ' + RULE.minTrades + '-trade floor (n=' + trades + ')';
  if (netPF >= RULE.minNetPF) return 'clears PF ' + RULE.minNetPF;
  return 'fails PF ' + RULE.minNetPF + ' (measured ' + f(netPF) + ')';
}

/**
 * The verdict when the toll falls BETWEEN two measured levels.
 *
 * The ladder is 0 / 0.02 / 0.05 / 0.10 / 0.15 %; the measured toll is 12.5 bps = 0.125%,
 * which is not on it. Calling that "clears 1.5" because 0.10% does would be interpolating
 * in the flattering direction, so the row reports the bracket and says where it sits.
 */
function bracketedVerdict(atLo, atHi, trades) {
  if (trades == null || !trades) return 'no trades — nothing proved';
  if (trades < RULE.minTrades) return 'below the ' + RULE.minTrades + '-trade floor (n=' + trades + ')';
  const lo = atLo == null ? null : atLo >= RULE.minNetPF;
  const hi = atHi == null ? null : atHi >= RULE.minNetPF;
  if (lo && hi) return 'clears PF ' + RULE.minNetPF + ' at the toll';
  if (!lo && !hi) return 'fails PF ' + RULE.minNetPF + ' (' + f(atHi) + ' at 0.15%)';
  return 'STRADDLES the ' + RULE.minNetPF + ' floor: passes at 0.10%, fails at 0.15%, toll is 0.125%';
}

function main() {
  const intraday = readJson(INTRADAY);
  const dailyRes = readJson(DAILY);
  const lines = [];

  lines.push('# Every engine, separately, and the book as a whole');
  lines.push('');
  lines.push('Generated ' + new Date().toISOString() + ' by `scripts/reportBacktests.js`.');
  lines.push('');
  lines.push('Two harnesses, because the two families obey different holding rules: `backtest/runAll.js`');
  lines.push('closes every hold at the entry session\'s own close (rule 5) and measures the intraday');
  lines.push('engines; `backtest/dailySwing.js` holds across sessions and measures the daily ones.');
  lines.push('Neither harness\'s numbers are used for the other family, and the toll is charged ONCE per');
  lines.push('round trip (' + RULE.toll + ' bps) in both.');
  lines.push('');

  // ---------------------------------------------------------------- intraday
  lines.push('## Intraday engines — `backtest/runAll.js`');
  lines.push('');
  if (!intraday) {
    lines.push('_No artifact at `' + path.relative(ROOT, INTRADAY) + '` — this section is empty, not zero._');
  } else {
    const corpus = intraday.corpus || {};
    const span = corpus.span || {};
    lines.push('Corpus: **' + (corpus.symbols || '?') + ' symbols**, ' + (corpus.bars || '?') + ' one-minute bars, span `' +
      (span.from || '—') + ' → ' + (span.to || '—') + '` (' + (span.sessions || '?') + ' sessions).');
    lines.push('Hold caps from the registry; rule 5 ends every hold at its entry session\'s close.');
    lines.push('');
    lines.push('| engine | trades | win% | netPF @0 | netPF @0.05% | netPF @0.10% | netPF @0.15% | netR @0.10% | verdict |');
    lines.push('| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |');
    // pooling needs positive and negative R separately; PF and netR determine both when PF ≠ 1
    const unpool = (m) => {
      if (!m || m.netPF == null || m.netPF === 1) return { pos: Math.max(0, m && m.netR || 0), neg: Math.max(0, -(m && m.netR || 0)) };
      const neg = Math.abs((m.netR || 0) / (m.netPF - 1));
      return { pos: m.netPF * neg, neg };
    };
    const pooled = { trades: 0, netR: 0, pos: 0, neg: 0 };
    for (const eng of Object.values(intraday.engines || {})) {
      const at = (c) => metricsAt(eng, c);
      const m0 = at(0), m05 = at(0.05), m10 = at(0.10), m15 = at(0.15);
      const probe = m10 && m10.m;
      if (!probe) { lines.push('| ' + eng.key + ' | 0 | — | — | — | — | — | — | no trades |'); continue; }
      lines.push('| ' + eng.key + ' | ' + probe.trades + ' | ' + f(probe.winPct, 1) + ' | ' +
        f(m0 && m0.m.netPF) + ' | ' + f(m05 && m05.m.netPF) + ' | ' + f(probe.netPF) + ' | ' +
        f(m15 && m15.m.netPF) + ' | ' + f(probe.netR) + ' | ' +
        bracketedVerdict(probe.netPF, m15 && m15.m.netPF, probe.trades) + ' |');
      pooled.trades += probe.trades || 0;
      pooled.netR += probe.netR || 0;
      const u = unpool(probe);
      pooled.pos += u.pos; pooled.neg += u.neg;
    }
    lines.push('| **pooled** | ' + pooled.trades + ' | — | — | — | — | — | ' + f(pooled.netR) + ' | ' +
      (pooled.neg ? 'pooled PF ' + f(pooled.pos / pooled.neg) + ' at 0.10%' : 'no losses') + ' |');
    lines.push('');
    lines.push('**Read the trade counts, not the PFs.** A 52,000-trade engine at PF 1.03 dominates any');
    lines.push('pooled total in this table; pooling is a sum of R, so the book\'s PF is the big engine\'s PF.');
    lines.push('The 12.5 bps toll sits BETWEEN the 0.10% and 0.15% columns — both are printed rather than');
    lines.push('interpolated, because an interpolated PF is a fabricated measurement.');
  }
  lines.push('');

  // ------------------------------------------------------------------- daily
  lines.push('## Daily swing engines — `backtest/dailySwing.js`');
  lines.push('');
  if (!dailyRes) {
    lines.push('_No artifact at `' + path.relative(ROOT, DAILY) + '` — this section is empty, not zero._');
  } else {
    const u = dailyRes.universe || {};
    lines.push('Universe: **' + u.withData + ' symbols** of ' + u.requested + ' requested, `' +
      dailyRes.generatedAt + '`, index gate read from ' + (dailyRes.index || 'nothing') + '.');
    lines.push('Rules: no look-ahead, next-open fill, stop-first on a double touch, holds up to the cap');
    lines.push('across sessions, exits = T1 half + breakeven, T2, 3-session failure cut, EMA20 runner.');
    lines.push('');
    lines.push('| engine | trades | win% | netR @0 | netR @' + RULE.toll + 'bps | netPF @' + RULE.toll + 'bps | verdict |');
    lines.push('| --- | ---: | ---: | ---: | ---: | ---: | --- |');
    const byKey = {};
    for (const eng of dailyRes.engines || []) {
      byKey[eng.key] = byKey[eng.key] || {};
      byKey[eng.key][eng.costBps] = eng.stats || {};
    }
    for (const [key, byCost] of Object.entries(byKey)) {
      const s0 = byCost[0] || {};
      const st = byCost[12.5] || byCost[Object.keys(byCost).pop()] || {};
      lines.push('| ' + key + ' | ' + (st.trades || 0) + ' | ' + f(st.winRate, 1) + ' | ' +
        f(s0.netR) + ' | ' + f(st.netR) + ' | ' + f(st.netPF) + ' | ' + verdict(st.netPF, st.trades) + ' |');
    }
    // THE POOLED ROW COMES FROM POOLED TRADES, not from adding up engine totals: the
    // artifact carries an `overall` block computed by re-running summarise() over the
    // combined trade list, which is the only way to get a PF that means anything.
    const ov = (dailyRes.overall || {})['12.5'] || {};
    const ov0 = (dailyRes.overall || {})['0'] || {};
    lines.push('| **pooled** | ' + (ov.trades || 0) + ' | ' + f(ov.winRate, 1) + ' | ' + f(ov0.netR) +
      ' | ' + f(ov.netR) + ' | ' + f(ov.netPF) + ' | all three swing engines as one book |');
  }
  lines.push('');

  // --------------------------------------------------------------- the rules
  lines.push('## What these numbers may and may not be read as');
  lines.push('');
  lines.push('- **The rule for speaking** in this tree is netPF ≥ ' + RULE.minNetPF + ' AND ≥ ' +
    RULE.minTrades + ' trades at the ' + RULE.toll + ' bps toll. An engine under the trade floor is');
  lines.push('  "not yet answered", not "good": a 3-trade 3.0 PF is noise wearing a number.');
  lines.push('- **No sizing, no concurrency.** Every pooled row is the arithmetic sum of R. It does not');
  lines.push('  model margin, position limits, or three signals on one symbol competing for one slot.');
  lines.push('- **The intraday rows are a corpus sample**, not the canonical artifact');
  lines.push('  (`data/terminal/backtest_results.json`), which this run deliberately did not overwrite.');
  lines.push('- **The daily rows are the full universe** the data directory holds (925 of 1,006 symbols');
  lines.push('  have ≥210 sessions), so their counts are close to census, not sample.');
  lines.push('');

  fs.mkdirSync(path.dirname(OUT), { recursive: true });
  fs.writeFileSync(OUT, lines.join('\n') + '\n');
  console.log(lines.join('\n'));
  console.log('\nwrote ' + path.relative(ROOT, OUT));
}

if (require.main === module) main();
module.exports = { main, verdict, metricsAt };
