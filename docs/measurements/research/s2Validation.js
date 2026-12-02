'use strict';

/**
 * research/s2Validation.js — FROZEN validation harness for the S2 exhaustion/fade
 * candidate. NOT a strategy. No tunable parameter exists in this file.
 *
 * FROZEN HYPOTHESIS (identical constants to research/s2Candidate.js — do NOT edit)
 *   Extension state : r20 and r60 same-signed, both |.| >= 0.30%
 *   Meaningful      : |r20| >= 0.50%          <-- PRE-REGISTERED. FROZEN.
 *   Entry           : the tick where a NEW extension episode starts (at the event)
 *   Direction       : fade the extension (exhaustion, NOT continuation)
 *   One entry per continuous episode per symbol; 15s per-symbol cooldown
 *   Outcome         : horizons 30s/60s/2m/5m, primary 60s, risk 0.20%, cost 0.05%
 *
 * UNSEEN-SESSION GUARD
 *   The harness compares the requested sessions with the frozen DISCOVERY set.
 *   If every requested session was part of discovery, it reports
 *     status = 'SESSION_HELD_OUT (in-sample) — NOT out-of-sample validation'
 *   and never claims validation. If genuinely unseen tapes are supplied, it
 *   reports status = 'GENUINE OUT-OF-SAMPLE'.
 *
 *   node research/s2Validation.js [--days=YYYY-MM-DD,...] [--out=...]
 */

const fs = require('fs');
const path = require('path');
const readline = require('readline');
const crypto = require('crypto');

const { priceAt } = require('../strategies/roc/rocEngineV2');
const { createOutcomeTracker } = require('../strategies/roc/outcomeTracker');

const LABEL = 'S2 EXHAUSTION/FADE — FROZEN VALIDATION HARNESS (READ-ONLY)';

// ---- FROZEN: the exact pre-registered constants. Never tuned. ----
const PREREG = Object.freeze({
  EXT_MIN: 0.30,
  MEANINGFUL_EXT: 0.50,     // PRE-REGISTERED — FROZEN
  COOLDOWN_MS: 15000,
  IMP_MS: 60000, SHORT_MS: 10000, EXT_MS: 20000, HIST_MS: 180000, EXT_LOOK_MS: 60000,
});
const OUTCOME = { horizonsMs: [30000, 60000, 120000, 300000], primaryHorizonMs: 60000, riskPct: 0.20, costPct: 0.05, maxHoldMs: 300000, targetR: 1.0 };
const RISK = OUTCOME.riskPct, COST = OUTCOME.costPct;
const SLIPPAGE = [0, 0.02, 0.05, 0.10];                        // added to the round-trip cost
const COST_LEVELS = [0, 0.02, 0.05, 0.10, 0.20];               // cost-only sensitivity

// The sessions the hypothesis was developed on. Anything in here is IN-SAMPLE.
const DISCOVERY_DAYS = Object.freeze(['2026-09-28', '2026-09-29', '2026-09-30', '2026-10-01']);

// The frozen conclusion. This string does not change until genuine unseen sessions
// survive deduplication, cost and tail-removal checks.
const FROZEN_CONCLUSION = 'FROZEN RESEARCH HYPOTHESIS — NOT VALIDATED — NOT DEPLOYED';

// Content fingerprints of the discovery tapes, generated once with --gen-manifest.
// Used to prove a "new" session is not a copy/rename of a development session.
const MANIFEST_PATH = process.env.GB_S2_MANIFEST ? path.resolve(process.env.GB_S2_MANIFEST) : path.join(__dirname, 's2-discovery-manifest.json');

const ROOT = path.resolve(__dirname, '..');
const TAPE_DIR = process.env.GB_ORDERFLOW_DIR || path.join(ROOT, 'data', 'orderflow');
const TERMINAL_DIR = path.join(ROOT, 'data', 'terminal');
const argv = process.argv.slice(2);
const arg = (n, d) => { const h = argv.find((a) => a.startsWith('--' + n + '=')); return h ? h.split('=')[1] : d; };

