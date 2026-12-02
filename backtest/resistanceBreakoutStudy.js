'use strict';

/**
 * backtest/resistanceBreakoutStudy.js — an HONEST simulator for the two files that are now
 * the only live strategy in strategies/mine/:
 *
 *   strategies/mine/resistanceBreakoutStrategy.js   (JavaScript engine)
 *   strategies/mine/resistance_breakout_v6.pine     (TradingView v6)
 *
 * WHY THIS FILE EXISTS
 * Those two files emit SIGNALS. Neither contains an exit, so a "win rate" cannot be read
 * off them at all. Every number in strategies/mine/README.md (65.11% win, PF 2.38, 10.8%
 * stop-outs) therefore has to come from a simulator like this one — the README does not
 * come with one. This is that simulator, written to the README's own rules, so the claim
 * can be checked instead of trusted.
 *
 * WHAT IT DOES NOT DO
 * It does not re-implement the entry logic. It imports the real class and calls the real
 * evaluateBreakout() on each session. Only the ENTRY/EXIT bracket lives here, because the
 * engine has none.
 *
 * VARIANTS (so every difference can be attributed to one cause)
 *   code    the JavaScript file exactly as written: enter on BREAKOUT_DETECTED or
 *           BREAKOUT_CONFIRMED, stop at signal.stopLoss, target at signal.target2.
 *   pine    the Pine file exactly as written: its isBreakoutDetected condition only.
 *   readme  the README's rule list on top of the code's detector: green-only, volume
 *           >= 1.8x, gap < 2%, the +3% surveillance exit, measured-move target.
 *
 * USAGE
 *   node backtest/resistanceBreakoutStudy.js
 *   node backtest/resistanceBreakoutStudy.js --variant=readme --from=2026-01-01
 *   node backtest/resistanceBreakoutStudy.js --variant=code --target=8 --surv=1
 *   node backtest/resistanceBreakoutStudy.js --grid
 */

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const Strategy = require('../strategies/mine/resistanceBreakoutStrategy');

const argv = process.argv.slice(2);
const arg = (name, dflt) => {
  const hit = argv.find((a) => a.startsWith('--' + name + '='));
  return hit ? hit.split('=').slice(1).join('=') : dflt;
};

const DAILY_DIR = path.join(ROOT, 'data', 'ohlcv_3y');
const UNIVERSE = path.join(ROOT, 'data', 'universe_filtered.json');
const COST_BPS = Number(arg('cost', 41.56));       // the README's own Zerodha/NSE delivery toll
const MAX_HOLD = Number(arg('hold', 30));
const MAX_SYMBOLS = Number(arg('symbols', 0)) || 0;
const FROM = String(arg('from', '')).trim();
const TO = String(arg('to', '')).trim();
const TARGET_MODE = String(arg('target', 'measured')).trim(); // measured | <pct>
const COOLDOWN = Number(arg('cooldown', 5)) || 5;

// ---------------------------------------------------------------------------
// data
// ---------------------------------------------------------------------------
function readSessions(file) {
  let raw;
  try { raw = JSON.parse(fs.readFileSync(file, 'utf8')); } catch (_) { return null; }
  const candles = raw && raw.candles;
  if (!Array.isArray(candles) || candles.length < 60) return null;
  const out = [];
  for (const c of candles) {
    const o = Number(c[1]), h = Number(c[2]), l = Number(c[3]), cl = Number(c[4]), v = Number(c[5]);
    if (![o, h, l, cl].every((x) => isFinite(x) && x > 0)) continue;
    out.push({ date: String(c[0]).slice(0, 10), open: o, high: h, low: l, close: cl, volume: isFinite(v) ? v : 0 });
  }
  return out.length >= 60 ? out : null;
}

/**
 * The class reads bar.volSMA20 and bar.ema200. Both are standard, both are causal here:
 * the value stored on bar i uses bars 0..i only.
 */
