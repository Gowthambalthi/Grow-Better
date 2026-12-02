'use strict';

/**
 * THE FAST WIRE'S RULES, TESTED WITHOUT THE NETWORK.
 *
 * The lane exists because the news tab was 13 minutes behind on its newest item and 2.5 hours
 * behind at the median (measured 2026-10-29 at 16:35 IST) — the archive pull asks an engine that
 * ranks by RELEVANCE once every 30 minutes, and no cadence fixes a ranking. What has to be true for
 * the replacement to be trustworthy is all in the pure functions below: which rows count as a
 * wire, which are backlog, and how "how fast is it" is computed. Those are tested here with
 * fixtures; the fetching itself is measured by the endpoint (/api/news/wire/status), not asserted.
 */

const test = require('node:test');
const assert = require('node:assert');
const path = require('path');

const wire = require('../common/news/fastWire');

const NOW = Date.parse('2026-10-29T11:30:00Z');
const minsAgo = (m) => new Date(NOW - m * 60000).toUTCString();

const SRC = { id: 'fixture', label: 'Fixture Wire', kind: 'feed' };
const feedItem = (over) => Object.assign({
  title: 'Reliance Industries reports Q2 profit above estimates',
  link: 'https://example.test/a',
  pubDate: minsAgo(2),
  contentSnippet: 'Reliance beat street estimates on strong retail margins.',
}, over || {});

test('a wire row keeps the publisher stamp and measures its own lag', () => {
  const rows = wire.normalizeFeedItems([feedItem()], { source: SRC, nowMs: NOW, maxAgeMin: 180, isKnown: () => false });
  assert.equal(rows.length, 1);
  const r = rows[0];
  assert.equal(r.lane, 'wire', 'the lane must be stamped so latency() can select it');
  assert.equal(r.wireSource, 'fixture');
  assert.equal(r.ts, Date.parse(minsAgo(2)), 'the row keeps the PUBLISHER time, not the fetch time');
  assert.equal(r.lagSec, 120, 'lag is publisher stamp → first seen, in seconds');
  assert.equal(r.firstSeenAt, NOW);
});

test('stale and future-stamped rows are not wire rows', () => {
  const stale = wire.normalizeFeedItems([feedItem({ pubDate: minsAgo(400) })], { source: SRC, nowMs: NOW, maxAgeMin: 180, isKnown: () => false });
  assert.equal(stale.length, 0, 'a 400-minute-old story is history, not a flash');

  const ahead = wire.normalizeFeedItems([feedItem({ title: 'Some company seals a large order today', pubDate: new Date(NOW + 3600000).toUTCString() })], { source: SRC, nowMs: NOW, maxAgeMin: 180, isKnown: () => false });
  assert.equal(ahead.length, 0, 'a clock an hour in the future is a broken stamp, not a scoop');
});

test('an unreadable stamp or a stub title is refused rather than ingested as now', () => {
  const noDate = wire.normalizeFeedItems([feedItem({ pubDate: '', isoDate: '' })], { source: SRC, nowMs: NOW, maxAgeMin: 180, isKnown: () => false });
  assert.equal(noDate.length, 0, 'a row with no readable publication time cannot claim to be live');

  const stub = wire.normalizeFeedItems([feedItem({ title: 'Q2' })], { source: SRC, nowMs: NOW, maxAgeMin: 180, isKnown: () => false });
  assert.equal(stub.length, 0, 'a two-character headline is a feed defect, not news');
});

test('a story already in the store is not appended twice', () => {
  const first = wire.normalizeFeedItems([feedItem()], { source: SRC, nowMs: NOW, maxAgeMin: 180, isKnown: () => false });
  const known = new Set(first.map((r) => r.id));
  const second = wire.normalizeFeedItems([feedItem({ pubDate: minsAgo(1), link: 'https://example.test/mirror' })], {
    source: { id: 'mirror', label: 'Mirror', kind: 'feed' }, nowMs: NOW, maxAgeMin: 180, isKnown: (id) => known.has(id),
  });
  assert.equal(second.length, 0, 'the same (date, title) from a second publisher is the same story');
});

test('latency excludes backlog and never averages it in', () => {
  const rows = [
    { lane: 'wire', ts: NOW - 60000, lagSec: 12, firstSeenAt: NOW - 60000, backlog: false },
    { lane: 'wire', ts: NOW - 120000, lagSec: 18, firstSeenAt: NOW - 120000, backlog: false },
    { lane: 'wire', ts: NOW - 7200000, lagSec: 7000, firstSeenAt: NOW, backlog: true },
    { lane: 'flash', ts: NOW - 60000, lagSec: 1 },
  ];
  const l = wire.latency(rows, 720, NOW);
  assert.equal(l.n, 2, 'only non-backlog wire rows are wire speed');
  assert.equal(l.backlogN, 1, 'and the backlog is reported, not silently dropped');
  assert.equal(l.medianSec, 15);
  assert.equal(l.maxSec, 18, 'a 7000-second backlog row must not become the max');
});