function availableDays() { return fs.readdirSync(TAPE_DIR).map((f) => /^ticks-(\d{4}-\d{2}-\d{2})\.jsonl$/.exec(f)).filter(Boolean).map((m) => m[1]).sort(); }
function pct(a, b) { return ((a / b) - 1) * 100; }

function sha256File(p) {
  return new Promise((res, rej) => {
    const h = crypto.createHash('sha256');
    const s = fs.createReadStream(p);
    s.on('data', (d) => h.update(d));
    s.on('end', () => res(h.digest('hex')));
    s.on('error', rej);
  });
}

async function genManifest() {
  const tapes = {};
  for (const d of DISCOVERY_DAYS) {
    const file = path.join(TAPE_DIR, 'ticks-' + d + '.jsonl');
    if (!fs.existsSync(file)) { console.log('missing discovery tape ' + d); continue; }
    tapes[d] = { file: 'ticks-' + d + '.jsonl', size: fs.statSync(file).size, sha256: await sha256File(file) };
    console.log('fingerprinted ' + d + ' (' + tapes[d].size + ' bytes)');
  }
  fs.writeFileSync(MANIFEST_PATH, JSON.stringify({ generatedAt: new Date().toISOString(), discoveryDays: DISCOVERY_DAYS, tapes }, null, 2));
  console.log('wrote ' + path.relative(ROOT, MANIFEST_PATH));
}

/**
 * Classify requested sessions. A session is GENUINELY UNSEEN only if its DATE was
 * not part of discovery AND its CONTENT does not match any discovery tape. This
 * makes an accidental copy/rename (or a replay) impossible to mistake for new data.
 */
async function classifySessions(requested) {
  const manifest = fs.existsSync(MANIFEST_PATH) ? JSON.parse(fs.readFileSync(MANIFEST_PATH, 'utf8')) : null;
  const knownHashes = new Map();
  if (manifest) for (const [d, t] of Object.entries(manifest.tapes || {})) knownHashes.set(t.sha256, d);
  const per = {};
  for (const d of requested) {
    const file = path.join(TAPE_DIR, 'ticks-' + d + '.jsonl');
    const inDiscoveryDate = DISCOVERY_DAYS.includes(d);
    const row = { day: d, inDiscoveryDate, size: fs.statSync(file).size, replayPresent: fs.existsSync(path.join(TAPE_DIR, 'replay-' + d + '.jsonl')) };
    if (inDiscoveryDate) {
      row.klass = 'IN_SAMPLE';
    } else {
      row.sha256 = await sha256File(file);
      const dupOf = knownHashes.get(row.sha256);
      row.klass = dupOf ? 'DUPLICATE_CONTENT' : 'UNSEEN';
      if (dupOf) row.duplicateOf = dupOf;
    }
    per[d] = row;
  }
  const unseen = Object.values(per).filter((r) => r.klass === 'UNSEEN').map((r) => r.day);
  const dups = Object.values(per).filter((r) => r.klass === 'DUPLICATE_CONTENT');
  const inSample = Object.values(per).filter((r) => r.klass === 'IN_SAMPLE').map((r) => r.day);
  let status;
  if (dups.length && !unseen.length) status = 'BLOCKED — content duplicates a discovery tape (NOT independent)';
  else if (dups.length) status = 'BLOCKED — a requested session duplicates a discovery tape; remove it before validating';
  else if (unseen.length && inSample.length) status = 'MIXED — contains in-sample sessions; only the UNSEEN ones are out-of-sample';
  else if (unseen.length) status = 'GENUINE OUT-OF-SAMPLE';
  else if (!manifest) status = 'SESSION_HELD_OUT (in-sample) — no discovery manifest found (run --gen-manifest) — NOT validation';
  else status = 'SESSION_HELD_OUT (in-sample) — NOT out-of-sample validation: no unseen session tape exists';
  return { manifest: manifest ? true : false, per, unseen, dups: dups.map((r) => r.day + ' (dup of ' + r.duplicateOf + ')'), inSample, status };
}