function enrich(sessions) {
  const n = sessions.length;
  let volSum = 0;
  for (let i = 0; i < n; i++) {
    volSum += sessions[i].volume;
    if (i >= 20) volSum -= sessions[i - 20].volume;
    sessions[i].volSMA20 = i >= 19 ? volSum / 20 : 0;
  }
  const k200 = 2 / 201;
  const k20 = 2 / 21;
  let ema200 = sessions[0].close;
  let ema20 = sessions[0].close;
  for (let i = 0; i < n; i++) {
    ema200 = i === 0 ? sessions[i].close : (sessions[i].close - ema200) * k200 + ema200;
    ema20 = i === 0 ? sessions[i].close : (sessions[i].close - ema20) * k20 + ema20;
    sessions[i].ema200 = ema200;
    sessions[i].ema20 = ema20;
    // turnover in crore (1 Cr = 1e7 rupees) — the v2 engine gates the universe on it
    sessions[i].turnoverCr = (sessions[i].close * sessions[i].volume) / 1e7;
  }
  // simple ATR14 and its own rolling mean, both causal
  let prevClose = sessions[0].close;
  const trs = [];
  for (let i = 0; i < n; i++) {
    const b = sessions[i];
    const tr = Math.max(b.high - b.low, Math.abs(b.high - prevClose), Math.abs(b.low - prevClose));
    trs.push(tr);
    prevClose = b.close;
    let sum = 0;
    let cnt = 0;
    for (let j = Math.max(0, i - 13); j <= i; j++) { sum += trs[j]; cnt++; }
    b.atr14 = sum / cnt;
  }
  return sessions;
}

// ---------------------------------------------------------------------------
// the Pine file's own detection, reproduced exactly (it is the ONLY thing that file does)
// ---------------------------------------------------------------------------
function pineDetect(bars, i, lookback = 45) {
  if (i < lookback + 1) return false;
  const cur = bars[i];
  const ceil = bars[i - 1].high;
  let ceil45 = -Infinity;
  let floor45 = Infinity;
  for (let j = i - lookback; j <= i - 1; j++) {
    if (bars[j].high > ceil45) ceil45 = bars[j].high;
    if (bars[j].low < floor45) floor45 = bars[j].low;
  }
  const baseDepth = (ceil45 - floor45) / (floor45 > 0 ? floor45 : 1);
  const isValidBase = baseDepth >= 0.04 && baseDepth <= 0.18;
  const range = Math.max(cur.high - cur.low, 1e-4);
  const closeLoc = (cur.close - cur.low) / range;
  const upperWickPct = (cur.high - Math.max(cur.open, cur.close)) / range;
  const isGreen = cur.close > cur.open;
  return Boolean(
    isValidBase && isGreen &&
    cur.close >= ceil45 * 1.002 &&
    upperWickPct <= 0.28 &&
    closeLoc >= 0.65 &&
    bars[i - 1].close <= ceil45 * 1.005
  );
}

// ---------------------------------------------------------------------------
// exit bracket — the piece neither file contains
// ---------------------------------------------------------------------------
function isDoji(b) {
  const body = Math.abs(b.close - b.open) / b.close;
  return body <= 0.0035;
}
function isShootingStar(b) {
  const range = Math.max(b.high - b.low, 1e-4);
  return (b.high - Math.max(b.open, b.close)) / range >= 0.50;
}

function simulate(bars, entryIdx, entryPx, stopPx, targetPx, opts) {
  const risk = entryPx - stopPx;
  if (!(risk > 0)) return { rejected: 'BAD_RISK' };
  const target = targetPx == null ? null : targetPx;
  let armed = false;
  const hold = (opts && opts.hold) || MAX_HOLD;
  const end = Math.min(bars.length - 1, entryIdx + hold);

  for (let i = entryIdx; i <= end; i++) {
    const b = bars[i];

    // adverse before favourable: an intrabar stop fills before a limit that would help us
    if (b.low <= stopPx) {
      return { exitIdx: i, exitPx: stopPx, outcome: 'STOP', sessionsHeld: i - entryIdx + 1 };
    }
    if (target != null && b.high >= target) {
      return { exitIdx: i, exitPx: target, outcome: 'TARGET', sessionsHeld: i - entryIdx + 1 };
    }

    // the README's +3% Active Surveillance rule (only when asked for)
    if (opts.surv) {
      if (!armed && b.high >= entryPx * 1.03) armed = true;
      if (armed && i > entryIdx) {
        const prev = bars[i - 1];
        if (isDoji(b)) return { exitIdx: i, exitPx: b.close, outcome: 'SURV_DOJI', sessionsHeld: i - entryIdx + 1 };
        if (isShootingStar(b)) return { exitIdx: i, exitPx: b.close, outcome: 'SURV_STAR', sessionsHeld: i - entryIdx + 1 };
        if (b.close < prev.low) return { exitIdx: i, exitPx: b.close, outcome: 'SURV_BREAK', sessionsHeld: i - entryIdx + 1 };
      }
    }
  }
  const b = bars[end];
  return { exitIdx: end, exitPx: b.close, outcome: 'TIME', sessionsHeld: end - entryIdx + 1 };
}

