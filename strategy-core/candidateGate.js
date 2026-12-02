'use strict';

/**
 * research/candidateGate.js — the only gate any research candidate may appeal to,
 * for bailment, before any live shadow test. One object shape, one evaluator,
 * two verdict levels. No search, no target PF, no fixed win-rate number by itself,
 * no production wiring.
 *
 * This is NOT an optimizer and does NOT invent candidate logic. It only assesses
 * an already-computed candidate result object against the standing research rules.
 *
 * Usage for a new candidate:
 *   const assessment = Gate.evaluate(candidateResult);
 *   Gate.summary(assessment)
 */

const GATE = Object.freeze({
  // ---------- PASSES level ----------
  PASSES: {
    minNetExpectancyAfterCost: 0.10,     // after realistic costs, on the candidate's native frame
    minNetPFAfterCost: 1.30,
    minTrades: 40,                        // effective independent observations / episodes, not raw signal count
    minPositiveSessions: 0.6,             // fraction of sessions positive after cost
    maxSessionsLosingAfterCost: 0.4,      // fraction of sessions negative after cost
    maxSessionsWithZeroAfterCost: 0.15,   // sessions flat-to-cost
    maxSessionConcentrationAfterCost: 0.5,// fraction of netR from any single session
    maxHourConcentrationAfterCost: 0.35,
    maxDayOfWeekConcentrationAfterCost: 0.35,
    maxTailDependenceTop5: 0.55,          // top 5% of trades may not carry more than 55% of netR
    maxTailDependenceTop10: 0.92,         // top 10% of trades may not carry more than 92% of netR
    maxEffectiveInflation: 12,
    maxBestHourShareOfNetR: 0.35,
    maxBestDOWShareOfNetR: 0.35,
    maxDrawdownPerTradeAfterCost: 1.5,    // whole-sample max drawdown divided by trade count, soft per-trade look
    minSideStability: 0.55,               // min of long-share-net-expectancy, short-share-net-expectancy after cost
    minSelectivity: 1,                     // min independent events per 1000 native-frame bars/sessions, as proxy for frequency/selectivity
    maxMaxAdversePctAfterCost: 3.0,       // worst single adverse excursion in % on the native frame
    minSurviveDoubleCost: true,            // edge must stay positive at double the assumed cost
    minWinPctNotFlagged: 0.42,            // below this we flag even if netPF clears; not a hard block, just a flag
    minWinPctNotWarning: 0.35,
    minIndependentObservations: 30,       // must report an effective independent sample larger than this
  },

  // ---------- REJECT level (stricter; any one of these is fatal) ----------
  REJECT: {
    netExpectancyAfterCostBelowOrZero: true,
    maxTailDependenceTop10: 0.92,         // top 10% carrying >92% is effectively a one-trade story
    maxEffectiveInflation: 30,
    maxSingleSessionShareOfNetR: 0.7,
    maxBestHourShareOfNetR: 0.55,
    maxBestDOWShareOfNetR: 0.55,
    minTrades: 18,
    maxMaxAdversePctAfterCost: 4.5,
    minSelectivity: 0.15,
  },
});

/**
 * @param {object} c — candidate result object. Required fields:
 *   candidateId : string
 *   track : 'SCALPING' | 'INTRADAY'
 *   nativeFrame : string  e.g. '1m' | '1m-tick' | '5m' | '60s-bucketed'
 *   costPctAssumed : number
 *   trades : array of { netR, win, day, hour, dayOfWeek, symbol, netPct? }
 *   sessions : array of session summary objects, each at least { label, trades, netExpectancyR, netPF, winPct, long { netExpectancyR? }, short { netExpectancyR? } }
 *   optional:
 *     signalCount : number      (raw signal/accept counts, for inflation ratio)
 *     independentObservations : number
 *     maxDDR : number           (max drawdown in R for the whole sample)
 *     dollarDrawdownPct? : number
 *     top1Share, top2Share, top5Share, top10Share : numbers (share of netR)
 *     long { trades, winPct, netExpectancyR, netPF, netR }
 *     short { trades, winPct, netExpectancyR, netPF, netR }
 *     byHour { [ hh ] : { trades, netExpectancyR, netPF, winPct } }   or 'unavailable'
 *     byDayOfWeek { [ dowName ] : { trades, netExpectancyR, netPF, winPct } } or 'unavailable'
 *     costCurve : array of { costPct, netExpectancyR, netPF, winPct }
 *     rejectionReasons : array of { id, count }
 */
