/**
 * research/pybacktest/dump_js_trades.js — DUMP THE JAVASCRIPT HARNESS'S TRADES.
 *
 * The other half of the parity check. It runs the SAME strategies through the SAME
 * engine on the SAME bars and writes the resulting trades, so research/pybacktest/
 * parity.py can compare them one for one.
 *
 * It runs over each symbol's FULL bar history rather than the measurement window,
 * because the point is to compare the LOGIC. The window (warmup + a hard stop at the
 * last authorized session) is a separate, much smaller function and is compared on
 * its own: python research/pybacktest/sweep.py --compare=<a JS report>.
 *
 *   node research/pybacktest/dump_js_trades.js --symbols=3
 *   node research/pybacktest/dump_js_trades.js --symbols=5 --out=.freebuff/js-parity.json
 *
 * It reads and writes only; it never runs a measurement, writes a report or touches
 * a frozen file.
 */
'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..', '..');
// readSymbol is exported by the harness so there is ONE bar reader: a private copy
// here could drift, and a parity check whose inputs differ proves nothing.
const H = require(path.join(ROOT, 'backtest', 'intradayStrategies.js'));
const { STRATEGIES, runStrategy, readSymbol } = H;

const argv = process.argv.slice(2);
const arg = (n, d) => {
  const h = argv.find((a) => a.startsWith('--' + n + '='));
  return h ? h.split('=')[1] : d;
};

const CORPUS = arg('corpus', path.join(ROOT, 'data', 'ohlcv_1m'));
const OUT = arg('out', path.join(ROOT, '.freebuff', 'js-parity.json'));
const N = Number(arg('symbols', 3)) || 3;

const files = fs.readdirSync(CORPUS).filter((f) => f.endsWith('.json')).sort().slice(0, N);
const symbols = {};
let trades = 0;

for (const f of files) {
  const raw = readSymbol(path.join(CORPUS, f));
  if (!raw) continue;
  const byKey = {};
  for (const def of STRATEGIES) {
    const tr = runStrategy(def, raw.symbol, raw.bars, null, {});
    byKey[def.key] = tr.map((t) => ({
      side: t.side, day: t.day, entry: t.entry, exit: t.exit,
      barsHeld: t.barsHeld, reason: t.reason,
      entryMin: t.entryMin, exitMin: t.exitMin, grossPct: t.grossPct,
    }));
    trades += tr.length;
  }
  symbols[raw.symbol] = byKey;
}

fs.mkdirSync(path.dirname(OUT), { recursive: true });
fs.writeFileSync(OUT, JSON.stringify({
  generatedAt: new Date().toISOString(),
  harness: 'backtest/intradayStrategies.js',
  corpus: CORPUS,
  trades,
  symbols: symbols,
}, null, 1));

console.log('[dump] ' + Object.keys(symbols).length + ' symbols, ' + trades + ' trades -> ' + OUT);
console.log('[dump] compare with: python research/pybacktest/parity.py --dump=' + OUT);
