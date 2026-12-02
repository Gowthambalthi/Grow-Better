/**
 * scripts/backtestThreeMoreData.js
 *
 * THE SAME THREE RULES, ON MUCH MORE DATA.
 *
 * This is a BREADTH CHECK, not a new strategy and not a re-tune. Every entry,
 * stop, target, threshold and time window below is transcribed verbatim from the
 * script that published the number, so the ONLY things that change are how much
 * data is looked at and what the result is measured against:
 *
 *   ORB          scripts/backtestAllStrategies.js      "Opening Range Breakout (ORB)"
 *   INTRADAY_ROC scripts/backtestAllStrategies.js      "Intraday ROC + Volume Surge"
 *   VOL_BURST    scripts/backtestScalpingStrategies.js "1-Min Volume Surge + 5-Bar ROC Velocity"
 *
 * WHAT IT ADDS, and why none of it is a tweak:
 *
 *   1. EVERY symbol in data/ohlcv_1m, not the 15 / 20 hand-picked large caps.
 *      The universe and the session count are printed so the two are comparable.
 *   2. COST. The originals charge nothing at all. The programme's contract round
 *      trip is 7.0bp (COST_PRIMARY_BP), and these are sub-1%-target scalps where
 *      that is not a rounding error, so every trade is ALSO reported net of 5bp
 *      and 7bp.
 *   3. THE OPENING-RANGE LOOK-AHEAD, measured. backtestAllStrategies computes the
 *      09:15-09:30 opening range UP FRONT and then allows entries from 09:25, so a
 *      09:25 entry can be triggered by a 09:26-09:30 high the trade could not have
 *      seen. Entries before 09:31 are counted, and --orClosedGate refuses them.
 *   4. SAME-BAR AMBIGUITY, counted. When one bar's range covers BOTH the stop and
 *      the target the originals always book the TARGET. The ambiguous count is
 *      printed and --pessimistic books the stop instead, which bounds the result.
 *   5. THE FILL, stressed. The originals enter at the CLOSE of the very bar whose
 *      close and volume produced the signal. --nextOpen fills at the next bar's
 *      open instead, which is the earliest a real order can go in.
 *   6. THE UNIT. "Net PnL (%)" is the SUM of per-trade percentage returns with no
 *      position sizing — 5,000 trades each making +0.01% prints as +50%. The
 *      per-trade expectancy is printed beside it because that one is a rate.
 *
 * THE SESSION CONTRACT IS HONOURED. Default window is LEARNING (on or before
 * 2026-05-29). VALIDATION, FINAL and the SEALED 2026-09-24..09-30 block are NOT
 * read unless asked for explicitly with --window=all or a date range.
 *
 * Usage:
 *   node scripts/backtestThreeMoreData.js [--window=learning|all|FROM:TO]
 *                                        [--symbols=all|sample] [--limit=N]
 *                                        [--cost=5|7|5,7] [--orClosedGate]
 *                                        [--pessimistic] [--nextOpen]
 */

'use strict';

const fs = require('fs');
const path = require('path');

const OHLCV_DIR = path.join(__dirname, '..', 'data', 'ohlcv_1m');

// The exact samples the originals used, so the reproduction is honest.
const SAMPLE_ALL = ['RELIANCE', 'HDFCBANK', 'INFY', 'ICICIBANK', 'TCS', 'SBIN', 'BHARTIARTL',
  'AXISBANK', 'LT', 'MARUTI', 'KOTAKBANK', 'TATAMOTORS', 'BAJFINANCE', 'ADANIENT', 'SUNPHARMA'];
const SAMPLE_SCALP = SAMPLE_ALL.concat(['BEL', 'HAL', 'DIXON', 'COALINDIA', 'TRENT']);

const COST_PRIMARY_BP = 7.0;      // the programme's contract round trip
const COST_BUCKETS_BP = [5.0, 7.0];

// ---------------------------------------------------------------- arguments --
const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };
const flag = (n) => argv.includes('--' + n);

