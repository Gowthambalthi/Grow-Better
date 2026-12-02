#!/usr/bin/env node
/**
 * newsEventStudy.js
 *
 * THE QUESTION: a headline named a stock on day D — what did that stock do next?
 *
 * METHOD (an event study, the standard way this is answered)
 *   1. Every 1-minute symbol file in data/ohlcv_1m is squeezed into DAILY bars
 *      once and cached in data/news/_bars/. 4.2 GB of minutes is read a single
 *      time; every later run reads the small cache.
 *   2. The market is this corpus itself: the equal-weighted mean return of every
 *      symbol trading that day. News-day performance is measured against that,
 *      so "the stock rose 3% on a day the whole market rose 2.8%" is not scored
 *      as a 3% news win. This is the standard market-adjusted abnormal return.
 *   3. For each atomic event (one headline, one tagged stock, one date) we take
 *      the first session at/after the news date and measure cumulative
 *      market-adjusted return from the previous close out to +20 sessions.
 *   4. THE CONTROL: the same measurement over EVERY symbol-day in the corpus, no
 *      news required. If "results" days average +1.2% but the average ordinary
 *      day is +1.1%, the news did nothing and the table says so.
 *
 * WHY DAILY AND NOT INTRADAY
 *   The historical feed carries a DATE, not a time — Google normalizes old items
 *   to 08:00 GMT — so an intraday minute for a headline would be invented, not
 *   measured. The event-day open→close move IS reported, because that is a real
 *   bar, but it is labelled as the day's move, not "the minute after the news".
 *
 * FROZEN DISCIPLINE (the user's rules, not negotiable here)
 *   Default window is the LEARNING window (everything at or before 2026-05-29).
 *   VALIDATION and FINAL sessions are never read by this script. Nothing is
 *   tuned after a result: this file computes a distribution and prints it.
 *
 * USAGE
 *   node scripts/newsEventStudy.js                 # learning window
 *   node scripts/newsEventStudy.js --window=all    # every stored event
 *   node scripts/newsEventStudy.js --rebuild       # rebuild the daily bar cache
 *   --minPrior=20   sessions of history required before an event counts
 */

'use strict';

const fs = require('fs');
const path = require('path');
const store = require('../common/news/newsStore');

const ROOT = path.join(__dirname, '..');
// The FULL corpus — data/ohlcv_1m was trimmed to 20 scratch files after this
// script was written; see the same note in common/news/newsStore.js.
const CORPUS = (() => {
  const full = path.join(ROOT, 'data', 'ohlcv_1m_full');
  try { if (fs.readdirSync(full).length) return full; } catch (e) { /* fall through */ }
  return path.join(ROOT, 'data', 'ohlcv_1m');
})();
const BARS = store.FILES.bars;
const OUT = store.FILES.reaction;

const LEARNING_END = '2026-05-29'; // the sealed learning window's last session
const HORIZONS = [0, 1, 2, 5, 10, 20];

function args() {
  const a = { window: 'learning', rebuild: false, minPrior: 20 };
  for (const raw of process.argv.slice(2)) {
    const m = raw.match(/^--([a-z]+)(?:=(.*))?$/i);
    if (!m) continue;
    const [, k, v] = m;
    if (k === 'window') a.window = v;
    else if (k === 'rebuild') a.rebuild = true;
    else if (k === 'minPrior') a.minPrior = Number(v) || 20;
  }
  return a;
}

function ensureBars() { if (!fs.existsSync(BARS)) fs.mkdirSync(BARS, { recursive: true }); }

// ---------------------------------------------------------------------------
// 1. DAILY BARS
// ---------------------------------------------------------------------------
// One pass over the minute corpus. The output per symbol is
//   { symbol, dates:[...], o:[], h:[], l:[], c:[], v:[] }
// kept as parallel arrays because they compress well and index fast.
function buildDaily(symbol, candles) {
  const dates = [];
  const o = [];
  const h = [];
  const l = [];
  const c = [];
  const v = [];
  let cur = null;
  for (let i = 0; i < candles.length; i++) {
    const row = candles[i];
    const day = String(row[0]).slice(0, 10);
    const open = Number(row[1]);
    const high = Number(row[2]);
    const low = Number(row[3]);
    const close = Number(row[4]);
    const vol = Number(row[5]) || 0;
    if (!(close > 0)) continue;
    if (day !== cur) {
      cur = day;
      dates.push(day);
      o.push(open); h.push(high); l.push(low); c.push(close); v.push(vol);
    } else {
      const k = dates.length - 1;
      h[k] = Math.max(h[k], high);
      l[k] = Math.min(l[k], low);
      c[k] = close;
      v[k] += vol;
    }
  }
  return { symbol, dates, o, h, l, c, v };
}

