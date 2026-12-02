const math = require('../common/market/volumeLensMath');

console.log('Testing RS Ratings...');
const rs = math.computeRelativeStrengthRatings();
console.log('RS Ratings count:', Object.keys(rs.ratings).length);
console.log('INFY RS Rating:', rs.ratings['INFY']);
console.log('DBL RS Rating:', rs.ratings['DBL']);

console.log('\nTesting Minervini SEPA on INFY...');
const sepaInfy = math.evaluateMinerviniSEPA('INFY', require('./test_candles').loadCandles ? [] : undefined);
console.log('INFY SEPA Score:', sepaInfy.sepaScore, 'isStage2:', sepaInfy.isStage2, 'EMAs:', sepaInfy.emas);

console.log('\nTesting Session Volume Profile for INFY...');
const vp = math.buildSessionVolumeProfile('INFY', '2026-10-01');
console.log('POC:', vp ? vp.poc : 'none', 'VAH:', vp ? vp.vah : 'none', 'VAL:', vp ? vp.val : 'none');

console.log('\nTesting Ad-Hoc Scanner with Minervini Stage 2 Filter...');
const adhoc = math.runCustomScannerAdHoc({
  filters: [
    { type: 'is_stage2', operator: 'equals', value: 'yes' },
    { type: 'rs_rating', operator: 'greater_than', value: 70 }
  ],
  logic: 'AND',
  sortBy: 'rs_rating',
  sortDir: 'DESC',
  pageSize: 10
});
console.log('Adhoc results count:', adhoc.count, 'execution time:', adhoc.execution_time_ms + 'ms');
if (adhoc.results.length > 0) {
  console.log('Top Match:', adhoc.results[0].symbol, 'Price:', adhoc.results[0].current_price, 'RS:', adhoc.results[0].rs_rating, 'SEPA:', adhoc.results[0].sepa_score);
}