const WINDOW = arg('window', 'learning');
const SYMBOLS = arg('symbols', 'all');
const LIMIT = Number(arg('limit', 0)) || 0;
const OR_CLOSED_GATE = flag('orClosedGate');
const PESSIMISTIC = flag('pessimistic');
const NEXT_OPEN = flag('nextOpen');

// The session contract, in one place. LEARNING is the default because that is the
// only window this programme has agreed to learn on.
const CONTRACT = {
  learningEnd: '2026-05-29',
  validation: ['2026-06-01', '2026-08-31'],
  final: ['2026-09-01', '2026-10-05'],
  sealed: ['2026-09-24', '2026-09-30'],
};

function windowRange(w) {
  if (w === 'all') return [null, null];
  if (w === 'learning') return [null, CONTRACT.learningEnd];
  if (w === 'validation') return CONTRACT.validation;
  if (w === 'final') return CONTRACT.final;
  const m = /^(\d{4}-\d{2}-\d{2}):(\d{4}-\d{2}-\d{2})$/.exec(w);
  if (m) return [m[1], m[2]];
  throw new Error('unrecognised --window=' + w);
}
const [FROM, TO] = windowRange(WINDOW);
const inWindow = (day) => (!FROM || day >= FROM) && (!TO || day <= TO);

/** The sealed block, reported but never silently mixed in. */
const isSealed = (day) => day >= CONTRACT.sealed[0] && day <= CONTRACT.sealed[1];

// ------------------------------------------------------------------- helpers --
const parseTimeNum = (timeStr) => {
  const parts = String(timeStr || '').split(' ');
  if (parts.length < 2) return 0;
  const t = parts[1].split(':');
  if (t.length < 2) return 0;
  return parseInt(t[0], 10) * 100 + parseInt(t[1], 10);
};
const dayOf = (c) => String(c[0]).slice(0, 10);

// ------------------------------------------------------------------- results --
const STRATS = ['ORB', 'INTRADAY_ROC', 'VOL_BURST'];
const fresh = () => ({
  trades: 0, sum: 0, wins: 0,
  target: 0, stop: 0, timeout: 0, sqoff: 0,
  pcts: [], ambiguous: 0, orLookahead: 0, sealedTrades: 0,
  byMonth: {}, symbols: new Set(), sessions: new Set(),
});

function note(res, tr) {
  res.trades++;
  res.sum += tr.pct;
  if (tr.pct > 0) res.wins++;
  res[tr.reason === 'TARGET' ? 'target'
    : tr.reason === 'STOP' ? 'stop'
      : tr.reason === 'TIMEOUT' ? 'timeout' : 'sqoff']++;
  res.pcts.push(tr.pct);
  if (tr.ambiguous) res.ambiguous++;
  if (tr.orLookahead) res.orLookahead++;
  if (tr.sealed) res.sealedTrades++;
  res.symbols.add(tr.symbol);
  res.sessions.add(tr.day);
  const mo = tr.day.slice(0, 7);
  (res.byMonth[mo] = res.byMonth[mo] || { trades: 0, sum: 0 }).trades++;
  res.byMonth[mo].sum += tr.pct;
}

// ------------------------------------------------------- the two rule-sets --
/**
 * TRANSCRIBED FROM backtestAllStrategies.js. Returns ORB and INTRADAY_ROC trades
 * for one symbol-day. The scaffolding is the original's: the opening range is
 * built from every bar stamped 09:15-09:30, signals are gated to 09:25-15:00, one
 * position per strategy per day, management on the bar AFTER entry, and the
 * forced square-off at the first bar stamped 15:15 or later.
 */
