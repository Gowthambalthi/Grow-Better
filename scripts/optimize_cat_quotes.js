'use strict';

const fs = require('fs');
const path = require('path');

const serverFile = path.join(__dirname, '..', 'Server.js');
let code = fs.readFileSync(serverFile, 'utf8');

const oldTarget = `    const syms = Array.from(catMap.values()).map(c => c.symbol).filter(Boolean);
    if (!syms.length) return;
    const quotes = await liveQuoteEngine.fetchStockQuotes(syms);`;

const newTarget = `    const allItems = Array.from(catMap.values()).filter(c => c && c.symbol);
    if (!allItems.length) return;
    const nowMs = Date.now();
    const freshSyms = allItems
      .filter(c => c.isHighPriority || (c.ts && (nowMs - Number(c.ts)) < 3 * 3600 * 1000))
      .map(c => c.symbol);
    const syms = Array.from(new Set([...freshSyms, ...allItems.map(c => c.symbol)])).slice(0, 40);
    const quotes = await liveQuoteEngine.fetchStockQuotes(syms);`;

if (code.includes(oldTarget)) {
  code = code.replace(oldTarget, newTarget);
  fs.writeFileSync(serverFile, code, 'utf8');
  console.log('Successfully optimized refreshCatalystStockQuotes');
} else {
  console.error('Could not find oldTarget in Server.js');
}