// ---------------------------------------------------------------------------
// stats
// ---------------------------------------------------------------------------
function stats(trades, costBps) {
  const n = trades.length;
  if (!n) return { trades: 0 };
  let wins = 0;
  let grossWin = 0;
  let grossLoss = 0;
  let netR = 0;
  const byOutcome = {};
  const byStatus = {};
  let riskSum = 0;
  let pctSum = 0;
  for (const t of trades) {
    byOutcome[t.outcome] = (byOutcome[t.outcome] || 0) + 1;
    byStatus[t.status] = (byStatus[t.status] || 0) + 1;
    netR += t.netR;
    riskSum += t.riskPct;
    pctSum += t.grossPct;
    if (t.netR > 0) { wins++; grossWin += t.netR; } else grossLoss += -t.netR;
  }
  const months = new Set(trades.map((t) => t.entryDay.slice(0, 7)));
  return {
    trades: n,
    winRate: (wins / n) * 100,
    netR,
    avgR: netR / n,
    pf: grossLoss > 0 ? grossWin / grossLoss : Infinity,
    avgRiskPct: riskSum / n,
    avgPct: pctSum / n,
    byOutcome,
    byStatus,
    months: months.size,
    perMonth: n / Math.max(1, months.size),
    costBps,
  };
}

const f = (x, d = 2) => (Number.isFinite(x) ? x.toFixed(d) : 'inf');
const pad = (s, w) => String(s).padStart(w);
const lpad = (s, w) => String(s).padEnd(w);

function line(label, st) {
  if (!st.trades) return '  ' + lpad(label, 26) + 'no trades';
  const oc = Object.entries(st.byOutcome).sort((a, b) => b[1] - a[1]).map(([k, v]) => k + ':' + v).join(' ');
  return '  ' + lpad(label, 26) + pad(st.trades, 7) + pad(f(st.winRate, 1), 8) +
    pad(f(st.netR, 1), 9) + pad(f(st.avgR, 3), 8) + pad(f(st.pf, 2), 7) +
    pad(f(st.avgRiskPct, 2), 8) + pad(f(st.perMonth, 1), 8) + '  ' + oc;
}

function header() {
  return '  ' + lpad('variant / window', 26) + pad('trades', 7) + pad('win%', 8) +
    pad('netR', 9) + pad('avgR', 8) + pad('PF', 7) + pad('risk%', 8) + pad('tr/mo', 8) + '  outcomes';
}