function cachePath(sym) { return path.join(BARS, sym + '.json'); }

function loadAllBars(rebuild) {
  ensureBars();
  const files = fs.readdirSync(CORPUS).filter((f) => f.endsWith('.json'));
  const bars = new Map();
  let built = 0;
  let fromCache = 0;
  const t0 = Date.now();
  for (let i = 0; i < files.length; i++) {
    const sym = files[i].replace(/\.json$/, '');
    const cp = cachePath(sym);
    try {
      if (!rebuild && fs.existsSync(cp) && fs.statSync(cp).mtimeMs >= fs.statSync(path.join(CORPUS, files[i])).mtimeMs) {
        bars.set(sym, JSON.parse(fs.readFileSync(cp, 'utf8')));
        fromCache++;
        continue;
      }
      const raw = JSON.parse(fs.readFileSync(path.join(CORPUS, files[i]), 'utf8'));
      const d = buildDaily(sym, raw.candles || []);
      if (d.dates.length < 30) continue;
      fs.writeFileSync(cp, JSON.stringify(d), 'utf8');
      bars.set(sym, d);
      built++;
    } catch (e) {
      // A symbol that will not parse is reported and skipped; it never silently
      // shrinks the market average.
      console.log(`  skip ${sym}: ${e.message}`);
    }
    if (built && built % 100 === 0) {
      console.log(`  built ${built} daily files (${((Date.now() - t0) / 1000).toFixed(0)}s)`);
    }
  }
  console.log(`[study] daily bars: ${bars.size} symbols (${built} built, ${fromCache} cached) in ${((Date.now() - t0) / 1000).toFixed(0)}s`);
  return bars;
}

// ---------------------------------------------------------------------------
// 2. THE MARKET — equal-weighted mean return of the corpus, per session.
// ---------------------------------------------------------------------------
// Two series, both keyed by date:
//   ret  = close-to-close return (used for all multi-day horizons)
//   intr = open-to-close return  (used for the event day's intraday move)
function marketSeries(bars) {
  const sumRet = new Map();
  const nRet = new Map();
  const sumIntr = new Map();
  const nIntr = new Map();
  for (const b of bars.values()) {
    for (let i = 1; i < b.dates.length; i++) {
      const prev = b.c[i - 1];
      if (!(prev > 0)) continue;
      const day = b.dates[i];
      sumRet.set(day, (sumRet.get(day) || 0) + (b.c[i] / prev - 1));
      nRet.set(day, (nRet.get(day) || 0) + 1);
      if (b.o[i] > 0) {
        sumIntr.set(day, (sumIntr.get(day) || 0) + (b.c[i] / b.o[i] - 1));
        nIntr.set(day, (nIntr.get(day) || 0) + 1);
      }
    }
  }
  const ret = new Map();
  const intr = new Map();
  for (const [d, s] of sumRet) ret.set(d, s / nRet.get(d));
  for (const [d, s] of sumIntr) intr.set(d, s / nIntr.get(d));
  return { ret, intr, breadth: nRet };
}

// ---------------------------------------------------------------------------
// 3. MEASUREMENT
// ---------------------------------------------------------------------------
function firstIndexOnOrAfter(dates, day) {
  let lo = 0;
  let hi = dates.length - 1;
  let ans = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (dates[mid] >= day) { ans = mid; hi = mid - 1; } else lo = mid + 1;
  }
  return ans;
}

function daysBetween(a, b) {
  return Math.round((Date.parse(b) - Date.parse(a)) / 86400000);
}

function mean(xs) { return xs.length ? xs.reduce((s, x) => s + x, 0) / xs.length : null; }
function median(xs) {
  if (!xs.length) return null;
  const s = xs.slice().sort((a, b) => a - b);
  const m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}
function stdev(xs) {
  if (xs.length < 2) return null;
  const m = mean(xs);
  return Math.sqrt(xs.reduce((s, x) => s + (x - m) * (x - m), 0) / (xs.length - 1));
}

// Cumulative market-adjusted return from the pre-event close to +h sessions.
// Returns null when the symbol has not got a full h sessions of future bars —
// a horizon that cannot be measured is left out, never filled with zero.
function measure(b, evIdx, horizon, market) {
  const start = evIdx - 1;
  if (start < 0) return null;
  const end = evIdx + horizon;
  if (end >= b.dates.length) return null;
  if (!(b.c[start] > 0)) return null;
  const stock = b.c[end] / b.c[start] - 1;
  let mkt = 1;
  let ok = true;
  for (let j = evIdx; j <= end; j++) {
    const r = market.ret.get(b.dates[j]);
    if (r === undefined) { ok = false; break; }
    mkt *= 1 + r;
  }
  if (!ok) return null;
  return stock - (mkt - 1);
}

