const fs = require('fs');
let code = fs.readFileSync('Server.js', 'utf8');

// 1. Upgrade refreshCatalystStockQuotes
const oldRefresh = `let _refreshingQuotes = false;
async function refreshCatalystStockQuotes() {
  if (_refreshingQuotes) return;
  _refreshingQuotes = true;
  try {
    const pmc = require('./common/news/preMarketCatalysts');
    const catMap = pmc.loadPreMarketCatalysts();
    if (!catMap || catMap.size === 0) return;
    const allItems = Array.from(catMap.values()).filter(c => c && c.symbol);
    if (!allItems.length) return;

    // Guaranteed Top 5 inclusion + newest 35 + top 20 high-priority
    let top5Syms = [];
    try {
      if (global._cachedOvernightTop5 && Array.isArray(global._cachedOvernightTop5)) {
        top5Syms = global._cachedOvernightTop5.map(c => c.symbol).filter(Boolean);
      } else {
        const top5Path = path.join(__dirname, 'data', 'news', 'top5_catalysts_verified.json');
        if (fs.existsSync(top5Path)) {
          const t5 = JSON.parse(fs.readFileSync(top5Path, 'utf8'));
          top5Syms = (t5.catalysts || []).map(c => c.symbol).filter(Boolean);
        }
      }
    } catch (_) {}

    const sortedDesc = [...allItems].sort((a, b) => Number(b.ts || 0) - Number(a.ts || 0));
    const recentSyms = sortedDesc.slice(0, 35).map(c => c.symbol);
    const highPriSyms = allItems.filter(c => c.isHighPriority).slice(0, 20).map(c => c.symbol);
    const syms = Array.from(new Set([...top5Syms, ...recentSyms, ...highPriSyms]));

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
}`;

const newRefresh = `let _refreshingQuotes = false;
let _refreshingQuotesStartedAt = 0;
async function refreshCatalystStockQuotes() {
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
}`;

// 2. Wire listener hook
const oldFastWireStart = `// Enable fastWire for ultra-high-speed news wire polling (500ms fast tier, 2s slow tier)
try {
  fastWire.start({ fastMs: 500, pollMs: 2000 });
  console.log('[News] fastWire started: 500ms fast tier / 2s slow tier');
} catch (e) {
  console.warn('[News] fast wire could not start:', e.message);
}`;

const newFastWireStart = `// Enable fastWire for ultra-high-speed news wire polling (500ms fast tier, 2s slow tier)
try {
  fastWire.start({ fastMs: 500, pollMs: 2000 });
  console.log('[News] fastWire started: 500ms fast tier / 2s slow tier');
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
  }
} catch (e) {
  console.warn('[News] fast wire could not start:', e.message);
}`;

let updated = 0;
// Normalize line endings
const norm = str => str.replace(/\\r\\n/g, '\\n');
let normCode = norm(code);

if (normCode.includes(norm(oldRefresh))) {
  normCode = normCode.replace(norm(oldRefresh), newRefresh);
  updated++;
  console.log('1. Replaced refreshCatalystStockQuotes');
} else {
  console.warn('1. Could not match oldRefresh');
}

if (normCode.includes(norm(oldFastWireStart))) {
  normCode = normCode.replace(norm(oldFastWireStart), newFastWireStart);
  updated++;
  console.log('2. Replaced fastWire.start');
} else {
  console.warn('2. Could not match oldFastWireStart');
}

if (updated > 0) {
  fs.writeFileSync('Server.js', normCode, 'utf8');
  console.log('Server.js successfully updated (' + updated + ' changes applied)');
}