// ---------------------------------------------------------------------------
// main
// ---------------------------------------------------------------------------
function main() {
  const uni = JSON.parse(fs.readFileSync(UNIVERSE, 'utf8')).stocks.map((s) => s.symbol);
  const symbols = MAX_SYMBOLS ? uni.slice(0, MAX_SYMBOLS) : uni;

  const data = [];
  for (const symbol of symbols) {
    const s = readSessions(path.join(DAILY_DIR, symbol + '.json'));
    if (s) data.push({ symbol, bars: enrich(s) });
  }
  const first = data[0].bars[0].date;
  const last = data[0].bars[data[0].bars.length - 1].date;

  console.log('='.repeat(112));
  console.log('RESISTANCE BREAKOUT — the two live files, measured');
  console.log('  universe   ' + data.length + ' symbols of ' + symbols.length + ' with daily history');
  console.log('  window     ' + first + ' .. ' + last);
  console.log('  cost       ' + COST_BPS + ' bps round trip (README\'s own Zerodha/NSE delivery toll in R)');
  console.log('  hold cap   ' + MAX_HOLD + ' sessions   cooldown ' + COOLDOWN + ' sessions   entry next-day open');
  console.log('  exits      the bracket NEITHER file contains — stop at the signal\'s own stopLoss,');
  console.log('             target at the measured move, ceil + (ceil-floor), or a fixed +8%,');
  console.log('             tested with and without the README\'s +3% surveillance rule');
  console.log('='.repeat(112));

  const runs = {};

  const variants = [
    { key: 'code · target=measured', v: 'code', tgt: 'measured', surv: false },
    { key: 'code · target=+8%', v: 'code', tgt: '8', surv: false },
    { key: 'code · +8% + surveillance', v: 'code', tgt: '8', surv: true },
    { key: 'pine · target=measured', v: 'pine', tgt: 'measured', surv: false },
    { key: 'pine · target=+8%', v: 'pine', tgt: '8', surv: false },
  ];

  console.log('\n' + header());
  for (const cfg of variants) {
    const r = runWith(cfg.v, data, cfg.tgt, { surv: cfg.surv });
    runs[cfg.key] = r;
    console.log(line(cfg.key, r.stats));
  }

  console.log('\nREADME RULE LIST, ADDED ONE AT A TIME (target +8%, code detector)\n');
  console.log(header());
  const ladder = [
    { key: '+ green breakout only', o: { green: true } },
    { key: '+ volume >= 1.8x', o: { green: true, minvol: 1.8 } },
    { key: '+ gap < 2%', o: { green: true, minvol: 1.8, gap: true } },
    { key: '+ surveillance exit', o: { green: true, minvol: 1.8, gap: true, surv: true } },
  ];
  for (const step of ladder) {
    const r = runWith('code', data, '8', step.o);
    console.log(line(step.key, r.stats));
  }

  // ---- the structural question: which stop can an 8% (or R-multiple) target survive? ----
  console.log('\nSTOP FAMILY x TARGET — profit factor, all years / 2026 only (code detector, +8% // measured)\n');
  const stopModes = ['floor-buffer', 'floor', 'cap8', 'cap5', 'atr2', 'atr15', 'swing'];
  const targets = ['measured', '8', 'R2', 'R3'];
  console.log('  ' + lpad('stop', 14) + pad('risk%', 7) + targets.map((t) => pad(t, 17)).join(''));
  for (const sm of stopModes) {
    let riskPct = 0;
    let n = 0;
    const cells = [];
    for (const tg of targets) {
      const r = runWith('code', data, tg, { stopMode: sm });
      if (!r.stats.trades) { cells.push(pad('-', 17)); continue; }
      riskPct += r.stats.avgRiskPct * r.stats.trades; n += r.stats.trades;
      const y = stats(r.trades.filter((t) => t.entryDay >= '2026-01-01'), COST_BPS);
      cells.push(pad(f(r.stats.pf, 2) + '/' + (y.trades ? f(y.pf, 2) : '-') +
        ' n' + r.stats.trades, 17));
    }
    console.log('  ' + lpad(sm, 14) + pad(n ? f(riskPct / n, 1) : '-', 7) + cells.join(''));
  }

  // ---- does the 3-touch ceiling rule earn its keep? ----
  console.log('\nDOES THE 3-TOUCH CEILING RULE EARN ITS KEEP? (stop floor-buffer, targets measured/+8%)\n');
  console.log(header());
  for (const t of [1, 2, 3]) {
    for (const tg of ['measured', '8']) {
      const r = runWith('code', data, tg, { stratConfig: { minCeilingTouches: t } });
      console.log(line('touches>=' + t + ' · target=' + tg, r.stats));
    }
  }

  // ---- this year, alone ----
  console.log('\nTHIS YEAR (2026-01-01 .. ' + last + '), cost ' + COST_BPS + ' bps\n');
  console.log(header());
  const in2026 = (t) => t.entryDay >= '2026-01-01';
  for (const cfg of variants) {
    console.log(line(cfg.key, stats(runs[cfg.key].trades.filter(in2026), COST_BPS)));
  }

  // ---- which half of the market it is losing in ----
  console.log('\nBY YEAR (code detector, target +8%)\n');
  console.log(header());
  const base = runs['code · target=+8%'].trades;
  const years = [...new Set(base.map((t) => t.entryDay.slice(0, 4)))].sort();
  for (const y of years) {
    console.log(line(y, stats(base.filter((t) => t.entryDay.startsWith(y)), COST_BPS)));
  }

  // ---- gates ----
  const r0 = runs['code · target=+8%'];
  console.log('\nWHY SIGNALS DISAPPEAR (code detector, target +8%)\n');
  console.log('  refused: ' + (Object.entries(r0.gates).map(([k, v]) => k + ':' + v).join('  ') || 'none'));

  const st = runs['code · target=+8%'].stats;
  console.log('\nwhere the exits land: ' +
    Object.entries(st.byOutcome).sort((a, b) => b[1] - a[1]).map(([k, v]) => k + ':' + v + ' (' + f(v / st.trades * 100, 1) + '%)').join('  '));
  console.log('which stage fired:    ' +
    Object.entries(st.byStatus).sort((a, b) => b[1] - a[1]).map(([k, v]) => k + ':' + v).join('  '));
  console.log('average stop width:   ' + f(st.avgRiskPct, 2) + '% of price  (a +8% target is ' + f(8 / st.avgRiskPct, 2) + 'R)');
  console.log('');
}

