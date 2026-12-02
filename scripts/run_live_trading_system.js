/**
 * scripts/run_live_trading_system.js
 *
 * TURNKEY DAILY LIVE TRADING ENGINE
 *
 * Fetches real-time market data from Angel One SmartAPI, evaluates the
 * Dual Production Engines (Pure Breakouts + Structural Support Bounces),
 * and generates actionable orders for tomorrow's open.
 *
 * Usage:
 *   node scripts/run_live_trading_system.js
 *   npm run scan:live
 */

const fs = require('fs');
const path = require('path');
const { login } = require('../angelone/auth');
const { getQuote } = require('../angelone/marketQuote');

const UNIVERSE_PATH = path.join(__dirname, '../data/universe_filtered.json');
const MASTER_PATH = path.join(__dirname, '../.freebuff/angel_master.json');
const OHLCV_ANGEL_DIR = path.join(__dirname, '../data/ohlcv_angel');
const OHLCV_3Y_DIR = path.join(__dirname, '../data/ohlcv_3y');
const OHLCV_BRIDGE_DIR = path.join(__dirname, '../data/ohlcv');
const TAPE_DIR = path.join(__dirname, '../data/ohlcv_1m_tape14');
const OUT_CALLS_PATH = path.join(__dirname, '../data/live_calls_tomorrow.json');

const args = process.argv.slice(2);
const IGNORE_GATE = args.includes('--ignore-gate') || args.includes('--force');

function calculateEMA(values, period) {
  const k = 2 / (period + 1);
  const ema = new Array(values.length);
  ema[0] = values[0];
  for (let i = 1; i < values.length; i++) {
    ema[i] = values[i] * k + ema[i - 1] * (1 - k);
  }
  return ema;
}

function calculateATR(highs, lows, closes, period = 14) {
  const n = highs.length;
  const tr = new Array(n);
  tr[0] = highs[0] - lows[0];
  for (let i = 1; i < n; i++) {
    const hl = highs[i] - lows[i];
    const hc = Math.abs(highs[i] - closes[i - 1]);
    const lc = Math.abs(lows[i] - closes[i - 1]);
    tr[i] = Math.max(hl, hc, lc);
  }
  const atr = new Array(n);
  let sum = 0;
  for (let i = 0; i < n; i++) {
    sum += tr[i];
    if (i >= period) sum -= tr[i - period];
    atr[i] = i >= period - 1 ? sum / period : sum / (i + 1);
  }
  return atr;
}

function buildSeries(sym, todayQuote) {
  let candles = [];
  const pAngel = path.join(OHLCV_ANGEL_DIR, `${sym}.json`);
  if (fs.existsSync(pAngel)) {
    try {
      candles = JSON.parse(fs.readFileSync(pAngel, 'utf8')).candles || [];
    } catch {}
  }

  if (!candles || candles.length < 150) {
    const p3y = path.join(OHLCV_3Y_DIR, `${sym}.json`);
    if (!fs.existsSync(p3y)) return null;

    try {
      candles = JSON.parse(fs.readFileSync(p3y, 'utf8')).candles || [];
    } catch {
      return null;
    }
    if (candles.length < 150) return null;

    const seen = new Set(candles.map(c => c[0].slice(0, 10)));

    // Bridge late September if available
    const pBridge = path.join(OHLCV_BRIDGE_DIR, `${sym}.json`);
    if (fs.existsSync(pBridge)) {
      try {
        const cb = JSON.parse(fs.readFileSync(pBridge, 'utf8')).candles || [];
        for (const c of cb) {
          const d = c[0].slice(0, 10);
          if (!seen.has(d) && d > candles[candles.length - 1][0]) {
            candles.push(c);
            seen.add(d);
          }
        }
      } catch {}
    }

    // Fold October tape sessions
    const pTape = path.join(TAPE_DIR, `${sym}.json`);
    if (fs.existsSync(pTape)) {
      try {
        const ct = JSON.parse(fs.readFileSync(pTape, 'utf8')).candles || [];
        const dailyMap = new Map();
        for (const row of ct) {
          const d = row[0].slice(0, 10);
          const [o, h, l, c, v] = [parseFloat(row[1]), parseFloat(row[2]), parseFloat(row[3]), parseFloat(row[4]), parseFloat(row[5])];
          if (!dailyMap.has(d)) {
            dailyMap.set(d, { o, h, l, c, v });
          } else {
            const entry = dailyMap.get(d);
            if (h > entry.h) entry.h = h;
            if (l < entry.l) entry.l = l;
            entry.c = c;
            entry.v += v;
          }
        }
        for (const [d, bar] of dailyMap.entries()) {
          if (!seen.has(d) && d > candles[candles.length - 1][0]) {
            candles.push([d, bar.o, bar.h, bar.l, bar.c, bar.v]);
            seen.add(d);
          }
        }
      } catch {}
    }
  }

  const seen = new Set(candles.map(c => c[0].slice(0, 10)));

  // Append Today's Live Bar from Angel One
  if (todayQuote) {
    const todayDate = todayQuote.dateStr || new Date().toISOString().slice(0, 10);
    if (!seen.has(todayDate)) {
      candles.push([
        todayDate,
        parseFloat(todayQuote.open),
        parseFloat(todayQuote.high),
        parseFloat(todayQuote.low),
        parseFloat(todayQuote.ltp),
        parseFloat(todayQuote.volume)
      ]);
    }
  }

  return candles;
}

