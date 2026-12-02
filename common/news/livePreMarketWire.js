'use strict';

/**
 * common/news/livePreMarketWire.js
 *
 * Tiny in-process wire that feeds /api/news/flash with non-filing breaking news
 * during the 09:08 → 09:30 catalyst window.
 *
 * The existing flash lane only stores EXCHANGE FILINGS (NSE/BSE corporate
 * announcements). The user wants the 09:08 AM top-5 to also reflect non-filing
 * news that arrives pre-open (wire stories, analyst cuts, results flashes) —
 * the stuff that does not appear on the exchange feed but still moves a stock
 * before 09:30. This module bridges that gap for the LIVE dashboard only; it
 * does not replace the historical archive (items.jsonl / flash.jsonl), which
 * remain the source of truth for the archive, event study and search.
 *
 * What it does:
 *  - keeps an in-memory ring of recent live headlines (symbol, title, ts,
 *    source, category) that arrived since the last poll
 *  - the /api/news/flash endpoint (Server.js) can optionally merge this ring
 *    into its answer so the flash card shows wire stories alongside filings
 *  - it does NOT persist to flash.jsonl — that file is exchange filings only,
 *    which is intentional (archive = filings; live dashboard = filings + wire)
 *
 * Sources are Google News RSS scoped with when:1h (so recency is the ranking),
 * plus one fast ticker-style pulse source, all keyless. Duplicate suppression is
 * aggressive: same title head within the window is skipped, same id is skipped.
 */

const axios = require('axios');
const Parser = require('rss-parser');

const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36';

const SOURCES = [
  // Narrow Google News queries scoped to the last hour — recency is the ranking,
  // not relevance, which is the whole point of a pre-open wire.
  { id: 'gnews-nse',      label: 'Google News · NSE/BSE',  url: 'https://news.google.com/rss/search?q="NSE"+OR+"BSE"+when:1h&hl=en-IN&gl=IN&ceid=IN:en' },
  { id: 'gnews-results',  label: 'Google News · results',  url: 'https://news.google.com/rss/search?q=results+OR+profit+OR+order+when:1h&hl=en-IN&gl=IN&ceid=IN:en' },
  { id: 'gnews-corp',     label: 'Google News · corporate', url: 'https://news.google.com/rss/search?q=India+stock+OR+shares+when:1h&hl=en-IN&gl=IN&ceid=IN:en' },
  // One publisher feed that publishes on a clock.
  { id: 'pulse-zerodha',  label: 'Pulse by Zerodha',      url: 'https://pulse.zerodha.com/feed.php?n=50' },
];

const parser = new Parser({ timeout: 4000 });

const MAX_ITEMS = 120;          // in-memory ring size
const DEDUP_TITLE_SEC = 1200;   // same title head within this window is a dup
const POLL_MS = 20000;          // every 20s — fast enough for pre-open, not spammy

const ring = [];                 // newest first
const seenIds = new Set();
const titleKeys = new Map();    // key → first-seen ts
let timer = null;
let running = false;
let lastPollAt = null;
let lastOk = null;
let lastError = null;
let lastAdded = 0;
let totalAdded = 0;

function titleKeyOf(title) {
  return String(title || '').toLowerCase().replace(/[^a-z0-9]+/g, '').slice(0, 60);
}

function publishedMsOf(item) {
  const raw = item.pubDate || item.isoDate || item.published || item.updated || '';
  const p = Date.parse(raw);
  return Number.isFinite(p) ? p : null;
}

function cleanDesc(item) {
  const raw = item.contentSnippet || item.content || item.summary || item.description || '';
  return String(raw).replace(/<[^>]*>/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 400);
}

function isDuplicateTitle(title, nowMs) {
  const key = titleKeyOf(title);
  if (!key) return true;
  for (const [k, at] of titleKeys) if (nowMs - at > DEDUP_TITLE_SEC * 1000) titleKeys.delete(k);
  return titleKeys.has(key);
}

function rememberTitle(title, nowMs) {
  titleKeys.set(titleKeyOf(title), nowMs);
}

