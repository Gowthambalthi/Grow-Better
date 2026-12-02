const h = require('../angelone/historical');

const thursdays = [
  '2026-11-19',
  '2026-11-12',
  '2026-11-05',
  '2026-10-29',
  '2026-10-22',
  '2026-10-15',
  '2026-10-08',
  '2026-10-01'
];

(async () => {
  console.log('Testing Angel One API for past Thursday Expiry sessions...');
  for (const day of thursdays) {
    try {
      const candles = await h.getCandleData({
        exchange: 'NSE',
        symboltoken: '99926000', // NIFTY
        fromdate: day + ' 09:15',
        todate: day + ' 15:30',
        interval: 'FIVE_MINUTE'
      });
      if (candles && candles.length > 0) {
        const o = candles[0][1];
        const hi = Math.max(...candles.map(c => c[2]));
        const lo = Math.min(...candles.map(c => c[3]));
        const cl = candles[candles.length - 1][4];
        const rangePts = (hi - lo).toFixed(1);
        const dayChangePct = (((cl - o) / o) * 100).toFixed(2);
        console.log('[EXPIRY TAPE] ' + day + ' -> Open: ' + o + ' | High: ' + hi + ' | Low: ' + lo + ' | Close: ' + cl + ' | Range: ' + rangePts + ' pts (' + dayChangePct + '%) | Bars: ' + candles.length);
      } else {
        console.log('[NO DATA] ' + day + ' (Possible holiday)');
      }
      await new Promise(r => setTimeout(r, 400));
    } catch(err) {
      console.log(day + ' error:', err.message);
    }
  }
})();
