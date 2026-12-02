/**
 * scripts/fetchWindowOhlcv.js — fetch a DATE WINDOW of 1m candles for the whole
 * universe into a fresh corpus directory.
 *
 * WHY THIS EXISTS. scripts/fetchSessionOhlcv.js appends one session to
 * data/ohlcv_1m, whose symbol list is that directory itself — 20 symbols. A
 * windowed backtest on recent sessions (backtest/runAll.js --from/--to) needs
 * the whole universe, and the shipped corpora stop at 2026-10-06. This is the
 * same fetch, minus the hardwired destination:
 *
 *   - the symbol/token list comes from --src (default data/ohlcv_1m_full, 1031 files)
 *   - candles are written to --out (default data/ohlcv_1m_recent), ADDITIVELY
 *     (existing candles are never rewritten; new ones are de-duplicated)
 *   - one historical request per symbol covers the whole [from .. to] range
 *
 * The destination is a SEPARATE directory on purpose: the shipped corpora are
 * the artifacts the docs quote, and this script must never touch them.
 *
 *   node scripts/fetchWindowOhlcv.js --from=2026-10-20 --to=2026-10-28 \
 *         [--out=data/ohlcv_1m_recent] [--src=data/ohlcv_1m_full] [--limit=N] [--gap=350]
 */
'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const { getCandleData } = require('../angelone/historical');
const { normalizeTs } = require('./fetchSessionOhlcv');

const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };

const FROM = String(arg('from', '')).trim();
const TO = String(arg('to', '')).trim();
const SRC = path.resolve(ROOT, arg('src', path.join('data', 'ohlcv_1m_full')));
const OUT = path.resolve(ROOT, arg('out', path.join('data', 'ohlcv_1m_recent')));
const LIMIT = Number(arg('limit', 0)) || 0;
const GAP = Number(arg('gap', 350)) || 350;
// Angel's historical endpoint answers one symbol in ~5s, so a sequential pass over
// 1,031 symbols is a ~100-minute fetch. Workers share the queue; 6 keeps the request
// rate near 1.5/s, far below the API's throttle, and cuts it to ~15 minutes.
const WORKERS = Math.max(1, Math.min(16, Number(arg('workers', 6)) || 6));

