#!/usr/bin/env node
/**
 * newsHarvest.js
 *
 * Pulls dated headlines out of Google News RSS and writes them to
 * data/news/items.jsonl through common/news/newsStore.js.
 *
 * WHY GOOGLE NEWS RSS AND NOT AN API
 *   It is free, needs no key, and — checked against the live endpoint before
 *   this file was written — it honours `after:YYYY-MM-DD before:YYYY-MM-DD`
 *   inside the query string all the way back to at least Jan 2023. That is the
 *   only source on this machine that can hand back two-plus years of DATED
 *   headlines for NSE companies without a paid subscription.
 *
 * WHAT IT ASKS
 *   One query per category per month. The category's `search` terms are joined
 *   with OR, so a single request returns every "bulk deal" style story that
 *   month instead of one request per term. ~9 categories x 46 months = ~414
 *   requests, spaced 1.3s apart, which is why this runs as a background job.
 *
 * MODES
 *   node scripts/newsHarvest.js --from=2023-01 --to=2026-10      full history
 *   node scripts/newsHarvest.js --live                            current month only
 *   node scripts/newsHarvest.js --symbols=60 --from=2025-01       per-stock news
 *   --force re-fetches months already marked done in state.json.
 *   --dry       prints what it WOULD ask, fetches nothing.
 *
 * Resumable: state.json records every finished (category, month) chunk, so an
 * interrupted run continues where it stopped and never re-asks for a month.
 */

'use strict';

const fs = require('fs');
const path = require('path');
const axios = require('axios');
const Parser = require('rss-parser');
const store = require('../common/news/newsStore');

const parser = new Parser({
  customFields: { item: [['source', 'source'], ['description', 'desc']] },
  timeout: 25000,
});

const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36';

function args() {
  const a = { from: '2023-01', to: null, live: false, force: false, dry: false, delay: 1300, symbols: 0, categories: null };
  for (const raw of process.argv.slice(2)) {
    const m = raw.match(/^--([a-z]+)(?:=(.*))?$/i);
    if (!m) continue;
    const [, k, v] = m;
    if (k === 'live') a.live = true;
    else if (k === 'force') a.force = true;
    else if (k === 'dry') a.dry = true;
    else if (k === 'from') a.from = v;
    else if (k === 'to') a.to = v;
    else if (k === 'delay') a.delay = Number(v) || 1300;
    else if (k === 'symbols') a.symbols = Number(v) || 0;
    else if (k === 'recategorize') a.recategorize = true;
    else if (k === 'categories') a.categories = String(v).split(',');
  }
  return a;
}

const THIS_MONTH = new Date().toISOString().slice(0, 7);

function monthsBetween(from, to) {
  const out = [];
  let [y, m] = from.split('-').map(Number);
  const [ty, tm] = to.split('-').map(Number);
  while (y < ty || (y === ty && m <= tm)) {
    out.push(`${y}-${String(m).padStart(2, '0')}`);
    m++;
    if (m > 12) { m = 1; y++; }
  }
  return out;
}

// `before:` is given as the FIRST day of the NEXT month. Google treated a
// month-end date as a soft bound and leaked the next month into the results,
// and an end-of-month date also silently cut the range short in testing.
function monthBounds(ym) {
  const [y, m] = ym.split('-').map(Number);
  const ny = m === 12 ? y + 1 : y;
  const nm = m === 12 ? 1 : m + 1;
  return { start: `${ym}-01`, end: `${ny}-${String(nm).padStart(2, '0')}-01` };
}

function sleep(ms) { return new Promise((r) => setTimeout(r, ms)); }

function gnewsUrl(query, start, end) {
  const q = `${query} after:${start} before:${end}`;
  return 'https://news.google.com/rss/search?q=' + encodeURIComponent(q) + '&hl=en-IN&gl=IN&ceid=IN:en';
}

// Google News titles are "Headline - Publisher". The publisher is also in
// <source>, so cut the repeated tail rather than showing it twice on the page.
function splitTitle(title, source) {
  let t = String(title || '').trim();
  const s = String(source || '').trim();
  if (s && t.endsWith(' - ' + s)) t = t.slice(0, -(s.length + 3)).trim();
  else {
    const m = t.match(/^(.*) - ([^-]{2,60})$/);
    if (m && !s) return { title: m[1].trim(), source: m[2].trim() };
  }
  return { title: t, source: s || 'google-news' };
}

