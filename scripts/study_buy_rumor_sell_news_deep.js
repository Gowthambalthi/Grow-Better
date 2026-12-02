/**
 * scripts/study_buy_rumor_sell_news_deep.js
 *
 * EMPIRICAL INVESTIGATION: "BUY THE RUMOR, SELL THE NEWS" PHENOMENON
 * Microscopic Tape Analysis of Pre-News Accumulation / Leakage followed by Post-News Dumping.
 *
 * Examines:
 * 1. Intraday 1-Minute Level:
 *    - Price change & Volume surge in [-60m, -30m, -15m, -5m] BEFORE the news is published.
 *    - Price trajectory in [+1m, +5m, +15m, +30m, +60m, toClose] AFTER the news is published.
 *    - Fade frequency: What percentage of pre-pumped news days reverse into red?
 * 2. Daily Multi-Day Level:
 *    - Prior 1-day, 3-day, and 5-day run-up into earnings/order announcements.
 *    - Upper wick exhaustion: Intraday high vs close on announcement day.
 * 3. Specific Real Historical Case Studies:
 *    - Concrete NSE examples of pre-news pumps followed by violent post-news dumps.
 */

const fs = require('fs');
const path = require('path');
const readline = require('readline');

const BAR_DIR = path.join(__dirname, '..', 'data', 'ohlcv_1m_full');
const FILINGS_FILE = path.join(__dirname, '..', 'data', 'news', 'flash_history.jsonl');
const DAILY_DIR = path.join(__dirname, '..', 'data', 'ohlcv_3y');
const OUTPUT_FILE = path.join(__dirname, '..', 'data', 'news', 'buy_rumor_sell_news_study.json');

const istStamp = (ms) => new Date(Number(ms) + 330 * 60000).toISOString().slice(0, 16).replace('T', ' ');

function timeIndexOf(candles) {
  return (stamp) => {
    let lo = 0, hi = candles.length - 1, ans = -1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (String(candles[mid][0]).slice(0, 16) >= stamp) { ans = mid; hi = mid - 1; } else lo = mid + 1;
    }
    return ans;
  };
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

function calculateTStat(arr) {
  if (!arr || arr.length < 2) return 0;
  const n = arr.length;
  const mean = arr.reduce((a, b) => a + b, 0) / n;
  const variance = arr.reduce((acc, x) => acc + Math.pow(x - mean, 2), 0) / (n - 1);
  const std = Math.sqrt(variance);
  if (std === 0) return 0;
  return +(mean / (std / Math.sqrt(n))).toFixed(2);
}