async function collect(days) {
  const meta = new Map();
  let ticks = 0, episodes = 0, fired = 0, blocked = 0;
  const perDay = {};
  const rows = [];
  for (const day of days) {
    // FRESH per-session state — a session is an independent observation. No price
    // history, episode flag, cooldown or pending outcome may cross the day boundary:
    // a surviving overnight price fabricates an extension at the open (priceAt returns
    // the last tick <= target, including one from 15h earlier), and the per-session
    // numbers then depend on which other sessions were loaded. They did — 10-01 gave
    // n=2226 pooled vs n=2092 standalone before this reset.
    const tracker = createOutcomeTracker(OUTCOME);
    const state = new Map();
    const dc = perDay[day] = { ticks: 0, episodes: 0, fired: 0, blocked: 0 };
    const file = path.join(TAPE_DIR, 'ticks-' + day + '.jsonl');
    const rl = readline.createInterface({ input: fs.createReadStream(file), crlfDelay: Infinity });
    for await (const line of rl) {
      if (!line) continue;
      let t; try { t = JSON.parse(line); } catch (_) { continue; }
      const symbol = t.s; if (!symbol || !(t.p > 0)) continue;
      const ts = t.t, price = t.p; ticks += 1; dc.ticks += 1;
      let s = state.get(symbol);
      if (!s) { s = { hist: [], inEpisode: false, lastEntryTs: null }; state.set(symbol, s); }
      s.hist.push({ t: ts, p: price });
      if (s.hist.length > 2) { const floor = ts - PREREG.HIST_MS; let drop = 0; while (drop < s.hist.length - 1 && s.hist[drop].t < floor) drop += 1; if (drop) s.hist.splice(0, drop); }
      tracker.observe(symbol, price, ts);

      const p10 = priceAt(s.hist, ts - PREREG.SHORT_MS), p20 = priceAt(s.hist, ts - PREREG.EXT_MS), p60 = priceAt(s.hist, ts - PREREG.IMP_MS);
      if (!p10 || !p20 || !p60) continue;
      const r10 = pct(price, p10.p), r20 = pct(price, p20.p), r60 = pct(price, p60.p);
      const extDir = (r20 >= PREREG.EXT_MIN && r60 >= PREREG.EXT_MIN) ? 'UP' : (r20 <= -PREREG.EXT_MIN && r60 <= -PREREG.EXT_MIN) ? 'DOWN' : null;
      if (extDir == null) { s.inEpisode = false; continue; }
      if (s.inEpisode) continue;
      s.inEpisode = true; episodes += 1; dc.episodes += 1;
      if (!(Math.abs(r20) >= PREREG.MEANINGFUL_EXT)) continue;
      if (s.lastEntryTs != null && ts - s.lastEntryTs < PREREG.COOLDOWN_MS) { blocked += 1; dc.blocked += 1; continue; }
      const dir = extDir === 'UP' ? 'SELL' : 'BUY';
      tracker.register({ label: LABEL, hypothesis: 'REVERSAL', symbol, ts, time: null, ltp: price, direction: dir, display: dir === 'SELL' ? '🔴 SELL' : '🟢 BUY', roc10: r10, roc20: r20 });
      meta.set(symbol + '|' + ts, { symbol, ts, day, direction: dir, extMag: Math.abs(r20) });
      s.lastEntryTs = ts; fired += 1; dc.fired += 1;
    }
    for (const symbol of [...tracker.pending.keys()]) for (const p of (tracker.pending.get(symbol) || []).slice()) tracker.observe(symbol, p.entry, p.entryTs + tracker.config.maxHoldMs + 1);
    for (const o of tracker.finalized) rows.push(Object.assign({}, o, meta.get(o.symbol + '|' + o.ts) || {}));
  }
  // Deterministic row order (ts, then symbol). Settlement order and the order the
  // sessions were requested in must not change a single reported number.
  rows.sort((a, b) => a.ts - b.ts || (a.symbol < b.symbol ? -1 : a.symbol > b.symbol ? 1 : 0));
  return { rows, ticks, episodes, fired, blocked, perDay };
}

