/**
 * scripts/study_micro_10min_window.js
 *
 * HYPER-FOCUSED 10-MINUTE INTRADAY MICROSTUDY
 * Evaluates the exact 10 minutes BEFORE news vs 10 minutes AFTER news.
 *
 * Micro Questions Answered:
 * 1. If buyers bought in the last 10 minutes before the news (pre-pump),
 *    does it dump in the 10 minutes after?
 * 2. If the stock was quiet in the last 10 minutes, how does it move in the next 10 minutes?
 * 3. What is the minute-by-minute curve: t+1, t+2, t+3, t+5, t+10?
 * 4. At what exact minute does the move peak (optimal intraday exit)?
 * 5. What are the win rates, Wilson 95% CIs, and t-stats at t+3, t+5, and t+10?
 */

const fs = require('fs');
const path = require('path');
const readline = require('readline');

const BAR_DIR = path.join(__dirname, '..', 'data', 'ohlcv_1m_full');
const FILINGS_FILE = path.join(__dirname, '..', 'data', 'news', 'flash_history.jsonl');
const OUTPUT_FILE = path.join(__dirname, '..', 'data', 'news', 'micro_10min_study.json');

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

async function run10MinStudy() {
  console.log('========================================================================');
  console.log('  10-MINUTE MICRO INTRADAY STUDY: PRE-10M vs POST-10M TAPE TRAJECTORY');
  console.log('========================================================================\n');

  console.log('Loading live exchange filings...');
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

  console.log(`Loaded ${count} filings across ${filingsBySym.size} symbols.\n`);

  // Target groups based on the LAST 10 MINUTES before news:
  const groups = {
    'Pumped in Last 10m (Pre-10m >= +0.8%)': [],
    'Mild Run in Last 10m (Pre-10m +0.3% to +0.8%)': [],
    'Quiet Base in Last 10m (|Pre-10m| <= 0.2%)': [],
    'Dipped in Last 10m (Pre-10m <= -0.5%)': []
  };

  // Track minute-by-minute trajectory: t+1 through t+10
  const minuteCurves = {
    all: Array(10).fill(0).map(() => []),
    pumped: Array(10).fill(0).map(() => []),
    quiet: Array(10).fill(0).map(() => []),
    dipped: Array(10).fill(0).map(() => [])
  };

  let evaluated = 0;
  const concreteExamples = [];

  // Iterate over files
  const availableFiles = fs.readdirSync(BAR_DIR).filter(f => f.endsWith('.json'));
  console.log(`Found ${availableFiles.length} stock candle files. Processing in-session 10m windows...`);

  for (const file of availableFiles) {
    const sym = file.replace('.json', '');
    const fList = filingsBySym.get(sym);
    if (!fList || fList.length === 0) continue;

    let data;
    try {
      data = JSON.parse(fs.readFileSync(path.join(BAR_DIR, file), 'utf8'));
    } catch (_) {
      continue;
    }

    const candles = data.candles || [];
    if (candles.length < 200) continue;

    const idxOf = timeIndexOf(candles);

    for (const f of fList) {
      const stamp = f.timeIST;
      // Filter for market hours: 09:25 to 15:20 IST (must have 10m before and 10m after inside the same session)
      const timeStr = stamp.slice(11, 16);
      if (timeStr < '09:25' || timeStr > '15:20') continue;

      const i0 = idxOf(stamp);
      if (i0 < 10 || i0 + 10 >= candles.length) continue;

      const day = candles[i0][0].slice(0, 10);
      if (candles[i0 - 10][0].slice(0, 10) !== day || candles[i0 + 10][0].slice(0, 10) !== day) continue;

      const pMinus10 = candles[i0 - 10][4]; // Close 10 min before
      const pMinus5 = candles[i0 - 5][4];  // Close 5 min before
      const pAtNews = candles[i0][4];     // Close at announcement

      if (!(pMinus10 > 0 && pAtNews > 0)) continue;

      const pre10mMove = +(((pAtNews - pMinus10) / pMinus10) * 100).toFixed(2);
      const pre5mMove = +(((pAtNews - pMinus5) / pMinus5) * 500).toFixed(2);

      // Trajectory 1 to 10 minutes post news
      const postMinMoves = [];
      let maxHigh = -Infinity;
      let minLow = Infinity;
      let peakMinute = 0;

      for (let m = 1; m <= 10; m++) {
        const bar = candles[i0 + m];
        const close = bar[4];
        const high = bar[2];
        const low = bar[3];

        if (high > maxHigh) {
          maxHigh = high;
          peakMinute = m;
        }
        if (low < minLow) minLow = low;

        const moveFromNews = +(((close - pAtNews) / pAtNews) * 100).toFixed(2);
        postMinMoves.push(moveFromNews);
      }

      const m1 = postMinMoves[0];
      const m2 = postMinMoves[1];
      const m3 = postMinMoves[2];
      const m5 = postMinMoves[4];
      const m10 = postMinMoves[9];

      const maxHighPct = +(((maxHigh - pAtNews) / pAtNews) * 100).toFixed(2);
      const minLowPct = +(((minLow - pAtNews) / pAtNews) * 100).toFixed(2);
      const dumpFromPeak = +(((candles[i0 + 10][4] - maxHigh) / maxHigh) * 100).toFixed(2);

      evaluated++;

      // Record curve
      for (let m = 0; m < 10; m++) {
        minuteCurves.all[m].push(postMinMoves[m]);
      }

      const rec = {
        sym,
        mat: f.mat,
        title: f.title,
        timeIST: f.timeIST,
        pre10mMove,
        m1,
        m2,
        m3,
        m5,
        m10,
        maxHighPct,
        minLowPct,
        peakMinute,
        dumpFromPeak
      };

      if (pre10mMove >= 0.8) {
        groups['Pumped in Last 10m (Pre-10m >= +0.8%)'].push(rec);
        for (let m = 0; m < 10; m++) minuteCurves.pumped[m].push(postMinMoves[m]);
        if (dumpFromPeak <= -1.0 && concreteExamples.length < 15) {
          concreteExamples.push(rec);
        }
      } else if (pre10mMove >= 0.3) {
        groups['Mild Run in Last 10m (Pre-10m +0.3% to +0.8%)'].push(rec);
      } else if (Math.abs(pre10mMove) <= 0.2) {
        groups['Quiet Base in Last 10m (|Pre-10m| <= 0.2%)'].push(rec);
        for (let m = 0; m < 10; m++) minuteCurves.quiet[m].push(postMinMoves[m]);
      } else if (pre10mMove <= -0.5) {
        groups['Dipped in Last 10m (Pre-10m <= -0.5%)'].push(rec);
        for (let m = 0; m < 10; m++) minuteCurves.dipped[m].push(postMinMoves[m]);
      }
    }
  }

  console.log(`Evaluated ${evaluated} strictly in-session live news events.\n`);

  // --- REPORT 1: PRE-10M CONDITION vs POST-10M OUTCOME ---
  console.log('---------------------------------------------------------------------------------------------------------------------------------------------');
  console.log('PRE-NEWS 10-MINUTE BEHAVIOR vs POST-NEWS 10-MINUTE INTRADAY TRAJECTORY');
  console.log('Pre-News 10m Condition             |   N   | Win (+10m) (95% CI)       | Max Peak | t+1 Min | t+3 Min | t+5 Min | t+10 Min | Dump from Peak');
  console.log('-----------------------------------|-------|---------------------------|----------|---------|---------|---------|----------|---------------');

  const summary = {};

  for (const [name, list] of Object.entries(groups)) {
    const n = list.length;
    if (n === 0) continue;
    const wins = list.filter(x => x.m10 > 0).length;
    const ci = calculateWilsonCI(wins, n);
    const peakMean = +(list.reduce((a, b) => a + b.maxHighPct, 0) / n).toFixed(2);
    const m1Mean = +(list.reduce((a, b) => a + b.m1, 0) / n).toFixed(2);
    const m3Mean = +(list.reduce((a, b) => a + b.m3, 0) / n).toFixed(2);
    const m5Mean = +(list.reduce((a, b) => a + b.m5, 0) / n).toFixed(2);
    const m10Mean = +(list.reduce((a, b) => a + b.m10, 0) / n).toFixed(2);
    const dumpMean = +(list.reduce((a, b) => a + b.dumpFromPeak, 0) / n).toFixed(2);

    summary[name] = {
      n,
      winRate: ci.center,
      ci: [ci.lower, ci.upper],
      peakMean,
      m1Mean,
      m3Mean,
      m5Mean,
      m10Mean,
      dumpMean
    };

    console.log(`${name.padEnd(34)} | ${String(n).padStart(5)} | ${String(ci.center + '%').padStart(6)} [${ci.lower}%-${ci.upper}%] | ${((peakMean >= 0 ? '+' : '') + peakMean.toFixed(2) + '%').padStart(8)} | ${((m1Mean >= 0 ? '+' : '') + m1Mean.toFixed(2) + '%').padStart(7)} | ${((m3Mean >= 0 ? '+' : '') + m3Mean.toFixed(2) + '%').padStart(7)} | ${((m5Mean >= 0 ? '+' : '') + m5Mean.toFixed(2) + '%').padStart(7)} | ${((m10Mean >= 0 ? '+' : '') + m10Mean.toFixed(2) + '%').padStart(8)} | ${((dumpMean.toFixed(2)) + '%').padStart(14)}`);
  }
  console.log('---------------------------------------------------------------------------------------------------------------------------------------------\n');

  // --- REPORT 2: MINUTE-BY-MINUTE MICRO TRAJECTORY (t+1 TO t+10) ---
  console.log('==================================================================================================');
  console.log('  MINUTE-BY-MINUTE MICRO PATH: EXACT TRAJECTORY FROM t+1 TO t+10 MINUTES');
  console.log('==================================================================================================');
  console.log('Minute:     | t+1m   | t+2m   | t+3m   | t+4m   | t+5m   | t+6m   | t+7m   | t+8m   | t+9m   | t+10m');
  console.log('------------|--------|--------|--------|--------|--------|--------|--------|--------|--------|------');

  function printCurveRow(label, arrOfLists) {
    const means = arrOfLists.map(list => {
      if (!list || list.length === 0) return '  —   ';
      const m = list.reduce((a, b) => a + b, 0) / list.length;
      return (m >= 0 ? '+' : '') + m.toFixed(2) + '%';
    });
    console.log(`${label.padEnd(11)} | ` + means.map(s => s.padStart(6)).join(' | '));
  }

  printCurveRow('All News', minuteCurves.all);
  printCurveRow('Pre-Pumped', minuteCurves.pumped);
  printCurveRow('Quiet Base', minuteCurves.quiet);
  printCurveRow('Pre-Dipped', minuteCurves.dipped);
  console.log('==================================================================================================\n');

  // --- REPORT 3: REAL CONCRETE 10-MINUTE CASE STUDIES ---
  console.log('==================================================================================================');
  console.log('  REAL CONCRETE INTRADAY 10-MINUTE EXAMPLES: PRE-PUMP (10m) -> DUMP (10m)');
  console.log('==================================================================================================');
  for (const cs of concreteExamples.slice(0, 8)) {
    console.log(`\n📌 ${cs.sym} [${cs.mat}] on ${cs.timeIST}`);
    console.log(`   Headline: "${cs.title.slice(0, 95)}..."`);
    console.log(`   1. Last 10m Pre-Pump : +${cs.pre10mMove.toFixed(2)}% in the 10 minutes right before the news`);
    console.log(`   2. Post-News Peak    : +${cs.maxHighPct.toFixed(2)}% (hit at minute t+${cs.peakMinute})`);
    console.log(`   3. Trajectory        : t+1: ${cs.m1.toFixed(2)}% | t+3: ${cs.m3.toFixed(2)}% | t+5: ${cs.m5.toFixed(2)}% | t+10: ${cs.m10.toFixed(2)}%`);
    console.log(`   4. 10m Dump from Top : ${cs.dumpFromPeak.toFixed(2)}% collapse!`);
  }
  console.log('\n==================================================================================================\n');

  // Write outputs
  fs.writeFileSync(OUTPUT_FILE, JSON.stringify({
    generatedAt: new Date().toISOString(),
    totalEvaluated: evaluated,
    summary,
    minuteCurves: {
      all: minuteCurves.all.map(l => +(l.reduce((a,b)=>a+b,0)/(l.length||1)).toFixed(3)),
      pumped: minuteCurves.pumped.map(l => +(l.reduce((a,b)=>a+b,0)/(l.length||1)).toFixed(3)),
      quiet: minuteCurves.quiet.map(l => +(l.reduce((a,b)=>a+b,0)/(l.length||1)).toFixed(3)),
      dipped: minuteCurves.dipped.map(l => +(l.reduce((a,b)=>a+b,0)/(l.length||1)).toFixed(3))
    },
    concreteExamples: concreteExamples.slice(0, 15)
  }, null, 2));

  console.log(`Saved 10-minute micro study to ${OUTPUT_FILE}`);
}

run10MinStudy();
