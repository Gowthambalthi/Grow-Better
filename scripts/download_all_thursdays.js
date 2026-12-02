const fs = require('fs');
const path = require('path');
const h = require('../angelone/historical');

const ROOT = path.resolve(__dirname, '..');
const CACHE_FILE = path.join(ROOT, 'data', 'options', 'thursdays_5m_cache.json');

// 29 Thursdays from May 2026 to Nov 2026
const THURSDAYS = [
  '2026-05-07', '2026-05-14', '2026-05-21', '2026-05-28',
  '2026-06-04', '2026-06-11', '2026-06-18', '2026-06-25',
  '2026-07-02', '2026-07-09', '2026-07-16', '2026-07-23', '2026-07-30',
  '2026-08-06', '2026-08-13', '2026-08-20', '2026-08-27',
  '2026-09-03', '2026-09-10', '2026-09-17', '2026-09-24',
  '2026-10-01', '2026-10-08', '2026-10-15', '2026-10-22', '2026-10-29',
  '2026-11-05', '2026-11-12', '2026-11-19'
];

async function sleep(ms) {
  return new Promise(resolve => setTimeout(resolve, ms));
}

(async () => {
  let cache = {};
  if (fs.existsSync(CACHE_FILE)) {
    try {
      cache = JSON.parse(fs.readFileSync(CACHE_FILE, 'utf8'));
    } catch (e) {
      cache = {};
    }
  }

  console.log(`Checking ${THURSDAYS.length} Thursday sessions... Already cached: ${Object.keys(cache).length}`);

  for (let i = 0; i < THURSDAYS.length; i++) {
    const d = THURSDAYS[i];
    if (cache[d] && cache[d].length >= 60) {
      console.log(`[CACHED] ${d} -> ${cache[d].length} bars`);
      continue;
    }

    console.log(`[FETCHING ${i+1}/${THURSDAYS.length}] ${d} from Angel One...`);
    let fetched = false;
    for (let attempt = 1; attempt <= 3; attempt++) {
      try {
        const candles = await h.getCandleData({
          exchange: 'NSE',
          symboltoken: '99926000', // NIFTY
          fromdate: `${d} 09:15`,
          todate: `${d} 15:30`,
          interval: 'FIVE_MINUTE'
        });

        if (candles && candles.length >= 60) {
          cache[d] = candles;
          const open = candles[0][1];
          const close = candles[candles.length - 1][4];
          const hi = Math.max(...candles.map(c => c[2]));
          const lo = Math.min(...candles.map(c => c[3]));
          console.log(`  ✓ Success: ${candles.length} bars | Open: ${open} | Close: ${close} | Range: ${(hi-lo).toFixed(1)} pts`);
          fetched = true;
          // Save incrementally
          fs.writeFileSync(CACHE_FILE, JSON.stringify(cache, null, 2));
          break;
        } else {
          console.log(`  ✗ Empty or short data: ${candles ? candles.length : 0} bars (Market may have been closed)`);
          break;
        }
      } catch (err) {
        console.log(`  Attempt ${attempt} error: ${err.message}`);
        await sleep(3000);
      }
    }
    // Respect rate limits with 1.2s delay
    await sleep(1200);
  }

  const validDates = Object.keys(cache).filter(k => cache[k].length >= 60);
  console.log(`\nDONE! Total valid Thursday sessions cached: ${validDates.length} of ${THURSDAYS.length}`);
})();