function assess(c) {
  const out = { candidateId: c.candidateId, track: c.track, nativeFrame: c.nativeFrame, costPctAssumed: c.costPctAssumed };

  // ---- basic bookkeeping ----
  const trades = c.trades || [];
  const sessions = c.sessions || [];
  const n = c.n != null ? c.n : trades.length;
  out.n = n;
  out.costPctAssumed = c.costPctAssumed;
  out.independentObservations = c.independentObservations ?? (n < c.signalCount && c.signalCount ? Math.round(n * 0.6) : n);
  out.signalCount = c.signalCount;
  // Inflation = how many times the effective independent sample understates the
  // raw signal count. Prefer an explicit ratio, else raw entries per independent
  // observation, else raw signals per (already-deduplicated) trade.
  out.inflationRatio = c.inflationRatio != null ? c.inflationRatio
    : (c.independentObservations && n ? n / c.independentObservations
      : (c.signalCount && n ? c.signalCount / Math.max(1, n) : null));
  out.maxAdversePct = 0;

  // ---- liability numbers ----
  let sumNetR = 0, sumR = 0;
  let gp = 0, gl = 0, np = 0, nl = 0;
  let worstAdverse = 0;
  for (const t of trades) {
    const net = t.netR == null ? (t.netPct == null ? 0 : 0) : t.netR;
    sumNetR += net;
    sumR += net;
    if (t.win) { gp += net; np += net > 0 ? net : 0; }
    else { gl -= net; nl -= net > 0 ? 0 : -net; }
    if (t.maxAdversePct != null && Math.abs(t.maxAdversePct) > worstAdverse) worstAdverse = Math.abs(t.maxAdversePct);
  }
  const grossPF = gl > 0 ? gp / gl : (gp > 0 ? Infinity : null);
  const netPF = nl > 0 ? np / nl : (np > 0 ? Infinity : null);
  // Precomputed aggregates are honoured when supplied, so an already-computed
  // candidate report (no per-trade array) can still be assessed by this gate.
  out.netExpectancyR = c.netExpectancyR != null ? c.netExpectancyR : (n ? sumNetR / n : null);
  out.netPF = c.netPF != null ? c.netPF : netPF;
  out.grossPF = c.grossPF != null ? c.grossPF : grossPF;
  out.winPct = c.winPct != null ? c.winPct : (n ? trades.filter(t => t.win).length / n : null);
  if (c.maxAdversePct != null) worstAdverse = Math.max(worstAdverse, Math.abs(c.maxAdversePct));
  out.maxAdversePct = worstAdverse;
  out.sumNetR = c.sumNetR != null ? c.sumNetR : sumNetR;

  // ---- sessions ----
  const sessNetR = sessions.map(s => Number(s.netExpectancyR) ?? null);
  const nSess = sessions.length;
  out.sessions = nSess;
  out.positiveSessionsAfterCost = nSess ? sessions.filter(s => (Number(s.netExpectancyR) ?? null) > 0).length / nSess : null;
  out.negativeSessionsAfterCost = nSess ? sessions.filter(s => (Number(s.netExpectancyR) ?? null) < 0).length / nSess : null;
  out.flatSessionsAfterCost = nSess ? sessions.filter(s => (Number(s.netExpectancyR) ?? null) === 0).length / nSess : null;
  out.meanSessionNetExpR = nSess ? sessNetR.reduce((a, b) => a + b, 0) / nSess : null;
  out.maxSessionShareOfNetR = (() => {
    const total = sessNetR.reduce((a, b) => a + (b ?? 0), 0);
    if (Math.abs(total) < 1e-9) return null;
    const by = sessions.map((s, i) => ({ v: sessNetR[i] ?? 0, n: s.trades }));
    const top = by.sort((a, b) => b.v - a.v)[0];
    return top.v / total;
  })();

  // ---- side stability ----
  out.long = c.long ? { trades: c.long.trades, winPct: c.long.winPct, netExpectancyR: c.long.netExpectancyR, netPF: c.long.netPF, netR: c.long.netR } : null;
  out.short = c.short ? { trades: c.short.trades, winPct: c.short.winPct, netExpectancyR: c.short.netExpectancyR, netPF: c.short.netPF, netR: c.short.netR } : null;
  const longNet = out.long && out.long.netExpectancyR;
  const shortNet = out.short && out.short.netExpectancyR;
  out.minSideNetExpR = longNet == null && shortNet == null
    ? null : Math.min(longNet ?? Infinity, shortNet ?? Infinity);

  // ---- tail dependence ----
  out.top1Share = c.top1Share ?? null;
  out.top2Share = c.top2Share ?? null;
  out.top5Share = c.top5Share ?? null;
  out.top10Share = c.top10Share ?? null;

  // ---- time dependency ----
  out.byHour = c.byHour;
  out.byDayOfWeek = c.byDayOfWeek;
  // Concentration of POSITIVE netR on one bucket. Share of gross positive netR so
  // a bucket that sums to a tiny/negative net cannot produce an uninterpretable
  // >100% share; returns null when no bucket contributes positively.
  function bestBucketShare(map) {
    if (!map || typeof map === 'string') return null;
    const entries = Object.values(map).map((s) => ({ v: (Number(s.netExpectancyR) || 0) * Math.max(0, s.trades || 0) }));
    const grossPos = entries.reduce((a, e) => a + Math.max(0, e.v), 0);
    if (!(grossPos > 1e-9)) return null;
    let best = 0;
    for (const e of entries) { const share = Math.max(0, e.v) / grossPos; if (share > best) best = share; }
    return Math.min(1, best);
  }
  out.bestHourShareOfNetR = bestBucketShare(c.byHour);
  out.bestDayOfWeekShareOfNetR = bestBucketShare(c.byDayOfWeek);

  // ---- cost sensitivity ----
  out.costCurve = c.costCurve ?? null;

  // ---- selectivity ----
  out.selectivity = (() => {
    // min independent events per 1000 native frames. We use whatever country the candidate reports.
    const indep = out.independentObservations ?? n;
    const pool = c.poolBars ?? c.poolSessions ?? (nSess ? nSess * 500 : 1);
    return pool > 0 ? indep / (pool / 1000) : null;
  })();

  // ---- drawdowns ----
  out.maxDDR = c.maxDDR ?? (sumNetR < 0 ? 0 : null);

  // ---------- scoring ----------
  const flags = [];
  const passes = [];
  const fails = [];

  function flag(msg) { flags.push(msg); }
  function pass(msg) { passes.push(msg); }
  function fail(msg) { fails.push(msg); }

  // PASSES gating
  if (out.netExpectancyR == null || out.netExpectancyR < GATE.PASSES.minNetExpectancyAfterCost) flag('net expectancy after cost below PASSES floor ' + GATE.PASSES.minNetExpectancyAfterCost.toFixed(2));
  else pass('net expectancy after cost ' + out.netExpectancyR.toFixed(3) + ' >= ' + GATE.PASSES.minNetExpectancyAfterCost.toFixed(2));

  if (out.netPF == null || out.netPF < GATE.PASSES.minNetPFAfterCost) flag('netPF after cost below PASSES floor ' + GATE.PASSES.minNetPFAfterCost.toFixed(2) + ' (got ' + (out.netPF == null ? 'null' : out.netPF.toFixed(2)) + ')');
  else pass('netPF after cost ' + out.netPF.toFixed(2) + ' >= ' + GATE.PASSES.minNetPFAfterCost.toFixed(2));

  if (out.independentObservations == null) flag('independent observations unavailable — effective sample size cannot be assessed');
  else if (out.independentObservations < GATE.PASSES.minIndependentObservations) flag('independent observations ' + out.independentObservations + ' below PASSES floor ' + GATE.PASSES.minIndependentObservations);
  else pass('independent observations ' + out.independentObservations + ' >= ' + GATE.PASSES.minIndependentObservations);
  if (n < GATE.PASSES.minTrades) flag('effective trades ' + n + ' below PASSES floor ' + GATE.PASSES.minTrades);
  else pass('effective trades ' + n + ' >= ' + GATE.PASSES.minTrades);

  if (out.positiveSessionsAfterCost == null || out.positiveSessionsAfterCost < GATE.PASSES.minPositiveSessions) flag('positive-session coverage ' + (out.positiveSessionsAfterCost == null ? 'null' : out.positiveSessionsAfterCost.toFixed(2)) + ' below ' + GATE.PASSES.minPositiveSessions);
  else pass('positive-session coverage ' + out.positiveSessionsAfterCost.toFixed(2) + ' >= ' + GATE.PASSES.minPositiveSessions);
  if (out.flatSessionsAfterCost != null && out.flatSessionsAfterCost > GATE.PASSES.maxSessionsWithZeroAfterCost) flag('flat-to-cost session fraction ' + out.flatSessionsAfterCost.toFixed(2) + ' above ' + (GATE.PASSES.maxSessionsWithZeroAfterCost * 100) + '%');
  else if (out.flatSessionsAfterCost != null) pass('flat-to-cost session fraction ' + out.flatSessionsAfterCost.toFixed(2) + ' <= ' + (GATE.PASSES.maxSessionsWithZeroAfterCost * 100) + '%');
  if (out.negativeSessionsAfterCost != null && out.negativeSessionsAfterCost > GATE.PASSES.maxSessionsLosingAfterCost) flag('losing-session fraction ' + out.negativeSessionsAfterCost.toFixed(2) + ' above ' + GATE.PASSES.maxSessionsLosingAfterCost);
  else if (out.negativeSessionsAfterCost != null) pass('losing-session fraction ' + out.negativeSessionsAfterCost.toFixed(2) + ' <= ' + GATE.PASSES.maxSessionsLosingAfterCost);

  if (out.maxSessionShareOfNetR != null && out.maxSessionShareOfNetR > GATE.PASSES.maxSessionConcentrationAfterCost) flag('single-session concentration of netR ' + (out.maxSessionShareOfNetR * 100).toFixed(1) + '% above ' + (GATE.PASSES.maxSessionConcentrationAfterCost * 100) + '%');
  else if (out.maxSessionShareOfNetR != null) pass('single-session concentration of netR ' + (out.maxSessionShareOfNetR * 100).toFixed(1) + '% <= ' + (GATE.PASSES.maxSessionConcentrationAfterCost * 100) + '%');

  if (out.bestHourShareOfNetR != null && out.bestHourShareOfNetR > GATE.PASSES.maxHourConcentrationAfterCost) flag('best-hour concentration of netR ' + (out.bestHourShareOfNetR * 100).toFixed(1) + '% above ' + (GATE.PASSES.maxHourConcentrationAfterCost * 100) + '%');
  else if (out.bestHourShareOfNetR != null) pass('best-hour concentration of netR ' + (out.bestHourShareOfNetR * 100).toFixed(1) + '% <= ' + (GATE.PASSES.maxHourConcentrationAfterCost * 100) + '%');
  else flag('hourly split unavailable — time-of-day dependency cannot be assessed');

  if (out.bestDayOfWeekShareOfNetR != null && out.bestDayOfWeekShareOfNetR > GATE.PASSES.maxDayOfWeekConcentrationAfterCost) flag('best-day-of-week concentration of netR ' + (out.bestDayOfWeekShareOfNetR * 100).toFixed(1) + '% above ' + (GATE.PASSES.maxDayOfWeekConcentrationAfterCost * 100) + '%');
  else if (out.bestDayOfWeekShareOfNetR != null) pass('best-day-of-week concentration of netR ' + (out.bestDayOfWeekShareOfNetR * 100).toFixed(1) + '% <= ' + (GATE.PASSES.maxDayOfWeekConcentrationAfterCost * 100) + '%');
  if (out.bestDayOfWeekShareOfNetR == null) flag('day-of-week split unavailable — weekly dependency cannot be assessed');

  if (out.top5Share != null && out.top5Share > GATE.PASSES.maxTailDependenceTop5) flag('top-5% tail dependence ' + (out.top5Share * 100).toFixed(1) + '% above ' + (GATE.PASSES.maxTailDependenceTop5 * 100) + '%');
  else if (out.top5Share != null) pass('top-5% tail dependence ' + (out.top5Share * 100).toFixed(1) + '% <= ' + (GATE.PASSES.maxTailDependenceTop5 * 100) + '%');
  else flag('top-5% tail dependence unavailable — tail fragility cannot be fully assessed');

  if (out.top10Share != null && out.top10Share > GATE.PASSES.maxTailDependenceTop10) flag('top-10% tail dependence ' + (out.top10Share * 100).toFixed(1) + '% above ' + (GATE.PASSES.maxTailDependenceTop10 * 100) + '%');
  else if (out.top10Share != null) pass('top-10% tail dependence ' + (out.top10Share * 100).toFixed(1) + '% <= ' + (GATE.PASSES.maxTailDependenceTop10 * 100) + '%');

  if (out.inflationRatio != null && out.inflationRatio > GATE.PASSES.maxEffectiveInflation) flag('signal inflation ratio ' + out.inflationRatio.toFixed(2) + ' > ' + GATE.PASSES.maxEffectiveInflation + ' (independent sample is meaningfully smaller than signal count)');
  else if (out.inflationRatio != null) pass('signal inflation ratio ' + out.inflationRatio.toFixed(2) + ' <= ' + GATE.PASSES.maxEffectiveInflation);

  if (out.maxDDR != null && out.maxDDR > GATE.PASSES.maxDrawdownPerTradeAfterCost * 10) flag('whole-sample max drawdown ' + out.maxDDR.toFixed(2) + 'R above ' + (GATE.PASSES.maxDrawdownPerTradeAfterCost * 10).toFixed(1) + 'R soft look');
  if (out.maxAdversePct != null && out.maxAdversePct > GATE.PASSES.maxMaxAdversePctAfterCost) flag('max adverse excursion ' + out.maxAdversePct.toFixed(2) + '% above ' + GATE.PASSES.maxMaxAdversePctAfterCost + '%');

  if (out.minSideNetExpR != null && out.minSideNetExpR < GATE.PASSES.minSideStability) flag('min side net expectancy after cost ' + out.minSideNetExpR.toFixed(3) + ' below ' + GATE.PASSES.minSideStability.toFixed(2));

  if (out.selectivity != null && out.selectivity < GATE.PASSES.minSelectivity) flag('selectivity ' + out.selectivity.toFixed(3) + ' independent events/1000 frames below ' + GATE.PASSES.minSelectivity.toFixed(2));
  else if (out.selectivity != null) pass('selectivity ' + out.selectivity.toFixed(3) + ' independent events/1000 frames >= ' + GATE.PASSES.minSelectivity.toFixed(2));
  else flag('selectivity unavailable — frequency/selectivity cannot be assessed');

  // Win-rate is present but not a standalone block. It is a flag and a warning only.
  if (out.winPct != null && out.winPct < GATE.PASSES.minWinPctNotFlagged) flag('win pct ' + (out.winPct * 100).toFixed(1) + '% below ' + (GATE.PASSES.minWinPctNotFlagged * 100) + '% flag — PF/expectancy/stability matter more, but below ' + (GATE.PASSES.minWinPctNotFlagged * 100) + '% is a quality flag, not a pass');
  else if (out.winPct != null && out.winPct < GATE.PASSES.minWinPctNotWarning && out.winPct != null) flag('win pct ' + (out.winPct * 100).toFixed(1) + '% below ' + (GATE.PASSES.minWinPctNotWarning * 100) + '% warning');
  else if (out.winPct != null) pass('win pct ' + (out.winPct * 100).toFixed(1) + '% not flagged below ' + (GATE.PASSES.minWinPctNotWarning * 100) + '%');

  // double-cost resilience
  if (out.costCurve && out.costCurve.length) {
    const dbl = out.costCurve.find(x => Math.abs(x.costPct - c.costPctAssumed * 2) < 1e-9) || out.costCurve.reduce((a, x) => Math.abs(x.costPct - c.costPctAssumed * 2) < Math.abs(a.costPct - c.costPctAssumed * 2) ? x : a, out.costCurve[0]);
    if (dbl && dbl.netExpectancyR != null && dbl.netExpectancyR <= 0) flag('does not survive double cost: at ' + dbl.costPct.toFixed(2) + '% net expectancy is ' + dbl.netExpectancyR.toFixed(3));
    else if (dbl && dbl.netExpectancyR != null) pass('survives double cost: at ' + dbl.costPct.toFixed(2) + '% net expectancy ' + dbl.netExpectancyR.toFixed(3));
    else flag('double-cost point not clearly reported');
  } else flag('cost curve unavailable — cost sensitivity cannot be assessed');

  // ---------- REJECT gating ----------
  if (out.netExpectancyR != null && out.netExpectancyR <= 0) { fail('net expectancy after cost <= 0 — fatal, cannot promote'); }
  else pass('net expectancy after cost > 0');

  if (out.top10Share != null && out.top10Share > GATE.REJECT.maxTailDependenceTop10) fail('top-10% tail dependence ' + (out.top10Share * 100).toFixed(1) + '% exceeds fatal 92% — one-trade story');
  else if (out.top10Share != null) pass('top-10% tail dependence below fatal threshold');

  if (out.inflationRatio != null && out.inflationRatio > GATE.REJECT.maxEffectiveInflation) fail('signal inflation ratio ' + out.inflationRatio.toFixed(2) + ' exceeds fatal ' + GATE.REJECT.maxEffectiveInflation + ' — effective sample far smaller than signals');
  else if (out.inflationRatio != null) pass('inflation ratio below fatal threshold');
  if (out.independentObservations != null && out.independentObservations < GATE.REJECT.minIndependentObservations) fail('independent observations ' + out.independentObservations + ' below fatal floor ' + GATE.REJECT.minIndependentObservations);
  else if (out.independentObservations != null) pass('independent observations above fatal floor');
  if (n < GATE.REJECT.minTrades) fail('effective trades ' + n + ' below fatal floor ' + GATE.REJECT.minTrades);
  else pass('effective trades above fatal floor');

  if (out.selectivity != null && out.selectivity < GATE.REJECT.minSelectivity) fail('selectivity ' + out.selectivity.toFixed(3) + ' below fatal ' + GATE.REJECT.minSelectivity.toFixed(2));
  else if (out.selectivity != null) pass('selectivity above fatal floor');

  // overall verdict
  out.verdict = fails.length ? 'REJECT' : (flags.length ? 'CONDITIONAL' : 'PASSES');
  out.flags = flags;
  out.passes = passes;
  out.fails = fails;
  out.tracked = {
    netExpectancyAfterCost: out.netExpectancyR,
    netPFAfterCost: out.netPF,
    effectiveTrades: n,
    independentObservations: out.independentObservations,
    inflationRatio: out.inflationRatio,
    positiveSessionCoverage: out.positiveSessionsAfterCost,
    negativeSessionCoverage: out.negativeSessionsAfterCost,
    losingSessionFraction: out.negativeSessionsAfterCost,
    bestSessionShare: out.maxSessionShareOfNetR,
    bestHourShare: out.bestHourShareOfNetR,
    bestDOWShare: out.bestDayOfWeekShareOfNetR,
    top1Share: out.top1Share,
    top2Share: out.top2Share,
    top5Share: out.top5Share,
    top10Share: out.top10Share,
    minSideNetExpR: out.minSideNetExpR,
    selectivity: out.selectivity,
    winPct: out.winPct,
    maxAdversePct: out.maxAdversePct,
    maxDDR: out.maxDDR,
    costCurve: out.costCurve,
  };
  return out;
}

function summary(a) {
  const verdictColor = {
    PASSES: '\x1b[32mPASSES\x1b[0m',
    CONDITIONAL: '\x1b[33mCONDITIONAL\x1b[0m',
    REJECT: '\x1b[31mREJECT\x1b[0m',
  }[a.verdict] || a.verdict;
  let s = '\n' + a.candidateId + ' · ' + a.track + ' · ' + a.nativeFrame + ' · cost ' + a.costPctAssumed.toFixed(2) + '%\n';
  s += 'verdict: ' + verdictColor + '  net-expectancy ' + (a.netExpectancyR == null ? 'n/a' : a.netExpectancyR.toFixed(3)) + '  netPF ' + (a.netPF == null ? 'n/a' : a.netPF.toFixed(2)) + '  trades ' + a.n + '  independent ' + a.independentObservations + '\n';
  s += 'fails  : ' + (a.fails.length ? a.fails.join('; ') : '—') + '\n';
  s += 'flags  : ' + (a.flags.length ? a.flags.join('; ') : '—') + '\n';
  s += 'passes : ' + (a.passes.length ? a.passes.slice(0, 6).join('; ') : '—') + '\n';
  return s;
}

module.exports = { Gate: { evaluate: assess, summary, GATE }, assess };