/**
 * The index regime, supplied by the caller as a set of dates on which the index closed above
 * its own 50-session EMA. Long breakouts should not be taken while the market is falling;
 * this is the one gate earlier work on this repo found to matter, so it is measured here.
 */
let REGIME_UP = null;
function setRegime(set) { REGIME_UP = set; }
function inUptrend(day) { return REGIME_UP ? REGIME_UP.has(day) : true; }

/**
 * The index candle the v2 engine wants: {close, ema50}. NIFTYBEES is the ETF proxy already
 * used elsewhere in this repo for NIFTY.
 */
let NIFTY = null;
function setNiftyIndex(map) { NIFTY = map; }
function niftyAt(day) { return NIFTY ? NIFTY.get(day) || null : null; }

function atr14(bars, i, period = 14) {
  let sum = 0;
  let n = 0;
  for (let j = Math.max(1, i - period + 1); j <= i; j++) {
    const t = Math.max(
      bars[j].high - bars[j].low,
      Math.abs(bars[j].high - bars[j - 1].close),
      Math.abs(bars[j].low - bars[j - 1].close)
    );
    sum += t; n++;
  }
  return n ? sum / n : (bars[i].high - bars[i].low);
}

/**
 * The runner. Every configuration choice is passed in, so a grid is measured in one pass
 * against one loaded copy of the strategy module.
 */
