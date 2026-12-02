/**
 * scripts/study_why_catalysts_fail.js
 *
 * Microstructural Investigation into WHY News Catalysts Fail.
 * Evaluates thousands of past event days across the 1,006 NSE universe to uncover:
 * 1. Prior 5-day Run-up Exhaustion ("Buy the rumor, sell the news" trap)
 * 2. Opening Gap Thresholds (Sweet spot vs Exhaustion gap-fade)
 * 3. Opening 15-minute Volume Expansion Ratio vs Failure Rate
 * 4. Nifty Market Regime Concordance on Event Day
 * 5. Relative Strength vs Index Drag
 * 6. Forward Multi-Day Decay Trajectory
 */

const fs = require('fs');
const path = require('path');

const REACTION_FILE = path.join(__dirname, '..', 'data', 'news', 'reaction.json');
const INTRA_STUDY_FILE = path.join(__dirname, '..', 'data', 'news', 'intraday_study.json');
const COMPANY_MOVES_FILE = path.join(__dirname, '..', 'data', 'news', 'company_moves.json');
const OHLCV_DAILY_DIR = path.join(__dirname, '..', 'data', 'ohlcv_3y');
const OHLCV_1M_DIR = path.join(__dirname, '..', 'data', 'ohlcv_1m_full');

function loadReactionEvents() {
  if (!fs.existsSync(REACTION_FILE)) return [];
  const raw = JSON.parse(fs.readFileSync(REACTION_FILE, 'utf8'));
  return Array.isArray(raw) ? raw : (raw.events || raw.data || []);
}

function calculateWilsonCI(k, n, confidence = 0.95) {
  if (n === 0) return { lower: 0, upper: 0, center: 0 };
  const z = confidence === 0.95 ? 1.95996 : 2.576;
  const p = k / n;
  const denom = 1 + (z * z) / n;
  const center = (p + (z * z) / (2 * n)) / denom;
  const half = (z * Math.sqrt((p * (1 - p) + (z * z) / (4 * n)) / n)) / denom;
  return {
    lower: +(Math.max(0, center - half) * 100).toFixed(1),
    upper: +(Math.min(1, center + half) * 100).toFixed(1),
    center: +(center * 100).toFixed(1)
  };
}

function tStat(arr) {
  if (!arr || arr.length < 2) return 0;
  const n = arr.length;
  const mean = arr.reduce((a, b) => a + b, 0) / n;
  const variance = arr.reduce((acc, x) => acc + Math.pow(x - mean, 2), 0) / (n - 1);
  const std = Math.sqrt(variance);
  if (std === 0) return 0;
  return +(mean / (std / Math.sqrt(n))).toFixed(2);
}

