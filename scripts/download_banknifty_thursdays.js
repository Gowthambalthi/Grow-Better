const fs = require('fs');
const path = require('path');
const h = require('../angelone/historical');

const ROOT = path.resolve(__dirname, '..');
const CACHE_FILE = path.join(ROOT, 'data', 'options', 'banknifty_thursdays_5m_cache.json');

const THURSDAYS = [
  '2026-05-07', '2026-05-14', '2026-05-21',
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
    try { cache = JSON.parse(fs.readFileSync(CACHE_FILE, 'utf8')); } catch (e) {}
  }

  console.log(`Fetching BankNifty candles for ${THURSDAYS.length} sessions...`);
  for (let i = 0; i < THURSDAYS.length; i++) {
    const d = THURSDAYS[i];
    if (cache[d] && cache[d].length >= 60) continue;

    try {
      const candles = await h.getCandleData({
        exchange: 'NSE',
        symboltoken: '99926009', // BANKNIFTY
        fromdate: `${d} 09:15`,
        todate: `${d} 15:30`,
        interval: 'FIVE_MINUTE'
      });

      if (candles && candles.length >= 60) {
        cache[d] = candles;
        console.log(`  ✓ ${d}: ${candles.length} bars`);
        fs.writeFileSync(CACHE_FILE, JSON.stringify(cache, null, 2));
      }
    } catch (err) {
      console.log(`  ✗ ${d}: ${err.message}`);
    }
    await sleep(1000);
  }
  console.log('BankNifty caching complete!');
})();