function runAllStrategies(symbol, dayCandles, out) {
  if (dayCandles.length < 30) return;

  let orHigh = -Infinity;
  let orLow = Infinity;
  let orBars = 0;
  for (const c of dayCandles) {
    const t = parseTimeNum(c[0]);
    if (t >= 915 && t <= 930) {
      if (c[2] > orHigh) orHigh = c[2];
      if (c[3] < orLow) orLow = c[3];
      orBars++;
    }
  }
  if (!orBars) { orHigh = -Infinity; orLow = Infinity; }

  const pos = { ORB: null, INTRADAY_ROC: null };
  const day = dayOf(dayCandles[0]);

  for (let i = 20; i < dayCandles.length; i++) {
    const c = dayCandles[i];
    const prev = dayCandles[i - 1];
    const t = parseTimeNum(c[0]);
    const close = c[4];
    const high = c[2];
    const low = c[3];

    // 1. auto square-off at the first bar stamped 15:15 or later
    if (t >= 1515) {
      for (const k of STRATS) {
        const p = pos[k];
        if (!p || p.klass !== 'all') continue;
        out.push({
          strat: k, symbol, day, side: p.side, entry: p.entry, exit: close,
          reason: 'SQOFF', barsHeld: i - p.entryIdx,
          pct: p.side === 'BUY' ? ((close - p.entry) / p.entry) * 100 : ((p.entry - close) / p.entry) * 100,
          ambiguous: false, orLookahead: false, sealed: isSealed(day),
        });
        pos[k] = null;
      }
      continue;
    }

    // 2. manage what is open (the original checks the TARGET first)
    for (const k of STRATS) {
      const p = pos[k];
      if (!p || p.klass !== 'all' || i <= p.entryIdx) continue;
      const hitT = p.side === 'BUY' ? high >= p.target : low <= p.target;
      const hitS = p.side === 'BUY' ? low <= p.stop : high >= p.stop;
      const ambiguous = hitT && hitS;
      if (hitT || hitS) {
        const toStop = PESSIMISTIC && ambiguous;   // both touched: bound it with the stop
        const reason = toStop ? 'STOP' : (hitT ? 'TARGET' : 'STOP');
        const level = reason === 'TARGET' ? p.target : p.stop;
        out.push({
          strat: k, symbol, day, side: p.side, entry: p.entry, exit: level, reason,
          barsHeld: i - p.entryIdx,
          pct: p.side === 'BUY' ? ((level - p.entry) / p.entry) * 100 : ((p.entry - level) / p.entry) * 100,
          ambiguous, orLookahead: !!p.orLookahead, sealed: isSealed(day),
        });
        pos[k] = null;
      }
    }

    // 3. the signal gate: 09:25-15:00 only
    if (t < 925 || t >= 1500) continue;

    const enterIdx = NEXT_OPEN ? i + 1 : i;
    if (enterIdx >= dayCandles.length) continue;
    const entry = NEXT_OPEN ? dayCandles[enterIdx][1] : close;
    const orLook = t < 931;    // the opening range was not complete when this bar decided

    // ORB
    if (!pos.ORB && isFinite(orHigh)) {
      const brkUp = close > orHigh && prev[4] <= orHigh;
      const brkDn = close < orLow && prev[4] >= orLow;
      if ((brkUp || brkDn) && !(OR_CLOSED_GATE && orLook)) {
        pos.ORB = brkUp
          ? { klass: 'all', side: 'BUY', entry, entryIdx: enterIdx, stop: +(entry * 0.993).toFixed(2), target: +(entry * 1.014).toFixed(2), orLookahead: orLook }
          : { klass: 'all', side: 'SHORT', entry, entryIdx: enterIdx, stop: +(entry * 1.007).toFixed(2), target: +(entry * 0.986).toFixed(2), orLookahead: orLook };
      }
    }

    // INTRADAY_ROC
    if (!pos.INTRADAY_ROC && i >= 10) {
      const roc10 = ((close - dayCandles[i - 10][4]) / dayCandles[i - 10][4]) * 100;
      let vol = 0;
      for (let j = i - 10; j < i; j++) vol += dayCandles[j][5];
      const avgVol = vol / 10;
      const surge = c[5] > avgVol * 2.0;
      if (roc10 > 0.8 && surge) {
        pos.INTRADAY_ROC = { klass: 'all', side: 'BUY', entry, entryIdx: enterIdx, stop: +(entry * 0.993).toFixed(2), target: +(entry * 1.014).toFixed(2) };
      } else if (roc10 < -0.8 && surge) {
        pos.INTRADAY_ROC = { klass: 'all', side: 'SHORT', entry, entryIdx: enterIdx, stop: +(entry * 1.007).toFixed(2), target: +(entry * 0.986).toFixed(2) };
      }
    }
  }
}

