const pmc = require('../common/news/preMarketCatalysts');
const fs = require('fs');

const shItem = {
  id: 'NSE:106853444',
  source: 'NSE',
  lane: 'flash',
  symbol: 'SHRIRAMFIN',
  name: 'Shriram Finance Limited',
  kind: 'Updates',
  title: "Shriram Finance Limited has informed the Exchange regarding Payment of Interim Dividend for FY 2026-27",
  text: "Shriram Finance Limited has informed the Exchange regarding Payment of Interim Dividend for FY 2026-27",
  ts: 1794220572000,
  date: '2026-11-09',
  materiality: 'CAPITAL',
  category: 'deals'
};

const pred = pmc.predictCatalyst(shItem);
console.log('SHRIRAMFIN prediction:', pred);

// Check if SHRIRAMFIN is in loadPreMarketCatalysts map
const map = pmc.loadPreMarketCatalysts();
console.log('Is SHRIRAMFIN in catMap?', map.has('SHRIRAMFIN'));
if (map.has('SHRIRAMFIN')) {
  console.log('SHRIRAMFIN in map:', map.get('SHRIRAMFIN'));
}

// Check overnightBatch top movers
const batch = pmc.getOvernightCatalystBatch();
console.log('Batch top movers symbols:', (batch.top5Movers || []).map(m => m.symbol));
const allM = (batch.allFilings || []).find(f => f.symbol === 'SHRIRAMFIN');
console.log('SHRIRAMFIN in batch.allFilings?', !!allM, allM);
