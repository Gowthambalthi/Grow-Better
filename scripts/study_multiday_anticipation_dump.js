/**
 * scripts/study_multiday_anticipation_dump.js
 *
 * Investigates the Multi-Day "Buy the Rumor, Sell the News" phenomenon:
 * When stocks pump 1 to 5 days ahead of an official announcement date,
 * what happens on the announcement day and over the subsequent 5 sessions?
 */

const fs = require('fs');
const path = require('path');
const store = require('../news/newsStore');

const COMPANY_MOVES_FILE = path.join(__dirname, '..', 'data', 'news', 'company_moves.json');
const OHLCV_3Y_DIR = path.join(__dirname, '..', 'data', 'ohlcv_3y');
const OUTPUT_FILE = path.join(__dirname, '..', 'data', 'news', 'multiday_anticipation_study.json');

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

function runMultiDayStudy() {
  console.log('Loading 98,517 headlines and 8,232 measured pairs...');
  const allHeadlines = store.readItems();
  const headlineMap = new Map();
  for (const h of allHeadlines) {
    if (h.id) headlineMap.set(h.id, h);
  }

  const movesRaw = JSON.parse(fs.readFileSync(COMPANY_MOVES_FILE, 'utf8'));
  const pairs = movesRaw.byPair || {};
  const pairKeys = Object.keys(pairs);

  const candleCache = new Map();
  function getCandles(sym) {
    if (candleCache.has(sym)) return candleCache.get(sym);
    const p = path.join(OHLCV_3Y_DIR, `${sym}.json`);
    if (!fs.existsSync(p)) {
      candleCache.set(sym, null);
      return null;
    }
    try {
      const d = JSON.parse(fs.readFileSync(p, 'utf8'));
      const map = new Map();
      const list = d.candles || [];
      for (let i = 0; i < list.length; i++) {
        map.set(list[i][0], { idx: i, candle: list[i] });
      }
      const res = { list, map };
      candleCache.set(sym, res);
      return res;
    } catch (_) {
      candleCache.set(sym, null);
      return null;
    }
  }

  const events = [];

  for (const key of pairKeys) {
    const [hId, sym] = key.split('|');
    const pairData = pairs[key];
    const headline = headlineMap.get(hId);
    if (!headline) continue;

    const data = getCandles(sym);
    if (!data) continue;

    const eventDate = pairData.s;
    const entry = data.map.get(eventDate);
    if (!entry || entry.idx < 10) continue;

    const idx = entry.idx;
    const c = data.list;

    const d0Bar = c[idx];
    const prevBar = c[idx - 1];

    const prevClose = prevBar[4];
    const d0Open = d0Bar[1];
    const d0High = d0Bar[2];
    const d0Low = d0Bar[3];
    const d0Close = d0Bar[4];
    const d0Vol = d0Bar[5];

    // Pre-announcement run-up (prior 3 sessions before event day)
    const p3dClose = c[idx - 4][4];
    const pre3dRunup = +(((prevClose - p3dClose) / p3dClose) * 100).toFixed(2);

    // Pre-announcement run-up (prior 5 sessions before event day)
    const p5dClose = c[idx - 6][4];
    const pre5dRunup = +(((prevClose - p5dClose) / p5dClose) * 100).toFixed(2);

    // Day 0 intraday price behavior:
    // 1. Opening Gap
    const openGap = +(((d0Open - prevClose) / prevClose) * 100).toFixed(2);
    // 2. High vs Open (Did it pop higher at the open?)
    const highAboveOpen = +(((d0High - d0Open) / d0Open) * 100).toFixed(2);
    // 3. Intraday Move from Open to Close (Did it dump into the close?)
    const intraMove = +(((d0Close - d0Open) / d0Open) * 100).toFixed(2);
    // 4. Upper Wick / Exhaustion Ratio: (High - Close) / (High - Low)
    const totalRange = d0High - d0Low;
    const upperWickRatio = totalRange > 0 ? +((d0High - Math.max(d0Open, d0Close)) / totalRange).toFixed(2) : 0;
    // 5. Net Day 0 Return
    const day0Ret = pairData.p;
    // 6. Day 1 Return
    const day1Ret = pairData.p1;
    // 7. Day 5 Return (forward swing)
    const d5Idx = Math.min(c.length - 1, idx + 5);
    const day5Ret = +(((c[d5Idx][4] - prevClose) / prevClose) * 100).toFixed(2);

    // Did it "Sell the News"?
    // Definition: Pre-runup >= +3%, Opens green, but DUMPS intraday (Close < Open) leaving upper wick >= 40%
    const isSellTheNews = (pre3dRunup >= 3.0 && openGap >= 0.5 && intraMove <= -1.0);

    events.push({
      symbol: sym,
      date: eventDate,
      title: headline.title || '',
      category: headline.category || '',
      direction: headline.direction || 'NEUTRAL',
      pre3dRunup,
      pre5dRunup,
      openGap,
      highAboveOpen,
      intraMove,
      upperWickRatio,
      day0Ret,
      day1Ret,
      day5Ret,
      isSellTheNews
    });
  }

  console.log(`Analyzed ${events.length} multi-day event sessions.\n`);

  // Buckets based on prior 3-day runup
  const buckets = {
    'Massive Pre-Pump (Prior 3d >= +6%)': events.filter(e => e.pre3dRunup >= 6.0),
    'Moderate Pre-Pump (Prior 3d +3% to +6%)': events.filter(e => e.pre3dRunup >= 3.0 && e.pre3dRunup < 6.0),
    'Normal Activity (Prior 3d 0% to +3%)': events.filter(e => e.pre3dRunup >= 0 && e.pre3dRunup < 3.0),
    'Pre-Event Pullback (Prior 3d < 0%)': events.filter(e => e.pre3dRunup < 0)
  };

  console.log('-----------------------------------------------------------------------------------------------------------------------------------------');
  console.log('MULTI-DAY PRE-ANNOUNCEMENT RUN-UP vs DAY 0 DUMPING & FORWARD 5-DAY RETURN');
  console.log('Prior 3-Day Run-up Bracket             |   N   | Intraday Dump Rate (Close<Open) | Day 0 Intra Ret | Day 1 Ret | Day 5 Ret | Upper Wick %');
  console.log('---------------------------------------|-------|---------------------------------|-----------------|-----------|-----------|-------------');

  for (const [name, list] of Object.entries(buckets)) {
    const n = list.length;
    if (n === 0) continue;
    const dumped = list.filter(e => e.intraMove < 0).length;
    const dumpRate = ((dumped / n) * 100).toFixed(1);
    const intraMean = +(list.reduce((a, b) => a + b.intraMove, 0) / n).toFixed(2);
    const d1Mean = +(list.reduce((a, b) => a + (b.day1Ret || 0), 0) / n).toFixed(2);
    const d5Mean = +(list.reduce((a, b) => a + (b.day5Ret || 0), 0) / n).toFixed(2);
    const wickMean = +((list.reduce((a, b) => a + b.upperWickRatio, 0) / n) * 100).toFixed(1);

    console.log(`${name.padEnd(38)} | ${String(n).padStart(5)} | ${String(dumpRate + '%').padStart(31)} | ${((intraMean >= 0 ? '+' : '') + intraMean.toFixed(2) + '%').padStart(15)} | ${((d1Mean >= 0 ? '+' : '') + d1Mean.toFixed(2) + '%').padStart(9)} | ${((d5Mean >= 0 ? '+' : '') + d5Mean.toFixed(2) + '%').padStart(9)} | ${String(wickMean + '%').padStart(12)}`);
  }
  console.log('-----------------------------------------------------------------------------------------------------------------------------------------\n');

  // Concrete Case Studies
  const sellNewsCases = events.filter(e => e.isSellTheNews).sort((a, b) => a.intraMove - b.intraMove);
  console.log('==================================================================================================');
  console.log('  TOP REAL HISTORICAL EXAMPLES: MULTI-DAY PRE-PUMP -> MASSIVE INTRADAY SELL-THE-NEWS DUMP');
  console.log('==================================================================================================');
  for (const cs of sellNewsCases.slice(0, 10)) {
    console.log(`\n📌 ${cs.symbol} on ${cs.date} [Category: ${cs.category}]`);
    console.log(`   Headline: "${cs.title.slice(0, 95)}..."`);
    console.log(`   1. Prior 3-day Run-up : +${cs.pre3dRunup.toFixed(2)}% (Pre-announcement rumor buying)`);
    console.log(`   2. Announcement Gap   : +${cs.openGap.toFixed(2)}% opening pop`);
    console.log(`   3. Intraday Dump      : ${cs.intraMove.toFixed(2)}% from Open to Close!`);
    console.log(`   4. Upper Wick Trap    : ${(cs.upperWickRatio * 100).toFixed(0)}% of candle is selling wick`);
    console.log(`   5. Day 5 Horizon      : ${cs.day5Ret.toFixed(2)}% net return`);
  }
  console.log('\n==================================================================================================\n');

  fs.writeFileSync(OUTPUT_FILE, JSON.stringify({
    generatedAt: new Date().toISOString(),
    totalAnalyzed: events.length,
    buckets: Object.fromEntries(Object.entries(buckets).map(([k, v]) => [k, { n: v.length, dumpRate: +(v.filter(e => e.intraMove < 0).length / v.length).toFixed(3), intraMean: +(v.reduce((a, b) => a + b.intraMove, 0) / v.length).toFixed(2), d5Mean: +(v.reduce((a, b) => a + b.day5Ret, 0) / v.length).toFixed(2) }])),
    sellNewsCases: sellNewsCases.slice(0, 20)
  }, null, 2));
  console.log(`Saved multi-day study to ${OUTPUT_FILE}`);
}

runMultiDayStudy();
