const pmc = require('../common/news/preMarketCatalysts');
const batch = pmc.getOvernightCatalystBatch();
console.log('top5Movers length:', batch.top5Movers.length);
batch.top5Movers.forEach((m, idx) => {
  const btn = m.auctionAssessment ? m.auctionAssessment.actionBtnLabel : '';
  console.log((idx + 1) + '. ' + m.symbol + ' | prob: ' + (m.probability || m.confidence) + '% | takeTrade: ' + m.takeTrade + ' | tradeStatus: ' + m.tradeStatus + ' | actionBtn: ' + btn + ' | title: ' + (m.title || '').slice(0, 50));
});