// ---- estimators ----
function stats(rows, costOverride) {
  const c = costOverride == null ? COST : costOverride;
  const n = rows.length;
  if (!n) return { n: 0, winRate: null, grossPF: null, netPF: null, expectancyR: null, netExpectancyR: null };
  let gp = 0, gl = 0, np = 0, nl = 0, sumR = 0, sumNet = 0;
  for (const r of rows) {
    const f = r.forwardPct, net = f - c;
    if (f > 0) gp += f; else gl -= f;
    if (net > 0) np += net; else nl -= net;
    sumR += f / RISK; sumNet += net / RISK;
  }
  return { n, winRate: rows.filter((r) => r.win).length / n, grossPF: gl ? gp / gl : (gp ? Infinity : null), netPF: nl ? np / nl : (np ? Infinity : null), expectancyR: sumR / n, netExpectancyR: sumNet / n };
}
function clusterMean(rows, ms) {
  const m = new Map();
  for (const r of rows) { const b = Math.floor(r.ts / ms); (m.get(b) || m.set(b, []).get(b)).push(r); }
  const means = [...m.values()].map((l) => l.reduce((s, r) => s + r.netR, 0) / l.length);
  return { buckets: m.size, meanOfMeans: means.length ? means.reduce((s, x) => s + x, 0) / means.length : null };
}
function onePerBucket(rows, ms) {
  // DETERMINISTIC selection (matches the pre-registered treatment): earliest ts,
  // then symbol. Insertion order is settlement order and must not be used.
  const m = new Map();
  const sorted = rows.slice().sort((a, b) => a.ts - b.ts || (a.symbol < b.symbol ? -1 : a.symbol > b.symbol ? 1 : 0));
  for (const r of sorted) { const b = Math.floor(r.ts / ms); if (!m.has(b)) m.set(b, r); }
  return [...m.values()];
}
function onePerSymbolSession(rows) {
  // DETERMINISTIC: earliest ts per symbol-session, never insertion order.
  const m = new Map();
  const sorted = rows.slice().sort((a, b) => a.ts - b.ts || (a.symbol < b.symbol ? -1 : a.symbol > b.symbol ? 1 : 0));
  for (const r of sorted) { const k = r.symbol + '|' + r.day; if (!m.has(k)) m.set(k, r); }
  return [...m.values()];
}
function dropTop(rows, frac) { const k = Math.max(1, Math.floor(rows.length * frac)); return rows.slice().sort((a, b) => b.netR - a.netR).slice(k); }