/**
 * TRANSCRIBED FROM backtestScalpingStrategies.js. VOL_BURST only — the other four
 * setups in that file are not what was asked about. Target +0.55%, stop -0.4%,
 * forced exit when barsHeld reaches 6, window 09:20-15:00. The original books the
 * SL as an exact -0.4% and the target as an exact +0.55%; that is kept, because it
 * is the published rule.
 */
const TARGET_PCT = 0.55;
const MAX_HOLD_BARS = 6;

function runScalping(symbol, dayCandles, out) {
  if (dayCandles.length < 20) return;
  const day = dayOf(dayCandles[0]);
  let pos = null;

  for (let i = 20; i < dayCandles.length; i++) {
    const c = dayCandles[i];
    const prev = dayCandles[i - 1];
    const t = parseTimeNum(c[0]);
    const close = c[4];
    const high = c[2];
    const low = c[3];

    if (pos && i > pos.entryIdx) {
      pos.barsHeld++;
      const hitT = pos.side === 'BUY' ? high >= pos.target : low <= pos.target;
      const hitS = pos.side === 'BUY' ? low <= pos.stop : high >= pos.stop;
      const ambiguous = hitT && hitS;
      if (hitT || hitS) {
        const toStop = PESSIMISTIC && ambiguous;
        const reason = toStop ? 'STOP' : (hitT ? 'TARGET' : 'STOP');
        out.push({
          strat: 'VOL_BURST', symbol, day, side: pos.side, entry: pos.entry,
          exit: reason === 'TARGET' ? pos.target : pos.stop, reason,
          barsHeld: pos.barsHeld,
          pct: reason === 'TARGET' ? TARGET_PCT : -0.4,
          ambiguous, orLookahead: false, sealed: isSealed(day),
        });
        pos = null;
      } else if (pos.barsHeld >= MAX_HOLD_BARS) {
        out.push({
          strat: 'VOL_BURST', symbol, day, side: pos.side, entry: pos.entry, exit: close,
          reason: 'TIMEOUT', barsHeld: pos.barsHeld,
          pct: pos.side === 'BUY' ? ((close - pos.entry) / pos.entry) * 100 : ((pos.entry - close) / pos.entry) * 100,
          ambiguous: false, orLookahead: false, sealed: isSealed(day),
        });
        pos = null;
      }
    }

    if (t < 920 || t >= 1500) continue;
    const enterIdx = NEXT_OPEN ? i + 1 : i;
    if (enterIdx >= dayCandles.length) continue;
    const entry = NEXT_OPEN ? dayCandles[enterIdx][1] : close;

    if (!pos && i >= 10) {
      const roc5 = ((close - dayCandles[i - 5][4]) / dayCandles[i - 5][4]) * 100;
      let vol = 0;
      for (let j = i - 10; j < i; j++) vol += dayCandles[j][5];
      const avgVol = vol / 10;
      const surge = c[5] > avgVol * 3.0;
      if (roc5 > 0.45 && surge) {
        pos = { side: 'BUY', entry, entryIdx: enterIdx, target: +(entry * (1 + TARGET_PCT / 100)).toFixed(2), stop: +(entry * 0.996).toFixed(2), barsHeld: 0 };
      } else if (roc5 < -0.45 && surge) {
        pos = { side: 'SHORT', entry, entryIdx: enterIdx, target: +(entry * (1 - TARGET_PCT / 100)).toFixed(2), stop: +(entry * 1.004).toFixed(2), barsHeld: 0 };
      }
    }
  }
}