async function fetchSource(source) {
  const t0 = Date.now();
  const res = await axios.get(source.url, {
    timeout: 4000,
    responseType: 'text',
    transformResponse: [(d) => d],
    headers: {
      'User-Agent': UA,
      Accept: 'application/rss+xml, application/xml, text/xml, */*',
      'Accept-Language': 'en-IN,en;q=0.9',
      'Cache-Control': 'no-cache',
    },
  });
  const feed = await parser.parseString(res.data);
  return { items: feed.items || [], ms: Date.now() - t0 };
}

function normaliseRow(item, source, nowMs) {
  const ms = publishedMsOf(item);
  if (!ms || ms > nowMs + 5 * 60000) return null;     // broken future stamp → skip
  if (ms < nowMs - 36 * 3600000) return null;          // stale — not wire
  const title = String(item.title || '').replace(/\s+/g, ' ').trim();
  if (title.length < 12) return null;
  if (/\b(cricket|scorecard|ipl|t20|betting|lottery|casino|bollywood|horoscope)\b/i.test(title)) return null;
  return {
    id: 'WIRE:' + (item.guid || item.link || title).toString().slice(0, 80).replace(/\s/g, '_'),
    title,
    desc: cleanDesc(item),
    url: item.link || item.guid || '',
    source: source.label,
    publishedMs: ms,
    ts: ms,
    firstSeenAt: nowMs,
    wireSource: source.id,
    lane: 'wire',
  };
}

async function pollOnce() {
  const nowMs = Date.now();
  lastPollAt = new Date(nowMs).toISOString();
  let added = 0;
  let okCount = 0;
  const errors = [];
  const fresh = [];

  const results = await Promise.allSettled(SOURCES.map((s) => fetchSource(s)));
  const pending = new Set();
  results.forEach((r, i) => {
    const source = SOURCES[i];
    if (r.status === 'rejected') {
      const e = r.reason || {};
      errors.push(source.id + ': ' + String((e.response && e.response.status) || e.code || e.message || 'failed').slice(0, 80));
      return;
    }
    okCount += 1;
    const rows = (r.value.items || [])
      .map((it) => normaliseRow(it, source, nowMs))
      .filter(Boolean);
    for (const row of rows) {
      if (seenIds.has(row.id) || pending.has(row.id)) continue;
      if (isDuplicateTitle(row.title, nowMs)) continue;
      pending.add(row.id);
      fresh.push(row);
    }
  });

  if (fresh.length) {
    for (const row of fresh) {
      seenIds.add(row.id);
      rememberTitle(row.title, nowMs);
      ring.unshift(row);
      if (ring.length > MAX_ITEMS) ring.pop();
    }
    added = fresh.length;
    totalAdded += added;
  }

  lastAdded = added;
  lastOk = okCount ? new Date(nowMs).toISOString() : null;
  lastError = errors.length ? errors.join(' · ').slice(0, 400) : null;
  running = true;
  return { added, totalAdded, ok: okCount > 0 };
}

function start() {
  if (timer) return snapshot();
  const tick = async () => {
    try { await pollOnce(); } catch (e) { lastError = String(e.message || e).slice(0, 200); }
    finally { const t = setTimeout(tick, POLL_MS); if (t.unref) t.unref(); timer = t; }
  };
  tick();
  return snapshot();
}

function stop() {
  if (timer) { clearTimeout(timer); timer = null; }
  running = false;
}

// Snapshot of the live ring + metadata. Consumed by /api/news/flash when the
// dashboard asks for recent wire stories during the catalyst window.
function snapshot() {
  return {
    ok: true,
    running,
    lastPollAt,
    lastOk,
    lastError,
    lastAdded,
    totalAdded,
    since: Date.now() - 36 * 3600000,
    items: ring.slice(0, 40),     // newest 40 — enough for the top-5 + a few fallback
  };
}

// Public read-only accessor for the endpoint.
function recentItems(limit) {
  const n = Math.min(Math.max(Number(limit) || 40, 1), ring.length);
  return ring.slice(0, n);
}

module.exports = { SOURCES, start, stop, snapshot, recentItems, pollOnce };
