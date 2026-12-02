const fs = require('fs');
let code = fs.readFileSync('Server.js', 'utf8');

// 1. Target refreshCatalystStockQuotes
const startStr = 'async function refreshCatalystStockQuotes() {';
const endStr = 'setInterval(refreshCatalystStockQuotes, 1500);';
const sIdx = code.indexOf(startStr);
const eIdx = code.indexOf(endStr);

if (sIdx !== -1 && eIdx !== -1) {
  const newFunc = `async function refreshCatalystStockQuotes() {
  if (_refreshingQuotes) {
    if (Date.now() - _refreshingQuotesStartedAt > 5000) {
      _refreshingQuotes = false;
    } else {
      return;
    }
  }
  _refreshingQuotes = true;
  _refreshingQuotesStartedAt = Date.now();
  try {
    const pmc = require('./common/news/preMarketCatalysts');
    const catMap = pmc.loadPreMarketCatalysts();
    const allItems = catMap ? Array.from(catMap.values()).filter(c => c && c.symbol) : [];

    // Guaranteed Top 5 inclusion + high priority watchlist
    const hardcodedWatch = ['DBL', 'DIACABS', 'COALINDIA', 'JWL', 'VOLTAS', 'JKCEMENT', 'PNB', 'ARVIND', 'HFCL', 'APLAPOLLO'];
    let top5Syms = [...hardcodedWatch];
    try {
      if (global._cachedOvernightTop5 && Array.isArray(global._cachedOvernightTop5)) {
        top5Syms.push(...global._cachedOvernightTop5.map(c => c.symbol).filter(Boolean));
      } else {
        const top5Path = path.join(__dirname, 'data', 'news', 'top5_catalysts_verified.json');
        if (fs.existsSync(top5Path)) {
          const t5 = JSON.parse(fs.readFileSync(top5Path, 'utf8'));
          top5Syms.push(...(t5.catalysts || []).map(c => c.symbol).filter(Boolean));
        }
      }
    } catch (_) {}

    try {
      const fastWire = require('./common/news/fastWire');
      const recentWires = fastWire.recentSince(0, 30) || [];
      for (const w of recentWires) {
        if (Array.isArray(w.symbols)) top5Syms.push(...w.symbols);
      }
    } catch (_) {}

    const sortedDesc = [...allItems].sort((a, b) => Number(b.ts || 0) - Number(a.ts || 0));
    const recentSyms = sortedDesc.slice(0, 35).map(c => c.symbol);
    const highPriSyms = allItems.filter(c => c.isHighPriority).slice(0, 20).map(c => c.symbol);
    const syms = Array.from(new Set([...top5Syms, ...recentSyms, ...highPriSyms])).filter(s => s && s !== 'BSE' && s !== 'NSE' && s !== 'ALL' && !/^\\d+$/.test(s));

    // Dynamically ensure all catalyst symbols are subscribed to WebSocket 2
    try {
      const angelMultiFeed = require('./common/market/angelMultiFeedManager');
      if (typeof angelMultiFeed.subscribeStockSymbols === 'function') {
        angelMultiFeed.subscribeStockSymbols(syms);
      }
    } catch (_) {}

    const quotes = await liveQuoteEngine.fetchStockQuotes(syms);
    if (quotes && Object.keys(quotes).length > 0) {
      const now = Date.now();
      for (const [sym, q] of Object.entries(quotes)) {
        if (q && q.ltp > 0) {
          trackPrice10s(sym, q.ltp, now);
          broadcastScalpingEvent('stock-tick', {
            symbol: sym,
            ltp: q.ltp,
            change: q.change,
            changePct: q.changePct,
            volume: q.volume || 0,
            ts: now
          });
        }
      }
      _catalystStockQuotes = Object.assign(_catalystStockQuotes, quotes);
      try { fs.writeFileSync(CAT_QUOTES_FILE, JSON.stringify(_catalystStockQuotes), 'utf8'); } catch (_) {}

      // Keep global._cachedOvernightTop5 reactive
      if (global._cachedOvernightTop5 && Array.isArray(global._cachedOvernightTop5)) {
        for (const item of global._cachedOvernightTop5) {
          if (item && quotes[item.symbol] && quotes[item.symbol].ltp > 0) {
            const q = quotes[item.symbol];
            item.ltp = q.ltp;
            item.price = q.ltp;
            item.dayMovePct = q.changePct;
            item.changePct = q.changePct;
            item.change = q.change;
            if (item.priceAtFiling && item.priceAtFiling > 0) {
              item.postNewsMovePts = +(q.ltp - item.priceAtFiling).toFixed(2);
              item.postNewsMovePct = +((item.postNewsMovePts / item.priceAtFiling) * 100).toFixed(2);
            }
          }
        }
      }

      for (const item of allItems) {
        if (item.symbol && quotes[item.symbol] && quotes[item.symbol].ltp > 0) {
          const q = quotes[item.symbol];
          filingPriceTracker.recordAndGetFilingPrice(item.symbol, item.ts, q.ltp, q.open, q.close);
        }
      }
    }
  } catch (err) {
    console.warn('[refreshCatalystStockQuotes] error:', err.message);
  } finally {
    _refreshingQuotes = false;
  }
}

let _refreshingQuotesStartedAt = 0;
`;

  code = code.slice(0, sIdx) + newFunc + code.slice(eIdx);
  console.log('1. Replaced refreshCatalystStockQuotes');
}

// 2. Wire listener hook
const targetWire = 'fastWire.start({ fastMs: 500, pollMs: 2000 });';
const wireIdx = code.indexOf(targetWire);
if (wireIdx !== -1 && !code.includes('fastWire.onNewItems((freshItems)')) {
  const newWire = `fastWire.start({ fastMs: 500, pollMs: 2000 });
  if (typeof fastWire.onNewItems === 'function') {
    fastWire.onNewItems((freshItems) => {
      try {
        const wireItems = (freshItems || []).map(w => {
          const syms = w.symbols || [];
          const primarySym = syms.find(s => s && s !== 'BSE' && s !== 'NSE' && s !== 'ALL' && !/^\\d+$/.test(s)) || '';
          return {
            id: w.id,
            symbol: primarySym,
            extractedSymbols: syms,
            title: w.title,
            description: w.desc || w.title,
            url: w.url,
            source: w.source || 'Wire',
            lane: 'wire',
            ts: Number(w.ts || w.firstSeenAt || Date.now()),
            direction: w.direction || 'NEUTRAL',
            bias: w.direction === 'UP' ? 'BULLISH' : w.direction === 'DOWN' ? 'BEARISH' : 'NEUTRAL',
            impactScore: 25,
            isLiveWire: true
          };
        });
        if (wireItems.length > 0) {
          broadcastScalpingEvent('news-tick', { items: wireItems, ts: Date.now() });
          refreshCatalystStockQuotes();
        }
      } catch (err) {
        console.warn('[fastWire onNewItems error]', err.message);
      }
    });
  }`;

  code = code.slice(0, wireIdx) + newWire + code.slice(wireIdx + targetWire.length);
  console.log('2. Attached fastWire.onNewItems');
}

fs.writeFileSync('Server.js', code, 'utf8');
console.log('Done patching Server.js');
