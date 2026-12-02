'use strict';

/**
 * common/news/newsMoves.js — THE ONE PLACE that answers
 * "this headline named THIS company — how much did the stock move after it?"
 *
 * WHAT IT IS NOT
 *   The reaction table beside the feed is an event study: a distribution over
 *   many headlines, market-adjusted, with its learning window declared. That
 *   answers "does this CLASS of news pay". This file answers the smaller,
 *   plainer question a reader asks while looking at one row: "and what did the
 *   company itself do?". Those are different questions and they are kept in
 *   different files, so a per-company number can never be mistaken for the
 *   measured edge.
 *
 * THE MEASUREMENT (identical arithmetic to scripts/newsEventStudy.js)
 *   event session = the first trading session at or after the headline's date
 *   (daily feeds carry a date, not a time, so an intraday "the minute after"
 *   number would be invented); the move is close-to-close from the session
 *   BEFORE the news day, so it includes the overnight gap the news caused.
 *   p  = the stock's own % move that session.
 *   a  = p minus the equal-weighted corpus return for the same session
 *        (abnormal return — "it rose 3% on a day the market rose 2.8%" is not
 *        a 3% news win).
 *   p1/a1 = the same cumulative figures one session later.
 *   A pair with no bar for that session is LEFT OUT, never filled with a zero.
 *
 * FRESHNESS, STATED RATHER THAN HIDDEN
 *   The bar cache is built from the 1-minute corpus and therefore ends at the
 *   last session the corpus has (`counts.lastSession`). A headline newer than
 *   that is not measurable yet; the page marks it "no bar yet" rather than
 *   guessing, and the server may fill it from a live quote (see the Server.js
 *   route) which is a DIFFERENT measurement, labelled as such.
 *
 * USAGE
 *   node scripts/buildNewsMoves.js     # rewrite data/news/company_moves.json
 */

const fs = require('fs');
const path = require('path');

const DIR = path.join(__dirname, fs.existsSync(path.join(__dirname, '..', 'data')) ? '..' : '../..', 'data', 'news');
const BARS = path.join(DIR, '_bars');
const FILE = path.join(DIR, 'company_moves.json');

// A headline dated Friday, measured on Monday, is still that news' first
// session. Beyond a week the "event session" is no longer the news — the rule
// matches the event study's, so the two files cannot disagree about which day
// a headline belongs to.
const MAX_LAG_DAYS = 7;

function daysBetween(a, b) {
  return Math.round((Date.parse(b) - Date.parse(a)) / 86400000);
}

// ---------------------------------------------------------------------------
// 1. DAILY BARS — the cache scripts/newsEventStudy.js builds, read only.
// ---------------------------------------------------------------------------
function loadBars() {
  const bars = new Map();
  let files;
  try { files = fs.readdirSync(BARS).filter((f) => f.endsWith('.json')); } catch (e) { return bars; }
  for (const f of files) {
    try {
      const b = JSON.parse(fs.readFileSync(path.join(BARS, f), 'utf8'));
      if (b && Array.isArray(b.dates) && b.dates.length) bars.set(b.symbol || f.replace(/\.json$/, ''), b);
    } catch (e) { /* a corrupt cache file shrinks the sample, it does not stop the build */ }
  }
  return bars;
}

// The market is the corpus itself: the equal-weighted mean close-to-close return
// per session, exactly as the event study defines it. Same definition or the
// per-company abnormal return would not be comparable to the table beside it.
function marketSeries(bars) {
  const sum = new Map();
  const n = new Map();
  for (const b of bars.values()) {
    for (let i = 1; i < b.dates.length; i++) {
      const prev = b.c[i - 1];
      if (!(prev > 0) || !(b.c[i] > 0)) continue;
      const d = b.dates[i];
      sum.set(d, (sum.get(d) || 0) + (b.c[i] / prev - 1));
      n.set(d, (n.get(d) || 0) + 1);
    }
  }
  const ret = new Map();
  for (const [d, s] of sum) ret.set(d, s / n.get(d));
  return ret;
}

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

const r3 = (x) => (x === null || x === undefined || !isFinite(x) ? null : Math.round(x * 1000) / 1000);