let _lastHit = 0;
async function fetchChunk(query, start, end, attempt) {
  const url = gnewsUrl(query, start, end);
  // Google throttles bursts. One request per 1.3s keeps us under the radar;
  // a 429/5xx backs off instead of hammering.
  const wait = Math.max(0, 1300 - (Date.now() - _lastHit));
  if (wait) await sleep(wait);
  try {
    const res = await axios.get(url, { headers: { 'User-Agent': UA, Accept: 'application/rss+xml,text/xml,*/*' }, timeout: 30000 });
    _lastHit = Date.now();
    const feed = await parser.parseString(res.data);
    return { items: feed.items || [] };
  } catch (e) {
    _lastHit = Date.now();
    const a = attempt || 0;
    if (a < 3) {
      const back = 5000 * Math.pow(2, a);
      console.log(`    retry ${a + 1}/3 after ${back}ms — ${e.message}`);
      await sleep(back);
      return fetchChunk(query, start, end, a + 1);
    }
    return { items: [], error: e.message };
  }
}

// The QUERY a headline arrived from is a HINT, not the classification. A first
// cut stamped every item with the query's category, and "promoter holding"
// queries then claimed 1,681 of 1,710 stored items — Google returns loosely
// related market stories for a phrase, and the store was recording the search
// box instead of the headline. The headline is classified on its own text; the
// query only decides when the text carries no signal at all.
function toStoreItems(rawItems, categoryHint, query) {
  const out = [];
  for (const it of rawItems) {
    const src = typeof it.source === 'string' ? it.source : (it.source && it.source._) || '';
    const { title, source } = splitTitle(it.title, src);
    const desc = it.contentSnippet || it.desc || it.content || '';
    const norm = store.normalize({
      title,
      desc,
      url: it.link,
      source,
      published: it.isoDate || it.pubDate,
      category: null,
    }, query);
    if (!norm) continue;
    if (norm.category === 'other' && categoryHint) norm.category = categoryHint;
    norm.categoryHint = categoryHint || null;
    out.push(norm);
  }
  return out;
}

// Symbol mode: ask Google about the company by name, so news that never used a
// category phrase ("Reliance Q2 profit beats") still lands in the store. The
// symbol list is the corpus itself, longest-history first.
function symbolQueries(n) {
  const path = require('path');
  // FULL corpus — data/ohlcv_1m was trimmed to 20 scratch files; see the note in
  // common/news/newsStore.js. A harvest against the trimmed directory would
  // ask about 20 companies and call it a per-stock run.
  let dir = path.join(__dirname, '..', 'data', 'ohlcv_1m_full');
  try { if (!fs.readdirSync(dir).length) dir = path.join(__dirname, '..', 'data', 'ohlcv_1m'); } catch (e) { dir = path.join(__dirname, '..', 'data', 'ohlcv_1m'); }
  const names = new Map();
  try {
    const idx = JSON.parse(fs.readFileSync(path.join(__dirname, '..', 'data', 'news_symbol_index.json'), 'utf8'));
    for (const e of idx.entries) names.set(e.symbol, e.name);
  } catch (e) { /* names are optional */ }
  const files = fs.readdirSync(dir).filter((f) => f.endsWith('.json'));
  const sized = files.map((f) => {
    const sym = f.replace(/\.json$/, '');
    let bars = 0;
    try { bars = fs.statSync(path.join(dir, f)).size; } catch (e) { /* keep 0 */ }
    return { sym, bars };
  }).sort((a, b) => b.bars - a.bars).slice(0, n);
  return sized.map((s) => {
    const nm = names.get(s.sym);
    return nm && nm.length > 5 ? `"${nm}"` : `"${s.sym}"`;
  });
}

// Re-derive category, direction and tagged symbols for items already on disk.
// Needed because the first pass stamped the search query onto the item instead
// of reading the headline. Safe to run repeatedly; it rewrites the file whole,
// so run it when no harvest is in flight.
function recategorize() {
  const items = store.readItems();
  // Which category owns the query string an old item was fetched with?
  const owner = new Map();
  for (const c of store.CATEGORIES) for (const t of c.search) owner.set(t, c.id);
  let changed = 0;
  for (const it of items) {
    const before = it.category;
    const own = owner.get(it.query) || it.categoryHint || null;
    let cat = store.categoryOf(it.title + ' ' + (it.desc || ''));
    if (cat === 'other' && own) cat = own;
    it.category = cat;
    it.direction = store.directionOf(it.title + ' ' + (it.desc || ''));
    it.symbols = store.tagSymbols(it.title, it.desc);
    if (it.category !== before) changed++;
  }
  fs.writeFileSync(store.FILES.items, items.map((i) => JSON.stringify(i)).join('\n') + '\n', 'utf8');
  const sum = store.summarize(items);
  console.log(`[news] recategorised ${items.length} items, ${changed} changed`);
  console.log('[news] by category:', JSON.stringify(sum.byCategory));
  console.log(`[news] ${sum.tagged} tagged to a stock`);
}

