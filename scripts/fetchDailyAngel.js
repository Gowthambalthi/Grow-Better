/**
 * scripts/fetchDailyAngel.js — keep a DAILY corpus current from Angel One.
 *
 * WHY. Every backtest in this repo reads a frozen file from disk, so the newest
 * number it can ever produce is the day the corpus was last written
 * (data/ohlcv_3y stops at 2026-09-15). Live call generation needs today's bar.
 * This fetches ONE_DAY candles through Angel's getCandleData endpoint into a
 * SEPARATE directory so the shipped corpus the docs quote is never rewritten.
 *
 * Merges are additive and de-duplicated by trading date, so:
 *   - running it daily just appends today's bar,
 *   - an interrupted run is resumed by re-running it,
 *   - --force=1 rewrites a symbol from scratch.
 *
 * RATE LIMITS. Angel answers a concurrent burst with HTTP 403 "Access denied
 * because of exceeding access rate". Measured here: 8 workers lost 108 of 120
 * symbols to it, while the same requests sequentially all succeeded. So the
 * defaults are deliberately low and every throttled request is retried with
 * exponential backoff.
 *
 *   node scripts/fetchDailyAngel.js
 *   node scripts/fetchDailyAngel.js --from=2026-09-16 --limit=200
 *   node scripts/fetchDailyAngel.js --force=1 --workers=4
 */

'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const { getCandleData } = require('../angelone/historical');

const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };

const TODAY = new Date().toISOString().slice(0, 10);
const FROM = String(arg('from', TODAY)).trim();
const TO = String(arg('to', TODAY)).trim();
const SRC = path.resolve(ROOT, arg('src', path.join('data', 'ohlcv_3y')));
const OUT = path.resolve(ROOT, arg('out', path.join('data', 'ohlcv_angel')));
const LIMIT = Number(arg('limit', 0)) || 0;
const WORKERS = Math.max(1, Math.min(8, Number(arg('workers', 3)) || 3));
const GAP = Number(arg('gap', 400)) || 400;
const RETRIES = Number(arg('retries', 5));
const FORCE = String(arg('force', '')) === '1';

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const dayOf = (ts) => String(ts).slice(0, 10);

/** One historical request, retried while Angel answers with a throttle rather than a result. */
async function fetchWithRetry(args) {
  let last = null;
  for (let attempt = 0; attempt <= RETRIES; attempt++) {
    try {
      return await getCandleData(args);
    } catch (e) {
      last = e;
      const status = e && e.response ? e.response.status : 0;
      const body = e && e.response ? JSON.stringify(e.response.data || '') : String(e && e.message);
      const throttled = status === 403 || status === 429 || /AB1012|access rate|too fast|accessing api/i.test(body);
      if (!throttled || attempt === RETRIES) break;
      await sleep(700 * Math.pow(2, attempt));
    }
  }
  throw last;
}

/** Merge fresh bars into one symbol's file, one bar per trading date. Returns bars added. */
function mergeSymbol(symbol, token, fresh, outDir) {
  const file = path.join(outDir, symbol + '.json');
  let j = null;
  if (!FORCE) {
    try { j = JSON.parse(fs.readFileSync(file, 'utf8')); } catch (_) { j = null; }
  }
  if (!j) {
    // Seed from the shipped corpus so the series is continuous, not just today's bar.
    try { j = JSON.parse(fs.readFileSync(path.join(SRC, symbol + '.json'), 'utf8')); } catch (_) { j = { symbol, token, candles: [] }; }
  }
  const have = new Set((j.candles || []).map((c) => dayOf(c[0])));
  let added = 0;
  for (const c of fresh) {
    const d = dayOf(c[0]);
    if (!d || have.has(d)) continue;
    const o = +c[1], h = +c[2], l = +c[3], cl = +c[4], v = +c[5];
    if (![o, h, l, cl].every((x) => isFinite(x) && x > 0)) continue;
    have.add(d);
    j.candles.push([d, o, h, l, cl, isFinite(v) ? v : 0]);
    added += 1;
  }
  if (!added) return 0;
  j.symbol = symbol;
  j.token = token;
  j.interval = 'ONE_DAY';
  j.candles.sort((a, b) => String(a[0]).localeCompare(String(b[0])));
  j.from = j.candles[0][0];
  j.to = j.candles[j.candles.length - 1][0];
  j.sessions = j.candles.length;
  j.bars = j.candles.length;
  fs.writeFileSync(file, JSON.stringify(j));
  return added;
}

async function main() {
  fs.mkdirSync(OUT, { recursive: true });
  const files = fs.readdirSync(SRC).filter((f) => f.endsWith('.json')).sort();
  const list = LIMIT ? files.slice(0, LIMIT) : files;

  console.log('');
  console.log('=== ANGEL ONE DAILY FETCH · ' + FROM + ' .. ' + TO + ' ===');
  console.log('token map : ' + path.relative(ROOT, SRC) + ' (' + files.length + ' symbols)');
  console.log('output    : ' + path.relative(ROOT, OUT));
  console.log('workers   : ' + WORKERS + ' · gap ' + GAP + 'ms · retries ' + RETRIES + (FORCE ? ' · FORCE' : ''));
  console.log('');

  let ok = 0, empty = 0, failed = 0, added = 0, done = 0;
  const failedNames = [];
  const t0 = Date.now();
  let cursor = 0;

  const progress = () => {
    if (done % 50 && done !== list.length) return;
    const perMin = done / Math.max(1e-9, (Date.now() - t0) / 60000);
    const eta = Math.max(0, Math.round((list.length - done) / Math.max(1, perMin)));
    console.log('[' + done + '/' + list.length + '] ok=' + ok + ' empty=' + empty + ' failed=' + failed +
      ' bars=' + added.toLocaleString() + '  ' + Math.round(perMin) + '/min · ETA ' + eta + ' min');
  };

  const handle = async (f) => {
    const symbol = f.replace('.json', '');
    let token = null;
    try { token = JSON.parse(fs.readFileSync(path.join(SRC, f), 'utf8')).token; } catch (_) { token = null; }
    if (!token) { failed += 1; if (failedNames.length < 12) failedNames.push(symbol + '(no token)'); return; }
    try {
      const fresh = await fetchWithRetry({
        symboltoken: String(token),
        fromdate: FROM + ' 09:15',
        todate: TO + ' 15:30',
        interval: 'ONE_DAY',
        exchange: 'NSE',
      });
      if (!fresh || !fresh.length) { empty += 1; return; }
      const n = mergeSymbol(symbol, token, fresh, OUT);
      if (n) { ok += 1; added += n; } else { empty += 1; }
    } catch (e) {
      failed += 1;
      if (failedNames.length < 12) failedNames.push(symbol + '(' + String(e.message).slice(0, 44) + ')');
    }
  };

  const worker = async () => {
    while (cursor < list.length) {
      const f = list[cursor];
      cursor += 1;
      await handle(f);
      done += 1;
      progress();
      await sleep(GAP);
    }
  };
  await Promise.all(Array.from({ length: Math.min(WORKERS, list.length) }, () => worker()));

  console.log('');
  console.log('symbols updated     : ' + ok);
  console.log('bars added          : ' + added);
  console.log('no new data         : ' + empty);
  console.log('failed              : ' + failed + (failedNames.length ? '  ' + failedNames.join(', ') : ''));
  console.log('elapsed             : ' + Math.round((Date.now() - t0) / 1000) + 's');
  console.log('');
}

if (require.main === module) main().catch((e) => { console.error(e); process.exit(1); });

module.exports = { mergeSymbol, fetchWithRetry };
