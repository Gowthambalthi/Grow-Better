#!/usr/bin/env node
/**
 * topUpNewsBars.js
 *
 * WHY THIS EXISTS
 *   data/news/_bars (the daily bars scripts/newsEventStudy.js builds) comes from
 *   the 1-minute corpus, and that corpus ends at the last session it was fetched
 *   for. So every headline published AFTER that session had no measured move —
 *   which is exactly the part of the feed a reader is looking at. This extends the
 *   bars the per-headline MOVES are read from; the study's learning window and its
 *   numbers are untouched.
 *
 * WHAT IT DOES
 *   For every symbol named by a headline newer than the newest cached bar, it asks
 *   Angel for ONE_DAY candles from that session forward and APPENDS them to
 *   data/news/_bars/<SYM>.json. Existing rows are never rewritten: a top-up that
 *   disagrees with the corpus is a coverage question, not a licence to overwrite a
 *   measurement.
 *
 *   The session still in progress is NEVER written. A partial day counted as a
 *   full close-to-close move is a wrong number that looks like a right one, and
 *   the page would have no way to tell. `lastMarketClose()` already encodes that
 *   rule (weekends and exchange holidays included).
 *
 *   Then it rebuilds data/news/company_moves.json, so the feed picks the fresh
 *   sessions up without a second command.
 *
 *   node scripts/topUpNewsBars.js                 # symbols in headlines after the cache
 *   node scripts/topUpNewsBars.js --symbol=SBIN   # one symbol (debugging)
 */

'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..');
const store = require('../common/news/newsStore');
const moves = require('../common/news/newsMoves');
const sessionTiming = require('../common/market/sessionTiming');
const { getCandleData } = require('../angelone/historical');

const ARGV = process.argv.slice(2);
const arg = (n) => { const h = ARGV.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : null; };
const ONLY = arg('symbol');
const GAP_MS = 320;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// The NSE token for a symbol, read from the corpus file that symbol already has.
// The instrument master would be the other source, but it is loaded only by the
// server, and a standalone script must not depend on that having succeeded.
function tokenFor(sym) {
  const candidates = [
    path.join(ROOT, 'data', 'ohlcv_1m_full', sym + '.json'),
    path.join(ROOT, 'data', 'ohlcv_1m', sym + '.json'),
    path.join(ROOT, 'data', 'ohlcv', sym + '.json'),
  ];
  for (const f of candidates) {
    try {
      const j = JSON.parse(fs.readFileSync(f, 'utf8'));
      if (j && j.token) return String(j.token);
    } catch (e) { /* next source */ }
  }
  return null;
}

/** "2026-10-21T00:00:00+05:30" / "2026-10-21 09:15" -> "2026-10-21" */
function dayOf(ts) {
  const m = /^(\d{4}-\d{2}-\d{2})/.exec(String(ts));
  return m ? m[1] : null;
}

function readBar(sym) {
  try { return JSON.parse(fs.readFileSync(path.join(moves.BARS, sym + '.json'), 'utf8')); } catch (e) { return null; }
}

function writeBar(sym, b) {
  fs.mkdirSync(moves.BARS, { recursive: true });
  fs.writeFileSync(path.join(moves.BARS, sym + '.json'), JSON.stringify(b), 'utf8');
}

async function main() {
  const lastClose = sessionTiming.lastMarketClose();
  const toDate = lastClose.date; // the last FINISHED session, weekends/holidays aware
  const cache = moves.loadBars();
  if (!cache.size) {
    console.log('[topup] no bar cache — run node scripts/newsEventStudy.js first (it builds the daily bars)');
    return;
  }
  // PER SYMBOL, not one global date. The cache is built in one pass but a symbol
  // stops at whatever its corpus file stopped at, so "the cache is current" was
  // false for every symbol except the one a debug run had just extended.
  const symLast = new Map();
  for (const [sym, b] of cache) symLast.set(sym, b.dates[b.dates.length - 1]);

  const want = new Set();
  for (const it of store.readItems()) {
    if (!it.date || it.date > toDate) continue;
    for (const s of (it.symbols || [])) {
      const last = symLast.get(s);
      if (last && it.date > last) want.add(s);
    }
  }
  if (ONLY) {
    want.clear();
    want.add(String(ONLY).toUpperCase());
  }
  const symbols = [...want].filter((s) => cache.has(s)).sort();
  if (!symbols.length) {
    console.log(`[topup] every symbol with news is already measured through ${toDate}`);
    const built0 = moves.build(store.readItems());
    moves.write(built0);
    console.log(`[topup] rebuilt company moves: measured=${built0.counts.measured}/${built0.counts.pairs} pairs`);
    return;
  }
  console.log(`[topup] last finished session ${toDate} — ${symbols.length} symbol(s) have news after their last cached bar`);

  let updated = 0;
  let added = 0;
  let failed = 0;
  let noToken = 0;

  for (let i = 0; i < symbols.length; i++) {
    const sym = symbols[i];
    const token = tokenFor(sym);
    if (!token) { noToken++; continue; }
    const b = readBar(sym);
    if (!b) { failed++; continue; }
    const last = b.dates[b.dates.length - 1];
    if (last >= toDate) continue;
    let candles = null;
    let err = null;
    for (let attempt = 0; attempt < 3 && !candles; attempt++) {
      try {
        candles = await getCandleData({
          symboltoken: token,
          fromdate: last + ' 09:15',
          todate: toDate + ' 15:30',
          interval: 'ONE_DAY',
        });
      } catch (e) {
        err = e;
        await sleep(GAP_MS * (attempt + 1));
      }
    }
    if (!candles) {
      failed++;
      if (err) console.log(`  ${sym}: ${err.message}`);
      await sleep(GAP_MS);
      continue;
    }
    let n = 0;
    for (const c of candles) {
      const day = dayOf(c[0]);
      if (!day || day <= last || day > toDate) continue;
      const close = Number(c[4]);
      if (!(close > 0)) continue;
      b.dates.push(day);
      b.o.push(Number(c[1]));
      b.h.push(Number(c[2]));
      b.l.push(Number(c[3]));
      b.c.push(close);
      b.v.push(Number(c[5]) || 0);
      n++;
    }
    if (n) {
      // sorted by date — newsMoves binary-searches these arrays
      const order = b.dates.map((d, k) => k).sort((x, y) => (b.dates[x] < b.dates[y] ? -1 : (b.dates[x] > b.dates[y] ? 1 : 0)));
      const reorder = (arr) => order.map((k) => arr[k]);
      b.dates = reorder(b.dates); b.o = reorder(b.o); b.h = reorder(b.h); b.l = reorder(b.l); b.c = reorder(b.c); b.v = reorder(b.v);
      writeBar(sym, b);
      updated++;
      added += n;
    }
    if ((i + 1) % 25 === 0) console.log(`  ${i + 1}/${symbols.length} symbols (${added} sessions added)`);
    await sleep(GAP_MS);
  }

  console.log(`[topup] ${updated} symbol file(s) extended with ${added} session(s)` +
    (noToken ? `, ${noToken} without a token` : '') +
    (failed ? `, ${failed} could not be fetched` : ''));

  const built = moves.build(store.readItems());
  moves.write(built);
  const c = built.counts;
  console.log(`[topup] rebuilt company moves: lastSession=${built.lastSession} measured=${c.measured}/${c.pairs} pairs, ${c.symbols} companies`);
}

main().catch((e) => { console.error('[topup] failed:', e.message); process.exit(1); });