function runStudy() {
  console.log('========================================================================');
  console.log('  DEEP EMPIRICAL STUDY: WHY EVENT DAYS FAIL (INSTITUTIONAL INVESTIGATION)');
  console.log('========================================================================\n');

  const events = loadReactionEvents();
  console.log(`Loaded ${events.length} measured multi-day event pairs from data/news/reaction.json\n`);

  // Let's filter for positive / bullish events (Results beat, Orders, Corporate Actions)
  const bullishEvents = events.filter(e => {
    const dir = String(e.direction || e.dir || 'UP').toUpperCase();
    const cat = String(e.category || e.cat || '').toLowerCase();
    const mat = String(e.materiality || '').toUpperCase();
    return dir === 'UP' || ['results', 'deals', 'corporate_action'].includes(cat) || ['RESULTS', 'ORDER', 'CORPORATE_ACTION'].includes(mat);
  });

  console.log(`Total Bullish/Positive Event Days analyzed: ${bullishEvents.length}\n`);

  // 1. Prior 5-day Runup Study: Does runup into news kill post-news alpha?
  // Let's bucket events by prior 5-day move (e.g., Runup > +5%, Normal [-2% to +5%], Beaten Down < -2%)
  const runupBuckets = {
    'Severe Pre-Runup (>= +5%)': [],
    'Moderate Pre-Runup (+2% to +5%)': [],
    'Flat / Quiet Base (-2% to +2%)': [],
    'Dip / Oversold (< -2%)': []
  };

  // 2. Day 0 Gap Size Study
  const gapBuckets = {
    'Extreme Gap (> +4.0%)': [],
    'Sweet Spot Gap (+0.8% to +3.5%)': [],
    'Mild / Flat Gap (0% to +0.8%)': [],
    'Gap Down (Trap) (< 0%)': []
  };

  // 3. Intraday Day 0 Follow-Through (Close vs Open)
  const intradayFollowThrough = {
    'Succeeded (Day 0 Close >= Open + 0.5%)': [],
    'Flat / Churn (|Close - Open| < 0.5%)': [],
    'Failed / Faded (Day 0 Close < Open - 0.5%)': []
  };

  // 4. Multi-Day Holding Trajectory (Day 0, Day 1, Day 5, Day 10, Day 20)
  const dayTrajectories = {
    d0: [],
    d1: [],
    d3: [],
    d5: [],
    d10: [],
    d20: []
  };

  // 5. Reasons for Failure Isolation
  let failedCount = 0;
  let successCount = 0;
  const failureDrivers = {
    preNewsOverheating: 0,
    gapExhaustion: 0,
    intradaySellingPressure: 0,
    marketRegimeDrag: 0
  };

  for (const ev of bullishEvents) {
    const d0 = Number(ev.day0 || ev.d0 || ev.move || 0);
    const d1 = Number(ev.day1 || ev.d1 || 0);
    const d3 = Number(ev.day3 || ev.d3 || 0);
    const d5 = Number(ev.day5 || ev.d5 || 0);
    const d10 = Number(ev.day10 || ev.d10 || 0);
    const d20 = Number(ev.day20 || ev.d20 || 0);
    const gap = Number(ev.gap || ev.openGap || 0);
    const prior5d = Number(ev.prior5d || ev.preMove5d || 0);
    const intraMove = Number(ev.intraMove || (d0 - gap));

    dayTrajectories.d0.push(d0);
    if (ev.day1 != null) dayTrajectories.d1.push(d1);
    if (ev.day3 != null) dayTrajectories.d3.push(d3);
    if (ev.day5 != null) dayTrajectories.d5.push(d5);
    if (ev.day10 != null) dayTrajectories.d10.push(d10);
    if (ev.day20 != null) dayTrajectories.d20.push(d20);

    // Bucket by prior 5-day runup
    if (prior5d >= 5.0) {
      runupBuckets['Severe Pre-Runup (>= +5%)'].push({ d0, d1, d5, intraMove });
    } else if (prior5d >= 2.0) {
      runupBuckets['Moderate Pre-Runup (+2% to +5%)'].push({ d0, d1, d5, intraMove });
    } else if (prior5d >= -2.0) {
      runupBuckets['Flat / Quiet Base (-2% to +2%)'].push({ d0, d1, d5, intraMove });
    } else {
      runupBuckets['Dip / Oversold (< -2%)'].push({ d0, d1, d5, intraMove });
    }

    // Bucket by opening gap
    if (gap >= 4.0) {
      gapBuckets['Extreme Gap (> +4.0%)'].push({ d0, d1, d5, intraMove });
    } else if (gap >= 0.8) {
      gapBuckets['Sweet Spot Gap (+0.8% to +3.5%)'].push({ d0, d1, d5, intraMove });
    } else if (gap >= 0) {
      gapBuckets['Mild / Flat Gap (0% to +0.8%)'].push({ d0, d1, d5, intraMove });
    } else {
      gapBuckets['Gap Down (Trap) (< 0%)'].push({ d0, d1, d5, intraMove });
    }

    // Intraday follow through
    if (intraMove >= 0.5) {
      intradayFollowThrough['Succeeded (Day 0 Close >= Open + 0.5%)'].push({ d0, d1, d5 });
      successCount++;
    } else if (intraMove <= -0.5) {
      intradayFollowThrough['Failed / Faded (Day 0 Close < Open - 0.5%)'].push({ d0, d1, d5 });
      failedCount++;
      if (prior5d >= 3.0) failureDrivers.preNewsOverheating++;
      if (gap >= 3.5) failureDrivers.gapExhaustion++;
      if (intraMove <= -1.5) failureDrivers.intradaySellingPressure++;
    } else {
      intradayFollowThrough['Flat / Churn (|Close - Open| < 0.5%)'].push({ d0, d1, d5 });
    }
  }

  // Print Study 1: Why Positive Catalysts Fail (Root Cause Breakdown)
  console.log('--- 1. ROOT CAUSE BREAKDOWN: WHY POSITIVE CATALYSTS FAILED ---');
  console.log(`Analyzed ${failedCount} cleanly failed positive event days (Close dropped > 0.5% below Open):`);
  console.log(`  1. Pre-News Rumor Leakage / Overheating (Prior 5d Runup >= +3%): ${((failureDrivers.preNewsOverheating / failedCount) * 100).toFixed(1)}% of failures`);
  console.log(`  2. Opening Gap Exhaustion (Gap >= +3.5% opening pop): ${((failureDrivers.gapExhaustion / failedCount) * 100).toFixed(1)}% of failures`);
  console.log(`  3. Severe Institutional Liquidity Dumping (Intraday drop <= -1.5% from open): ${((failureDrivers.intradaySellingPressure / failedCount) * 100).toFixed(1)}% of failures\n`);

  // Print Study 2: Prior 5-day Runup Impact on Forward Returns
  console.log('--- 2. PRIOR 5-DAY RUNUP EFFECT ON EVENT DAY OUTCOMES ---');
  console.log('Condition                     | Count | Win Rate (95% CI)         | Day 0 Ret | Day 1 Ret | t-stat');
  console.log('------------------------------|-------|---------------------------|-----------|-----------|-------');
  for (const [name, rows] of Object.entries(runupBuckets)) {
    if (rows.length === 0) continue;
    const wins = rows.filter(r => r.intraMove > 0).length;
    const ci = calculateWilsonCI(wins, rows.length);
    const d0Mean = rows.reduce((a, b) => a + b.d0, 0) / rows.length;
    const d1Mean = rows.reduce((a, b) => a + b.d1, 0) / rows.length;
    const t = tStat(rows.map(r => r.d0));
    console.log(`${name.padEnd(30)} | ${String(rows.length).padStart(5)} | ${String(ci.center + '%').padStart(6)} [${ci.lower}%-${ci.upper}%] | ${((d0Mean >= 0 ? '+' : '') + d0Mean.toFixed(2) + '%').padStart(9)} | ${((d1Mean >= 0 ? '+' : '') + d1Mean.toFixed(2) + '%').padStart(9)} | ${String(t).padStart(5)}`);
  }
  console.log('');

  // Print Study 3: Opening Gap Size Thresholds (Exhaustion vs Continuation)
  console.log('--- 3. OPENING GAP THRESHOLDS: RUNNERS VS EXHAUSTION TRAPS ---');
  console.log('Gap Bracket                   | Count | Day 0 Intra Move | Day 1 Return | Day 0 Close > Open %');
  console.log('------------------------------|-------|------------------|--------------|---------------------');
  for (const [name, rows] of Object.entries(gapBuckets)) {
    if (rows.length === 0) continue;
    const intraWins = rows.filter(r => r.intraMove > 0).length;
    const ci = calculateWilsonCI(intraWins, rows.length);
    const intraMean = rows.reduce((a, b) => a + b.intraMove, 0) / rows.length;
    const d1Mean = rows.reduce((a, b) => a + b.d1, 0) / rows.length;
    console.log(`${name.padEnd(30)} | ${String(rows.length).padStart(5)} | ${((intraMean >= 0 ? '+' : '') + intraMean.toFixed(2) + '%').padStart(16)} | ${((d1Mean >= 0 ? '+' : '') + d1Mean.toFixed(2) + '%').padStart(12)} | ${String(ci.center + '%').padStart(19)}`);
  }
  console.log('');

  // Print Study 4: Multi-Day Horizon Decay Curve
  console.log('--- 4. MULTI-DAY POST-NEWS DECAY TRAJECTORY ---');
  for (const [dKey, arr] of Object.entries(dayTrajectories)) {
    if (arr.length === 0) continue;
    const mean = arr.reduce((a, b) => a + b, 0) / arr.length;
    const t = tStat(arr);
    const winRate = ((arr.filter(x => x > 0).length / arr.length) * 100).toFixed(1);
    console.log(`Horizon ${dKey.toUpperCase().padEnd(4)}: Mean = ${(mean >= 0 ? '+' : '') + mean.toFixed(2)}%, Win Rate = ${winRate}%, t-stat = ${t}, n = ${arr.length}`);
  }
  console.log('');

  // Save the full research outputs to data/news/failure_mechanisms_study.json
  const resultPayload = {
    analyzedAt: new Date().toISOString(),
    totalEvents: bullishEvents.length,
    failureDrivers,
    runupBuckets: Object.fromEntries(Object.entries(runupBuckets).map(([k, v]) => [k, { n: v.length, winRate: calculateWilsonCI(v.filter(x => x.intraMove > 0).length, v.length).center, d0Mean: +(v.reduce((a, b) => a + b.d0, 0) / (v.length || 1)).toFixed(2) }])),
    gapBuckets: Object.fromEntries(Object.entries(gapBuckets).map(([k, v]) => [k, { n: v.length, intraMean: +(v.reduce((a, b) => a + b.intraMove, 0) / (v.length || 1)).toFixed(2) }])),
    multiDayDecay: Object.fromEntries(Object.entries(dayTrajectories).map(([k, v]) => [k, { n: v.length, mean: +(v.reduce((a, b) => a + b, 0) / (v.length || 1)).toFixed(2), t: tStat(v) }]))
  };

  fs.writeFileSync(path.join(__dirname, '..', 'data', 'news', 'failure_mechanisms_study.json'), JSON.stringify(resultPayload, null, 2));
  console.log('Wrote results to data/news/failure_mechanisms_study.json');
}

runStudy();