// ---------------------------------------------------------------------------
// 2. THE MEASUREMENT — one row per (headline, company) pair.
// ---------------------------------------------------------------------------
function measurePairs(items, bars, market) {
  const byPair = {};
  let pairs = 0;
  let measured = 0;
  let noBar = 0;
  let noSession = 0;
  let noPrev = 0;

  for (const it of items) {
    if (!(it.symbols || []).length || !it.date) continue;
    for (const sym of it.symbols) {
      pairs++;
      const b = bars.get(sym);
      if (!b) { noBar++; continue; }
      const idx = firstIndexOnOrAfter(b.dates, it.date);
      if (idx < 0 || daysBetween(it.date, b.dates[idx]) > MAX_LAG_DAYS) { noSession++; continue; }
      if (!(b.c[idx] > 0) || !(b.c[idx - 1] > 0)) { noPrev++; continue; }
      const session = b.dates[idx];
      const p = b.c[idx] / b.c[idx - 1] - 1;
      const mkt0 = market.get(session);
      let a = null;
      if (mkt0 !== undefined) a = p - mkt0;
      // one session later, cumulative from the same pre-news close
      let p1 = null;
      let a1 = null;
      if (idx + 1 < b.dates.length && b.c[idx + 1] > 0) {
        p1 = b.c[idx + 1] / b.c[idx - 1] - 1;
        const mkt1 = market.get(b.dates[idx + 1]);
        if (mkt0 !== undefined && mkt1 !== undefined) a1 = p1 - ((1 + mkt0) * (1 + mkt1) - 1);
      }
      byPair[it.id + '|' + sym] = {
        s: session,
        p: r3(p * 100),
        a: r3(a === null ? null : a * 100),
        p1: r3(p1 === null ? null : p1 * 100),
        a1: r3(a1 === null ? null : a1 * 100),
      };
      measured++;
    }
  }
  return { byPair, counts: { pairs, measured, noBar, noSession, noPrev } };
}

// ---------------------------------------------------------------------------
// 3. BY COMPANY — "for every company, how much did it move after its news?"
// ---------------------------------------------------------------------------
// One row per ticker, over EVERY measured SESSION (not a learning-window claim:
// this is a description of what happened after stored headlines, and the file
// says so). `up` is the share of that company's news sessions that closed above
// the pre-news close; `adj` is the mean move against the market.
//
// ONE SESSION COUNTS ONCE. Ten outlets covering the same Q2 print are ten
// headlines and ONE move; counting them ten times made WIPRO's mean +1.27% on
// "n=118" when its 44 measured sessions averaged +0.34%. `mentions` keeps the
// coverage count so the page can show both, but the statistics use sessions.
function byCompany(byPair, items) {
  const dateOf = new Map();
  for (const it of items) dateOf.set(it.id, it.date);
  const g = new Map();
  for (const [key, m] of Object.entries(byPair)) {
    const sym = key.slice(key.indexOf('|') + 1);
    if (!g.has(sym)) g.set(sym, []);
    g.get(sym).push({ m, date: dateOf.get(key.slice(0, key.indexOf('|'))) || m.s });
  }
  const rows = [];
  for (const [symbol, list] of g) {
    const bySession = new Map();
    for (const x of list) if (!bySession.has(x.m.s)) bySession.set(x.m.s, x.m);
    const sessions = [...bySession.values()];
    const ps = sessions.map((m) => m.p).filter((x) => x !== null);
    const as = sessions.map((m) => m.a).filter((x) => x !== null);
    if (!ps.length) continue;
    ps.sort((x, y) => x - y);
    const mean = ps.reduce((s, x) => s + x, 0) / ps.length;
    const mid = ps.length % 2 ? ps[(ps.length - 1) / 2] : (ps[ps.length / 2 - 1] + ps[ps.length / 2]) / 2;
    const last = sessions.reduce((best, x) => (!best || x.s > best.s ? x : best), null);
    rows.push({
      symbol,
      n: ps.length,                 // distinct measured sessions
      mentions: list.length,        // headlines that produced them
      up: Math.round((ps.filter((x) => x > 0).length / ps.length) * 1000) / 1000,
      mean: r3(mean),
      med: r3(mid),
      adj: as.length ? r3(as.reduce((s, x) => s + x, 0) / as.length) : null,
      last: last ? last.s : null,
      lastPct: last ? last.p : null,
    });
  }
  rows.sort((a, b) => (b.n - a.n) || (b.mean - a.mean) || a.symbol.localeCompare(b.symbol));
  return rows;
}

