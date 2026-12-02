'use strict';

/**
 * research/s2Candidate.js — PRE-REGISTERED candidate test for S2_EXTENSION.
 *
 * ===================== PRE-REGISTRATION (frozen before the run) =================
 * HYPOTHESIS
 *   A meaningful EXTENSION EVENT, entered at the event itself, fades profitably
 *   in the opposite direction — without waiting for deceleration or a swing break.
 *
 * EVENT (exactly as pre-declared; NOT to be adjusted after the result)
 *   Extension state  : r20 and r60 are same-signed and both |.| >= 0.30%
 *   Meaningful       : |r20| >= 0.50%            <-- PRE-REGISTERED, FROZEN
 *   Entry            : the tick where a NEW extension episode starts
 *   Direction        : fade the extension (UP extension -> SELL, DOWN -> BUY)
 *   One entry per continuous extension episode per symbol; 15s per-symbol cooldown
 *   No future data: every input is computed from ticks that already arrived.
 *
 * OUTCOME (unchanged framework)
 *   horizons 30s/60s/2m/5m, primary 60s, risk 0.20%, cost 0.05%, maxHold 5m
 *   Same tick order, same tapes, same outcome tracker as every prior study.
 *
 * FORBIDDEN / NOT DONE
 *   no threshold sweep, no 0.5% change, no indicators, no VWAP/FVG/POC/order
 *   flow/volume, no combining with V2/V3, no parameter search.
 *
 * OVERLAP TREATMENT (declared in advance, because one price move can create many
 * correlated entries and inflate the apparent sample):
 *   - entries clustered into 5s / 60s / 300s global time buckets
 *   - "one per bucket" deterministic de-dup (first entry by ts, then symbol)
 *   - "one per symbol per session" collapse
 *   - cross-sectional pile-up exclusion (drop buckets with > 5 entries)
 *   - top-trade concentration (share of total netR from the top 1% of trades)
 * ===============================================================================
 */

const fs = require('fs');
const path = require('path');
const readline = require('readline');

const { priceAt, previousReturnPct } = require('../strategies/roc/rocEngineV2');
const { createOutcomeTracker } = require('../strategies/roc/outcomeTracker');
const { setupStats, byHour } = require('./structureMetrics');

const LABEL = 'S2 CANDIDATE — PRE-REGISTERED TEST (READ-ONLY)';
const EVIDENCE = 'DEVELOPMENT CORPUS (discovery tapes) — NOT Phase 5A independent validation';

const PREREG = Object.freeze({
  EXT_MIN: 0.30,            // extension state floor
  MEANINGFUL_EXT: 0.50,     // PRE-REGISTERED — FROZEN, do not change
  COOLDOWN_MS: 15000,
  IMP_MS: 60000, SHORT_MS: 10000, EXT_MS: 20000, HIST_MS: 180000,
  EXT_LOOK_MS: 60000,
});

const OUTCOME = { horizonsMs: [30000, 60000, 120000, 300000], primaryHorizonMs: 60000, riskPct: 0.20, costPct: 0.05, maxHoldMs: 300000, targetR: 1.0 };
const RISK = OUTCOME.riskPct, COST = OUTCOME.costPct;

const ROOT = path.resolve(__dirname, '..');
const TAPE_DIR = process.env.GB_ORDERFLOW_DIR || path.join(ROOT, 'data', 'orderflow');
const TERMINAL_DIR = path.join(ROOT, 'data', 'terminal');
const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };

function tapeDays() { return fs.readdirSync(TAPE_DIR).map((f) => /^ticks-(\d{4}-\d{2}-\d{2})\.jsonl$/.exec(f)).filter(Boolean).map((m) => m[1]).sort(); }
function pct(a, b) { return ((a / b) - 1) * 100; }

