'use strict';

/**
 * THE KEY IDEA'S OUTPUT SURFACE — pinned.
 *
 * PLAN OF RECORD: docs/NEWS-KEY-IDEA-AUDIT-2026-10-24.md
 *
 * What has to hold, or the call book misleads:
 *
 *   1. A row exists only for a name that filed after 15:30 on the PREVIOUS
 *      trading session — the same session matching the rule itself uses.
 *   2. AVOID means the exclusion fired, and it carries the measurement.
 *   3. CLEAR is never dressed up as a signal. The audit found no news entry edge,
 *      so a CLEAR row says "no exclusion applies", not "buy".
 *   4. A missing quote is NO_QUOTE, never silently dropped — an absent quote is a
 *      fact about the feed, and dropping it would look like a clean bill.
 */

const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('fs');
const os = require('os');
const path = require('path');

const keyIdeaCalls = require('../common/news/keyIdeaCalls');

const days = (map) => new Map(Object.entries(map).map(([k, v]) => [k, new Set(v)]));

// Friday 2026-03-06 files; Monday 2026-03-09 is the session that answers for it.
const FILED = days({
  AAA: ['2026-03-06'],
  BBB: ['2026-03-06'],
  CCC: ['2026-03-06'],
  DDD: ['2026-03-06'],
  EEE: ['2026-03-02'],   // an older filing must not reach 2026-03-09
});

test('filedBefore: only the immediately preceding trading session counts', () => {
  const found = keyIdeaCalls.filedBefore('2026-03-09', FILED).map((f) => f.symbol);
  assert.deepEqual(found, ['AAA', 'BBB', 'CCC', 'DDD']);
  assert.ok(!found.includes('EEE'), 'a filing from a week earlier must not appear');
});

test('buildCalls: a deep gap-down on a filing name is AVOID, with its basis', () => {
  const calls = keyIdeaCalls.buildCalls({
    day: '2026-03-09', days: FILED,
    quotes: { AAA: { open: 96, close: 100, ltp: 95.2 }, BBB: {}, CCC: {}, DDD: {} },
  });
  const a = calls.find((c) => c.symbol === 'AAA');
  assert.equal(a.kind, 'AVOID');
  assert.equal(a.code, 'NEWS_GAPDOWN_DEEP');
  assert.equal(a.gapPct, -4);
  assert.match(a.basis, /t=-7\.6/);
  assert.equal(a.reactionPct, -0.833, 'open -> last traded, descriptive only');
});

test('buildCalls: the moderate band is AVOID by default and CLEAR under strict:false', () => {
  const quotes = { BBB: { open: 98.5, close: 100, ltp: 99 }, AAA: {}, CCC: {}, DDD: {} };
  const strict = keyIdeaCalls.buildCalls({ day: '2026-03-09', days: FILED, quotes });
  assert.equal(strict.find((c) => c.symbol === 'BBB').kind, 'AVOID');
  assert.equal(strict.find((c) => c.symbol === 'BBB').code, 'NEWS_GAPDOWN_MODERATE');

  const loose = keyIdeaCalls.buildCalls({ day: '2026-03-09', days: FILED, quotes, strict: false });
  assert.equal(loose.find((c) => c.symbol === 'BBB').kind, 'CLEAR');
});

test('buildCalls: CLEAR says it is not a signal, in the row itself', () => {
  const calls = keyIdeaCalls.buildCalls({
    day: '2026-03-09', days: FILED,
    quotes: { CCC: { open: 99.6, close: 100, ltp: 100.4 }, AAA: {}, BBB: {}, DDD: {} },
  });
  const c = calls.find((x) => x.symbol === 'CCC');
  assert.equal(c.kind, 'CLEAR');
  assert.equal(c.code, null);
  assert.match(c.basis, /not a buy signal/);
});

test('buildCalls: a missing quote is NO_QUOTE, not a dropped row', () => {
  const calls = keyIdeaCalls.buildCalls({
    day: '2026-03-09', days: FILED,
    quotes: { AAA: { open: 96, close: 100 }, BBB: {}, CCC: {}, DDD: {} },
  });
  const d = calls.find((x) => x.symbol === 'DDD');
  assert.ok(d, 'the row must exist');
  assert.equal(d.kind, 'NO_QUOTE');
  assert.equal(d.gapPct, null);
});