// ---------------------------------------------------------------------------
// 4. BUILD / READ / ATTACH
// ---------------------------------------------------------------------------
function build(items) {
  const bars = loadBars();
  const market = marketSeries(bars);
  const { byPair, counts } = measurePairs(items, bars, market);
  // The newest session ANY symbol has, and the oldest of the newest ones: a
  // symbol that stopped earlier is coverage, not a bug, and the page should not
  // read "measured through X" as "every company was measured through X".
  let lastSession = null;
  let oldestLast = null;
  for (const b of bars.values()) {
    const d = b.dates[b.dates.length - 1];
    if (!d) continue;
    if (!lastSession || d > lastSession) lastSession = d;
    if (!oldestLast || d < oldestLast) oldestLast = d;
  }
  const companies = byCompany(byPair, items);
  const withBar = new Set([...bars.keys()]);
  return {
    kind: 'news-company-moves',
    generatedAt: new Date().toISOString(),
    method: [
      'event session = first trading session at or after the headline date (daily feeds carry a date, not a time)',
      'p = the company\'s own close-to-close % move that session, from the close BEFORE the news day',
      'a = p minus the equal-weighted corpus return for the same session (market-adjusted)',
      'p1/a1 = the same cumulative move one session later',
    ],
    note: 'A description of what happened after stored headlines — not the event study. The measured edge lives in data/news/reaction.json and stays on its learning window.',
    window: { mode: 'every stored headline', lastSession },
    counts: Object.assign({}, counts, { symbols: companies.length, symbolsWithBars: withBar.size, barOldest: oldestLast }),
    lastSession,
    byCompany: companies,
    byPair,
  };
}

let _cache = { mtime: 0, data: null };

/** The last build, or null when the file has never been written. */
function read() {
  try {
    const st = fs.statSync(FILE);
    if (st.mtimeMs !== _cache.mtime) _cache = { mtime: st.mtimeMs, data: JSON.parse(fs.readFileSync(FILE, 'utf8')) };
    return _cache.data;
  } catch (e) {
    return null;
  }
}

function write(data) {
  fs.mkdirSync(DIR, { recursive: true });
  fs.writeFileSync(FILE, JSON.stringify(data), 'utf8');
  _cache = { mtime: fs.statSync(FILE).mtimeMs, data };
}

/** One measured pair, or null. Shape: { s, p, a, p1, a1 } */
function moveFor(id, symbol, data) {
  const d = data || read();
  if (!d || !d.byPair) return null;
  return d.byPair[id + '|' + symbol] || null;
}

/**
 * Adds `moves` to a feed page: [{ symbol, pct, adj, p1, a1, session }] in the
 * row's own symbol order, with unmatched symbols left out (the page shows the
 * ticker plain rather than a zero it did not measure).
 */
function attach(items, data) {
  const d = data || read();
  if (!d) return items;
  for (const it of items) {
    const rows = [];
    for (const sym of (it.symbols || [])) {
      const m = (d.byPair || {})[it.id + '|' + sym];
      if (!m) continue;
      rows.push({ symbol: sym, pct: m.p, adj: m.a, p1: m.p1, a1: m.a1, session: m.s });
    }
    it.moves = rows;
  }
  return items;
}

/**
 * HOW RIGHT THE TAG HAS BEEN LATELY — the question the `59% (n=630)` in the
 * panel never answered. That number comes from the learning window (≤ 2026-05-29)
 * and was being quoted as today's edge; measured on the stored headlines from
 * 2026-09-21 onward the same tags are right about 54% of the time, which is a
 * coin flip with a story attached.
 *
 * Every measured (headline, company) pair is scored by direction only: UP is
 * right when the session closed up, DOWN when it closed down, and the
 * market-adjusted figure uses the same sign on `a`. `since` is a date string;
 * `classKey` groups by category_direction.
 */
