'use strict';

const fs = require('fs');
const path = require('path');
const readline = require('readline');

const BAR_DIR = path.join(__dirname, '..', 'data', 'ohlcv_1m_full');
const FILINGS = path.join(__dirname, '..', 'data', 'news', 'flash_history.jsonl');

const istStamp = (ms) => new Date(Number(ms) + 330 * 60000).toISOString().slice(0, 16).replace('T', ' ');
const istHour = (ms) => new Date(Number(ms) + 330 * 60000).getUTCHours();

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

async function run() {
  console.log('Loading filings for comprehensive predictive discovery...');
  const filingsBySym = new Map();
  const rl = readline.createInterface({ input: fs.createReadStream(FILINGS), crlfDelay: Infinity });
  let count = 0;

  for await (const line of rl) {
    if (!line) continue;
    let r; try { r = JSON.parse(line); } catch(_) { continue; }
    const mat = String(r.materiality || '').toUpperCase();
    if (mat === 'ORDER' || mat === 'RESULTS' || mat === 'CORPORATE_ACTION') {
      const ts = Number(r.ts);
      const sym = String(r.symbol || '').toUpperCase().trim();
      if (ts > 0 && sym) {
        if (!filingsBySym.has(sym)) filingsBySym.set(sym, []);
        filingsBySym.get(sym).push({ ts, sym, mat, title: r.title || '' });
        count++;
      }
    }
    if (count >= 30000) break;
  }

  console.log(`Loaded ${count} filings across ${filingsBySym.size} symbols.`);

  // 1. Time of Day Buckets
  const morning = [];   // 09:15 - 11:30 (hours 9, 10, 11)
  const midday = [];    // 11:30 - 13:30 (hours 12, 13)
  const afternoon = []; // 13:30 - 15:30 (hours 14, 15)

  // 2. Order Crore Size Buckets
  const megaOrders = [];    // >= 1000 Cr
  const midOrders = [];     // 200 - 1000 Cr
  const smallOrders = [];   // < 200 Cr

  // 3. Volume Surge Buckets (Volume in first 15m vs prior 60m average volume)
  const extremeSurge = [];  // Vol Surge >= 5.0x
  const healthySurge = [];  // Vol Surge 1.5x - 5.0x
  const weakVolume = [];    // Vol Surge < 1.5x

  let symbolsChecked = 0;
  for (const [sym, fList] of filingsBySym) {
    const fPath = path.join(BAR_DIR, sym + '.json');
    if (!fs.existsSync(fPath)) continue;

    let data;
    try { data = JSON.parse(fs.readFileSync(fPath, 'utf8')); } catch (_) { continue; }
    const candles = data.candles || [];
    if (candles.length < 500) continue;

    const idxOf = timeIndexOf(candles);

    for (const f of fList) {
      const stamp = istStamp(f.ts);
      const i0 = idxOf(stamp);
      if (i0 < 60 || i0 + 60 >= candles.length) continue;

      const day = candles[i0][0].slice(0, 10);
      if (candles[i0 - 60][0].slice(0, 10) !== day || candles[i0 + 60][0].slice(0, 10) !== day) continue;

      const pEntry = Number(candles[i0][4]);
      const pPlus60 = Number(candles[i0 + 60][4]);
      const pToClose = Number(candles[candles.length - 1][4]); // will check lastOfDay below

      let lastOfDay = i0;
      while (lastOfDay + 1 < candles.length && candles[lastOfDay + 1][0].slice(0, 10) === day) lastOfDay++;
      if (lastOfDay - i0 < 30) continue; // need at least 30m of session left

      const pClose = Number(candles[lastOfDay][4]);
      if (!(pEntry > 0) || !(pPlus60 > 0) || !(pClose > 0)) continue;

      const post60m = ((pPlus60 - pEntry) / pEntry) * 100;
      const postClose = ((pClose - pEntry) / pEntry) * 100;

      // Prior 60m volume vs First 15m volume
      let priorVolSum = 0;
      for (let k = i0 - 60; k < i0; k++) priorVolSum += Number(candles[k][5] || 0);
      const priorVol15mEquiv = (priorVolSum / 60) * 15;

      let postVol15m = 0;
      for (let k = i0; k < Math.min(i0 + 15, lastOfDay); k++) postVol15m += Number(candles[k][5] || 0);

      const volMult = priorVol15mEquiv > 0 ? (postVol15m / priorVol15mEquiv) : 1.0;

      const h = istHour(f.ts);
      const record = { sym, mat: f.mat, post60m, postClose, volMult };

      // Time of Day
      if (h >= 9 && h <= 11) morning.push(record);
      else if (h >= 12 && h <= 13) midday.push(record);
      else if (h >= 14 && h <= 15) afternoon.push(record);

      // Volume Surge
      if (volMult >= 5.0) extremeSurge.push(record);
      else if (volMult >= 1.5) healthySurge.push(record);
      else weakVolume.push(record);

      // Order Size
      if (f.mat === 'ORDER') {
        const m = f.title.match(/(?:inr|rs\.?|₹)?\s*([\d,]+(?:\.\d+)?)\s*(?:cr|crore)/i);
        if (m && m[1]) {
          const crore = Number(String(m[1]).replace(/,/g, ''));
          if (crore >= 1000) megaOrders.push(record);
          else if (crore >= 200) midOrders.push(record);
          else smallOrders.push(record);
        }
      }
    }

    if (++symbolsChecked >= 150) break;
  }

  const mean = a => a.length ? a.reduce((s, x) => s + x.postClose, 0) / a.length : 0;
  const win = a => a.length ? (a.filter(x => x.postClose > 0).length / a.length) * 100 : 0;
  const mean60 = a => a.length ? a.reduce((s, x) => s + x.post60m, 0) / a.length : 0;
  const win60 = a => a.length ? (a.filter(x => x.post60m > 0).length / a.length) * 100 : 0;

  console.log('\n========================================================================');
  console.log('   DEEP QUANTITATIVE STUDY: PREDICTING THE FUTURE FROM HISTORICAL EVENT DAYS');
  console.log('========================================================================');

  console.log('\n1. TIME OF DAY RELEASE EFFECT (Session Timing Edge):');
  console.log(`   - Morning (09:15 - 11:30)   [n=${morning.length}]: 60m = ${mean60(morning).toFixed(2)}% (Win ${win60(morning).toFixed(1)}%) | To Close = ${mean(morning).toFixed(2)}% (Win ${win(morning).toFixed(1)}%)`);
  console.log(`   - Midday (11:30 - 13:30)    [n=${midday.length}]: 60m = ${mean60(midday).toFixed(2)}% (Win ${win60(midday).toFixed(1)}%) | To Close = ${mean(midday).toFixed(2)}% (Win ${win(midday).toFixed(1)}%)`);
  console.log(`   - Afternoon (13:30 - 15:30) [n=${afternoon.length}]: 60m = ${mean60(afternoon).toFixed(2)}% (Win ${win60(afternoon).toFixed(1)}%) | To Close = ${mean(afternoon).toFixed(2)}% (Win ${win(afternoon).toFixed(1)}%)`);

  console.log('\n2. VOLUME SURGE MULTIPLIER (Institutional Confirmation vs Churn):');
  console.log(`   - Healthy Surge (1.5x - 5.0x) [n=${healthySurge.length}]: To Close = ${mean(healthySurge).toFixed(2)}% (Win Rate ${win(healthySurge).toFixed(1)}%)`);
  console.log(`   - Extreme Surge (>= 5.0x)     [n=${extremeSurge.length}]: To Close = ${mean(extremeSurge).toFixed(2)}% (Win Rate ${win(extremeSurge).toFixed(1)}%)`);
  console.log(`   - Weak Volume   (< 1.5x)      [n=${weakVolume.length}]: To Close = ${mean(weakVolume).toFixed(2)}% (Win Rate ${win(weakVolume).toFixed(1)}%)`);

  console.log('\n3. ORDER WIN CRORE SIZE TIER (Fundamental Scope Edge):');
  console.log(`   - Mega Orders (>= ₹1,000 Cr) [n=${megaOrders.length}]: To Close = ${mean(megaOrders).toFixed(2)}% (Win Rate ${win(megaOrders).toFixed(1)}%)`);
  console.log(`   - Mid Orders  (₹200 - ₹1,000 Cr) [n=${midOrders.length}]: To Close = ${mean(midOrders).toFixed(2)}% (Win Rate ${win(midOrders).toFixed(1)}%)`);
  console.log(`   - Small Orders (< ₹200 Cr)       [n=${smallOrders.length}]: To Close = ${mean(smallOrders).toFixed(2)}% (Win Rate ${win(smallOrders).toFixed(1)}%)`);
}

run();
