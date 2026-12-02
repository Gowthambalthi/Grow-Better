/**
 * scripts/tapesToCorpus.js — build a 1-minute OHLCV corpus from the captured tick tapes.
 *
 * WHY THIS EXISTS. The shipped corpora (data/ohlcv_1m*) stop at 2026-10-06, and the
 * Angel historical API rate-limits a whole-universe fetch into uselessness (~80% 403
 * past the first ~150 symbols). The tick tapes the live server recorded —
 * data/orderflow/ticks-YYYY-MM-DD.jsonl — carry every print for every symbol of those
 * sessions, which is the data the live engines actually traded on. Rebuilding bars
 * from them is both available offline and BETTER parity than an end-of-day fetch.
 *
 * BAR SEMANTICS mirror strategies/orderflow/liveMinuteEngine.js `ingestTick()`:
 *   - minute bucket = floor(epochMs / 60000), converted to IST "YYYY-MM-DD HH:MM"
 *   - o/h/l/c from the tick stream, v = sum of per-print quantities (t.q)
 *   - only 09:15–15:30 IST minutes are kept (the corpus convention)
 * Numeric `s` values in the tape are Angel TOKENS (index feeds carry no name); they
 * are resolved to names through the token field of data/ohlcv_1m_full, so the rebuilt
 * universe is addressable exactly like the shipped one.
 *
 *   node scripts/tapesToCorpus.js --days=2026-10-19,2026-10-21,... [--out=data/ohlcv_1m_tapes]
 *                                 [--src=data/ohlcv_1m_full] [--tape-dir=data/orderflow]
 */
'use strict';

const fs = require('fs');
const path = require('path');
const readline = require('readline');

const ROOT = path.resolve(__dirname, '..');
const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };

const DAYS = String(arg('days', '')).split(',').map((s) => s.trim()).filter(Boolean);
const OUT = path.resolve(ROOT, arg('out', path.join('data', 'ohlcv_1m_tapes')));
const SRC = path.resolve(ROOT, arg('src', path.join('data', 'ohlcv_1m_full')));
const TAPE_DIR = path.resolve(ROOT, arg('tape-dir', path.join('data', 'orderflow')));

if (!DAYS.length) {
  console.error('usage: node scripts/tapesToCorpus.js --days=YYYY-MM-DD,YYYY-MM-DD[,...]');
  process.exit(2);
}

/**
 * token -> symbol name, so the tape's numeric index ids become names.
 * Reads only the first 4KB of each file: the shipped corpus keys are ordered
 * {symbol, token, ...}, so the token is always in the head — and parsing all
 * 1,031 full files (~20GB of candles) just to read two fields took minutes.
 */
function tokenMap() {
  const map = {};
  for (const f of fs.readdirSync(SRC).filter((x) => x.endsWith('.json'))) {
    try {
      const fd2 = fs.openSync(path.join(SRC, f), 'r');
      const buf = Buffer.alloc(4096);
      const n = fs.readSync(fd2, buf, 0, 4096, 0);
      fs.closeSync(fd2);
      const head = buf.toString('utf8', 0, n);
      const m = /"token"\s*:\s*"?([0-9A-Za-z]+)"?/.exec(head);
      const s = /"symbol"\s*:\s*"([^"]+)"/.exec(head);
      if (m) map[String(m[1])] = (s && s[1]) || f.replace('.json', '');
    } catch (_) { /* unreadable file cannot name itself */ }
  }
  return map;
}

const epochToIstMinute = (ms) => {
  const d = new Date(ms + 330 * 60000);
  if (!Number.isFinite(d.getTime())) return null;   // a malformed t.t must skip its row, not kill the build
  return d.toISOString().replace('T', ' ').slice(0, 16);
};