function directionAccuracy(items, data, opts) {
  const since = opts && opts.since ? opts.since : null;
  const d = data || read();
  const byId = new Map(items.map((i) => [i.id, i]));
  const out = { since, n: 0, right: 0, adjN: 0, adjRight: 0, byClass: {} };
  if (!d || !d.byPair) return out;
  for (const [key, m] of Object.entries(d.byPair)) {
    const bar = key.indexOf('|');
    const it = byId.get(key.slice(0, bar));
    if (!it || (it.direction !== 'UP' && it.direction !== 'DOWN')) continue;
    if (since && it.date < since) continue;
    const sign = it.direction === 'UP' ? 1 : -1;
    const cls = it.category + '_' + it.direction;
    if (!out.byClass[cls]) out.byClass[cls] = { n: 0, right: 0, adjN: 0, adjRight: 0 };
    const c = out.byClass[cls];
    out.n++; c.n++;
    if (sign * m.p > 0) { out.right++; c.right++; }
    if (m.a !== null && m.a !== undefined) {
      out.adjN++; c.adjN++;
      if (sign * m.a > 0) { out.adjRight++; c.adjRight++; }
    }
  }
  const rate = (r, n) => (n ? Math.round((r / n) * 1000) / 1000 : null);
  out.hit = rate(out.right, out.n);
  out.adjHit = rate(out.adjRight, out.adjN);
  for (const c of Object.values(out.byClass)) {
    c.hit = rate(c.right, c.n);
    c.adjHit = rate(c.adjRight, c.adjN);
  }
  return out;
}

/**
 * WHAT IS LEFT AFTER THE NEWS DAY — the number the panel never showed.
 *
 * The class hit rate (~59%) describes the news session itself, which the gap at
 * the open already collects; a reader cannot buy it afterwards. `forwardStats`
 * measures the session AFTER that one: from the event-day close to the following
 * close, in the tag's direction. In this corpus it comes out at a coin flip
 * (see the panel), which is the difference between a measurement and a plan.
 */
function forwardStats(items, data) {
  const d = data || read();
  const byId = new Map(items.map((i) => [i.id, i]));
  const out = { n: 0, right: 0, sum: 0, adjN: 0, adjRight: 0, adjSum: 0 };
  if (!d || !d.byPair) return out;
  for (const [key, m] of Object.entries(d.byPair)) {
    const it = byId.get(key.slice(0, key.indexOf('|')));
    if (!it || (it.direction !== 'UP' && it.direction !== 'DOWN')) continue;
    if (m.p1 === null || m.p1 === undefined || m.p === null || m.p === undefined) continue;
    const sign = it.direction === 'UP' ? 1 : -1;
    // next session only, not cumulative from the pre-news close
    const next = ((1 + m.p1 / 100) / (1 + m.p / 100) - 1) * 100;
    out.n++;
    if (sign * next > 0) out.right++;
    out.sum += sign * next;
    if (m.a1 !== null && m.a1 !== undefined && m.a !== null && m.a !== undefined) {
      const nextAdj = next - (((1 + m.a1 / 100) / (1 + m.a / 100) - 1) * 100);
      out.adjN++;
      if (sign * nextAdj > 0) out.adjRight++;
      out.adjSum += sign * nextAdj;
    }
  }
  const r = (x, n) => (n ? Math.round((x / n) * 1000) / 1000 : null);
  out.hit = r(out.right, out.n);
  out.adjHit = r(out.adjRight, out.adjN);
  out.meanPct = out.n ? Math.round((out.sum / out.n) * 100) / 100 : null;
  out.adjMeanPct = out.adjN ? Math.round((out.adjSum / out.adjN) * 100) / 100 : null;
  return out;
}

module.exports = {
  FILE, BARS, MAX_LAG_DAYS,
  loadBars, marketSeries, measurePairs, byCompany, directionAccuracy, forwardStats,
  build, read, write, moveFor, attach,
};