test('the fast tier polls only its own sources — and never blocks the slow tier', async () => {
  // THE STRIP ON THE BOARD PROMISES SECONDS. That promise is two independent clocks, and the bug
  // this guards is a single shared `running` flag: a slow cycle in flight used to swallow the next
  // fast tick (one poll in ten silently skipped), which is precisely the failure a reader would
  // perceive as "the news is late again" while every chart said it was fine.
  const axios = require('axios');
  const store = require('../common/news/newsStore');
  const origGet = axios.get;
  const origAppend = store.appendItems;
  const hits = [];
  const rssFor = (url) => '<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>' +
    '<item><title>' + (url.includes('fast') ? 'Fast tier story about a large order win' : 'Slow tier story about a board meeting') + '</title>' +
    '<link>' + url + '/a</link><pubDate>' + new Date().toUTCString() + '</pubDate>' +
    '<description>Body text long enough to classify.</description></item></channel></rss>';
  axios.get = async (url) => {
    hits.push(String(url));
    // A REAL DELAY: both polls must overlap for the guard to be the thing under test.
    await new Promise((r) => setTimeout(r, 40));
    return { status: 200, data: rssFor(String(url)) };
  };
  store.appendItems = (items, known) => {
    if (known instanceof Set) for (const it of items) known.add(it.id);
    return { added: items.length, skipped: 0 };
  };
  const savedSources = wire.SOURCES.splice(0, wire.SOURCES.length,
    { id: 'fastsrc', label: 'Fast Feed', kind: 'feed', tier: 'fast', url: 'https://example.test/fast' },
    { id: 'slowsrc', label: 'Slow Feed', kind: 'feed', url: 'https://example.test/slow' });
  try {
    const [fast, slow] = await Promise.all([
      wire.pollOnce(Date.now(), { tier: 'fast' }),
      wire.pollOnce(Date.now(), { tier: 'slow' }),
    ]);
    assert.deepEqual(hits.sort(), ['https://example.test/fast', 'https://example.test/slow'],
      'each tier fetched exactly its own source — neither swallowed the other');
    assert.ok(fast.sources.fastsrc && fast.sources.fastsrc.lastOk, 'the fast tier answered');
    assert.ok(slow.sources.slowsrc && slow.sources.slowsrc.lastOk, 'the slow tier answered in the same window');
  } finally {
    axios.get = origGet;
    store.appendItems = origAppend;
    wire.SOURCES.splice(0, wire.SOURCES.length, ...savedSources);
  }
});

test('the stream cursor returns arrivals NEWER than the mark, newest last', () => {
  // What /api/news/stream answers, and the only thing the strip relies on: a row is delivered on
  // ARRIVAL time, so a story published an hour ago but found now still appears once. Reading the
  // ring by publication time instead would drop exactly those rows.
  const ring = wire._recent;
  const saved = ring.splice(0, ring.length);
  try {
    ring.push(
      { id: 'a', firstSeenAt: 1000, ts: 500, lane: 'wire' },
      { id: 'b', firstSeenAt: 2000, ts: 2000, lane: 'wire' },
      { id: 'c', firstSeenAt: 3000, ts: 1, lane: 'wire' },   // published long before it was found
      { id: 'd', firstSeenAt: 4000, ts: 4000, lane: 'flash' },
    );
    assert.deepEqual(wire.recentSince(2000, 10).map((r) => r.id), ['c', 'd'], 'strictly newer than the cursor');
    assert.deepEqual(wire.recentSince(0, 2).map((r) => r.id), ['c', 'd'], 'a cap keeps the NEWEST rows, not the oldest');
    assert.deepEqual(wire.recentSince(4000, 10).map((r) => r.id), [], 'a cursor at the high-water mark delivers nothing');
  } finally {
    ring.splice(0, ring.length, ...saved);
  }
});

test('a failed source does not stop the others, and the failure is named', async () => {
  // An unreachable host and a real RSS body: the poll must survive the first and ingest the second.
  const rss = '<?xml version="1.0"?><rss version="2.0"><channel><title>T</title>' +
    '<item><title>Infosys raises FY27 revenue guidance after strong deal wins</title>' +
    '<link>https://example.test/i</link><pubDate>' + new Date().toUTCString() + '</pubDate>' +
    '<description>Deal wins beat expectations.</description></item></channel></rss>';
  const axios = require('axios');
  const store = require('../common/news/newsStore');
  const origGet = axios.get;
  const origAppend = store.appendItems;
  axios.get = async (url) => {
    if (String(url).includes('unreachable')) { const e = new Error('getaddrinfo ENOTFOUND'); e.code = 'ENOTFOUND'; throw e; }
    return { status: 200, data: rss };
  };
  // THE STORE IS THE REAL DATA DIRECTORY, SO THIS TEST MUST NOT WRITE TO IT. A first version of
  // this case appended a fabricated "Infosys raises FY27 guidance" headline straight into
  // data/news/items.jsonl — a test that pollutes the product's own news history is worse than no
  // test. The write is captured here instead, which also lets the assertion check WHAT was written.
  let written = null;
  store.appendItems = (items, known) => {
    written = items;
    if (known instanceof Set) for (const it of items) known.add(it.id);
    return { added: items.length, skipped: 0 };
  };
  const savedSources = wire.SOURCES.splice(0, wire.SOURCES.length,
    { id: 'dead', label: 'Dead Feed', kind: 'feed', url: 'https://unreachable.invalid/rss' },
    { id: 'alive', label: 'Alive Feed', kind: 'feed', url: 'https://example.test/rss' });
  try {
    const st = await wire.pollOnce();
    assert.equal(st.sources.dead.lastError, 'ENOTFOUND', 'the dead source is named, not swallowed');
    assert.ok(st.sources.alive.lastOk, 'the live source still answered');
    assert.ok(written && written.length === 1, 'the live feed\'s story was handed to the store');
    assert.equal(written[0].wireSource, 'alive');
  } finally {
    axios.get = origGet;
    store.appendItems = origAppend;
    wire.SOURCES.splice(0, wire.SOURCES.length, ...savedSources);
  }
});
