const h = require('../angelone/historical');

const tokenList = [
  { token: '64451', name: '25200 CE' },
  { token: '64452', name: '25200 PE' },
  { token: '64456', name: '25300 CE' },
  { token: '64457', name: '25300 PE' },
  { token: '64462', name: '25400 CE' },
  { token: '64469', name: '25400 PE' },
  { token: '64473', name: '25500 CE' },
  { token: '64474', name: '25500 PE' }
];

(async () => {
  console.log('Fetching live/historical option candles from Angel One for today (2026-11-19)...');
  const results = {};
  for (const item of tokenList) {
    try {
      const candles = await h.getCandleData({
        exchange: 'NFO',
        symboltoken: item.token,
        fromdate: '2026-11-19 09:15',
        todate: '2026-11-19 15:30',
        interval: 'FIVE_MINUTE'
      });
      if (candles && candles.length > 0) {
        const openPrem = candles[0][1];
        const highPrem = Math.max(...candles.map(c => c[2]));
        const lowPrem = Math.min(...candles.map(c => c[3]));
        const closePrem = candles[candles.length - 1][4];
        console.log(`[REAL TAPE] ${item.name} (Token ${item.token}) -> 09:15 Open: Rs ${openPrem} | Day High: Rs ${highPrem} | Day Low: Rs ${lowPrem} | 15:30 Close: Rs ${closePrem} | Candles: ${candles.length}`);
        results[item.name] = candles;
      }
      await new Promise(r => setTimeout(r, 400));
    } catch(err) {
      console.log(`Error on ${item.name}:`, err.message);
    }
  }
  const fs = require('fs');
  fs.writeFileSync('data/options/real_tape_today_20261119.json', JSON.stringify(results, null, 2));
  console.log('Successfully saved real option tape to data/options/real_tape_today_20261119.json');
})();
