#!/usr/bin/env node
/**
 * buildNewsMoves.js
 *
 * Writes data/news/company_moves.json — for every stored headline that names a
 * company, how much that company's stock moved after it (own % and
 * market-adjusted %), plus the per-company summary the page's BY COMPANY view
 * reads.
 *
 * It does NOT rebuild the daily bar cache and does NOT touch reaction.json.
 *   - the bars come from scripts/newsEventStudy.js (`node scripts/newsEventStudy.js`
 *     builds them on its first run);
 *   - the measured EDGE stays in reaction.json on its learning window. This file
 *     is a description of what happened, per headline, and says so in `note`.
 *
 * USAGE
 *   node scripts/buildNewsMoves.js
 *   node scripts/buildNewsMoves.js --top=25    # rows printed
 */

'use strict';

const store = require('../common/news/newsStore');
const moves = require('../common/news/newsMoves');

function argTop() {
  for (const raw of process.argv.slice(2)) {
    const m = raw.match(/^--top=(\d+)$/);
    if (m) return Math.max(1, Number(m[1]));
  }
  return 25;
}

function main() {
  const items = store.readItems();
  if (!items.length) {
    console.log('[moves] no stored headlines — nothing to measure');
    return;
  }
  const t0 = Date.now();
  const built = moves.build(items);
  moves.write(built);
  const c = built.counts;

  const pct = (x) => (x === null || x === undefined || !isFinite(x) ? '     —' : (x >= 0 ? '+' : '') + x.toFixed(2) + '%');
  const lines = [];
  lines.push('');
  lines.push('NEWS → COMPANY MOVES — the session after each headline, from the close before it');
  lines.push(`headlines=${items.length} with a ticker=${c.pairs} pairs measured=${c.measured} companies=${c.symbols}`);
  lines.push(`bar cache through ${built.lastSession || '—'} · not measurable: ${c.noBar} no price file, ${c.noSession} no session near the date, ${c.noPrev} no previous close`);
  lines.push('');
  lines.push('company       n    mean     median   %up   vs market   last session   last move');
  for (const r of built.byCompany.slice(0, argTop())) {
    lines.push(
      r.symbol.padEnd(12) + String(r.n).padStart(4) +
      pct(r.mean).padStart(9) + pct(r.med).padStart(9) +
      ((r.up * 100).toFixed(0) + '%').padStart(6) +
      pct(r.adj).padStart(12) +
      ('  ' + String(r.last || '—')).padEnd(15) + pct(r.lastPct).padStart(10),
    );
  }
  lines.push('');
  lines.push('  (mean/median are the company\'s OWN move; "vs market" subtracts the equal-weighted corpus return;');
  lines.push('   %up is the share of its news sessions that closed above the pre-news close)');
  console.log(lines.join('\n'));
  console.log(`[moves] wrote ${moves.FILE} in ${((Date.now() - t0) / 1000).toFixed(1)}s`);
}

main();