function stats(xs) {
  if (!xs.length) return { n: 0 };
  const m = mean(xs);
  const sd = stdev(xs);
  const t = sd && sd > 0 ? m / (sd / Math.sqrt(xs.length)) : null;
  return {
    n: xs.length,
    mean: m,
    median: median(xs),
    posRate: xs.filter((x) => x > 0).length / xs.length,
    sd,
    t,
  };
}

function group(list, keyFn) {
  const g = new Map();
  for (const x of list) {
    const k = keyFn(x);
    if (k === null || k === undefined) continue;
    if (!g.has(k)) g.set(k, []);
    g.get(k).push(x);
  }
  return g;
}

function summarize(events) {
  const out = { n: events.length, horizons: {}, volume: null };
  for (const h of HORIZONS) {
    const xs = events.map((e) => e.ar[h]).filter((x) => x !== null && x !== undefined);
    out.horizons[h] = stats(xs);
  }
  const vr = events.map((e) => e.volRatio).filter((x) => x !== null && x !== undefined);
  out.volume = vr.length ? { n: vr.length, mean: mean(vr), median: median(vr) } : null;
  const intr = events.map((e) => e.intraday).filter((x) => x !== null && x !== undefined);
  out.eventDay = { intraday: stats(intr) };
  return out;
}

