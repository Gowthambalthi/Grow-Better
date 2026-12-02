'use strict';

/**
 * scripts/swingScan.js — the SWING scanner: what qualifies TODAY, from real data.
 *
 * WHY THIS EXISTS. Until now the board's swing tier read `/api/terminal/board`, a RECORDED
 * corpus replay, and the page said so in its own words: "no live swing engine is attached
 * to this board at all". That is a placeholder wearing a tier's clothing. This script runs
 * the two swing engines over the newest data on disk and writes what they would trade now.
 *
 * THE DATA, AND WHY IT IS TWO SOURCES. `data/ohlcv_3y` holds ~3 years of daily sessions per
 * symbol but stops at 2026-09-15; `data/ohlcv_1m_tape14` holds 14 later sessions of
 * one-minute bars. The scan folds the tape into daily sessions and APPENDS them, so the
 * series is current. The two sets do not overlap (verified: 0 shared dates across 116
 * symbols), so nothing is double-counted — that check is repeated here at runtime rather
 * than trusted from a note.
 *
 * WHAT IT DOES NOT DO. It does not arm anything. Both engines are registered
 * `enabled: false` because their measured records do not clear this repo's rule (CODEX
 * netPF 0.77 over 98 trades; SWING netPF 1.19 over 22). The scan is what the engines SEE,
 * not permission to trade — `status` on every row says which it is.
 *
 * USAGE
 *   node scripts/swingScan.js                 # full universe
 *   node scripts/swingScan.js --symbols=50    # a sample (for a quick look)
 */

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const { BY_KEY } = require('../strategy-core/engines');

const argv = process.argv.slice(2);
const arg = (name, dflt) => {
  const hit = argv.find((a) => a.startsWith('--' + name + '='));
  return hit ? hit.split('=')[1] : dflt;
};

const DAILY_DIR = path.join(ROOT, 'data', 'ohlcv_3y');
const TAPE_DIR = path.join(ROOT, 'data', 'ohlcv_1m_tape14');
const UNIVERSE = path.join(ROOT, 'data', 'universe_filtered.json');
const OUT = path.join(ROOT, arg('out', 'data/terminal/swing_scan.json'));
const LIMIT = Number(arg('symbols', 0)) || 0;
const ENGINES = ['CODEX', 'SWING', 'SWPT'];

function readDaily(file) {
  try {
    const j = JSON.parse(fs.readFileSync(file, 'utf8'));
    const out = [];
    for (const c of j.candles || []) {
      const o = Number(c[1]), h = Number(c[2]), l = Number(c[3]), cl = Number(c[4]), v = Number(c[5]);
      if (![o, h, l, cl].every((x) => isFinite(x) && x > 0)) continue;
      out.push({ date: String(c[0]).slice(0, 10), open: o, high: h, low: l, close: cl, volume: isFinite(v) ? v : 0 });
    }
    return out;
  } catch (_) { return []; }
}

/** Fold the 1-minute tape into one session per date. */
function foldTape(file) {
  try {
    const j = JSON.parse(fs.readFileSync(file, 'utf8'));
    const byDay = new Map();
    for (const c of j.candles || []) {
      const day = String(c[0]).slice(0, 10);
      const o = Number(c[1]), h = Number(c[2]), l = Number(c[3]), cl = Number(c[4]), v = Number(c[5]);
      if (![o, h, l, cl].every((x) => isFinite(x) && x > 0)) continue;
      const s = byDay.get(day);
      if (!s) byDay.set(day, { date: day, open: o, high: h, low: l, close: cl, volume: isFinite(v) ? v : 0 });
      else {
        if (h > s.high) s.high = h;
        if (l < s.low) s.low = l;
        s.close = cl;
        s.volume += isFinite(v) ? v : 0;
      }
    }
    return [...byDay.values()].sort((a, b) => (a.date < b.date ? -1 : 1));
  } catch (_) { return []; }
}

/** 3-year daily sessions, then any tape session LATER than the last daily one. */
function series(symbol) {
  const daily = readDaily(path.join(DAILY_DIR, symbol + '.json'));
  const tape = foldTape(path.join(TAPE_DIR, symbol + '.json'));
  if (!daily.length) return { sessions: daily, appended: 0, overlap: 0 };
  const lastDaily = daily[daily.length - 1].date;
  const dailyDates = new Set(daily.map((s) => s.date));
  const overlap = tape.filter((t) => dailyDates.has(t.date)).length;
  const appended = tape.filter((t) => t.date > lastDaily);
  return { sessions: daily.concat(appended), appended: appended.length, overlap };
}

