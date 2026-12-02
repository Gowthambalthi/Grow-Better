with open('Server.js', 'r', encoding='utf-8') as f:
    content = f.read()

# 1. Update onStockTick
old_on_stock = '''            trackPrice10s(sym, ltp, now);
            broadcastScalpingEvent('stock-tick', {
              symbol: sym,
              ltp,
              change,
              changePct: pChange,
              volume: tick.volumeTradedToday || 0,
              ts: now
            });'''

new_on_stock = '''            trackPrice10s(sym, ltp, now);
            if (global._cachedOvernightTop5 && Array.isArray(global._cachedOvernightTop5)) {
              for (const item of global._cachedOvernightTop5) {
                if (item && item.symbol === sym) {
                  item.ltp = ltp;
                  item.price = ltp;
                  item.dayMovePct = pChange;
                  item.changePct = pChange;
                  item.change = change;
                  if (item.priceAtFiling && item.priceAtFiling > 0) {
                    item.postNewsMovePts = +(ltp - item.priceAtFiling).toFixed(2);
                    item.postNewsMovePct = +((item.postNewsMovePts / item.priceAtFiling) * 100).toFixed(2);
                  }
                }
              }
            }
            broadcastScalpingEvent('stock-tick', {
              symbol: sym,
              ltp,
              change,
              changePct: pChange,
              volume: tick.volumeTradedToday || 0,
              ts: now
            });'''

assert old_on_stock in content, "old_on_stock not found"
content = content.replace(old_on_stock, new_on_stock, 1)

# 2. Update refreshCatalystStockQuotes
old_refresh = '''    // Prioritize newest 35 filings and top 20 high-priority symbols (50 symbols max per single batch)
    const sortedDesc = [...allItems].sort((a, b) => Number(b.ts || 0) - Number(a.ts || 0));
    const recentSyms = sortedDesc.slice(0, 35).map(c => c.symbol);
    const highPriSyms = allItems.filter(c => c.isHighPriority).slice(0, 20).map(c => c.symbol);
    const syms = Array.from(new Set([...recentSyms, ...highPriSyms]));'''

new_refresh = '''    // Guaranteed Top 5 inclusion + newest 35 + top 20 high-priority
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
    } catch (_) {}'''

assert old_refresh in content, "old_refresh not found"
content = content.replace(old_refresh, new_refresh, 1)

with open('Server.js', 'w', encoding='utf-8') as f:
    f.write(content)

print("Server.js patched successfully.")