function runWith(variant, data, targetMode, o) {
  // the touch requirement and base bounds are constructor config, so lowering them is
  // measured through the same detector rather than through a re-derivation of it
  const strat = new Strategy(o.stratConfig || {});
  const trades = [];
  const gates = { fake: 0, redBar: 0, weakVolume: 0, wrongGap: 0 };

  for (const { symbol, bars } of data) {
    let busyUntil = -1;
    let lastSignal = -99;

    for (let i = 46; i < bars.length - 1; i++) {
      const day = bars[i].date;
      if (FROM && day < FROM) continue;
      if (TO && day > TO) continue;
      if (i <= busyUntil) continue;
      if (i - lastSignal < COOLDOWN) continue;

      let sig = null;
      let ok = false;

      if (variant === 'pine') {
        ok = pineDetect(bars, i, 45);
        if (ok) {
          let floor = Infinity;
          for (let j = i - 45; j <= i - 1; j++) if (bars[j].low < floor) floor = bars[j].low;
          sig = {
            status: 'BREAKOUT_DETECTED',
            stopLoss: floor * 0.985,
            target2: bars[i].close + (bars[i].close - floor),
          };
        }
      } else {
        // v1 returned {status, stopLoss, target2}. v2 returns {score, classification,
        // execution:{initialStopLoss, target1, ...}} and has no status field, so the shape is
        // detected rather than assumed — the file changed under this harness once already.
        sig = strat.evaluateBreakout(bars, i, o.niftyGate ? niftyAt(day) : null);
        if (!sig) continue;
        ok = sig.status
          ? (sig.status === 'BREAKOUT_DETECTED' || sig.status === 'BREAKOUT_CONFIRMED')
          : true;
        if (sig.status === 'FAKE_BREAKOUT') { gates.fake++; ok = false; }
      }
      if (!ok || !sig) continue;

      if (o.green && bars[i].close <= bars[i].open) { gates.redBar++; continue; }
      if (o.minvol != null) {
        const vr = bars[i].volSMA20 > 0 ? bars[i].volume / bars[i].volSMA20 : 0;
        if (vr < o.minvol) { gates.weakVolume++; continue; }
      }
      if (o.gap) {
        const gap = (bars[i].open - bars[i - 1].close) / bars[i - 1].close;
        if (gap >= 0.02) { gates.wrongGap++; continue; }
      }

      // ---- regime gate: is the index itself in an uptrend? measured, not assumed ----
      if (o.regime && !inUptrend(day)) { gates.regime = (gates.regime || 0) + 1; continue; }

      // ---- entry timing. This is the knob the audit could not test, and the one that decides
      // whether you are buying the pivot or an extended close. A limit at the ceiling is the
      // throwback fill that 55-65% of breakouts offer; it is also a lower price than the next
      // open, which improves the payoff without touching the stop.
      const entryMode = o.entryMode || 'next-open';
      const ceil = sig.ceilingResistance != null ? sig.ceilingResistance : bars[i].close;
      let entryIdx = i + 1;
      let entryPx = bars[entryIdx].open;

      if (entryMode === 'limit' || entryMode === 'limit-close' || entryMode === 'retest') {
        const wait = o.waitBars || 5;
        let filled = -1;
        for (let j = i + 1; j <= Math.min(bars.length - 2, i + wait); j++) {
          if (bars[j].low <= ceil) {
            if (entryMode === 'limit-close' && bars[j].close < ceil) continue;
            if (entryMode === 'retest' && bars[j].close < ceil) continue;
            filled = j;
            break;
          }
        }
        if (filled < 0) { gates.noFill = (gates.noFill || 0) + 1; continue; }
        if (entryMode === 'retest') {
          // HONEST fill: the bar that touches the ceiling and closes back above it is only
          // known at ITS close, so the order goes in for the next session's open. 'limit-close'
          // buys at the ceiling on that same bar, which uses end-of-bar information to price
          // the fill and is therefore optimistic.
          if (filled + 1 > bars.length - 2) { gates.noFill = (gates.noFill || 0) + 1; continue; }
          entryIdx = filled + 1;
          entryPx = bars[filled + 1].open;
        } else {
          entryIdx = filled;
          entryPx = Math.min(ceil, bars[filled].open > ceil ? ceil : bars[filled].open);
        }
      }

      // ---- stop family. The file hardcodes floor*0.985; the evidence says that is 15%+ of
      // price, which a +8% target cannot pay for. Each alternative is measured, not assumed.
      let stopPx = sig.stopLoss != null ? sig.stopLoss
        : (sig.execution && sig.execution.initialStopLoss);
      const mode = o.stopMode || 'signal';
      // 'signal' keeps whatever the engine itself declares (v2: max(candle low, entry - 1 ATR))
      if (mode === 'floor') stopPx = sig.baseFloor != null ? sig.baseFloor : sig.stopLoss;
      if (mode === 'cap8') stopPx = Math.max(sig.stopLoss, entryPx * 0.92);
      if (mode === 'cap5') stopPx = Math.max(sig.stopLoss, entryPx * 0.95);
      if (mode === 'atr2') stopPx = entryPx - 2 * atr14(bars, i);
      if (mode === 'atr15') stopPx = entryPx - 1.5 * atr14(bars, i);
      if (mode === 'swing') {
        let lo = Infinity;
        for (let j = Math.max(0, i - 9); j <= i; j++) if (bars[j].low < lo) lo = bars[j].low;
        stopPx = lo;
      }
      // the FINAL CONTRACTION low: the tightest pullback low just before the break, which is
      // where the pattern's invalidation actually sits (the research's own stop, not the base)
      if (mode === 'contraction' || mode === 'contraction-cap8') {
        let lo = Infinity;
        for (let j = Math.max(0, i - 4); j <= i - 1; j++) if (bars[j].low < lo) lo = bars[j].low;
        stopPx = lo;
        if (mode === 'contraction-cap8') stopPx = Math.max(stopPx, entryPx * 0.92);
      }
      if (!(entryPx > stopPx)) continue;

      const riskPx = entryPx - stopPx;

      // A stop that sits essentially ON the entry price normalises R into nonsense: a 0.05%
      // risk turns an ordinary 8% move into +160R and a normal cost into -8R. Those trades are
      // not tradeable at any position size, and they dominate the mean. backtest/dailySwing.js
      // already refuses anything under 0.5% risk for the same reason.
      const minRiskPct = o.minRiskPct == null ? 0 : o.minRiskPct;
      if (minRiskPct > 0 && (riskPx / entryPx) * 100 < minRiskPct) {
        gates.riskTooSmall = (gates.riskTooSmall || 0) + 1;
        continue;
      }
      // and a stop closer than a fraction of the ATR is inside the day's own noise
      if (o.minRiskATR && riskPx < o.minRiskATR * atr14(bars, i)) {
        gates.noiseStop = (gates.noiseStop || 0) + 1;
        continue;
      }
      const height = (sig.ceilingResistance != null && sig.baseFloor != null)
        ? sig.ceilingResistance - sig.baseFloor : riskPx;
      let targetPx;
      if (targetMode === 'measured') targetPx = sig.target2 != null ? sig.target2 : (entryPx + height);
      else if (targetMode === 'signalT1' && sig.execution && sig.execution.target1 != null) targetPx = sig.execution.target1;
      else if (targetMode === 'time') targetPx = null;
      else if (/^R/.test(targetMode)) targetPx = entryPx + Number(targetMode.slice(1)) * riskPx;
      else if (/^H/.test(targetMode)) targetPx = entryPx + Number(targetMode.slice(1)) * height;
      else targetPx = entryPx * (1 + Number(targetMode) / 100);
      const out = simulate(bars, entryIdx, entryPx, stopPx, targetPx, { surv: Boolean(o.surv), hold: o.hold });
      if (out.rejected) continue;

      const risk = entryPx - stopPx;
      const grossR = (out.exitPx - entryPx) / risk;
      const costR = (COST_BPS / 10000) * (entryPx / risk);
      // Does this trade exist ONLY because the engine read tomorrow's close? v2 awards its
      // sixth score point for `nextBar.close >= ceiling`, which is not knowable at decision
      // time. A score of exactly 7 that only clears the >=7 gate with that point is a trade
      // the live system could not have taken.
      const lookahead = Boolean(
        sig.score == null ? false :
          (sig.score === 7 && bars[i + 1] && sig.ceilingResistance != null &&
            bars[i + 1].close >= sig.ceilingResistance));

      trades.push({
        symbol,
        decisionDay: day,
        entryDay: bars[entryIdx].date,
        status: sig.status || sig.classification,
        score: sig.score,
        lookahead,
        entryPx,
        stopPx,
        targetPx,
        exitPx: out.exitPx,
        riskPct: (risk / entryPx) * 100,
        grossPct: ((out.exitPx - entryPx) / entryPx) * 100,
        outcome: out.outcome,
        sessionsHeld: out.sessionsHeld,
        netR: grossR - costR,
      });

      lastSignal = i;
      busyUntil = Math.min(bars.length - 1, entryIdx + out.sessionsHeld - 1);
    }
  }
  return { trades, gates, stats: stats(trades, COST_BPS) };
}

if (require.main === module) main();

module.exports = { readSessions, enrich, pineDetect, simulate, stats, runWith, atr14, setRegime, setNiftyIndex, niftyAt };

