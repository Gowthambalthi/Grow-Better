const pmc = require('../common/news/preMarketCatalysts');
const flashNews = require('../common/news/flashNews');
const sessionTiming = require('../common/market/sessionTiming');

const allItems = flashNews.readAll();
console.log('Total flashNews items:', allItems.length);

const shItems = allItems.filter(it => it && it.symbol === 'SHRIRAMFIN');
console.log('Found SHRIRAMFIN items in flashNews.readAll():', shItems.length);

const lastClose = sessionTiming.lastMarketClose();
console.log('lastClose:', lastClose);

for (const it of shItems) {
  const ts = Number(it.ts || it.firstSeenAt);
  console.log('item ts:', ts, new Date(ts).toISOString());
  console.log('windowStartInstant (lastClose.instant):', lastClose.instant, new Date(lastClose.instant).toISOString());
  console.log('ts >= lastClose.instant?', ts >= lastClose.instant);
  console.log('materiality:', it.materiality, 'kind:', it.kind, 'title:', it.title);
}
