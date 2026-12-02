#!/usr/bin/env node
/**
 * scripts/flashHarvest.js — THE FLASH LANE'S BACKFILL.
 *
 * WHY A BACKFILL AT ALL. The live lane (common/news/flashNews.js) answers "what
 * just happened", which is one row at a time and unmeasurable until you have
 * weeks of it. The same NSE endpoint takes `from_date`/`to_date` and returns a
 * WHOLE MONTH in one request — measured 2026-10-21: 12,702 rows for Jan 2026,
 * 17,127 for Sep 2026, 2,259 distinct tickers — with the exchange's own
 * `an_dt` stamp to the second. That is enough history to ask the only question
 * that matters before writing a rule on top: when a filing lands, what does the
 * stock actually do next?
 *
 *   node scripts/flashHarvest.js --from=2025-06 --to=2026-10
 *   node scripts/flashHarvest.js --from=2026-10 --force     re-fetch a month
 *   node scripts/flashHarvest.js --dry                     list months, fetch nothing
 *
 * WRITES data/news/flash_history.jsonl — a SEPARATE file from the live lane's
 * flash.jsonl, on purpose. A historical row has no honest `firstSeenAt` (we were
 * not watching when it was filed), so it must never enter the live lane's
 * latency statistics, which claim to measure our own dispatch lag. Here each row
 * is marked `historical: true` and carries `lagMs: null`, so the two lanes can be
 * pooled for a study and never confused for one another.
 *
 * Resumable: data/news/flash_state.json records finished months. Re-running only
 * asks for the months that are missing.
 */

'use strict';

const fs = require('fs');
const path = require('path');
const axios = require('axios');
const flash = require('../common/news/flashNews');

const DIR = path.join(__dirname, '..', 'data', 'news');
const FILE = path.join(DIR, 'flash_history.jsonl');
const STATE = path.join(DIR, 'flash_state.json');

const UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36';

function args() {
  const a = { from: '2025-06', to: new Date().toISOString().slice(0, 7), force: false, dry: false, delay: 1200 };
  for (const raw of process.argv.slice(2)) {
    const m = raw.match(/^--([a-z]+)(?:=(.*))?$/i);
    if (!m) continue;
    const [, k, v] = m;
    if (k === 'force') a.force = true;
    else if (k === 'dry') a.dry = true;
    else if (k === 'from') a.from = v;
    else if (k === 'to') a.to = v;
    else if (k === 'delay') a.delay = Number(v) || 1200;
  }
  return a;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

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

// NSE wants DD-MM-YYYY and treats both ends inclusively. Month end is computed,
// not assumed 30, or February silently loses three sessions.
function monthRange(ym) {
  const [y, m] = ym.split('-').map(Number);
  const last = new Date(Date.UTC(y, m, 0)).getUTCDate();
  const pad = (n) => String(n).padStart(2, '0');
  return { from: `01-${pad(m)}-${y}`, to: `${pad(last)}-${pad(m)}-${y}`, last };
}

function readState() {
  try { return JSON.parse(fs.readFileSync(STATE, 'utf8')); } catch (e) { return { done: {}, runs: 0 }; }
}
function writeState(s) {
  fs.mkdirSync(DIR, { recursive: true });
  fs.writeFileSync(STATE, JSON.stringify(s, null, 2), 'utf8');
}

// The archive is append-only and deduped on the exchange's own seq_id, so a
// re-fetched month cannot double every row in the study.
function existingIds() {
  const ids = new Set();
  let raw = '';
  try { raw = fs.readFileSync(FILE, 'utf8'); } catch (e) { return ids; }
  for (const line of raw.split('\n')) {
    if (!line.trim()) continue;
    try { ids.add(JSON.parse(line).id); } catch (e) { /* skip torn line */ }
  }
  return ids;
}

async function fetchMonth(from, to, attempt) {
  const url = 'https://www.nseindia.com/api/corporate-announcements?index=equities'
    + `&from_date=${from}&to_date=${to}`;
  try {
    const res = await axios.get(url, {
      headers: { 'User-Agent': UA, Accept: 'application/json, text/plain, */*', 'Accept-Language': 'en-IN,en;q=0.9' },
      timeout: 45000,
      validateStatus: () => true,
    });
    if (res.status !== 200) throw new Error('NSE answered ' + res.status);
    if (!Array.isArray(res.data)) throw new Error('NSE answered a non-array (block page?)');
    return { rows: res.data };
  } catch (e) {
    const a = attempt || 0;
    if (a < 3) {
      const back = 4000 * Math.pow(2, a);
      console.log(`    retry ${a + 1}/3 in ${back}ms — ${e.message}`);
      await sleep(back);
      return fetchMonth(from, to, a + 1);
    }
    return { rows: [], error: e.message };
  }
}

async function main() {
  const a = args();
  const months = monthsBetween(a.from, a.to);
  const state = readState();
  state.done = state.done || {};
  state.runs = (state.runs || 0) + 1;

  console.log(`[flash] HISTORICAL ${a.from}..${a.to} — ${months.length} monthly requests`);
  if (a.dry) {
    for (const m of months) {
      const r = monthRange(m);
      console.log('  would ask:', r.from, '->', r.to, state.done[m] ? `(done: ${state.done[m].rows})` : '');
    }
    return;
  }

  const seen = existingIds();
  let totalAdded = 0;
  let totalRows = 0;
  const t0 = Date.now();

  for (let i = 0; i < months.length; i++) {
    const m = months[i];
    const { from, to } = monthRange(m);
    if (!a.force && state.done[m] && state.done[m].rows > 0) {
      console.log(`[${i + 1}/${months.length}] ${m} — already done (${state.done[m].rows} rows), skipping`);
      continue;
    }
    const { rows, error } = await fetchMonth(from, to);
    totalRows += rows.length;

    const batch = [];
    for (const row of rows) {
      const it = flash.normalise(row, null);
      if (!it) continue;
      // A backfilled row has no honest first-seen time. Say so explicitly rather
      // than pretending the lag was zero.
      it.firstSeenAt = null;
      it.lagMs = null;
      it.historical = true;
      if (seen.has(it.id)) continue;
      seen.add(it.id);
      batch.push(it);
    }
    if (batch.length) {
      fs.mkdirSync(DIR, { recursive: true });
      fs.appendFileSync(FILE, batch.map((x) => JSON.stringify(x)).join('\n') + '\n', 'utf8');
    }
    totalAdded += batch.length;
    state.done[m] = { at: new Date().toISOString(), rows: rows.length, added: batch.length };
    if (error) state.done[m].error = String(error).slice(0, 200);
    writeState(state);
    console.log(`[${i + 1}/${months.length}] ${m}: ${rows.length} rows, +${batch.length} new`
      + (error ? ' ERROR ' + error : '')
      + ` [${((Date.now() - t0) / 1000).toFixed(1)}s]`);
    if (i < months.length - 1) await sleep(a.delay);
  }

  writeState(state);
  console.log(`\n[flash] done. rowsSeen=${totalRows} added=${totalAdded} totalOnDisk=${seen.size} elapsed=${((Date.now() - t0) / 1000).toFixed(0)}s`);
  console.log(`[flash] archive: ${FILE}`);
}

main().catch((e) => { console.error('[flash] FATAL', e.stack || e.message); process.exit(1); });