test('buildCalls: every filed symbol gets exactly one row', () => {
  const calls = keyIdeaCalls.buildCalls({ day: '2026-03-09', days: FILED, quotes: {} });
  assert.equal(calls.length, 4);
  assert.equal(new Set(calls.map((c) => c.symbol)).size, 4);
});

test('record/read: the book round-trips with its counts', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'keyidea-'));
  const file = path.join(dir, 'calls.json');
  keyIdeaCalls.setOutputFile(file);
  try {
    const calls = [
      { symbol: 'AAA', kind: 'AVOID', gapPct: -4 },
      { symbol: 'CCC', kind: 'CLEAR', gapPct: -0.4 },
      { symbol: 'DDD', kind: 'NO_QUOTE', gapPct: null },
    ];
    const written = keyIdeaCalls.record('2026-03-09', calls, { filedCount: 3 });
    assert.equal(written.avoids, 1);
    assert.equal(written.clears, 1);
    assert.equal(written.noQuote, 1);
    assert.match(written.note, /CLEAR is not a signal/);

    const back = keyIdeaCalls.read();
    assert.equal(back.day, '2026-03-09');
    assert.equal(back.count, 3);
    assert.equal(back.filedCount, 3);
    assert.equal(back.calls.length, 3);
  } finally {
    keyIdeaCalls.setOutputFile(null);
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('collectLive: batches the quote calls and records the book', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'keyidea-live-'));
  keyIdeaCalls.setOutputFile(path.join(dir, 'calls.json'));
  try {
    // 100 filed names -> 45 + 45 + 10, so three batches for BATCH=45
    const many = {};
    for (let i = 0; i < 100; i++) many['S' + String(i).padStart(3, '0')] = ['2026-03-06'];
    const calls = [];
    const pauses = [];
    const payload = await keyIdeaCalls.collectLive({
      day: '2026-03-09',
      days: days(many),
      all: true,
      fetchQuotes: async (chunk) => {
        calls.push(chunk.length);
        const out = {};
        for (const s of chunk) out[s] = { open: 96, close: 100, ltp: 95 };   // -4% each
        return out;
      },
      sleep: async (ms) => { pauses.push(ms); },
    });
    assert.deepEqual(calls, [45, 45, 10], '45 per batch, per the documented 50-token limit');
    assert.equal(pauses.length, 2, 'a pause only between batches, not after the last');
    assert.equal(payload.filedCount, 100);
    assert.equal(payload.quotedCount, 100);
    assert.equal(payload.avoids, 100);
    assert.equal(payload.truncated, false);
  } finally {
    keyIdeaCalls.setOutputFile(null);
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('collectLive: a failed batch becomes NO_QUOTE and is reported, not swallowed', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'keyidea-fail-'));
  keyIdeaCalls.setOutputFile(path.join(dir, 'calls.json'));
  try {
    const payload = await keyIdeaCalls.collectLive({
      day: '2026-03-09',
      days: FILED,
      fetchQuotes: async () => { throw new Error('broker 503'); },
      sleep: async () => {},
    });
    assert.equal(payload.noQuote, 4);
    assert.equal(payload.quotedCount, 0);
    assert.equal(payload.quoteErrors.length, 1);
    assert.match(payload.quoteErrors[0], /broker 503/);
  } finally {
    keyIdeaCalls.setOutputFile(null);
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('collectLive: respect the limit and report truncation', async () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'keyidea-cap-'));
  keyIdeaCalls.setOutputFile(path.join(dir, 'calls.json'));
  try {
    let asked = 0;
    const payload = await keyIdeaCalls.collectLive({
      day: '2026-03-09',
      days: FILED,
      limit: 2,
      fetchQuotes: async (chunk) => { asked += chunk.length; return {}; },
      sleep: async () => {},
    });
    assert.equal(asked, 2);
    assert.equal(payload.filedCount, 4);
    assert.equal(payload.truncated, true);
  } finally {
    keyIdeaCalls.setOutputFile(null);
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

test('read: an absent book says so instead of throwing', () => {
  keyIdeaCalls.setOutputFile(path.join(os.tmpdir(), 'definitely-not-a-keyidea-book-' + Date.now() + '.json'));
  try {
    const r = keyIdeaCalls.read();
    assert.equal(r.available, false);
  } finally {
    keyIdeaCalls.setOutputFile(null);
  }
});