async function main() {
  const days = tapeDays();
  const meta = new Map();      // symbol|ts -> features
  const rows = [];
  let ticks = 0;
  const perDayFires = {};
  let episodes = 0, fired = 0, blockedCooldown = 0;

  for (const day of days) {
    // FRESH per-session state — see the identical note in research/s2Validation.js.
    // A session is an independent observation: price history / episode flag / cooldown
    // / pending outcomes must not cross the day boundary, otherwise a stale overnight
    // price fabricates an extension at the open and the per-day counts depend on which
    // other sessions were loaded (they did before this reset).
    const tracker = createOutcomeTracker(OUTCOME);
    const state = new Map();
    const file = path.join(TAPE_DIR, 'ticks-' + day + '.jsonl');
    const rl = readline.createInterface({ input: fs.createReadStream(file), crlfDelay: Infinity });
    for await (const line of rl) {
      if (!line) continue;
      let t; try { t = JSON.parse(line); } catch (_) { continue; }
      const symbol = t.s; if (!symbol || !(t.p > 0)) continue;
      const ts = t.t, price = t.p; ticks += 1;

      let s = state.get(symbol);
      if (!s) { s = { hist: [], inEpisode: false, lastEntryTs: null }; state.set(symbol, s); }
      s.hist.push({ t: ts, p: price });
      if (s.hist.length > 2) {
        const floor = ts - PREREG.HIST_MS;
        let drop = 0;
        while (drop < s.hist.length - 1 && s.hist[drop].t < floor) drop += 1;
        if (drop) s.hist.splice(0, drop);
      }

      tracker.observe(symbol, price, ts);

      const p10 = priceAt(s.hist, ts - PREREG.SHORT_MS);
      const p20 = priceAt(s.hist, ts - PREREG.EXT_MS);
      const p60 = priceAt(s.hist, ts - PREREG.IMP_MS);
      if (!p10 || !p20 || !p60) continue;
      const r10 = pct(price, p10.p), r20 = pct(price, p20.p), r60 = pct(price, p60.p);

      const extDir = (r20 >= PREREG.EXT_MIN && r60 >= PREREG.EXT_MIN) ? 'UP' : (r20 <= -PREREG.EXT_MIN && r60 <= -PREREG.EXT_MIN) ? 'DOWN' : null;
      if (extDir == null) { s.inEpisode = false; continue; }
      if (s.inEpisode) continue;                    // one entry per continuous episode
      s.inEpisode = true;
      episodes += 1;
      if (!(Math.abs(r20) >= PREREG.MEANINGFUL_EXT)) continue;   // PRE-REGISTERED filter
      if (s.lastEntryTs != null && ts - s.lastEntryTs < PREREG.COOLDOWN_MS) { blockedCooldown += 1; continue; }

      let hi = -Infinity, lo = Infinity;
      for (let i = s.hist.length - 1; i >= 0; i--) { const h = s.hist[i]; if (h.t < ts - PREREG.EXT_LOOK_MS) break; if (h.p > hi) hi = h.p; if (h.p < lo) lo = h.p; }
      const dir = extDir === 'UP' ? 'SELL' : 'BUY';
      const key = symbol + '|' + ts;
      tracker.register({ label: LABEL, hypothesis: 'REVERSAL', symbol, ts, time: null, ltp: price, direction: dir, display: dir === 'SELL' ? '🔴 SELL' : '🟢 BUY', roc10: r10, roc20: r20 });
      meta.set(key, {
        symbol, ts, day, direction: dir, r20, r60,
        extMag: Math.abs(r20),
        distExtreme: extDir === 'UP' ? (hi - price) / price * 100 : (price - lo) / price * 100,
      });
      s.lastEntryTs = ts;
      fired += 1;
      perDayFires[day] = (perDayFires[day] || 0) + 1;
    }
    for (const symbol of [...tracker.pending.keys()]) {
      for (const p of (tracker.pending.get(symbol) || []).slice()) tracker.observe(symbol, p.entry, p.entryTs + tracker.config.maxHoldMs + 1);
    }
    for (const o of tracker.finalized) rows.push(Object.assign({}, o, meta.get(o.symbol + '|' + o.ts) || {}));
  }

  // ---------------- overlap / de-duplication ----------------
  const inBucket = (ms) => { const m = new Map(); for (const r of rows) { const b = Math.floor(r.ts / ms); if (!m.has(b)) m.set(b, []); m.get(b).push(r); } return m; };
  const onePerBucket = (ms) => { const m = inBucket(ms); const keep = []; for (const [, list] of m) { list.sort((a, b) => a.ts - b.ts || (a.symbol < b.symbol ? -1 : 1)); keep.push(list[0]); } return keep; };
  const dropPileups = (ms, maxIn) => { const m = inBucket(ms); const keep = []; for (const [, list] of m) if (list.length <= maxIn) keep.push(...list); return keep; };
  const onePerSymbolDay = () => { const m = new Map(); for (const r of rows) { const k = r.symbol + '|' + r.day; if (!m.has(k)) m.set(k, []); m.get(k).push(r); } const keep = []; for (const [, list] of m) { list.sort((a, b) => a.ts - b.ts); keep.push(list[0]); } return keep; };

  const clusters60 = inBucket(60000);
  const sizes = [...clusters60.values()].map((l) => l.length).sort((a, b) => a - b);
  const clustersAll = inBucket(5000);
  const maxCluster = sizes.length ? sizes[sizes.length - 1] : 0;
  const overlap = {
    entries: rows.length,
    distinctBuckets5s: clustersAll.size,
    distinctBuckets60s: clusters60.size,
    distinctBuckets300s: inBucket(300000).size,
    symbolDays: new Set(rows.map((r) => r.symbol + '|' + r.day)).size,
    symbols: new Set(rows.map((r) => r.symbol)).size,
    medianCluster60s: sizes.length ? sizes[Math.floor(sizes.length / 2)] : null,
    p90Cluster60s: sizes.length ? sizes[Math.floor(sizes.length * 0.9)] : null,
    maxCluster60s: maxCluster,
    shareInBigClusters: rows.length ? clusters60.size && ([...clusters60.values()].filter((l) => l.length > 5).reduce((s, l) => s + l.length, 0)) / rows.length : null,
  };

  // ---------------- concentration / robustness ----------------
  const sorted = rows.slice().sort((a, b) => b.netR - a.netR);
  const totalNet = rows.reduce((s, r) => s + r.netR, 0);
  const topShare = (frac) => { const k = Math.max(1, Math.floor(rows.length * frac)); return totalNet ? sorted.slice(0, k).reduce((s, r) => s + r.netR, 0) / totalNet : null; };
  const withoutTop = (frac) => { const k = Math.max(1, Math.floor(rows.length * frac)); return setupStats(sorted.slice(k), OUTCOME); };

  const byDayGroups = {}; for (const r of rows) (byDayGroups[r.day] = byDayGroups[r.day] || []).push(r);
  const byDay = Object.fromEntries(Object.entries(byDayGroups).sort().map(([d, rs]) => [d, short(rs)]));
  const hourGroups = {}; for (const r of rows) { const h = new Date(r.ts + 330 * 60000).getUTCHours(); (hourGroups[h] = hourGroups[h] || []).push(r); }
  const byHourStats = Object.fromEntries(Object.entries(hourGroups).sort((a, b) => a[0] - b[0]).map(([h, rs]) => [h, short(rs)]));
  const bestDay = Object.entries(byDay).sort((a, b) => b[1].netExpectancyR - a[1].netExpectancyR)[0];
  const bestHour = Object.entries(byHourStats).sort((a, b) => b[1].netExpectancyR - a[1].netExpectancyR)[0];
  const daysSorted = Object.keys(byDayGroups);
  const withoutBestDay = setupStats(rows.filter((r) => r.day !== bestDay[0]), OUTCOME);
  const withoutBestHour = setupStats(rows.filter((r) => String(new Date(r.ts + 330 * 60000).getUTCHours()) !== bestHour[0]), OUTCOME);
  const excludingFirstHour = setupStats(rows.filter((r) => { const h = new Date(r.ts + 330 * 60000).getUTCHours(); return h >= 10; }), OUTCOME);

  const all = setupStats(rows, OUTCOME);
  const treatments = {
    AS_IS: all,
    ONE_PER_5S_BUCKET: setupStats(onePerBucket(5000), OUTCOME),
    ONE_PER_60S_BUCKET: setupStats(onePerBucket(60000), OUTCOME),
    ONE_PER_300S_BUCKET: setupStats(onePerBucket(300000), OUTCOME),
    DROP_PILEUPS_GT5_PER_60S: setupStats(dropPileups(60000, 5), OUTCOME),
    ONE_PER_SYMBOL_SESSION: setupStats(onePerSymbolDay(), OUTCOME),
    WITHOUT_TOP_1PCT: withoutTop(0.01),
    WITHOUT_TOP_5PCT: withoutTop(0.05),
    WITHOUT_BEST_DAY: withoutBestDay,
    WITHOUT_BEST_HOUR: withoutBestHour,
    EXCLUDING_FIRST_HOUR: excludingFirstHour,
  };

  const report = {
    generatedAt: new Date().toISOString(), label: LABEL, evidence: EVIDENCE, readOnly: true,
    preRegistration: PREREG, outcome: OUTCOME,
    data: { days, ticks, perDayFires, episodes, fired, blockedCooldown },
    overlap,
    headline: {
      trades: all.trades, winRate: all.winRate, grossPF: all.grossPF, netPF: all.netPF,
      expectancyR: all.expectancyR, netExpectancyR: all.netExpectancyR,
      maxMFE: all.avgMFE, maxMAE: all.avgMAE, maxAdversePct: all.maxAdversePct,
      maxDrawdownRPerTrade: all.maxDrawdownRPerTrade, lateShare: all.lateShare,
      costSensitivity: all.costSensitivity,
      long: all.long, short: all.short,
    },
    byDay, byHour: byHourStats,
    concentration: { top1PctShareOfNetR: topShare(0.01), top5PctShareOfNetR: topShare(0.05) },
    treatments: Object.fromEntries(Object.entries(treatments).map(([k, v]) => [k, pick(v)])),
  };
  const outAbs = path.resolve(arg('out', path.join(TERMINAL_DIR, 's2-candidate-preregistered.json')));
  fs.mkdirSync(path.dirname(outAbs), { recursive: true });
  fs.writeFileSync(outAbs, JSON.stringify(report, null, 2));

  console.log('');
  console.log('=== ' + LABEL + ' ===');
  console.log('PRE-REGISTERED: meaningful extension |r20| >= ' + PREREG.MEANINGFUL_EXT + '% (FROZEN) · entry at event · fade');
  console.log('days ' + days.join(', ') + ' · ticks ' + ticks + ' · episodes ' + episodes + ' · fired ' + fired + ' · cooldown-blocked ' + blockedCooldown);
  console.log('');
  console.log('  AS-IS: n=' + all.trades + '  win=' + fpct(all.winRate) + '  grossPF=' + fpf(all.grossPF) + '  netPF=' + fpf(all.netPF) + '  expR=' + fnum(all.expectancyR) + '  netExpR=' + fnum(all.netExpectancyR));
  console.log('         MFE=' + fnum(all.avgMFE) + '  MAE=' + fnum(all.avgMAE) + '  maxAdv=' + fnum(all.maxAdversePct, 1) + '  DD/trade=' + fnum(all.maxDrawdownRPerTrade) + '  late=' + fpct(all.lateShare));
  console.log('         long n=' + all.long.trades + ' netExpR ' + fnum(all.long.netExpectancyR) + ' | short n=' + all.short.trades + ' netExpR ' + fnum(all.short.netExpectancyR));
  console.log('         cost: ' + all.costSensitivity.map((c) => c.costPct + '%=' + fnum(c.netExpectancyR)).join(' '));
  console.log('');
  console.log('  OVERLAP: entries ' + overlap.entries + ' · 5s buckets ' + overlap.distinctBuckets5s + ' · 60s buckets ' + overlap.distinctBuckets60s + ' · 300s buckets ' + overlap.distinctBuckets300s);
  console.log('           symbol-days ' + overlap.symbolDays + ' · symbols ' + overlap.symbols + ' · cluster60s median ' + overlap.medianCluster60s + ' p90 ' + overlap.p90Cluster60s + ' max ' + overlap.maxCluster60s + ' · share in >5 clusters ' + fpct(overlap.shareInBigClusters));
  console.log('');
  console.log('  TREATMENTS (netExpR / n):');
  for (const k of Object.keys(treatments)) console.log('    ' + k.padEnd(26) + fnum(treatments[k].netExpectancyR).padStart(8) + '  n=' + treatments[k].trades);
  console.log('');
  console.log('  PER-DAY: ' + Object.entries(byDay).map(([d, v]) => d.slice(5) + ' n' + v.trades + '/' + fnum(v.netExpectancyR)).join('  '));
  console.log('  PER-HOUR: ' + Object.entries(byHourStats).map(([h, v]) => h + 'h n' + v.trades + '/' + fnum(v.netExpectancyR)).join('  '));
  console.log('  CONCENTRATION: top1% of trades = ' + fpct(report.concentration.top1PctShareOfNetR) + ' of total netR · top5% = ' + fpct(report.concentration.top5PctShareOfNetR));
  console.log('');
  console.log('written: ' + path.relative(ROOT, outAbs));
  return report;
}

function short(rows) { return { trades: rows.length, winRate: rows.length ? rows.filter((r) => r.win).length / rows.length : null, netExpectancyR: rows.length ? rows.reduce((s, r) => s + r.netR, 0) / rows.length : null }; }
function pick(s) { return { trades: s.trades, winRate: s.winRate, grossPF: s.grossPF, netPF: s.netPF, expectancyR: s.expectancyR, netExpectancyR: s.netExpectancyR }; }
function fnum(x, d) { return x == null ? 'n/a' : Number(x).toFixed(d == null ? 3 : d); }
function fpct(x) { return x == null ? 'n/a' : (x * 100).toFixed(1) + '%'; }
function fpf(x) { return x == null ? 'n/a' : (isFinite(x) ? x.toFixed(2) : 'inf'); }

if (require.main === module) main().catch((e) => { console.error(e); process.exit(1); });
module.exports = { main, PREREG, LABEL };