function dossier(rows) {
  const many = { raw: stats(rows) };
  many.one_per_60s = stats(onePerBucket(rows, 60000));
  many.one_per_300s = stats(onePerBucket(rows, 300000));
  many.one_per_symbol_session = stats(onePerSymbolSession(rows));
  many.without_top_1 = stats(dropTop(rows, 0.01));
  many.without_top_5 = stats(dropTop(rows, 0.05));
  many.without_top_10 = stats(dropTop(rows, 0.10));
  const cm60 = clusterMean(rows, 60000), cm300 = clusterMean(rows, 300000);
  const longRows = rows.filter((r) => r.direction === 'BUY'), shortRows = rows.filter((r) => r.direction === 'SELL');
  const byDay = {}; for (const r of rows) (byDay[r.day] = byDay[r.day] || []).push(r);
  const perDay = {};
  for (const d of Object.keys(byDay).sort()) perDay[d] = stats(byDay[d]);
  const sizes60 = [...new Set(rows.map((r) => Math.floor(r.ts / 60000)))].map((b) => rows.filter((r) => Math.floor(r.ts / 60000) === b).length);
  return {
    raw: many.raw,
    treatments: many,
    clusterMean60s: cm60,
    clusterMean300s: cm300,
    top10PctShare: (() => { const tot = rows.reduce((s, r) => s + r.netR, 0); const k = Math.max(1, Math.floor(rows.length * 0.10)); return tot ? rows.slice().sort((a, b) => b.netR - a.netR).slice(0, k).reduce((s, r) => s + r.netR, 0) / tot : null; })(),
    perDay, long: stats(longRows), short: stats(shortRows),
    costSensitivity: COST_LEVELS.map((c) => ({ costPct: c, netExpectancyR: stats(rows, c).netExpectancyR })),
    slippageSensitivity: SLIPPAGE.map((s) => ({ slippagePct: s, totalCostPct: COST + s, netExpectancyR: stats(rows, COST + s).netExpectancyR })),
    independent: {
      rawTrades: rows.length,
      buckets60s: cm60.buckets,
      buckets300s: cm300.buckets,
      symbolSessions: new Set(rows.map((r) => r.symbol + '|' + r.day)).size,
      symbols: new Set(rows.map((r) => r.symbol)).size,
      sessions: Object.keys(byDay).length,
      meanCluster60s: sizes60.length ? sizes60.reduce((a, b) => a + b, 0) / sizes60.length : null,
      maxCluster60s: sizes60.length ? Math.max(...sizes60) : null,
      inflationFactor: cm60.buckets ? rows.length / cm60.buckets : null,
    },
  };
}