function main() {
  const universe = JSON.parse(fs.readFileSync(UNIVERSE, 'utf8')).stocks.map((s) => s.symbol);
  const symbols = LIMIT ? universe.slice(0, LIMIT) : universe;
  const indexRaw = series(String(arg('index', 'NIFTYBEES')));
  const indexSessions = indexRaw.sessions;

  const rows = [];
  const gates = {};
  let scanned = 0, withData = 0, overlapSymbols = 0, maxOverlap = 0;

  for (const symbol of symbols) {
    scanned += 1;
    const { sessions, appended, overlap } = series(symbol);
    if (overlap > 0) { overlapSymbols += 1; maxOverlap = Math.max(maxOverlap, overlap); }
    if (sessions.length < 210) continue;
    withData += 1;
    const bars = sessions.map((s) => [s.date + ' 09:20', s.open, s.high, s.low, s.close, s.volume]);

    for (const key of ENGINES) {
      const entry = BY_KEY[key];
      if (!entry) continue;
      const eng = entry.mod.createEngine(Object.assign({}, entry.config, { indexSessions }));
      let sig = null;
      for (let i = 0; i < bars.length; i++) {
        const s = eng.onBar(bars, i);
        if (s) sig = s;               // the LAST signal is the most recent decision
      }
      if (!sig) { gates[key + ':no-signal'] = (gates[key + ':no-signal'] || 0) + 1; continue; }
      if (sig.ok === false) { gates[key + ':' + sig.gate] = (gates[key + ':' + sig.gate] || 0) + 1; continue; }
      rows.push({
        symbol,
        engine: key,
        // The strategy's own title, so a reader sees "Institutional Swing Breakout — Engine 1"
        // rather than the key the harness happens to file it under.
        name: entry.mod.name,
        setup: sig.setup,
        side: sig.side,
        decisionDay: sig.setupData && sig.setupData.decisionDay,
        entry: sig.entry,
        stop: sig.stop,
        t1: sig.t1,
        t2: sig.t2,
        riskPct: sig.riskPct,
        rr1: sig.rr1,
        reason: sig.reason,
        // THE STATUS IS NOT DECORATION. Both engines are registered disarmed, so a row is
        // an observation, not a call. The board reads this field rather than assuming.
        status: entry.enabled === false ? 'DISARMED — measured record does not clear the rule' : 'ARMED',
        appendedSessions: appended,
      });
    }
  }

  // Newest decision first; then by engine so the two engines read as two lists.
  rows.sort((a, b) => (a.decisionDay === b.decisionDay ? a.engine.localeCompare(b.engine) : (a.decisionDay < b.decisionDay ? 1 : -1)));

  const payload = {
    generatedAt: new Date().toISOString(),
    asOf: rows.length ? rows[0].decisionDay : null,
    basis: 'daily sessions — data/ohlcv_3y plus the 1-minute tape folded to sessions',
    engines: ENGINES.filter((k) => BY_KEY[k]).map((k) => ({
      key: k,
      name: BY_KEY[k].mod.name,
      enabled: BY_KEY[k].enabled !== false,
      setups: BY_KEY[k].setups.map((s) => s.setup),
    })),
    universe: { requested: symbols.length, scanned, withData },
    dataCheck: {
      overlappingDates: overlapSymbols,
      maxOverlapSessions: maxOverlap,
      note: overlapSymbols
        ? 'WARNING: the daily file and the tape share dates — those sessions would be double-counted'
        : 'no shared dates between the 3-year daily file and the 14-session tape; nothing is double-counted',
    },
    refusals: gates,
    rows,
  };

  fs.mkdirSync(path.dirname(OUT), { recursive: true });
  fs.writeFileSync(OUT, JSON.stringify(payload, null, 1));

  console.log('='.repeat(96));
  console.log('SWING SCAN — ' + payload.generatedAt);
  console.log('  scanned   ' + scanned + ' symbols · ' + withData + ' had ≥210 sessions');
  console.log('  as of     ' + (payload.asOf || '—') + ' (the most recent decision day with a signal)');
  console.log('  data      ' + payload.dataCheck.note);
  console.log('  rows      ' + rows.length);
  for (const r of rows.slice(0, 15)) {
    console.log('   ' + r.decisionDay + '  ' + r.engine.padEnd(6) + r.symbol.padEnd(14) +
      'entry ' + Number(r.entry).toFixed(2) + '  stop ' + Number(r.stop).toFixed(2) +
      '  T1 ' + Number(r.t1).toFixed(2) + '  (' + Number(r.riskPct).toFixed(2) + '% risk)  ' + r.status);
  }
  console.log('\nwrote ' + path.relative(ROOT, OUT));
}

if (require.main === module) main();
module.exports = { main, series, foldTape, readDaily };