// -------------------------------------------------------------- the summary --
function median(pcts) {
  if (!pcts.length) return null;
  const s = pcts.slice().sort((a, b) => a - b);
  const m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

function line(label, res, costBp) {
  const cost = (costBp || 0) / 100;              // bp -> percent of price
  const netSum = res.sum - res.trades * cost;
  const exp = res.trades ? res.sum / res.trades : 0;
  const netExp = res.trades ? netSum / res.trades : 0;
  return {
    label, costBp: costBp || 0, trades: res.trades,
    symbols: res.symbols.size, sessions: res.sessions.size,
    winRate: res.trades ? (res.wins / res.trades) * 100 : 0,
    sum: res.sum, netSum, expectancyPct: exp, netExpectancyPct: netExp,
    medianPct: median(res.pcts),
    target: res.target, stop: res.stop, timeout: res.timeout, sqoff: res.sqoff,
    ambiguous: res.ambiguous, orLookahead: res.orLookahead, sealedTrades: res.sealedTrades,
    byMonth: res.byMonth,
  };
}

function printTable(title, rows) {
  console.log('\n' + title);
  console.log('-'.repeat(title.length));
  const pad = (s, n) => String(s).padStart(n);
  console.log('  ' + 'measure'.padEnd(24) + ['gross', 'net@5bp', 'net@7bp'].map((h) => pad(h, 12)).join(''));
  console.log('  ' + 'sum of per-trade %'.padEnd(24) + [rows.gross.sum, rows.c5.netSum, rows.c7.netSum].map((v) => pad(v.toFixed(2) + '%', 12)).join(''));
  console.log('  ' + 'per-trade %'.padEnd(24) + [rows.gross.expectancyPct, rows.c5.netExpectancyPct, rows.c7.netExpectancyPct].map((v) => pad(v.toFixed(4) + '%', 12)).join(''));
  console.log('  ' + 'median per-trade %'.padEnd(24) + pad(rows.gross.medianPct == null ? '-' : rows.gross.medianPct.toFixed(4) + '%', 12));
  console.log('  ' + 'trades'.padEnd(24) + pad(rows.gross.trades, 12) +
    '   win ' + rows.gross.winRate.toFixed(1) + '%' +
    '   target ' + rows.gross.target + ' / stop ' + rows.gross.stop +
    ' / timeout ' + rows.gross.timeout + ' / sqoff ' + rows.gross.sqoff);
  console.log('  ' + 'symbols / sessions'.padEnd(24) + pad(rows.gross.symbols, 12) + '   ' + rows.gross.sessions);
  if (rows.gross.ambiguous || rows.gross.orLookahead) {
    console.log('  ' + 'defects'.padEnd(24) + 'both-stop-and-target-in-one-bar ' + rows.gross.ambiguous +
      '   OR-entry-before-window-closed ' + rows.gross.orLookahead);
  }
  if (rows.gross.sealedTrades) {
    console.log('  ' + 'SEALED-session trades'.padEnd(24) + rows.gross.sealedTrades + '  (2026-09-24..09-30)');
  }
}

// ---------------------------------------------------------------------- run --
function main() {
  const t0 = Date.now();
  const all = fs.readdirSync(OHLCV_DIR).filter((f) => f.endsWith('.json')).sort();
  // The published samples were NOT the same list: ORB and INTRADAY_ROC used 15
  // names, the scalper 20. In sample mode each rule only sees its own names, so
  // the reproduction is exact.
  const isSample = SYMBOLS === 'sample';
  const wanted = isSample ? new Set(SAMPLE_SCALP) : null;
  let files = wanted ? all.filter((f) => wanted.has(f.replace(/\.json$/, ''))) : all;
  if (LIMIT) files = files.slice(0, LIMIT);

  console.log('='.repeat(78));
  console.log('  THREE PUBLISHED RULES, RE-RUN ON THE FULL CORPUS');
  console.log('='.repeat(78));
  console.log('  window      : ' + WINDOW + (FROM || TO ? `  [${FROM || 'start'} .. ${TO || 'end'}]` : ''));
  console.log('  symbols     : ' + files.length + ' of ' + all.length + ' in data/ohlcv_1m');
  console.log('  variants    : OR-closed-gate=' + OR_CLOSED_GATE + '  pessimistic=' + PESSIMISTIC + '  nextOpen=' + NEXT_OPEN);
  console.log('  contract    : round trip ' + COST_PRIMARY_BP + 'bp charged as ' + COST_BUCKETS_BP.join('bp / ') + 'bp');
  if (WINDOW === 'learning') {
    console.log('  excluded    : VALIDATION ' + CONTRACT.validation.join('..') +
      ', FINAL ' + CONTRACT.final.join('..') + ', SEALED ' + CONTRACT.sealed.join('..'));
    console.log('                (session contract — pass --window=all to widen)');
  }

  const res = { ORB: fresh(), INTRADAY_ROC: fresh(), VOL_BURST: fresh() };
  let scanned = 0; let skipped = 0; let bars = 0;

  for (const f of files) {
    const symbol = f.replace(/\.json$/, '');
    let raw;
    try {
      raw = JSON.parse(fs.readFileSync(path.join(OHLCV_DIR, f), 'utf8'));
    } catch (e) { skipped++; continue; }
    const candles = Array.isArray(raw.candles) ? raw.candles : [];
    if (candles.length < 50) { skipped++; continue; }
    scanned++;
    bars += candles.length;

    // group by session, keeping order
    const sessions = new Map();
    for (const c of candles) {
      const d = dayOf(c);
      if (!inWindow(d)) continue;
      let arr = sessions.get(d);
      if (!arr) { arr = []; sessions.set(d, arr); }
      arr.push(c);
    }

    const out = [];
    const feedAll = !isSample || SAMPLE_ALL.includes(symbol);
    const feedScalp = true;
    for (const [d, dayCandles] of sessions) {
      if (!dayCandles.length) continue;
      if (feedAll) runAllStrategies(symbol, dayCandles, out);
      if (feedScalp) runScalping(symbol, dayCandles, out);
    }
    for (const tr of out) note(res[tr.strat], tr);
  }

  const wallS = ((Date.now() - t0) / 1000).toFixed(1);
  console.log('\n  scanned ' + scanned + ' symbols (' + skipped + ' skipped), ' +
    (bars / 1e6).toFixed(1) + 'M bars, in ' + wallS + 's');

  const summary = {};
  for (const k of STRATS) {
    summary[k] = {
      gross: line('gross', res[k], 0),
      c5: line('net5', res[k], 5),
      c7: line('net7', res[k], 7),
    };
    printTable(k === 'ORB' ? 'Opening Range Breakout (ORB)'
      : k === 'INTRADAY_ROC' ? 'Intraday ROC + Volume Surge'
        : '1-Min Volume Surge + 5-Bar ROC Velocity (0.55% target, 6-bar cap)', summary[k]);
  }

  // monthly, because a single fat month is not an edge
  console.log('\n\nBY MONTH — gross sum of per-trade %, and trades');
  console.log('-'.repeat(78));
  for (const k of STRATS) {
    const months = Object.keys(res[k].byMonth).sort();
    console.log('\n  ' + k + '  (' + months.length + ' months)');
    const cells = months.map((m) => m.slice(2) + ' ' + res[k].byMonth[m].sum.toFixed(1) + '%/' + res[k].byMonth[m].trades);
    for (let i = 0; i < cells.length; i += 6) console.log('    ' + cells.slice(i, i + 6).join('   '));
  }

  // The output name carries the VARIANT: a sample-window run must never be able to
  // overwrite the full-universe one it is being compared against.
  const tag = [WINDOW, SYMBOLS, OR_CLOSED_GATE ? 'orgate' : null, PESSIMISTIC ? 'pess' : null,
    NEXT_OPEN ? 'nextopen' : null].filter(Boolean).join('-');
  const outFile = path.join(__dirname, '..', 'data', 'terminal', `three-more-data-${tag}.json`);
  fs.writeFileSync(outFile, JSON.stringify({
    builtAt: new Date().toISOString(),
    window: WINDOW, from: FROM, to: TO,
    symbolsScanned: scanned, bars, wallS: Number(wallS),
    variants: { orClosedGate: OR_CLOSED_GATE, pessimistic: PESSIMISTIC, nextOpen: NEXT_OPEN },
    contract: CONTRACT, costPrimaryBp: COST_PRIMARY_BP, costBucketsBp: COST_BUCKETS_BP,
    summary: Object.fromEntries(STRATS.map((k) => [k, {
      gross: summary[k].gross, c5: summary[k].c5, c7: summary[k].c7,
      byMonth: summary[k].gross.byMonth,
    }])),
  }, null, 2));
  console.log('\nwrote ' + path.relative(path.join(__dirname, '..'), outFile));
}

main();