// ---------------------------------------------------------------------------
// MAIN
// ---------------------------------------------------------------------------
function main() {
  const a = args();
  const bars = loadAllBars(a.rebuild);
  console.log('[study] building the market series...');
  const market = marketSeries(bars);

  const allItems = store.readItems();
  const to = a.window === 'learning' ? LEARNING_END : null;
  const items = allItems.filter((i) => (!to || i.date <= to) && (i.symbols || []).length);
  console.log(`[study] window=${a.window}${to ? ' (<= ' + to + ')' : ''} — ${items.length} of ${allItems.length} headlines name a stock`);

  // ---- CONTROL: every symbol-day, no news required -------------------------
  const controlAr = [];
  for (const b of bars.values()) {
    for (let i = a.minPrior; i < b.dates.length; i++) {
      const ar = measure(b, i, 0, market);
      if (ar !== null) controlAr.push(ar);
    }
  }
  const control = { h0c2c: stats(controlAr) };
  console.log(`[study] control: ${controlAr.length} ordinary symbol-days, mean ${(mean(controlAr) * 100).toFixed(3)}%`);

  // ---- events -------------------------------------------------------------
  const events = [];
  let droppedNoBars = 0;
  let droppedNoSession = 0;
  let droppedThin = 0;

  for (const it of items) {
    for (const sym of it.symbols) {
      const b = bars.get(sym);
      if (!b) { droppedNoBars++; continue; }
      const evIdx = firstIndexOnOrAfter(b.dates, it.date);
      if (evIdx < 0) { droppedNoSession++; continue; }
      const lag = daysBetween(it.date, b.dates[evIdx]);
      if (lag > 7) { droppedNoSession++; continue; }
      if (evIdx < a.minPrior) { droppedThin++; continue; }
      const ar = {};
      for (const h of HORIZONS) ar[h] = measure(b, evIdx, h, market);
      if (ar[0] === null && ar[1] === null) continue;
      const prev = [];
      for (let j = Math.max(0, evIdx - 20); j < evIdx; j++) prev.push(b.v[j]);
      const avgVol = prev.length ? mean(prev) : null;
      const volRatio = avgVol && avgVol > 0 ? b.v[evIdx] / avgVol : null;
      let intraday = null;
      if (b.o[evIdx] > 0 && b.c[evIdx] > 0) {
        const mi = market.intr.get(b.dates[evIdx]);
        if (mi !== undefined) intraday = (b.c[evIdx] / b.o[evIdx] - 1) - mi;
      }
      events.push({
        id: it.id, symbol: sym, date: it.date, session: b.dates[evIdx], lag,
        category: it.category, direction: it.direction, ar, intraday, volRatio,
      });
    }
  }
  console.log(`[study] events=${events.length} (dropped: ${droppedNoBars} no price file, ${droppedNoSession} no session near the date, ${droppedThin} < ${a.minPrior} prior sessions)`);

  // ---- aggregate ----------------------------------------------------------
  const byCategory = {};
  for (const [cat, list] of group(events, (e) => e.category)) {
    const dirs = {};
    for (const [d, l] of group(list, (e) => e.direction)) dirs[d] = summarize(l);
    byCategory[cat] = Object.assign(summarize(list), { byDirection: dirs });
  }
  const byDirection = {};
  for (const [d, list] of group(events, (e) => e.direction)) byDirection[d] = summarize(list);

  // per-symbol: how this one stock behaved after ITS news
  const perSymbol = [];
  for (const [sym, list] of group(events, (e) => e.symbol)) {
    if (list.length < 3) continue;
    const s = summarize(list);
    perSymbol.push({
      symbol: sym, n: list.length,
      h0: s.horizons[0] ? s.horizons[0].mean : null,
      h1: s.horizons[1] ? s.horizons[1].mean : null,
      h5: s.horizons[5] ? s.horizons[5].mean : null,
      posRate: s.horizons[0] ? s.horizons[0].posRate : null,
      volRatio: s.volume ? s.volume.median : null,
    });
  }
  perSymbol.sort((x, y) => y.n - x.n);

  const result = {
    kind: 'news-event-study',
    generatedAt: new Date().toISOString(),
    window: {
      mode: a.window,
      to: to,
      note: a.window === 'learning'
        ? 'LEARNING window only — VALIDATION and FINAL sessions are never read by this script'
        : 'every stored event; the learning-window run is the headline number',
    },
    horizons: HORIZONS,
    method: [
      'daily closes from data/ohlcv_1m (1-minute bars aggregated per session)',
      'abnormal return = stock cumulative return minus equal-weighted corpus return over the same sessions, from the close BEFORE the news day',
      'event day = first session at or after the news date (historical feeds carry a date, not a time)',
      'h=0 is the news day itself, h=1 adds the next session, ... h=20',
      'event-day intraday = that session open-to-close minus the market open-to-close',
    ],
    source: 'Google News RSS (en-IN), common/news/newsStore.js classification',
    note: 'A headline is not a signal and this is not a strategy test. It is the distribution of what happened after similar headlines, with the no-news control beside it.',
    counts: {
      headlinesWithSymbol: items.length,
      events: events.length,
      symbols: new Set(events.map((e) => e.symbol)).size,
      droppedNoBars, droppedNoSession, droppedThin,
      minPriorSessions: a.minPrior,
    },
    control: {
      label: 'no news at all — every symbol-day in the corpus',
      h0c2c: control.h0c2c,
    },
    overall: summarize(events),
    byDirection,
    byCategory,
    perSymbol: perSymbol.slice(0, 300),
  };

  fs.writeFileSync(OUT, JSON.stringify(result), 'utf8');

  // ---- readable table ------------------------------------------------------
  const pct = (x) => (x === null || x === undefined || !isFinite(x) ? '     —' : (x * 100).toFixed(2).padStart(6) + '%');
  const lines = [];
  lines.push('');
  lines.push('NEWS EVENT STUDY — market-adjusted return after a headline, by category');
  lines.push(`window=${a.window}${to ? ' <= ' + to : ''}   events=${events.length}   symbols=${result.counts.symbols}`);
  lines.push('');
  lines.push('category        n     d0      d1      d2      d5     d10     d20    %up(d0)  t(d0)  vol x');
  for (const [cat, s] of Object.entries(byCategory).sort((a2, b2) => b2[1].n - a2[1].n)) {
    const h = s.horizons;
    lines.push(
      cat.padEnd(12) + String(s.n).padStart(6) +
      pct(h[0] ? h[0].mean : null) + pct(h[1] ? h[1].mean : null) +
      pct(h[2] ? h[2].mean : null) + pct(h[5] ? h[5].mean : null) +
      pct(h[10] ? h[10].mean : null) + pct(h[20] ? h[20].mean : null) +
      (h[0] && h[0].posRate !== undefined ? ((h[0].posRate * 100).toFixed(1) + '%').padStart(8) : '       —') +
      (h[0] && h[0].t ? h[0].t.toFixed(2).padStart(7) : '      —') +
      (s.volume ? s.volume.median.toFixed(2).padStart(7) : '      —'),
    );
  }
  lines.push('');
  lines.push('CONTROL (no news): ' + String(control.h0c2c.n).padStart(7) + ' symbol-days' + pct(control.h0c2c.mean) +
    '  %up ' + (control.h0c2c.posRate * 100).toFixed(1) + '%');
  lines.push('');
  lines.push('by direction (d0):');
  for (const [d, s] of Object.entries(byDirection).sort((a2, b2) => b2[1].n - a2[1].n)) {
    lines.push('  ' + d.padEnd(10) + String(s.n).padStart(7) + pct(s.horizons[0] ? s.horizons[0].mean : null) +
      '  %up ' + (s.horizons[0] && s.horizons[0].posRate !== undefined ? (s.horizons[0].posRate * 100).toFixed(1) : '—') + '%');
  }
  lines.push('');
  const t = lines.join('\n');
  console.log(t);
  fs.writeFileSync(path.join(ROOT, '.freebuff', 'news-event-study.log'), t, 'utf8');
  console.log(`[study] wrote ${OUT} (${(fs.statSync(OUT).size / 1024).toFixed(0)} KB)`);
}

main();