async function main() {
  fs.mkdirSync(OUT, { recursive: true });
  const tokens = tokenMap();
  console.log('');
  console.log('=== TAPES → 1m CORPUS ===');
  console.log('days : ' + DAYS.join(', '));
  console.log('out  : ' + path.relative(ROOT, OUT));

  // sym -> candles (array of [ts,o,h,l,c,v]); minutes are merged by key via a per-symbol Map.
  const bySymbol = new Map();
  let lines = 0, used = 0, bad = 0, skippedDays = 0;

  for (const day of DAYS) {
    const tape = path.join(TAPE_DIR, 'ticks-' + day + '.jsonl');
    if (!fs.existsSync(tape)) { console.log('MISSING tape: ' + path.basename(tape)); skippedDays += 1; continue; }
    const t0 = Date.now();
    const rl = readline.createInterface({ input: fs.createReadStream(tape), crlfDelay: Infinity });
    let dayLines = 0, dayUsed = 0;
    for await (const line of rl) {
      dayLines += 1;
      if (dayLines % 500000 === 0) {
        console.log('  ' + day + ': ' + (dayLines / 1e6).toFixed(1) + 'M lines (' + ((Date.now() - t0) / 1000).toFixed(0) + 's)');
      }
      let t;
      try { t = JSON.parse(line); } catch (_) { bad += 1; continue; }
      if (!t || !(t.p > 0) || !t.s || !t.t) { bad += 1; continue; }
      const tt = Number(t.t);
      if (!Number.isFinite(tt)) { bad += 1; continue; }
      const minute = Math.floor(tt / 60000) * 60000;
      const ts = epochToIstMinute(minute);
      if (!ts) { bad += 1; continue; }
      const hhmm = ts.slice(11);
      if (hhmm < '09:15' || hhmm > '15:30') continue;      // outside the session the corpus holds
      if (ts.slice(0, 10) !== day) continue;                // stray clock outside its own tape day
      const sym = /^\d+$/.test(String(t.s)) ? (tokens[String(t.s)] || null) : String(t.s);
      if (!sym) continue;                                   // an id the universe does not know
      let bars = bySymbol.get(sym);
      if (!bars) { bars = new Map(); bySymbol.set(sym, bars); }
      let b = bars.get(ts);
      if (!b) { b = [ts, t.p, t.p, t.p, t.p, 0]; bars.set(ts, b); }
      if (t.p > b[2]) b[2] = t.p;
      if (t.p < b[3]) b[3] = t.p;
      b[4] = t.p;
      b[5] += Number(t.q) || 0;
      used += 1; dayUsed += 1;
    }
    lines += dayLines;
    console.log('  ' + day + ': ' + (dayLines / 1e6).toFixed(1) + 'M lines → ' + dayUsed.toLocaleString() +
      ' bar-ticks in ' + ((Date.now() - t0) / 1000).toFixed(0) + 's');
  }

  // One file per symbol, candles sorted, from/to/sessions stamped like the shipped corpus.
  let written = 0, totalBars = 0;
  for (const [sym, bars] of bySymbol) {
    const candles = [...bars.values()].sort((a, b) => String(a[0]).localeCompare(String(b[0])));
    if (candles.length < 61) continue;      // runAll drops <=60-bar files anyway
    const j = {
      symbol: sym,
      token: null,
      interval: 'ONE_MINUTE',
      from: candles[0][0],
      to: candles[candles.length - 1][0],
      sessions: new Set(candles.map((c) => c[0].slice(0, 10))).size,
      bars: candles.length,
      candles,
      builtFrom: 'tick tape (scripts/tapesToCorpus.js)',
      days: DAYS,
    };
    fs.writeFileSync(path.join(OUT, sym + '.json'), JSON.stringify(j));
    written += 1; totalBars += candles.length;
  }

  console.log('');
  console.log('lines read     : ' + lines.toLocaleString());
  console.log('bar-ticks used : ' + used.toLocaleString() + '   bad/skipped: ' + bad.toLocaleString());
  console.log('symbols written: ' + written + '   bars: ' + totalBars.toLocaleString());
  console.log('tapes skipped  : ' + skippedDays);
  console.log('');
}

if (require.main === module) main().catch((e) => { console.error(e); process.exit(1); });
