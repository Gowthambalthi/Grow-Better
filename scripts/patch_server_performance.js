'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const serverPath = path.join(__dirname, '..', 'Server.js');
let raw = fs.readFileSync(serverPath, 'utf8');
const isCRLF = raw.includes('\r\n');
let content = raw.replace(/\r\n/g, '\n');

// 1. fastWire interval and remove synchronous refreshCatalystStockQuotes
const targetFastWire = `try {
  fastWire.start({ fastMs: 500, pollMs: 2000 });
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
  console.log('[News] fastWire started: 500ms fast tier / 2s slow tier');
} catch (e) {
  console.warn('[News] fast wire could not start:', e.message);
}`;

const replacementFastWire = `try {
  fastWire.start({ fastMs: 15000, pollMs: 30000 });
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
        }
      } catch (err) {
        console.warn('[fastWire onNewItems error]', err.message);
      }
    });
  }
  console.log('[News] fastWire started: 15s fast tier / 30s slow tier');
} catch (e) {
  console.warn('[News] fast wire could not start:', e.message);
}`;

if (!content.includes(targetFastWire)) {
  console.error('Target fastWire not found in Server.js!');
  process.exit(1);
}
content = content.replace(targetFastWire, replacementFastWire);

// 2. Adjust python engine intervals to prevent event loop starvation
content = content.replace('setInterval(runPythonCatalystEngine, 15000);', 'setInterval(runPythonCatalystEngine, 60000);');
content = content.replace('setInterval(runStrangleTrackerSync, 20000);', 'setInterval(runStrangleTrackerSync, 60000);');

if (isCRLF) {
  content = content.replace(/\n/g, '\r\n');
}

// Verify with VM
new vm.Script(content);
fs.writeFileSync(serverPath, content, 'utf8');
console.log('Successfully patched Server.js for optimal performance!');