async function main() {
  if (argv.includes('--gen-manifest')) { await genManifest(); return; }
  const avail = availableDays();
  const requested = arg('days', null) ? arg('days').split(',') : avail;
  const missing = requested.filter((d) => !fs.existsSync(path.join(TAPE_DIR, 'ticks-' + d + '.jsonl')));
  if (missing.length) { console.log('missing tapes: ' + missing.join(', ')); return; }
  const cls = await classifySessions(requested);
  const unseen = cls.unseen;
  const status = cls.status;

  // SINGLE pass over the tapes; per-session is derived from the same rows, so the
  // aggregate and the per-session numbers cannot diverge.
  const all = await collect(requested);
  const aggregate = Object.assign({ ticks: all.ticks, episodes: all.episodes, fired: all.fired, blocked: all.blocked }, dossier(all.rows));
  const per = {};
  for (const d of requested) {
    const dc = all.perDay[d] || { ticks: 0, episodes: 0, fired: 0, blocked: 0 };
    per[d] = Object.assign({}, dc, dossier(all.rows.filter((r) => r.day === d)));
  }

  const report = {
    generatedAt: new Date().toISOString(), label: LABEL, readOnly: true,
    status,
    frozenConclusion: FROZEN_CONCLUSION,
    sessionClassification: cls.per,
    unseenSessions: unseen,
    duplicateSessions: cls.dups,
    discoverySessions: DISCOVERY_DAYS,
    requestedSessions: requested,
    replayWarning: Object.values(cls.per).filter((r) => r.replayPresent && r.klass === 'UNSEEN').map((r) => r.day),
    preRegistration: PREREG, outcome: OUTCOME,
    hypothesis: 'exhaustion/fade of a meaningful extension, entered at the event; NOT continuation',
    aggregate,
    perSession: per,
  };
  const outAbs = path.resolve(arg('out', path.join(TERMINAL_DIR, 's2-validation.json')));
  fs.mkdirSync(path.dirname(outAbs), { recursive: true });
  fs.writeFileSync(outAbs, JSON.stringify(report, null, 2));

  console.log('');
  console.log('=== ' + LABEL + ' ===');
  console.log('CONCLUSION: ' + FROZEN_CONCLUSION);
  console.log('STATUS: ' + status);
  console.log('sessions: ' + requested.join(', '));
  if (cls.dups.length) console.log('DUPLICATE CONTENT (refused as independent): ' + cls.dups.join(', '));
  const replayWarn = Object.values(cls.per).filter((r) => r.replayPresent && r.klass === 'UNSEEN').map((r) => r.day);
  if (replayWarn.length) console.log('WARNING: a replay-*.jsonl exists for a requested unseen day: ' + replayWarn.join(', '));
  console.log('frozen rule: |r20| >= ' + PREREG.MEANINGFUL_EXT + '% (PRE-REGISTERED, unchanged) · fade · entry at event');
  console.log('');
  console.log('  INDEPENDENT OBSERVATIONS: raw ' + aggregate.independent.rawTrades + ' · 60s buckets ' + aggregate.independent.buckets60s + ' · 300s buckets ' + aggregate.independent.buckets300s + ' · symbol-sessions ' + aggregate.independent.symbolSessions + ' · inflation ' + fnum(aggregate.independent.inflationFactor, 2) + 'x');
  console.log('');
  console.log('  ESTIMATORS (netExpR / n):');
  const T = aggregate.treatments;
  const show = [['raw', T.raw], ['one_per_60s', T.one_per_60s], ['one_per_300s', T.one_per_300s], ['one_per_symbol_session', T.one_per_symbol_session], ['without_top_1%', T.without_top_1], ['without_top_5%', T.without_top_5], ['without_top_10%', T.without_top_10]];
  for (const [k, v] of show) console.log('    ' + k.padEnd(24) + fnum(v.netExpectancyR).padStart(8) + '  n=' + v.n + '  netPF=' + fpf(v.netPF));
  console.log('    cluster-mean 60s          ' + fnum(aggregate.clusterMean60s.meanOfMeans).padStart(8) + '  buckets=' + aggregate.clusterMean60s.buckets);
  console.log('    cluster-mean 300s         ' + fnum(aggregate.clusterMean300s.meanOfMeans).padStart(8) + '  buckets=' + aggregate.clusterMean300s.buckets);
  console.log('    top10% share of netR      ' + fpct(aggregate.top10PctShare));
  console.log('');
  console.log('  PER-SESSION (raw netExpR / n · one-per-60s netExpR / n):');
  for (const d of requested) console.log('    ' + d + '  ' + fnum(per[d].raw.netExpectancyR).padStart(8) + ' / n=' + String(per[d].raw.n).padEnd(6) + '   ' + fnum(per[d].treatments.one_per_60s.netExpectancyR).padStart(8) + ' / n=' + per[d].treatments.one_per_60s.n);
  console.log('');
  console.log('  LONG ' + fnum(aggregate.long.netExpectancyR) + ' (n=' + aggregate.long.n + ') | SHORT ' + fnum(aggregate.short.netExpectancyR) + ' (n=' + aggregate.short.n + ')');
  console.log('  COST: ' + aggregate.costSensitivity.map((c) => c.costPct + '%=' + fnum(c.netExpectancyR)).join(' '));
  console.log('  COST+SLIPPAGE: ' + aggregate.slippageSensitivity.map((s) => s.totalCostPct + '%=' + fnum(s.netExpectancyR)).join(' '));
  console.log('');
  console.log('written: ' + path.relative(ROOT, outAbs));
  return report;
}

function fnum(x, d) { return x == null ? 'n/a' : Number(x).toFixed(d == null ? 3 : d); }
function fpct(x) { return x == null ? 'n/a' : (x * 100).toFixed(1) + '%'; }
function fpf(x) { return x == null ? 'n/a' : (isFinite(x) ? x.toFixed(2) : 'inf'); }

if (require.main === module) main().catch((e) => { console.error(e); process.exit(1); });
module.exports = { main, PREREG, DISCOVERY_DAYS, LABEL, collect, dossier, classifySessions, genManifest, sha256File, availableDays, MANIFEST_PATH, TAPE_DIR, OUTCOME, COST_LEVELS, SLIPPAGE, COST, RISK };
