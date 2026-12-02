const fs = require('fs');
const path = require('path');

function testLoad(sym) {
  const pDay = path.join(__dirname, '..', 'data', 'ohlcv', `${sym}.json`);
  const p15 = path.join(__dirname, '..', 'data', 'ohlcv_15m', `${sym}.json`);
  const p1h = path.join(__dirname, '..', 'data', 'ohlcv_1h', `${sym}.json`);

  console.log('Daily exists:', fs.existsSync(pDay));
  console.log('15m exists:', fs.existsSync(p15));
  console.log('1h exists:', fs.existsSync(p1h));

  if (fs.existsSync(pDay)) {
    const d = JSON.parse(fs.readFileSync(pDay, 'utf8'));
    console.log('Daily candles:', d.candles ? d.candles.length : 0);
  }
  if (fs.existsSync(p15)) {
    const d = JSON.parse(fs.readFileSync(p15, 'utf8'));
    console.log('15m candles:', d.candles ? d.candles.length : 0);
    if (d.candles && d.candles.length > 0) {
      console.log('Sample 15m candle:', d.candles[d.candles.length - 1]);
    }
  }
}

testLoad('INFY');
testLoad('DBL');
testLoad('HDFCBANK');
