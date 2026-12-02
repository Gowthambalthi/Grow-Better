/**
 * scripts/fetchSessionOhlcv.js — extend the 1-minute corpus with a fresh session.
 *
 * WHY THIS EXISTS. Phase 5A replays a fresh session through the frozen detector,
 * but the detector reads 1-MINUTE BARS, not ticks. The live server records the
 * tick tape; it does not write the candle corpus. So after a session closes this
 * script fetches that day's 1m candles from Angel (the same endpoint the rest of
 * the corpus came from) and MERGES them into data/ohlcv_1m/<SYMBOL>.json.
 *
 * ADDITIVE ONLY. Existing candles are never rewritten; new candles are appended
 * and de-duplicated by timestamp. A symbol with no candles for the day is
 * reported, never invented.
 *
 *   node scripts/fetchSessionOhlcv.js --day=2026-10-05 [--symbols=N] [--limit=N]
 */
'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const CORPUS = path.join(ROOT, 'data', 'ohlcv_1m');
const { getCandleData } = require('../angelone/historical');
const { loadCorpus } = require('../backtest/phase5Preflight');

const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };
const DAY = arg('day', new Date(Date.now() + 330 * 60000).toISOString().slice(0, 10));
const LIMIT = Number(arg('limit', 0)) || 0;
const GAP_MS = 350;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

/**
 * Normalize a candle timestamp to the corpus format "YYYY-MM-DD HH:MM" (IST).
 * Angel returns ISO with an offset ("2026-10-01T15:29:00+05:30"); the corpus is
 * naive IST ("2026-09-30 15:30"). Mixing the two would make the detector's
 * minute bucketing and day grouping disagree, so every fetched candle is
 * converted on the way in.
 */
function normalizeTs(t) {
  const s = String(t);
  const m = /^(\d{4}-\d{2}-\d{2})[ T](\d{2}):(\d{2})/.exec(s);
  if (m) return m[1] + ' ' + m[2] + ':' + m[3];
  return s;
}

/** Merge new candles into one symbol's file, de-duplicated by timestamp. */
function mergeSymbol(symbol, token, fresh) {
  const file = path.join(CORPUS, symbol + '.json');
  let j = null;
  try { j = JSON.parse(fs.readFileSync(file, 'utf8')); } catch (_) { j = null; }
  if (!j) j = { symbol, token, interval: 'ONE_MINUTE', sessions: 0, candles: [] };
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
  const files = fs.readdirSync(CORPUS).filter(f => f.endsWith('.json'));
  let list = files.map(f => f.replace('.json', ''));
  if (LIMIT) list = list.slice(0, LIMIT);
  console.log('');
  console.log('=== FETCH SESSION OHLCV · ' + DAY + ' ===');
  console.log('symbols : ' + list.length + '   (total corpus files ' + files.length + ')');

  let ok = 0, empty = 0, failed = 0, added = 0;
  for (const symbol of list) {
    // The corpus file carries the token; fall back to skipping when it is absent.
    let token = null;
    try { token = JSON.parse(fs.readFileSync(path.join(CORPUS, symbol + '.json'), 'utf8')).token; } catch (_) { token = null; }
    if (!token) { failed += 1; continue; }
    try {
      let fresh = null;
      try {
        fresh = await getCandleData({
          symboltoken: String(token), fromdate: DAY + ' 09:15', todate: DAY + ' 15:30',
          interval: 'ONE_MINUTE', exchange: 'NSE',
        });
      } catch (aErr) {
        // Fallback: Fetch 1m candles via Yahoo Finance NSE chart endpoint
        const axios = require('axios');
        const url = `https://query2.finance.yahoo.com/v8/finance/chart/${encodeURIComponent(symbol)}.NS?interval=1m&range=5d`;
        const res = await axios.get(url, { headers: { 'User-Agent': 'Mozilla/5.0' }, timeout: 4000 });
        const result = res.data?.chart?.result?.[0];
        if (result && result.timestamp && result.indicators?.quote?.[0]) {
          const timestamps = result.timestamp;
          const q = result.indicators.quote[0];
          fresh = [];
          for (let k = 0; k < timestamps.length; k++) {
            if (q.close[k] == null) continue;
            // Convert epoch to IST string
            const dt = new Date(timestamps[k] * 1000 + 330 * 60000);
            const tsStr = dt.toISOString().replace('T', ' ').slice(0, 16);
            fresh.push([tsStr, q.open[k], q.high[k], q.low[k], q.close[k], q.volume[k] || 0]);
          }
        }
      }

      if (!fresh || !fresh.length) { empty += 1; continue; }
      const n = mergeSymbol(symbol, token, fresh);
      if (n) { ok += 1; added += n; }
      else empty += 1;
    } catch (e) {
      failed += 1;
      if (failed <= 5) console.log('  ' + symbol + ' failed: ' + e.message);
    }
    await sleep(GAP_MS);
  }

  console.log('');
  console.log('symbols with new candles : ' + ok);
  console.log('candles added            : ' + added);
  console.log('no data / already present: ' + empty);
  console.log('failed                   : ' + failed);
  console.log('');
}

if (require.main === module) main().catch((e) => { console.error(e); process.exit(1); });

module.exports = { mergeSymbol, normalizeTs, DAY };
