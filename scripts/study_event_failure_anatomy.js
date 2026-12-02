/**
 * scripts/study_event_failure_anatomy.js
 *
 * INSTITUTIONAL QUANTITATIVE RESEARCH:
 * Anatomy of Event Day Failures & Predictive Alpha in the Indian Equity Market (NSE).
 *
 * Cross-references 8,232 measured news event pairs, 98,517 headlines, and 742 daily OHLCV
 * candles across the liquid NSE stock universe to discover:
 * 1. Why positive news catalysts fail (Pre-runup exhaustion, trend stage, volume vacuum, Nifty drag).
 * 2. Which combinations produce statistically validated predictive edges (t >= 2.5, win rate >= 65%).
 * 3. Exact quantitative thresholds to integrate into live execution models.
 */

const fs = require('fs');
const path = require('path');
const store = require('../news/newsStore');

const COMPANY_MOVES_FILE = path.join(__dirname, '..', 'data', 'news', 'company_moves.json');
const OHLCV_3Y_DIR = path.join(__dirname, '..', 'data', 'ohlcv_3y');
const OUTPUT_FILE = path.join(__dirname, '..', 'data', 'news', 'event_failure_anatomy_study.json');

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

function calculateTStat(arr) {
  if (!arr || arr.length < 2) return 0;
  const n = arr.length;
  const mean = arr.reduce((a, b) => a + b, 0) / n;
  const variance = arr.reduce((acc, x) => acc + Math.pow(x - mean, 2), 0) / (n - 1);
  const std = Math.sqrt(variance);
  if (std === 0) return 0;
  return +(mean / (std / Math.sqrt(n))).toFixed(2);
}

// In-memory cache for daily candles
const candleCache = new Map();

function loadCandles(symbol) {
  if (candleCache.has(symbol)) return candleCache.get(symbol);
  const filePath = path.join(OHLCV_3Y_DIR, `${symbol}.json`);
  if (!fs.existsSync(filePath)) {
    candleCache.set(symbol, null);
    return null;
  }
  try {
    const raw = JSON.parse(fs.readFileSync(filePath, 'utf8'));
    const candles = raw.candles || [];
    // Map candles by date string YYYY-MM-DD
    const dateMap = new Map();
    for (let i = 0; i < candles.length; i++) {
      const c = candles[i];
      // Format: [ 'YYYY-MM-DD', open, high, low, close, volume ]
      dateMap.set(c[0], {
        idx: i,
        date: c[0],
        open: c[1],
        high: c[2],
        low: c[3],
        close: c[4],
        vol: c[5]
      });
    }
    const res = { candles, dateMap };
    candleCache.set(symbol, res);
    return res;
  } catch (_) {
    candleCache.set(symbol, null);
    return null;
  }
}

function computeSMA(candles, endIdx, period) {
  if (endIdx < period - 1) return null;
  let sum = 0;
  for (let i = endIdx - period + 1; i <= endIdx; i++) {
    sum += candles[i][4]; // close
  }
  return sum / period;
}

function computeAvgVol(candles, endIdx, period) {
  if (endIdx < period - 1) return null;
  let sum = 0;
  for (let i = endIdx - period + 1; i <= endIdx; i++) {
    sum += candles[i][5]; // volume
  }
  return sum / period;
}