async function main() {
  const a = args();
  if (a.recategorize) return recategorize();
  const to = a.to || (a.live ? THIS_MONTH : new Date().toISOString().slice(0, 7));
  const from = a.live ? THIS_MONTH : a.from;
  const months = monthsBetween(from, to);
  const cats = store.CATEGORIES.filter((c) => !a.categories || a.categories.includes(c.id));

  const state = store.readState();
  state.cursor = state.cursor || {};
  state.runs = (state.runs || 0) + 1;

  let queries = 0;
  let added = 0;
  let skipped = 0;
  const t0 = Date.now();

  // ONE QUERY PER TERM, not one per category. A long OR-joined query was
  // measured against the endpoint and returned 3 items where the terms asked
  // separately returned 9-14: Google's ranking degrades as the OR list grows,
  // so the extra requests are paid for in coverage.
  const chunks = [];
  for (const c of cats) for (const term of c.search) for (const m of months) chunks.push({ cat: c, term, month: m });
  // The current month is always re-fetched: it is still growing.
  const isCurrent = (m) => m === THIS_MONTH;

  console.log(`[news] ${a.live ? 'LIVE' : 'HISTORY'} ${from}..${to} — ${cats.length} categories x ${chunks.length / months.length} terms x ${months.length} months = ${chunks.length} queries`);
  if (a.dry) {
    for (const ch of chunks.slice(0, 6)) console.log('  would ask:', ch.cat.id, ch.month, '->', ch.term);
    const secs = chunks.length * (a.delay / 1000);
    console.log(`  ... ${chunks.length} total, ~${(secs / 60).toFixed(0)} min at ${a.delay}ms`);
    return;
  }

  let i = 0;
  for (const ch of chunks) {
    i++;
    const key = `${ch.cat.id}:${ch.term}:${ch.month}`;
    if (!a.force && !isCurrent(ch.month) && state.cursor[key] && state.cursor[key].items > 0) { skipped++; continue; }
    const { start, end } = monthBounds(ch.month);
    const { items: raw, error } = await fetchChunk(ch.term, start, end);
    queries++;
    const items = toStoreItems(raw, ch.cat.id, ch.term);
    const res = store.appendItems(items);
    added += res.added;
    state.cursor[key] = { at: new Date().toISOString(), items: items.length, found: res.added };
    if (error) state.cursor[key].error = String(error).slice(0, 200);
    if (i % 20 === 0 || error) store.writeState(state);
    const rate = (Date.now() - t0) / 1000;
    console.log(`[${i}/${chunks.length}] ${ch.cat.id} ${ch.month} "${ch.term}" — ${items.length} items (+${res.added} new)${error ? ' ERROR ' + error : ''} [${(rate / i).toFixed(2)}s/q]`);
  }

  // Optional per-symbol pass.
  if (a.symbols > 0) {
    const syms = symbolQueries(a.symbols);
    console.log(`[news] symbol pass: ${syms.length} companies x ${months.length} months = ${syms.length * months.length} queries`);
    let j = 0;
    for (const s of syms) {
      for (const m of months) {
        j++;
        const key = `sym:${s}:${m}`;
        if (!a.force && !isCurrent(m) && state.cursor[key] && state.cursor[key].items > 0) { skipped++; continue; }
        const { start, end } = monthBounds(m);
        const { items: raw, error } = await fetchChunk(s, start, end);
        queries++;
        const items = toStoreItems(raw, null, s);
        // A symbol query is about ONE company, so the query itself is the tag
        // when the text did not name it.
        const symName = s.replace(/"/g, '');
        for (const it of items) {
          if (!it.symbols.length) {
            const tagged = store.tagSymbols(symName, '');
            if (tagged.length === 1) it.symbols = tagged;
          }
        }
        const res = store.appendItems(items);
        added += res.added;
        state.cursor[key] = { at: new Date().toISOString(), items: items.length, found: res.added };
        if (error) state.cursor[key].error = String(error).slice(0, 200);
        if (j % 10 === 0) store.writeState(state);
        if (j % 20 === 0 || error) console.log(`  sym ${j}/${syms.length * months.length} — ${s} ${m} ${items.length} items (+${res.added})`);
      }
    }
  }

  state.lastRun = new Date().toISOString();
  store.writeState(state);

  const all = store.readItems();
  const sum = store.summarize(all);
  console.log(`\n[news] done. queries=${queries} added=${added} skippedChunks=${skipped} elapsed=${((Date.now() - t0) / 1000).toFixed(0)}s`);
  console.log(`[news] store: ${sum.total} items, ${sum.tagged} tagged to a stock, ${sum.from}..${sum.to}, ${sum.days} days`);
  console.log('[news] by category:', JSON.stringify(sum.byCategory));
}

main().catch((e) => { console.error('[news] FATAL', e.stack || e.message); process.exit(1); });
