'use strict';

const fs = require('fs');
const path = require('path');
const readline = require('readline');

const BAR_DIR = path.join(__dirname, '..', 'data', 'ohlcv_1m_full');
const FILINGS = path.join(__dirname, '..', 'data', 'news', 'flash_history.jsonl');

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

async function run() {
  console.log('Loading filings...');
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
    if (count >= 15000) break;
  }

  console.log(`Loaded ${count} filings across ${filingsBySym.size} symbols.`);

  // Evaluate across available symbols
  const leakedUp = [];    // pre60m >= +1.0% (Insider / smart money buying ahead of news)
  const quietBase = [];   // |pre60m| < 0.3% (Clean unpriced base)
  const leakedDown = [];  // pre60m <= -1.0% (Smart money dumping ahead of bad news)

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

      const pMinus60 = Number(candles[i0 - 60][4]);
      const pEntry = Number(candles[i0][4]);
      const pPlus60 = Number(candles[i0 + 60][4]);

      if (!(pMinus60 > 0) || !(pEntry > 0) || !(pPlus60 > 0)) continue;

      const preMove = ((pEntry - pMinus60) / pMinus60) * 100;
      const postMove = ((pPlus60 - pEntry) / pEntry) * 100;

      const item = { sym, mat: f.mat, preMove, postMove };
      if (preMove >= 1.0) leakedUp.push(item);
      else if (Math.abs(preMove) < 0.3) quietBase.push(item);
      else if (preMove <= -1.0) leakedDown.push(item);
    }

    if (++symbolsChecked >= 80) break;
  }

  const mean = a => a.length ? a.reduce((s, x) => s + x.postMove, 0) / a.length : 0;
  const median = a => {
    if (!a.length) return 0;
    const sorted = a.map(x => x.postMove).sort((x, y) => x - y);
    const m = sorted.length >> 1;
    return sorted.length % 2 ? sorted[m] : (sorted[m - 1] + sorted[m]) / 2;
  };
  const win = a => a.length ? (a.filter(x => x.postMove > 0).length / a.length) * 100 : 0;
  const tStat = a => {
    if (a.length < 3) return 0;
    const m = mean(a);
    const v = a.reduce((s, x) => s + (x.postMove - m) ** 2, 0) / (a.length - 1);
    return v > 0 ? m / Math.sqrt(v / a.length) : 0;
  };

  console.log('\n================================================================');
  console.log('   PRE-NEWS PRICE LEAKAGE vs POST-NEWS FORWARD DRIFT (+60m)');
  console.log('================================================================');
  console.log(`1. LEAKED UP (Runup >= +1.0% in 60m before headline) [n=${leakedUp.length}]:`);
  console.log(`   - Mean Post-News 60m Return : ${mean(leakedUp).toFixed(3)}%`);
  console.log(`   - Median 60m Return         : ${median(leakedUp).toFixed(3)}%`);
  console.log(`   - Win Rate (Positive Drift) : ${win(leakedUp).toFixed(1)}%`);
  console.log(`   - t-statistic               : ${tStat(leakedUp).toFixed(2)}`);

  console.log(`\n2. QUIET BASE (Flat |Move| < 0.3% in 60m before headline) [n=${quietBase.length}]:`);
  console.log(`   - Mean Post-News 60m Return : ${mean(quietBase).toFixed(3)}%`);
  console.log(`   - Median 60m Return         : ${median(quietBase).toFixed(3)}%`);
  console.log(`   - Win Rate (Positive Drift) : ${win(quietBase).toFixed(1)}%`);
  console.log(`   - t-statistic               : ${tStat(quietBase).toFixed(2)}`);

  console.log(`\n3. LEAKED DOWN (Drop <= -1.0% in 60m before headline) [n=${leakedDown.length}]:`);
  console.log(`   - Mean Post-News 60m Return : ${mean(leakedDown).toFixed(3)}%`);
  console.log(`   - Median 60m Return         : ${median(leakedDown).toFixed(3)}%`);
  console.log(`   - Win Rate (Positive Drift) : ${win(leakedDown).toFixed(1)}%`);
  console.log(`   - t-statistic               : ${tStat(leakedDown).toFixed(2)}`);
}

run();