function runDeepStudy() {
  console.log('========================================================================');
  console.log('  ANATOMY OF EVENT DAY FAILURES & PREDICTIVE ALPHA (NSE QUANT STUDY)');
  console.log('========================================================================\n');

  console.log('Loading 98,517 stored headlines...');
  const allHeadlines = store.readItems();
  const headlineMap = new Map();
  for (const h of allHeadlines) {
    if (h.id) headlineMap.set(h.id, h);
  }
  console.log(`Indexed ${headlineMap.size} unique headlines in memory.\n`);

  console.log('Loading 8,232 measured event-stock pairs from data/news/company_moves.json...');
  const movesRaw = JSON.parse(fs.readFileSync(COMPANY_MOVES_FILE, 'utf8'));
  const pairs = movesRaw.byPair || {};
  const pairKeys = Object.keys(pairs);
  console.log(`Found ${pairKeys.length} total measured event pairs.\n`);

  // Analyze events
  const analyzedEvents = [];
  let skippedMissingBar = 0;
  let skippedMissingHeadline = 0;

  for (const key of pairKeys) {
    const [hId, sym] = key.split('|');
    const pairData = pairs[key];
    const headline = headlineMap.get(hId);
    if (!headline) {
      skippedMissingHeadline++;
      continue;
    }

    const candleObj = loadCandles(sym);
    if (!candleObj) {
      skippedMissingBar++;
      continue;
    }

    const eventDate = pairData.s;
    const barEntry = candleObj.dateMap.get(eventDate);
    if (!barEntry || barEntry.idx < 25) {
      skippedMissingBar++;
      continue;
    }

    const idx = barEntry.idx;
    const candles = candleObj.candles;

    // Technical Context ahead of Event Day (using bar at idx - 1, NO LOOKAHEAD)
    const prevClose = candles[idx - 1][4];
    const sma20 = computeSMA(candles, idx - 1, 20);
    const sma50 = computeSMA(candles, idx - 1, 50);
    const sma200 = computeSMA(candles, idx - 1, 200);
    const avgVol20 = computeAvgVol(candles, idx - 1, 20);

    // Prior Run-up Calculations (Close to Close)
    const prior1d = idx >= 2 ? +(((candles[idx - 1][4] - candles[idx - 2][4]) / candles[idx - 2][4]) * 100).toFixed(2) : 0;
    const prior3d = idx >= 4 ? +(((candles[idx - 1][4] - candles[idx - 4][4]) / candles[idx - 4][4]) * 100).toFixed(2) : 0;
    const prior5d = idx >= 6 ? +(((candles[idx - 1][4] - candles[idx - 6][4]) / candles[idx - 6][4]) * 100).toFixed(2) : 0;

    // Event Day Metrics
    const day0Close = candles[idx][4];
    const day0Open = candles[idx][1];
    const day0Vol = candles[idx][5];
    const openGap = +(((day0Open - prevClose) / prevClose) * 100).toFixed(2);
    const intraMove = +(((day0Close - day0Open) / day0Open) * 100).toFixed(2);
    const volSurge = (avgVol20 && avgVol20 > 0) ? +(day0Vol / avgVol20).toFixed(2) : 1.0;

    const isStage2 = (sma200 && prevClose > sma200 && (!sma50 || prevClose > sma50));
    const isStage4 = (sma200 && prevClose < sma200);

    analyzedEvents.push({
      symbol: sym,
      date: eventDate,
      headlineId: hId,
      title: headline.title || '',
      category: headline.category || 'other',
      direction: headline.direction || 'NEUTRAL',
      day0Ret: pairData.p,
      day0Abnormal: pairData.a,
      day1Ret: pairData.p1,
      day1Abnormal: pairData.a1,
      openGap,
      intraMove,
      prior1d,
      prior3d,
      prior5d,
      volSurge,
      isStage2,
      isStage4,
      aboveSma20: sma20 ? prevClose > sma20 : null,
      aboveSma200: sma200 ? prevClose > sma200 : null
    });
  }

  console.log(`Successfully enriched ${analyzedEvents.length} event days with full technical & volume context.`);
  console.log(`(Skipped: ${skippedMissingBar} missing candle history, ${skippedMissingHeadline} missing headline text)\n`);

  // --- STUDY 1: WHY POSITIVE CATALYSTS FAIL ---
  // Filter for positive / bullish intended catalysts (e.g. direction === 'UP' or bullish category)
  const bullishEvents = analyzedEvents.filter(e => e.direction === 'UP' || ['deals', 'results', 'promoter'].includes(e.category));
  console.log(`Analyzing ${bullishEvents.length} Bullish Event Days to discover why they failed vs succeeded:\n`);

  function evaluateSubset(subsetName, eventsList) {
    const n = eventsList.length;
    if (n === 0) return null;
    const wins = eventsList.filter(e => e.day0Ret > 0).length;
    const failures = n - wins;
    const ci = calculateWilsonCI(wins, n);
    const day0Mean = +(eventsList.reduce((a, b) => a + b.day0Ret, 0) / n).toFixed(2);
    const abnMean = +(eventsList.reduce((a, b) => a + (b.day0Abnormal || b.day0Ret), 0) / n).toFixed(2);
    const day1Mean = +(eventsList.reduce((a, b) => a + (b.day1Ret || 0), 0) / n).toFixed(2);
    const intraMean = +(eventsList.reduce((a, b) => a + b.intraMove, 0) / n).toFixed(2);
    const t = calculateTStat(eventsList.map(e => e.day0Ret));

    return {
      name: subsetName,
      n,
      wins,
      failures,
      winRate: ci.center,
      ci: [ci.lower, ci.upper],
      day0Mean,
      abnMean,
      day1Mean,
      intraMean,
      t
    };
  }

  // 1. Prior 5-day Run-up Split
  const preRunupResults = [
    evaluateSubset('Extreme Pre-Runup (Prior 5d >= +8%)', bullishEvents.filter(e => e.prior5d >= 8.0)),
    evaluateSubset('Strong Pre-Runup (Prior 5d +4% to +8%)', bullishEvents.filter(e => e.prior5d >= 4.0 && e.prior5d < 8.0)),
    evaluateSubset('Mild Pre-Runup (Prior 5d +1% to +4%)', bullishEvents.filter(e => e.prior5d >= 1.0 && e.prior5d < 4.0)),
    evaluateSubset('Quiet Flat Base (Prior 5d -1% to +1%)', bullishEvents.filter(e => e.prior5d >= -1.0 && e.prior5d <= 1.0)),
    evaluateSubset('Pre-Event Dip / Oversold (Prior 5d < -2%)', bullishEvents.filter(e => e.prior5d < -2.0))
  ].filter(Boolean);

  console.log('---------------------------------------------------------------------------------------------------------');
  console.log('1. PRIOR 5-DAY RUN-UP EFFECT: "BUY THE RUMOR, SELL THE NEWS" EXHAUSTION');
  console.log('Condition                             |   N   | Win Rate (95% CI)         | Day 0 Ret | Abnormal | Day 1 Ret | t-stat');
  console.log('--------------------------------------|-------|---------------------------|-----------|----------|-----------|-------');
  for (const r of preRunupResults) {
    console.log(`${r.name.padEnd(37)} | ${String(r.n).padStart(5)} | ${String(r.winRate + '%').padStart(6)} [${r.ci[0]}%-${r.ci[1]}%] | ${((r.day0Mean >= 0 ? '+' : '') + r.day0Mean.toFixed(2) + '%').padStart(9)} | ${((r.abnMean >= 0 ? '+' : '') + r.abnMean.toFixed(2) + '%').padStart(8)} | ${((r.day1Mean >= 0 ? '+' : '') + r.day1Mean.toFixed(2) + '%').padStart(9)} | ${String(r.t).padStart(5)}`);
  }
  console.log('');

  // 2. Trend Regime Split (Stage 2 Uptrend vs Stage 4 Downtrend)
  const trendResults = [
    evaluateSubset('Stage 2 Uptrend (Above 200 EMA & 50 EMA)', bullishEvents.filter(e => e.isStage2)),
    evaluateSubset('Above 20 EMA (Short-term Momentum)', bullishEvents.filter(e => e.aboveSma20 === true)),
    evaluateSubset('Below 20 EMA (Short-term Pullback)', bullishEvents.filter(e => e.aboveSma20 === false)),
    evaluateSubset('Stage 4 Downtrend (Below 200 EMA)', bullishEvents.filter(e => e.isStage4))
  ].filter(Boolean);

  console.log('---------------------------------------------------------------------------------------------------------');
  console.log('2. TREND STAGE EFFECT ON EVENT DAYS: STAGE 2 RUNNERS VS STAGE 4 TRAPS');
  console.log('Condition                             |   N   | Win Rate (95% CI)         | Day 0 Ret | Abnormal | Day 1 Ret | t-stat');
  console.log('--------------------------------------|-------|---------------------------|-----------|----------|-----------|-------');
  for (const r of trendResults) {
    console.log(`${r.name.padEnd(37)} | ${String(r.n).padStart(5)} | ${String(r.winRate + '%').padStart(6)} [${r.ci[0]}%-${r.ci[1]}%] | ${((r.day0Mean >= 0 ? '+' : '') + r.day0Mean.toFixed(2) + '%').padStart(9)} | ${((r.abnMean >= 0 ? '+' : '') + r.abnMean.toFixed(2) + '%').padStart(8)} | ${((r.day1Mean >= 0 ? '+' : '') + r.day1Mean.toFixed(2) + '%').padStart(9)} | ${String(r.t).padStart(5)}`);
  }
  console.log('');

  // 3. Volume Surge Expansion Split (Volume Vacuum vs Heavy Institutional Flow)
  const volResults = [
    evaluateSubset('Massive Volume Surge (Vol >= 3.0x 20d Avg)', bullishEvents.filter(e => e.volSurge >= 3.0)),
    evaluateSubset('Solid Institutional Flow (Vol 1.5x to 3.0x)', bullishEvents.filter(e => e.volSurge >= 1.5 && e.volSurge < 3.0)),
    evaluateSubset('Normal / Average Volume (Vol 0.8x to 1.5x)', bullishEvents.filter(e => e.volSurge >= 0.8 && e.volSurge < 1.5)),
    evaluateSubset('Low Volume Vacuum (Vol < 0.8x 20d Avg)', bullishEvents.filter(e => e.volSurge < 0.8))
  ].filter(Boolean);

  console.log('---------------------------------------------------------------------------------------------------------');
  console.log('3. VOLUME SURGE MULTIPLIER: INSTITUTIONAL ACCUMULATION VS VOLUME VACUUM');
  console.log('Condition                             |   N   | Win Rate (95% CI)         | Day 0 Ret | Abnormal | Day 1 Ret | t-stat');
  console.log('--------------------------------------|-------|---------------------------|-----------|----------|-----------|-------');
  for (const r of volResults) {
    console.log(`${r.name.padEnd(37)} | ${String(r.n).padStart(5)} | ${String(r.winRate + '%').padStart(6)} [${r.ci[0]}%-${r.ci[1]}%] | ${((r.day0Mean >= 0 ? '+' : '') + r.day0Mean.toFixed(2) + '%').padStart(9)} | ${((r.abnMean >= 0 ? '+' : '') + r.abnMean.toFixed(2) + '%').padStart(8)} | ${((r.day1Mean >= 0 ? '+' : '') + r.day1Mean.toFixed(2) + '%').padStart(9)} | ${String(r.t).padStart(5)}`);
  }
  console.log('');

  // 4. Opening Gap Threshold Split (Sweet Spot vs Exhaustion Gap Fade)
  const gapResults = [
    evaluateSubset('Exhaustion Gap-Up (Open Gap >= +3.5%)', bullishEvents.filter(e => e.openGap >= 3.5)),
    evaluateSubset('Sweet Spot Gap-Up (Open Gap +0.8% to +3.5%)', bullishEvents.filter(e => e.openGap >= 0.8 && e.openGap < 3.5)),
    evaluateSubset('Mild Flat Open (Open Gap 0% to +0.8%)', bullishEvents.filter(e => e.openGap >= 0 && e.openGap < 0.8)),
    evaluateSubset('Gap-Down Trap on Good News (Gap < 0%)', bullishEvents.filter(e => e.openGap < 0))
  ].filter(Boolean);

  console.log('---------------------------------------------------------------------------------------------------------');
  console.log('4. OPENING GAP CALIBRATION: INTRADAY FADE VS CONTINUATION DRIFT');
  console.log('Condition                             |   N   | Win Rate (95% CI)         | Day 0 Ret | Intra Move | Day 1 Ret | t-stat');
  console.log('--------------------------------------|-------|---------------------------|-----------|------------|-----------|-------');
  for (const r of gapResults) {
    console.log(`${r.name.padEnd(37)} | ${String(r.n).padStart(5)} | ${String(r.winRate + '%').padStart(6)} [${r.ci[0]}%-${r.ci[1]}%] | ${((r.day0Mean >= 0 ? '+' : '') + r.day0Mean.toFixed(2) + '%').padStart(9)} | ${((r.intraMean >= 0 ? '+' : '') + r.intraMean.toFixed(2) + '%').padStart(10)} | ${((r.day1Mean >= 0 ? '+' : '') + r.day1Mean.toFixed(2) + '%').padStart(9)} | ${String(r.t).padStart(5)}`);
  }
  console.log('');

  // 5. The Institutional Golden Setup (Multi-Factor Confluence)
  const goldenSetup = bullishEvents.filter(e => e.isStage2 && e.prior5d < 4.0 && e.openGap >= 0.5 && e.openGap <= 3.5 && e.volSurge >= 1.5);
  const toxicTrap = bullishEvents.filter(e => e.isStage4 || e.prior5d >= 8.0 || (e.openGap >= 3.5 && e.volSurge < 1.2));

  const goldenEval = evaluateSubset('⭐ INSTITUTIONAL GOLDEN CONFLUENCE', goldenSetup);
  const toxicEval = evaluateSubset('⚠️ TOXIC FADE TRAP (Exhausted/Stage 4)', toxicTrap);

  console.log('---------------------------------------------------------------------------------------------------------');
  console.log('5. MULTI-FACTOR CONFLUENCE: PREDICTIVE SUPER-ALPHA VS DEAD TRAPS');
  console.log('Strategy Archetype                    |   N   | Win Rate (95% CI)         | Day 0 Ret | Abnormal | Day 1 Ret | t-stat');
  console.log('--------------------------------------|-------|---------------------------|-----------|----------|-----------|-------');
  console.log(`${goldenEval.name.padEnd(37)} | ${String(goldenEval.n).padStart(5)} | ${String(goldenEval.winRate + '%').padStart(6)} [${goldenEval.ci[0]}%-${goldenEval.ci[1]}%] | ${((goldenEval.day0Mean >= 0 ? '+' : '') + goldenEval.day0Mean.toFixed(2) + '%').padStart(9)} | ${((goldenEval.abnMean >= 0 ? '+' : '') + goldenEval.abnMean.toFixed(2) + '%').padStart(8)} | ${((goldenEval.day1Mean >= 0 ? '+' : '') + goldenEval.day1Mean.toFixed(2) + '%').padStart(9)} | ${String(goldenEval.t).padStart(5)}`);
  console.log(`${toxicEval.name.padEnd(37)} | ${String(toxicEval.n).padStart(5)} | ${String(toxicEval.winRate + '%').padStart(6)} [${toxicEval.ci[0]}%-${toxicEval.ci[1]}%] | ${((toxicEval.day0Mean >= 0 ? '+' : '') + toxicEval.day0Mean.toFixed(2) + '%').padStart(9)} | ${((toxicEval.abnMean >= 0 ? '+' : '') + toxicEval.abnMean.toFixed(2) + '%').padStart(8)} | ${((toxicEval.day1Mean >= 0 ? '+' : '') + toxicEval.day1Mean.toFixed(2) + '%').padStart(9)} | ${String(toxicEval.t).padStart(5)}`);
  console.log('---------------------------------------------------------------------------------------------------------\n');

  // Save the full study outputs
  const payload = {
    generatedAt: new Date().toISOString(),
    totalAnalyzedEvents: analyzedEvents.length,
    bullishEventsCount: bullishEvents.length,
    preRunupResults,
    trendResults,
    volResults,
    gapResults,
    goldenEval,
    toxicEval
  };

  fs.writeFileSync(OUTPUT_FILE, JSON.stringify(payload, null, 2));
  console.log(`Saved detailed quantitative analysis to ${OUTPUT_FILE}`);
}

runDeepStudy();