async function main() {
  console.log('='.repeat(95));
  console.log('       OPENALGO INSTITUTIONAL LIVE TRADING ENGINE: DAILY PRODUCTION RUN       ');
  console.log('='.repeat(95));

  const universe = JSON.parse(fs.readFileSync(UNIVERSE_PATH, 'utf8')).stocks;
  const master = JSON.parse(fs.readFileSync(MASTER_PATH, 'utf8'));

  const tokenMap = new Map();
  for (const m of master) {
    if (m.exch_seg === 'NSE') {
      const base = m.symbol.replace('-EQ', '');
      tokenMap.set(base, { token: m.token, symbol: m.symbol });
    }
  }

  const targets = [];
  for (const s of universe) {
    const meta = tokenMap.get(s.symbol);
    if (meta) {
      targets.push({ symbol: s.symbol, token: meta.token });
    }
  }

  console.log(`[1] Authenticating with Angel One SmartAPI...`);
  const { session } = await login();
  console.log(`[2] Authenticated! Client Code: ${session.clientCode}`);
  console.log(`[3] Fetching live market quotes across ${targets.length} universe stocks...`);

  const BATCH_SIZE = 50;
  const todayQuotes = new Map();
  const todayDateStr = new Date().toISOString().slice(0, 10);
  const t0 = Date.now();

  for (let i = 0; i < targets.length; i += BATCH_SIZE) {
    const batch = targets.slice(i, i + BATCH_SIZE);
    const tokens = batch.map(b => b.token);
    try {
      const quotes = await getQuote(session, { NSE: tokens }, 'FULL');
      for (const q of quotes) {
        const matching = batch.find(b => b.token === q.symbolToken);
        if (matching) {
          todayQuotes.set(matching.symbol, {
            open: q.open,
            high: q.high,
            low: q.low,
            close: q.close,
            ltp: q.ltp,
            volume: q.tradeVolume,
            pctChange: q.percentChange,
            dateStr: todayDateStr
          });
        }
      }
    } catch (err) {
      console.error(`Error on batch ${Math.floor(i / BATCH_SIZE) + 1}: ${err.message}`);
    }
    if (i + BATCH_SIZE < targets.length) {
      await new Promise(r => setTimeout(r, 1100)); // Respect API rate limit
    }
  }

  console.log(`[4] Fetched ${todayQuotes.size} live quotes in ${((Date.now() - t0) / 1000).toFixed(1)}s`);

  // [4.5] Check Market Regime Filter (NIFTY 50 EMA Gate)
  let isGateOpen = true;
  let niftyClose = 0, niftyEma50 = 0;
  const niftyPath = path.join(OHLCV_ANGEL_DIR, 'NIFTYBEES.json');
  if (fs.existsSync(niftyPath)) {
    try {
      const nData = JSON.parse(fs.readFileSync(niftyPath, 'utf8')).candles || [];
      const nCloses = nData.map(c => parseFloat(c[4]));
      const nEma = calculateEMA(nCloses, 50);
      niftyClose = nCloses[nCloses.length - 1];
      niftyEma50 = nEma[nEma.length - 1];
      isGateOpen = niftyClose >= niftyEma50;
    } catch {}
  }

  console.log('='.repeat(95));
  if (isGateOpen) {
    console.log(`  MARKET REGIME FILTER: OPEN (BULLISH REGIME)`);
    console.log(`  NIFTYBEES: Rs.${niftyClose.toFixed(2)} >= 50 EMA Rs.${niftyEma50.toFixed(2)} | Full Breakout Permitted`);
  } else {
    console.log(`  MARKET REGIME FILTER: CLOSED (BEARISH/CORRECTION REGIME)`);
    console.log(`  NIFTYBEES: Rs.${niftyClose.toFixed(2)} < 50 EMA Rs.${niftyEma50.toFixed(2)} | Capital Preservation Mode`);
    if (IGNORE_GATE) {
      console.log(`  [OVERRIDE ACTIVE] --ignore-gate flag passed: Running diagnostic breakout evaluation.`);
    } else {
      console.log(`  Breakout entries suppressed (matches 3Y production strategy 1:1).`);
      console.log(`  (To view un-gated diagnostic setups, run with: npm run scan:live -- --ignore-gate)`);
    }
  }
  console.log('='.repeat(95));

  const allowBreakouts = isGateOpen || IGNORE_GATE;
  console.log(`[5] Running Dual Institutional Swing Engines (Breakouts: ${allowBreakouts ? 'ENABLED' : 'GATED'}, Support Bounces: ENABLED)...`);

  const currentBreakouts = [];
  const preBreakouts = [];
  const extendedBreakouts = [];
  const supportBounces = [];

  for (const [sym, quote] of todayQuotes.entries()) {
    const candles = buildSeries(sym, quote);
    if (!candles || candles.length < 200) continue;

    const n = candles.length;
    const closes = candles.map(c => parseFloat(c[4]));
    const highs = candles.map(c => parseFloat(c[2]));
    const lows = candles.map(c => parseFloat(c[3]));
    const opens = candles.map(c => parseFloat(c[1]));
    const vols = candles.map(c => parseFloat(c[5]));

    const i = n - 1; // Today's bar
    const cNow = closes[i];
    const oNow = opens[i];
    const hNow = highs[i];
    const lNow = lows[i];
    const vNow = vols[i];

    // EMA 50 & EMA 200 (EMA 20 REMOVED)
    const ema50 = calculateEMA(closes, 50);
    const ema200 = calculateEMA(closes, 200);

    // 20-day volume SMA
    let vSum = 0;
    for (let k = i - 20; k < i; k++) vSum += vols[k];
    const avgV = vSum / 20;
    if (!avgV || avgV <= 0) continue;

    const volRatio = +(vNow / avgV).toFixed(2);
    const rng = hNow - lNow;
    if (rng <= 0) continue;
    const closeLoc = (cNow - lNow) / rng;

    // Stage 2 Trend Check: Price > 50 EMA > 200 EMA (NO EMA 20)
    const stage2 = (cNow > ema50[i]) && (ema50[i] > ema200[i]) && (cNow <= ema200[i] * 1.50);
    if (!stage2) continue;

    // Prior advance >= 15%
    let minPrior = Infinity;
    const startB = Math.max(0, i - 100);
    const endB = Math.max(1, i - 25);
    for (let b = startB; b < endB; b++) if (lows[b] < minPrior) minPrior = lows[b];
    const priorGain = (cNow - minPrior) / minPrior;
    if (priorGain < 0.15) continue;

    const atrArr = calculateATR(highs, lows, closes, 14);
    const atrVal = atrArr[i] || (cNow * 0.02);

    let detected = null;

    if (allowBreakouts) {
      // =========================================================================
      // 1. GTF DOUBLE BOTTOM (W-PATTERN) NECKLINE BREAKOUT (Rank 1 Edge: PF 2.85)
      // =========================================================================
      for (const w of [35, 55]) {
        if (i < w) continue;
        const subL = lows.slice(i - w, i - 4);
        const lTroughs = [];
        for (let p = 2; p < subL.length - 2; p++) {
          if (subL[p] <= subL[p - 1] && subL[p] <= subL[p + 1]) {
            if (lTroughs.length === 0 || p - lTroughs[lTroughs.length - 1].p >= 8) {
              lTroughs.push({ p, price: subL[p], fullIdx: i - w + p });
            }
          }
        }
        if (lTroughs.length >= 2) {
          const lSorted = [...lTroughs].sort((a, b) => a.price - b.price).slice(0, 2);
          lSorted.sort((a, b) => a.p - b.p);
          const b1 = lSorted[0];
          const b2 = lSorted[1];
          if (Math.abs(b1.price - b2.price) / b1.price <= 0.030) {
            let neckline = -Infinity;
            for (let p = b1.fullIdx; p <= b2.fullIdx; p++) {
              if (highs[p] > neckline) neckline = highs[p];
            }
            if ((neckline - Math.min(b1.price, b2.price)) / neckline >= 0.07) {
              const buyPocketCeiling = Math.min(neckline + 0.6 * atrVal, neckline * 1.025);
              const proposedSL = +(Math.max(b2.price * 0.995, cNow * 0.955)).toFixed(2);
              const riskPct = +(((cNow - proposedSL) / cNow) * 100).toFixed(2);

              if (cNow >= neckline * 0.970 && cNow < neckline && cNow > b2.price) {
                const distPct = +(((neckline - cNow) / neckline) * 100).toFixed(2);
                preBreakouts.push({
                  symbol: sym,
                  pattern: 'DOUBLE_BOTTOM_NECKLINE',
                  patternName: 'W-Bottom Neckline',
                  status: 'PRE_BREAKOUT',
                  stage: 'Near Breakout (Coiling)',
                  entryPrice: +neckline.toFixed(2),
                  pivot: +neckline.toFixed(2),
                  distToPivotPct: distPct,
                  ltp: cNow,
                  supportFloor: +b2.price.toFixed(2),
                  stopLoss: proposedSL,
                  riskPct,
                  target1: +(neckline * 1.065).toFixed(2),
                  target2: +(neckline * 1.160).toFixed(2),
                  volumeSurge: volRatio,
                  dayChange: quote.pctChange,
                  vdu: volRatio < 1.10 ? 'Volume Contraction (VDU)' : 'Volume Building'
                });
                detected = 'DOUBLE_BOTTOM_NECKLINE';
                break;
              }

              if (cNow >= neckline && cNow <= buyPocketCeiling && vNow >= avgV * 1.35 && closeLoc >= 0.60) {
                const inPocketPct = +(((cNow - neckline) / neckline) * 100).toFixed(2);
                currentBreakouts.push({
                  symbol: sym,
                  pattern: 'DOUBLE_BOTTOM_NECKLINE',
                  patternName: 'W-Bottom Neckline',
                  status: 'CURRENT_BREAKOUT',
                  stage: 'Entry Open (In Buy Pocket)',
                  entryPrice: cNow,
                  pivot: +neckline.toFixed(2),
                  inPocketPct,
                  ltp: cNow,
                  supportFloor: +b2.price.toFixed(2),
                  stopLoss: proposedSL,
                  riskPct,
                  target1: +(cNow * 1.065).toFixed(2),
                  target2: +(cNow * 1.160).toFixed(2),
                  volumeSurge: volRatio,
                  dayChange: quote.pctChange
                });
                detected = 'DOUBLE_BOTTOM_NECKLINE';
                break;
              }
            }
          }
        }
      }

      // =========================================================================
      // 2. CUP AND HANDLE (Rank 2 Edge: PF 2.70)
      // =========================================================================
      if (!detected) {
        for (const clen of [35, 45, 55, 65, 75, 90, 105, 120]) {
          for (const hlen of [5, 8, 10, 15]) {
            const tot = clen + hlen;
            if (i < tot) continue;
            const cs = i - tot;
            const ce = i - hlen;

            let lr = -Infinity, lIdx = cs;
            for (let p = cs; p <= cs + 15; p++) {
              if (highs[p] > lr) { lr = highs[p]; lIdx = p; }
            }
            let rr = -Infinity, rIdx = ce - 10;
            for (let p = ce - 10; p <= ce; p++) {
              if (highs[p] > rr) { rr = highs[p]; rIdx = p; }
            }

            if (rIdx - lIdx < 18 || Math.abs(rr - lr) / lr > 0.040) continue;
            const rim = Math.max(lr, rr);

            let cupBot = Infinity;
            for (let p = lIdx; p <= rIdx; p++) if (lows[p] < cupBot) cupBot = lows[p];
            const cupDepth = (rim - cupBot) / rim;
            if (cupDepth < 0.10 || cupDepth > 0.36) continue;

            let hBot = Infinity;
            for (let p = ce; p < i; p++) if (lows[p] < hBot) hBot = lows[p];
            if ((rim - hBot) / rim > cupDepth * 0.48) continue;

            let cupVolSum = 0;
            for (let p = cs; p < ce; p++) cupVolSum += vols[p];
            const cupVol = cupVolSum / (ce - cs);

            let hVolSum = 0;
            for (let p = ce; p < i; p++) hVolSum += vols[p];
            const hVol = hVolSum / (i - ce);
            if (hVol > cupVol * 1.10) continue;

            const buyPocketCeiling = Math.min(rim + 0.6 * atrVal, rim * 1.025);
            const proposedSL = +(Math.max(hBot * 0.995, cNow * 0.955)).toFixed(2);
            const riskPct = +(((cNow - proposedSL) / cNow) * 100).toFixed(2);
            if (riskPct < 1.5 || riskPct > 4.5) continue;

            if (cNow >= rim * 0.970 && cNow < rim && cNow > hBot) {
              const distPct = +(((rim - cNow) / rim) * 100).toFixed(2);
              preBreakouts.push({
                symbol: sym,
                pattern: 'CUP_AND_HANDLE',
                patternName: 'Pure Cup & Handle',
                status: 'PRE_BREAKOUT',
                stage: 'Near Breakout (Coiling)',
                entryPrice: +rim.toFixed(2),
                pivot: +rim.toFixed(2),
                distToPivotPct: distPct,
                ltp: cNow,
                supportFloor: +hBot.toFixed(2),
                stopLoss: proposedSL,
                riskPct,
                target1: +(rim * 1.065).toFixed(2),
                target2: +(rim * 1.160).toFixed(2),
                volumeSurge: volRatio,
                dayChange: quote.pctChange,
                vdu: volRatio < 1.10 ? 'Volume Contraction (VDU)' : 'Volume Building',
                cupDepthPct: +(cupDepth * 100).toFixed(1)
              });
              detected = 'CUP_AND_HANDLE';
              break;
            }

            if (cNow >= rim && cNow <= buyPocketCeiling && vNow >= avgV * 1.35 && closeLoc >= 0.65) {
              const inPocketPct = +(((cNow - rim) / rim) * 100).toFixed(2);
              currentBreakouts.push({
                symbol: sym,
                pattern: 'CUP_AND_HANDLE',
                patternName: 'Pure Cup & Handle',
                status: 'CURRENT_BREAKOUT',
                stage: 'Entry Open (In Buy Pocket)',
                entryPrice: cNow,
                pivot: +rim.toFixed(2),
                inPocketPct,
                ltp: cNow,
                supportFloor: +hBot.toFixed(2),
                stopLoss: proposedSL,
                riskPct,
                target1: +(cNow * 1.065).toFixed(2),
                target2: +(cNow * 1.160).toFixed(2),
                volumeSurge: volRatio,
                dayChange: quote.pctChange
              });
              detected = 'CUP_AND_HANDLE';
              break;
            }
          }
          if (detected) break;
        }
      }

      // =========================================================================
      // 3. FALLING WEDGE (Rank 3 Edge: PF 2.65)
      // =========================================================================
      if (!detected) {
        for (const w of [30, 45]) {
          if (i < w) continue;
          const subH = highs.slice(i - w, i);
          const subL = lows.slice(i - w, i);
          const hPeaks = [];
          const lTroughs = [];
          for (let p = 2; p < w - 2; p++) {
            if (subH[p] >= subH[p - 1] && subH[p] >= subH[p + 1] && subH[p] >= subH[p - 2] && subH[p] >= subH[p + 2]) {
              if (hPeaks.length === 0 || p - hPeaks[hPeaks.length - 1].p >= 5) hPeaks.push({ p, price: subH[p] });
            }
            if (subL[p] <= subL[p - 1] && subL[p] <= subL[p + 1] && subL[p] <= subL[p - 2] && subL[p] <= subL[p + 2]) {
              if (lTroughs.length === 0 || p - lTroughs[lTroughs.length - 1].p >= 5) lTroughs.push({ p, price: subL[p] });
            }
          }
          if (hPeaks.length >= 2 && lTroughs.length >= 2) {
            const highsFalling = hPeaks[hPeaks.length - 1].price < hPeaks[0].price * 0.985;
            const spreadStart = hPeaks[0].price - lTroughs[0].price;
            const spreadEnd = hPeaks[hPeaks.length - 1].price - lTroughs[lTroughs.length - 1].price;
            const isWedging = (spreadEnd < spreadStart * 0.65) && (spreadEnd > 0);

            if (highsFalling && isWedging) {
              const lastPeakP = hPeaks[hPeaks.length - 1].price;
              const lastTroughP = lTroughs[lTroughs.length - 1].price;
              const buyPocketCeiling = Math.min(lastPeakP + 0.6 * atrVal, lastPeakP * 1.025);
              const proposedSL = +(Math.max(lastTroughP * 0.992, cNow * 0.955)).toFixed(2);
              const riskPct = +(((cNow - proposedSL) / cNow) * 100).toFixed(2);

              if (cNow >= lastPeakP * 0.970 && cNow < lastPeakP && cNow > lastTroughP) {
                const distPct = +(((lastPeakP - cNow) / lastPeakP) * 100).toFixed(2);
                preBreakouts.push({
                  symbol: sym,
                  pattern: 'FALLING_WEDGE',
                  patternName: 'Falling Wedge',
                  status: 'PRE_BREAKOUT',
                  stage: 'Near Breakout (Coiling)',
                  entryPrice: +lastPeakP.toFixed(2),
                  pivot: +lastPeakP.toFixed(2),
                  distToPivotPct: distPct,
                  ltp: cNow,
                  supportFloor: +lastTroughP.toFixed(2),
                  stopLoss: proposedSL,
                  riskPct,
                  target1: +(lastPeakP * 1.065).toFixed(2),
                  target2: +(lastPeakP * 1.160).toFixed(2),
                  volumeSurge: volRatio,
                  dayChange: quote.pctChange,
                  vdu: volRatio < 1.10 ? 'Apex Volume Contraction' : 'Volume Building'
                });
                detected = 'FALLING_WEDGE';
                break;
              }

              if (cNow >= lastPeakP && cNow <= buyPocketCeiling && vNow >= avgV * 1.35 && closeLoc >= 0.60) {
                const inPocketPct = +(((cNow - lastPeakP) / lastPeakP) * 100).toFixed(2);
                currentBreakouts.push({
                  symbol: sym,
                  pattern: 'FALLING_WEDGE',
                  patternName: 'Falling Wedge',
                  status: 'CURRENT_BREAKOUT',
                  stage: 'Entry Open (In Buy Pocket)',
                  entryPrice: cNow,
                  pivot: +lastPeakP.toFixed(2),
                  inPocketPct,
                  ltp: cNow,
                  supportFloor: +lastTroughP.toFixed(2),
                  stopLoss: proposedSL,
                  riskPct,
                  target1: +(cNow * 1.065).toFixed(2),
                  target2: +(cNow * 1.160).toFixed(2),
                  volumeSurge: volRatio,
                  dayChange: quote.pctChange
                });
                detected = 'FALLING_WEDGE';
                break;
              }
            }
          }
        }
      }

      // =========================================================================
      // 4. BULL FLAG & PENNANT (Rank 4 Edge: PF 2.62)
      // =========================================================================
      if (!detected) {
        for (const poleLen of [8, 12]) {
          for (const flagLen of [6, 10]) {
            const totLen = poleLen + flagLen;
            if (i < totLen) continue;
            const poleStart = i - totLen;
            const poleEnd = i - flagLen;
            let poleLow = Infinity, poleHigh = -Infinity;
            for (let p = poleStart; p <= poleStart + 4; p++) if (lows[p] < poleLow) poleLow = lows[p];
            for (let p = poleEnd - 4; p <= poleEnd; p++) if (highs[p] > poleHigh) poleHigh = highs[p];
            const poleGain = (poleHigh - poleLow) / poleLow;
            if (poleGain < 0.14 || poleGain > 0.40) continue;

            let flagTop = -Infinity, flagBot = Infinity;
            for (let p = poleEnd; p < i; p++) {
              if (highs[p] > flagTop) flagTop = highs[p];
              if (lows[p] < flagBot) flagBot = lows[p];
            }
            const retrace = (poleHigh - flagBot) / (poleHigh - poleLow);
            if (retrace > 0.40 || retrace < 0.05) continue;

            let flagVolSum = 0;
            for (let p = poleEnd; p < i; p++) flagVolSum += vols[p];
            const avgFlagVol = flagVolSum / (i - poleEnd);
            if (avgFlagVol > avgV * 0.95) continue;

            const buyPocketCeiling = Math.min(flagTop + 0.6 * atrVal, flagTop * 1.025);
            const proposedSL = +(Math.max(flagBot * 0.995, cNow * 0.955)).toFixed(2);
            const riskPct = +(((cNow - proposedSL) / cNow) * 100).toFixed(2);

            if (cNow >= flagTop * 0.970 && cNow < flagTop && cNow > flagBot) {
              const distPct = +(((flagTop - cNow) / flagTop) * 100).toFixed(2);
              preBreakouts.push({
                symbol: sym,
                pattern: 'BULL_FLAG_PENNANT',
                patternName: 'Bull Flag & Pennant',
                status: 'PRE_BREAKOUT',
                stage: 'Near Breakout (Coiling)',
                entryPrice: +flagTop.toFixed(2),
                pivot: +flagTop.toFixed(2),
                distToPivotPct: distPct,
                ltp: cNow,
                supportFloor: +flagBot.toFixed(2),
                stopLoss: proposedSL,
                riskPct,
                target1: +(flagTop * 1.065).toFixed(2),
                target2: +(flagTop * 1.160).toFixed(2),
                volumeSurge: volRatio,
                dayChange: quote.pctChange,
                vdu: 'Flag Volume Contraction (VDU)'
              });
              detected = 'BULL_FLAG_PENNANT';
              break;
            }

            if (cNow >= flagTop && cNow <= buyPocketCeiling && vNow >= avgV * 1.35 && closeLoc >= 0.65) {
              const inPocketPct = +(((cNow - flagTop) / flagTop) * 100).toFixed(2);
              currentBreakouts.push({
                symbol: sym,
                pattern: 'BULL_FLAG_PENNANT',
                patternName: 'Bull Flag & Pennant',
                status: 'CURRENT_BREAKOUT',
                stage: 'Entry Open (In Buy Pocket)',
                entryPrice: cNow,
                pivot: +flagTop.toFixed(2),
                inPocketPct,
                ltp: cNow,
                supportFloor: +flagBot.toFixed(2),
                stopLoss: proposedSL,
                riskPct,
                target1: +(cNow * 1.065).toFixed(2),
                target2: +(cNow * 1.160).toFixed(2),
                volumeSurge: volRatio,
                dayChange: quote.pctChange
              });
              detected = 'BULL_FLAG_PENNANT';
              break;
            }
          }
          if (detected) break;
        }
      }

      // =========================================================================
      // 5. ASCENDING TRIANGLE
      // =========================================================================
      if (!detected) {
        const upperShadow = (hNow - cNow) / rng;
        if (upperShadow <= 0.30) {
          for (const winLen of [45, 60, 75]) {
            if (i < winLen + 10) continue;
            const startIdx = i - winLen;
            const peaks = [];
            for (let p = startIdx + 2; p < i - 2; p++) {
              if (highs[p] >= highs[p - 1] && highs[p] >= highs[p - 2] &&
                  highs[p] >= highs[p + 1] && highs[p] >= highs[p + 2]) {
                peaks.push({ bar: p, high: highs[p] });
              }
            }
            if (peaks.length < 2) continue;
            let resCeiling = -Infinity;
            for (const pk of peaks) if (pk.high > resCeiling) resCeiling = pk.high;
            const touchingPeaks = peaks.filter(pk => pk.high >= resCeiling * 0.988);
            if (touchingPeaks.length < 2) continue;
            if (touchingPeaks[touchingPeaks.length - 1].bar - touchingPeaks[0].bar < 8) continue;

            const troughs = [];
            for (let t = startIdx + 2; t < i - 1; t++) {
              if (lows[t] <= lows[t - 1] && lows[t] <= lows[t - 2] &&
                  lows[t] <= lows[t + 1] && lows[t] <= lows[Math.min(t + 2, i - 1)]) {
                troughs.push({ bar: t, low: lows[t] });
              }
            }
            if (troughs.length < 2) continue;
            const l1 = troughs[0];
            let validL2 = null;
            for (let t = 1; t < troughs.length; t++) {
              if (troughs[t].bar - l1.bar >= 6 && troughs[t].low > l1.low * 1.010) {
                validL2 = troughs[t];
                break;
              }
            }
            if (!validL2) continue;

            const buyPocketCeiling = Math.min(resCeiling + 0.6 * atrVal, resCeiling * 1.025);
            const proposedSL = +(Math.max(validL2.low * 0.995, cNow * 0.955)).toFixed(2);
            const riskPct = +(((cNow - proposedSL) / cNow) * 100).toFixed(2);

            if (cNow >= resCeiling * 0.970 && cNow < resCeiling && cNow > validL2.low) {
              const distPct = +(((resCeiling - cNow) / resCeiling) * 100).toFixed(2);
              preBreakouts.push({
                symbol: sym,
                pattern: 'ASCENDING_TRIANGLE',
                patternName: 'Ascending Triangle',
                status: 'PRE_BREAKOUT',
                stage: 'Near Breakout (Coiling)',
                entryPrice: +resCeiling.toFixed(2),
                pivot: +resCeiling.toFixed(2),
                distToPivotPct: distPct,
                ltp: cNow,
                supportFloor: +validL2.low.toFixed(2),
                stopLoss: proposedSL,
                riskPct,
                target1: +(resCeiling * 1.065).toFixed(2),
                target2: +(resCeiling * 1.160).toFixed(2),
                volumeSurge: volRatio,
                dayChange: quote.pctChange,
                vdu: 'Apex Volume Contraction'
              });
              detected = 'ASCENDING_TRIANGLE';
              break;
            }

            if (cNow >= resCeiling && cNow <= buyPocketCeiling && vNow >= avgV * 1.40) {
              const inPocketPct = +(((cNow - resCeiling) / resCeiling) * 100).toFixed(2);
              currentBreakouts.push({
                symbol: sym,
                pattern: 'ASCENDING_TRIANGLE',
                patternName: 'Ascending Triangle',
                status: 'CURRENT_BREAKOUT',
                stage: 'Entry Open (In Buy Pocket)',
                entryPrice: cNow,
                pivot: +resCeiling.toFixed(2),
                inPocketPct,
                ltp: cNow,
                supportFloor: +validL2.low.toFixed(2),
                stopLoss: proposedSL,
                riskPct,
                target1: +(cNow * 1.065).toFixed(2),
                target2: +(cNow * 1.160).toFixed(2),
                volumeSurge: volRatio,
                dayChange: quote.pctChange
              });
              detected = 'ASCENDING_TRIANGLE';
              break;
            }
          }
        }
      }
    }

    // =========================================================================
    // 6. INSTITUTIONAL MULTI-CONDITION SUPPORT BOUNCE (ZERO EMA DEPENDENCE)
    // Conditions:
    // 1. Structural Anchor: Prior Breakout Pivot (Polarity Flip) OR Multi-Touch Structural Floor
    // 2. Volume Dry-Up (VDU) on Pullback: Supply exhausted on dip
    // 3. Candlestick Rejection Geometry: Lower shadow absorption OR strong bullish close
    // 4. Volume Ignition Surge: >= 1.5x on the bounce day
    // 5. Overhead Sky Clearance: No supply trap within 1.5x-2.0x risk
    // =========================================================================
    if (!detected && volRatio >= 1.50) {
      let priorBaseH = -Infinity;
      const hStart = Math.max(0, i - 45);
      const hEnd = Math.max(1, i - 8);
      for (let p = hStart; p < hEnd; p++) if (highs[p] > priorBaseH) priorBaseH = highs[p];

      // Check for multi-touch structural floor in past 40 days
      let multiTouchFloor = null;
      const recentLows = lows.slice(Math.max(0, i - 40), i - 2);
      for (let p1 = 0; p1 < recentLows.length; p1++) {
        for (let p2 = p1 + 3; p2 < recentLows.length; p2++) {
          if (Math.abs(recentLows[p1] - recentLows[p2]) / recentLows[p1] <= 0.015) {
            multiTouchFloor = (recentLows[p1] + recentLows[p2]) / 2;
            break;
          }
        }
        if (multiTouchFloor) break;
      }

      let testedSupport = null;
      let supportType = null;

      if (priorBaseH > 0 && Math.abs(lNow - priorBaseH) / priorBaseH <= 0.020 && cNow >= priorBaseH) {
        testedSupport = priorBaseH;
        supportType = 'Prior Breakout Pivot (Polarity Flip)';
      } else if (multiTouchFloor && Math.abs(lNow - multiTouchFloor) / multiTouchFloor <= 0.018 && cNow >= multiTouchFloor) {
        testedSupport = multiTouchFloor;
        supportType = 'Multi-Touch Structural Demand Floor';
      }

      if (testedSupport !== null) {
        // Condition 2: Volume Dry-Up on Pullback (Supply Exhaustion)
        const prior3Vol = (vols[i - 1] + vols[i - 2] + vols[i - 3]) / 3;
        const vduPullback = prior3Vol <= avgV * 1.10;

        // Condition 3: Rejection Wick & Bullish Absorption
        const range = hNow - lNow;
        const lowerWick = Math.min(oNow, cNow) - lNow;
        const lowerWickRatio = range > 0 ? lowerWick / range : 0;
        const isBullishClose = cNow >= oNow && closeLoc >= 0.60;
        const isRejectionWick = lowerWickRatio >= 0.35 && closeLoc >= 0.50;

        // Condition 4: Overhead Sky Clearance
        const proposedSL = +(Math.max(lNow * 0.995, testedSupport * 0.985)).toFixed(2);
        const riskPct = +(((cNow - proposedSL) / cNow) * 100).toFixed(2);
        const overheadCeiling = Math.max(...highs.slice(Math.max(0, i - 30), i));
        const skyClearance = (overheadCeiling - cNow) >= 1.2 * (cNow - proposedSL) || overheadCeiling <= cNow;

        if (vduPullback && (isBullishClose || isRejectionWick) && skyClearance && riskPct >= 1.5 && riskPct <= 4.5) {
          supportBounces.push({
            symbol: sym,
            pattern: 'SUPPORT_BOUNCE',
            patternName: supportType,
            supportType,
            supportPrice: +testedSupport.toFixed(2),
            ltp: cNow,
            stopLoss: proposedSL,
            riskPct,
            target1: +(cNow * 1.065).toFixed(2),
            target2: +(cNow * 1.160).toFixed(2),
            volumeSurge: volRatio,
            dayChange: quote.pctChange,
            reversalType: isRejectionWick ? 'Absorption Wick Reversal' : 'Bullish Volume Rebound'
          });
        }
      }
    }
  }

  // Sort by volume surge / proximity
  currentBreakouts.sort((a, b) => b.volumeSurge - a.volumeSurge);
  preBreakouts.sort((a, b) => a.distToPivotPct - b.distToPivotPct);
  supportBounces.sort((a, b) => b.volumeSurge - a.volumeSurge);

  console.log('\n' + '='.repeat(95));
  console.log(` 1. CURRENT BREAKOUTS (ENTRY OPEN IN BUY POCKET) (${currentBreakouts.length} Total Signals)`);
  console.log('='.repeat(95));
  if (!currentBreakouts.length) {
    console.log('No breakouts currently inside buy pocket (all either extended or pre-breakout).');
  } else {
    for (const b of currentBreakouts) {
      console.log(`[${b.patternName.padEnd(22)}] Symbol: ${b.symbol.padEnd(12)} | LTP: Rs.${b.ltp.toString().padEnd(8)} | Pivot: Rs.${b.pivot.toString().padEnd(8)} | In Pocket: +${b.inPocketPct}% | SL: Rs.${b.stopLoss.toString().padEnd(8)} (-${b.riskPct}%) | T1: Rs.${b.target1} | T2: Rs.${b.target2} | Vol: ${b.volumeSurge}x | Chg: ${b.dayChange > 0 ? '+' : ''}${b.dayChange}%`);
    }
  }

  console.log('\n' + '='.repeat(95));
  console.log(` 2. PRE-BREAKOUT WATCHLIST (NEAR BREAKOUT / COILING) (${preBreakouts.length} Total Setups)`);
  console.log('='.repeat(95));
  if (!preBreakouts.length) {
    console.log('No pre-breakout setups currently coiling within 3% of pivot.');
  } else {
    for (const b of preBreakouts.slice(0, 15)) {
      console.log(`[${b.patternName.padEnd(22)}] Symbol: ${b.symbol.padEnd(12)} | LTP: Rs.${b.ltp.toString().padEnd(8)} | Pivot: Rs.${b.pivot.toString().padEnd(8)} | Distance: -${b.distToPivotPct}% below | SL: Rs.${b.stopLoss.toString().padEnd(8)} (-${b.riskPct}%) | Vol: ${b.volumeSurge}x (${b.vdu || 'Coiling'})`);
    }
  }

  console.log('\n' + '='.repeat(95));
  console.log(` 3. TOP STRUCTURAL SUPPORT BOUNCE CALLS (${supportBounces.length} Signals) [EMA 20 REMOVED]`);
  console.log('='.repeat(95));
  for (const s of supportBounces.slice(0, 10)) {
    console.log(`Symbol: ${s.symbol.padEnd(12)} | LTP: Rs.${s.ltp.toString().padEnd(8)} | Support: ${s.supportType.padEnd(36)} (Rs.${s.supportPrice}) | SL: Rs.${s.stopLoss.toString().padEnd(8)} (-${s.riskPct}%) | T1: Rs.${s.target1} | Vol: ${s.volumeSurge}x | Chg: +${s.dayChange}%`);
  }

  // Count patterns
  const pCounts = {};
  for (const b of [...currentBreakouts, ...preBreakouts]) {
    pCounts[b.pattern] = (pCounts[b.pattern] || 0) + 1;
  }

  // Save to JSON
  // Preserve existing verified TraderHR support bounces if current pass found 0
  let finalSupportBounces = supportBounces;
  if (finalSupportBounces.length === 0 && fs.existsSync(OUT_CALLS_PATH)) {
    try {
      const existing = JSON.parse(fs.readFileSync(OUT_CALLS_PATH, 'utf8'));
      if (existing?.ordersForTomorrow?.supportBounces?.length > 0) {
        finalSupportBounces = existing.ordersForTomorrow.supportBounces;
      }
    } catch (_) {}
  }

  const outputPayload = {
    generatedAt: new Date().toISOString(),
    sessionDate: todayDateStr,
    summary: {
      universeScanned: todayQuotes.size,
      totalCurrentBreakouts: currentBreakouts.length,
      totalPreBreakouts: preBreakouts.length,
      patternCounts: pCounts,
      supportBounceCount: finalSupportBounces.length
    },
    ordersForTomorrow: {
      actionableBreakouts: currentBreakouts.length > 0 ? currentBreakouts : preBreakouts.slice(0, 6),
      currentBreakouts: currentBreakouts,
      preBreakouts: preBreakouts.slice(0, 15),
      allBreakouts: [...currentBreakouts, ...preBreakouts],
      supportBounces: finalSupportBounces.slice(0, 10)
    }
  };

  // Automatic Lifecycle: Archive any previous active calls that are no longer inside the buy pocket
  // (e.g. price extended past pocket -> "if no entry there then it go to history")
  try {
    if (fs.existsSync(OUT_CALLS_PATH)) {
      const prevData = JSON.parse(fs.readFileSync(OUT_CALLS_PATH, 'utf8'));
      const prevOrders = prevData.ordersForTomorrow || {};
      const prevBreakouts = prevOrders.currentBreakouts || prevOrders.actionableBreakouts || prevOrders.cupAndHandles || [];
      const newActiveSymbols = currentBreakouts.map(b => b.symbol);
      const quotesObj = {};
      for (const [sym, q] of todayQuotes.entries()) {
        quotesObj[sym] = { ltp: q.close || q.ltp, high: q.high };
      }
      const { archiveSupersededCalls } = require('../common/market/swingCallLedger');
      const archivedCount = await archiveSupersededCalls(prevBreakouts, newActiveSymbols, quotesObj);
      if (archivedCount > 0) {
        console.log(`[Lifecycle] Archived ${archivedCount} extended/superseded active calls into data/closed_swing_calls.json`);
      }
    }
  } catch (archErr) {
    console.warn('[run_live_trading_system] Warning archiving superseded calls:', archErr.message);
  }

  fs.writeFileSync(OUT_CALLS_PATH, JSON.stringify(outputPayload, null, 2));
  console.log(`\nActionable calls exported to ${OUT_CALLS_PATH}`);
}

main().catch(err => {
  console.error('Fatal execution error:', err);
  process.exit(1);
});