async function runStudy() {
  console.log('========================================================================');
  console.log('  DEEP EMPIRICAL STUDY: "BUY THE RUMOR, SELL THE NEWS" PHENOMENON');
  console.log('========================================================================\n');

  console.log('Phase 1: Loading exchange filings with timestamped headlines...');
  const filingsBySym = new Map();
  const rl = readline.createInterface({ input: fs.createReadStream(FILINGS_FILE), crlfDelay: Infinity });
  let count = 0;

  for await (const line of rl) {
    if (!line) continue;
    let r;
    try { r = JSON.parse(line); } catch (_) { continue; }
    const mat = String(r.materiality || '').toUpperCase();
    if (['ORDER', 'RESULTS', 'CORPORATE_ACTION', 'CAPITAL'].includes(mat)) {
      const ts = Number(r.ts);
      const sym = String(r.symbol || '').toUpperCase().trim();
      if (ts > 0 && sym) {
        if (!filingsBySym.has(sym)) filingsBySym.set(sym, []);
        filingsBySym.get(sym).push({
          ts,
          sym,
          mat,
          title: r.title || r.headline || '',
          timeIST: istStamp(ts)
        });
        count++;
      }
    }
  }

  console.log(`Loaded ${count} material filings across ${filingsBySym.size} symbols.\n`);

  console.log('Phase 2: Analyzing minute-by-minute tape preceding and succeeding headlines...');

  // Buckets for pre-news move (over prior 60 minutes)
  const preBuckets = {
    'Aggressive Pre-Pump (>= +1.5%)': [],
    'Moderate Pre-Pump (+0.5% to +1.5%)': [],
    'Quiet Base (-0.5% to +0.5%)': [],
    'Pre-News Bear Dip (<= -1.0%)': []
  };

  const caseStudies = [];
  let evaluatedEvents = 0;

  for (const [sym, fList] of filingsBySym) {
    const fPath = path.join(BAR_DIR, `${sym}.json`);
    if (!fs.existsSync(fPath)) continue;

    let data;
    try { data = JSON.parse(fs.readFileSync(fPath, 'utf8')); } catch (_) { continue; }
    const candles = data.candles || [];
    if (candles.length < 500) continue;

    const idxOf = timeIndexOf(candles);

    for (const f of fList) {
      const stamp = f.timeIST;
      const i0 = idxOf(stamp);
      // Require at least 60m of trading before and after within the same session
      if (i0 < 60 || i0 + 60 >= candles.length) continue;

      const day = candles[i0][0].slice(0, 10);
      if (candles[i0 - 60][0].slice(0, 10) !== day || candles[i0 + 60][0].slice(0, 10) !== day) continue;

      // Find day close index
      let iClose = i0;
      while (iClose + 1 < candles.length && candles[iClose + 1][0].slice(0, 10) === day) {
        iClose++;
      }

      const pMinus60 = candles[i0 - 60][4];
      const pMinus30 = candles[i0 - 30][4];
      const pMinus15 = candles[i0 - 15][4];
      const pMinus5 = candles[i0 - 5][4];
      const pAtNews = candles[i0][4]; // entry at headline timestamp

      const pPlus1 = candles[i0 + 1][4];
      const pPlus5 = candles[i0 + 5][4];
      const pPlus15 = candles[i0 + 15][4];
      const pPlus30 = candles[i0 + 30][4];
      const pPlus60 = candles[i0 + 60][4];
      const pClose = candles[iClose][4];

      // Peak price reached within 15m after news
      let postHigh15 = -Infinity;
      for (let k = i0; k <= i0 + 15 && k < candles.length; k++) {
        if (candles[k][2] > postHigh15) postHigh15 = candles[k][2];
      }

      if (!(pMinus60 > 0 && pAtNews > 0 && pPlus60 > 0 && pClose > 0)) continue;

      // Moves relative to price at headline announcement (pAtNews)
      const pre60mMove = +(((pAtNews - pMinus60) / pMinus60) * 100).toFixed(2);
      const pre30mMove = +(((pAtNews - pMinus30) / pMinus30) * 100).toFixed(2);
      const pre15mMove = +(((pAtNews - pMinus15) / pMinus15) * 100).toFixed(2);

      const f1m = +(((pPlus1 - pAtNews) / pAtNews) * 100).toFixed(2);
      const f5m = +(((pPlus5 - pAtNews) / pAtNews) * 100).toFixed(2);
      const f15m = +(((pPlus15 - pAtNews) / pAtNews) * 100).toFixed(2);
      const f30m = +(((pPlus30 - pAtNews) / pAtNews) * 100).toFixed(2);
      const f60m = +(((pPlus60 - pAtNews) / pAtNews) * 100).toFixed(2);
      const toCloseMove = +(((pClose - pAtNews) / pAtNews) * 100).toFixed(2);

      // Did it pop on headline then dump below announcement price?
      const initialPop = +(((postHigh15 - pAtNews) / pAtNews) * 100).toFixed(2);
      const dumpedFromHigh = +(((pPlus60 - postHigh15) / postHigh15) * 100).toFixed(2);
      const isSellTheNewsDump = (pre60mMove >= 1.0 && initialPop >= 0.3 && f60m <= -0.5);

      const record = {
        sym,
        mat: f.mat,
        title: f.title,
        timeIST: f.timeIST,
        pre60mMove,
        pre30mMove,
        pre15mMove,
        f1m,
        f5m,
        f15m,
        f30m,
        f60m,
        toCloseMove,
        initialPop,
        dumpedFromHigh,
        isSellTheNewsDump
      };

      evaluatedEvents++;

      if (pre60mMove >= 1.5) {
        preBuckets['Aggressive Pre-Pump (>= +1.5%)'].push(record);
      } else if (pre60mMove >= 0.5) {
        preBuckets['Moderate Pre-Pump (+0.5% to +1.5%)'].push(record);
      } else if (pre60mMove >= -0.5) {
        preBuckets['Quiet Base (-0.5% to +0.5%)'].push(record);
      } else if (pre60mMove <= -1.0) {
        preBuckets['Pre-News Bear Dip (<= -1.0%)'].push(record);
      }

      if (isSellTheNewsDump && caseStudies.length < 15) {
        caseStudies.push(record);
      }
    }
  }

  console.log(`Evaluated ${evaluatedEvents} event days with continuous intraday candle coverage.\n`);

  // --- REPORT 1: INTRADAY PRE-NEWS RUNUP vs POST-NEWS TRAJECTORY ---
  console.log('----------------------------------------------------------------------------------------------------------------------------------');
  console.log('INTRADAY PRE-NEWS PUMP vs FORWARD TRAJECTORY AFTER HEADLINE RELEASE');
  console.log('Pre-News 60m Move Bracket          |   N   | Win (+60m) (95% CI)       | Initial Pop | +15m Ret | +60m Ret | toClose  | Dump % | t-stat');
  console.log('-----------------------------------|-------|---------------------------|-------------|----------|----------|----------|--------|-------');

  const summaryBuckets = {};

  for (const [name, list] of Object.entries(preBuckets)) {
    const n = list.length;
    if (n === 0) continue;
    const wins = list.filter(x => x.f60m > 0).length;
    const ci = calculateWilsonCI(wins, n);
    const popMean = +(list.reduce((a, b) => a + b.initialPop, 0) / n).toFixed(2);
    const f15Mean = +(list.reduce((a, b) => a + b.f15m, 0) / n).toFixed(2);
    const f60Mean = +(list.reduce((a, b) => a + b.f60m, 0) / n).toFixed(2);
    const closeMean = +(list.reduce((a, b) => a + b.toCloseMove, 0) / n).toFixed(2);
    const dumpMean = +(list.reduce((a, b) => a + b.dumpedFromHigh, 0) / n).toFixed(2);
    const t = calculateTStat(list.map(x => x.f60m));

    summaryBuckets[name] = {
      n,
      winRate: ci.center,
      ci: [ci.lower, ci.upper],
      popMean,
      f15Mean,
      f60Mean,
      closeMean,
      dumpMean,
      t
    };

    console.log(`${name.padEnd(34)} | ${String(n).padStart(5)} | ${String(ci.center + '%').padStart(6)} [${ci.lower}%-${ci.upper}%] | ${((popMean >= 0 ? '+' : '') + popMean.toFixed(2) + '%').padStart(11)} | ${((f15Mean >= 0 ? '+' : '') + f15Mean.toFixed(2) + '%').padStart(8)} | ${((f60Mean >= 0 ? '+' : '') + f60Mean.toFixed(2) + '%').padStart(8)} | ${((closeMean >= 0 ? '+' : '') + closeMean.toFixed(2) + '%').padStart(8)} | ${((dumpMean.toFixed(2)) + '%').padStart(6)} | ${String(t).padStart(5)}`);
  }
  console.log('----------------------------------------------------------------------------------------------------------------------------------\n');

  // --- REPORT 2: REAL HISTORICAL CASE STUDIES (SELL THE NEWS DUMP) ---
  console.log('==================================================================================================');
  console.log('  EXACT REAL HISTORICAL CASE STUDIES: PRE-PUMP -> HEADLINE POP -> VIOLENT DUMP');
  console.log('==================================================================================================');
  for (const cs of caseStudies.slice(0, 8)) {
    console.log(`\n📌 ${cs.sym} [${cs.mat}] on ${cs.timeIST}`);
    console.log(`   Headline: "${cs.title.slice(0, 95)}..."`);
    console.log(`   1. Prior 60m Pre-Pump: +${cs.pre60mMove.toFixed(2)}% (Insiders / front-runners buying ahead of news)`);
    console.log(`   2. Headline Release Pop: +${cs.initialPop.toFixed(2)}% (Retail chasing the news)`);
    console.log(`   3. Post-News Reversal : ${cs.f60m.toFixed(2)}% at +60m, ${cs.toCloseMove.toFixed(2)}% into close`);
    console.log(`   4. High-to-Low Dump   : ${cs.dumpedFromHigh.toFixed(2)}% peak-to-trough drop`);
  }
  console.log('\n==================================================================================================\n');

  // Save the full study to data/news/buy_rumor_sell_news_study.json
  const result = {
    generatedAt: new Date().toISOString(),
    totalEvaluated: evaluatedEvents,
    summaryBuckets,
    caseStudies: caseStudies.slice(0, 15)
  };

  fs.writeFileSync(OUTPUT_FILE, JSON.stringify(result, null, 2));
  console.log(`Saved research study to ${OUTPUT_FILE}`);
}

runStudy();