if (!FROM || !TO) {
  console.error('usage: node scripts/fetchWindowOhlcv.js --from=YYYY-MM-DD --to=YYYY-MM-DD [--limit=N]');
  process.exit(2);
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/** Merge fetched candles into one symbol's file in OUT, de-duplicated by timestamp. */
function mergeSymbol(symbol, token, fresh) {
  const file = path.join(OUT, symbol + '.json');
  let j = null;
  try { j = JSON.parse(fs.readFileSync(file, 'utf8')); } catch (_) { j = null; }
  if (!j) j = { symbol, token, interval: 'ONE_MINUTE', sessions: 0, bars: 0, candles: [] };
  const have = new Set((j.candles || []).map((c) => normalizeTs(c[0])));
  let added = 0;
  for (const c of fresh) {
    const ts = normalizeTs(c[0]);
    if (have.has(ts)) continue;
    have.add(ts);
    j.candles.push([ts, c[1], c[2], c[3], c[4], c[5]]);
    added += 1;
  }
  if (!added) return 0;
  j.candles.sort((a, b) => String(a[0]).localeCompare(String(b[0])));
  j.from = j.candles[0][0];
  j.to = j.candles[j.candles.length - 1][0];
  j.sessions = new Set(j.candles.map((c) => String(c[0]).slice(0, 10))).size;
  j.bars = j.candles.length;
  fs.writeFileSync(file, JSON.stringify(j));
  return added;
}

async function main() {
  fs.mkdirSync(OUT, { recursive: true });
  const files = fs.readdirSync(SRC).filter((f) => f.endsWith('.json')).sort();
  let list = files;
  if (LIMIT) list = list.slice(0, LIMIT);
  console.log('');
  console.log('=== FETCH WINDOW OHLCV · ' + FROM + ' .. ' + TO + ' ===');
  console.log('src     : ' + path.relative(ROOT, SRC) + ' (' + files.length + ' symbols)');
  console.log('out     : ' + path.relative(ROOT, OUT));
  console.log('workers : ' + WORKERS + '  gap ' + GAP + 'ms each');

  let ok = 0, empty = 0, failed = 0, added = 0, done = 0;
  const failedNames = [];
  const t0 = Date.now();
  const progress = () => {
    done = ok + empty + failed;
    if (done % 25 && done !== list.length) return;
    const rate = done / ((Date.now() - t0) / 1000 / 60);
    const eta = Math.max(0, Math.round((list.length - done) / Math.max(1, rate)));
    console.log('[' + done + '/' + list.length + '] ok=' + ok + ' empty=' + empty +
      ' failed=' + failed + ' candles=' + added.toLocaleString() + '  ' + Math.round(rate) + '/min, ETA ' + eta + ' min');
  };
  const handleSymbol = async (f) => {
    const symbol = f.replace('.json', '');
    let token = null;
    try { token = JSON.parse(fs.readFileSync(path.join(SRC, f), 'utf8')).token; } catch (_) { token = null; }
    if (!token) { failed += 1; failedNames.push(symbol + '(no token)'); progress(); return; }
    try {
      let fresh = null;
      try {
        fresh = await getCandleData({
          symboltoken: String(token),
          fromdate: FROM + ' 09:15',
          todate: TO + ' 15:30',
          interval: 'ONE_MINUTE',
          exchange: 'NSE',
        });
      } catch (aErr) {
        // Fallback: Yahoo's v8 chart endpoint carries the last ~7 sessions of 1m
        // bars — partial coverage of a longer window, still better than nothing,
        // and every candle it does return is de-duplicated on merge.
        try {
          const axios = require('axios');
          const url = `https://query2.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(symbol)}.NS?interval=1m&range=10d`;
          const res = await axios.get(url, { headers: { 'User-Agent': 'Mozilla/5.0' }, timeout: 4000 });
          const result = res.data?.chart?.result?.[0];
          if (result && result.timestamp && result.indicators?.quote?.[0]) {
            const timestamps = result.timestamp;
            const q = result.indicators.quote[0];
            fresh = [];
            for (let k = 0; k < timestamps.length; k++) {
              if (q.close[k] == null) continue;
              const dt = new Date(timestamps[k] * 1000 + 330 * 60000);
              const tsStr = dt.toISOString().replace('T', ' ').slice(0, 16);
              fresh.push([tsStr, q.open[k], q.high[k], q.low[k], q.close[k], q.volume[k] || 0]);
            }
          }
        } catch (_) { fresh = null; }
        if (!fresh) throw aErr;
      }

      if (!fresh || !fresh.length) { empty += 1; progress(); return; }
      const inWindow = fresh.filter((c) => {
        const d = normalizeTs(c[0]).slice(0, 10);
        return d >= FROM && d <= TO;
      });
      if (!inWindow.length) { empty += 1; progress(); return; }
      const n = mergeSymbol(symbol, token, inWindow);
      if (n) { ok += 1; added += n; } else { empty += 1; }
    } catch (e) {
      failed += 1;
      if (failedNames.length < 10) failedNames.push(symbol + '(' + e.message.slice(0, 50) + ')');
    }
    progress();
  };

  // WORKER POOL over one shared cursor: N workers each pull the next symbol,
  // fetch it, merge it, and pause their own GAP before the next pull.
  let cursor = 0;
  const worker = async () => {
    while (cursor < list.length) {
      const f = list[cursor];
      cursor += 1;
      if (cursor > list.length) return;
      await handleSymbol(f);
      await sleep(GAP);
    }
  };
  await Promise.all(Array.from({ length: Math.min(WORKERS, list.length) }, () => worker()));

  console.log('');
  console.log('symbols with candles : ' + ok);
  console.log('candles added        : ' + added);
  console.log('no data / already    : ' + empty);
  console.log('failed               : ' + failed + (failedNames.length ? '  ' + failedNames.join(', ') : ''));
  console.log('');
}

if (require.main === module) main().catch((e) => { console.error(e); process.exit(1); });

module.exports = { mergeSymbol };
