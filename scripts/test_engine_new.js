const engine = require('../common/market/volumeLensEngine');

const scan = engine.getCustomScanner('ROCKET');
console.log('CustomScanner ROCKET count:', scan.count);
if (scan.data.length > 0) {
  console.log('Sample ROCKET match:', scan.data[0].symbol, scan.data[0].matchedPresets);
}

const chartInfy = engine.getChartData('INFY', 'day');
console.log('Chart INFY:', chartInfy.symbol, 'Candles:', chartInfy.candles.length, 'POC:', chartInfy.keyLevels.poc);

const chartDbl = engine.getChartData('DBL', '15m');
console.log('Chart DBL 15m:', chartDbl.symbol, 'Candles:', chartDbl.candles.length, 'POC:', chartDbl.keyLevels.poc);

const mentorDbl = engine.getChartMentorAnalysis('DBL', 'day');
console.log('Mentor DBL verdict:', mentorDbl.verdict, 'Stop Loss:', mentorDbl.executionPlan.stopLoss, 'Target 2:', mentorDbl.executionPlan.target2);
console.log('Narration count:', mentorDbl.narration.length);
