"use strict";

/**
 * strategies/mine/backtest.js
 * Authoritative Multi-Year Execution Engine (Version C Realistic Engine) (Node.js)
 * Synchronized 1:1 with strategies/mine/backtest.py and scripts/controlled_experiment_abc.py
 */

const fs = require("fs");
const path = require("path");

const OHLCV_DIR = "data/ohlcv_3y";
const NIFTY_PATH = "data/ohlcv_3y/NIFTYBEES.json";
const FRICTION = 0.0028;

const nCandles = JSON.parse(fs.readFileSync(NIFTY_PATH, "utf8")).candles;
const nDates = nCandles.map(c => c[0].slice(0, 10));
const nCloses = nCandles.map(c => parseFloat(c[4]));

// Calculate 50 EMA on NIFTY
const nEma50 = new Array(nCloses.length);
const kEma = 2 / (50 + 1);
let prevEma = nCloses[0];
nEma50[0] = prevEma;
for (let i = 1; i < nCloses.length; i++) {
    prevEma = nCloses[i] * kEma + prevEma * (1 - kEma);
    nEma50[i] = prevEma;
}
const nMap = {};
for (let i = 0; i < nDates.length; i++) {
    nMap[nDates[i]] = { close: nCloses[i], bull: nCloses[i] > nEma50[i] };
}

function calculateATR(highs, lows, closes, period = 14) {
    const n = closes.length;
    const tr = new Array(n);
    tr[0] = highs[0] - lows[0];
    for (let i = 1; i < n; i++) {
        tr[i] = Math.max(highs[i] - lows[i], Math.abs(highs[i] - closes[i - 1]), Math.abs(lows[i] - closes[i - 1]));
    }
    const atr = new Array(n);
    let sum = 0;
    for (let i = 0; i < n; i++) {
        sum += tr[i];
        if (i >= period) sum -= tr[i - period];
        atr[i] = sum / Math.min(i + 1, period);
    }
    return atr;
}

function calculateEMA(arr, span) {
    const n = arr.length;
    const ema = new Array(n);
    const k = 2 / (span + 1);
    let prev = arr[0];
    ema[0] = prev;
    for (let i = 1; i < n; i++) {
        prev = arr[i] * k + prev * (1 - k);
        ema[i] = prev;
    }
    return ema;
}

function findDistinctPivots(highs, lows, ceil, floor, startIdx, blen) {
    const rPts = [];
    const sPts = [];
    for (let p = 2; p < blen - 2; p++) {
        const absP = startIdx + p;
        if (highs[absP] >= highs[absP - 1] && highs[absP] >= highs[absP - 2] && highs[absP] >= highs[absP + 1] && highs[absP] >= highs[absP + 2]) {
            if (highs[absP] >= ceil * 0.975) {
                if (rPts.length === 0 || (p - rPts[rPts.length - 1] >= 6)) {
                    rPts.push(p);
                }
            }
        }
        if (lows[absP] <= lows[absP - 1] && lows[absP] <= lows[absP - 2] && lows[absP] <= lows[absP + 1] && lows[absP] <= lows[absP + 2]) {
            if (lows[absP] <= floor * 1.030) {
                if (sPts.length === 0 || (p - sPts[sPts.length - 1] >= 6)) {
                    sPts.push(p);
                }
            }
        }
    }
    return { rPts, sPts };
}

function scanSymbolVersionC(filePath) {
    const sym = path.basename(filePath, ".json");
    try {
        const raw = JSON.parse(fs.readFileSync(filePath, "utf8"));
        const c = raw.candles;
        if (!c || c.length < 220) return [];
        const n = c.length;
        const dates = c.map(x => x[0].slice(0, 10));
        const opens = c.map(x => parseFloat(x[1]));
        const highs = c.map(x => parseFloat(x[2]));
        const lows = c.map(x => parseFloat(x[3]));
        const closes = c.map(x => parseFloat(x[4]));
        const vols = c.map(x => parseFloat(x[5]));

        const ema20 = calculateEMA(closes, 20);
        const ema50 = calculateEMA(closes, 50);
        const ema200 = calculateEMA(closes, 200);
        const atr14 = calculateATR(highs, lows, closes, 14);

        const volSma20 = new Array(n);
        let vSum = 0;
        for (let i = 0; i < n; i++) {
            vSum += vols[i];
            if (i >= 20) vSum -= vols[i - 20];
            volSma20[i] = vSum / Math.min(i + 1, 20);
        }

        const signals = [];
        let lastTradeIdx = -999;

        for (let i = 85; i < n - 26; i++) {
            if (i - lastTradeIdx < 35) continue;
            const dt = dates[i];
            if (!nMap[dt] || !nMap[dt].bull) continue;

            const cNow = closes[i];
            const vNow = vols[i];
            const avgV = volSma20[i - 1];
            if (!avgV || avgV <= 0 || vNow < avgV * 1.50) continue;

            if (cNow < ema50[i] || ema20[i] < ema50[i]) continue;
            if (cNow > ema200[i] * 1.45) continue;

            // Upper 35% close
            const rng = highs[i] - lows[i];
            if (rng <= 0 || (highs[i] - cNow) / rng > 0.35) continue;

            // Prior Uptrend Gate: >= 20% prior advance
            let priorGain = 0;
            if (i >= 100) {
                let minPrior = Infinity;
                const startB = Math.max(0, i - 100);
                const endB = Math.max(1, i - 25);
                for (let b = startB; b < endB; b++) {
                    if (lows[b] < minPrior) minPrior = lows[b];
                }
                priorGain = (closes[i] - minPrior) / minPrior;
                if (priorGain < 0.20) continue;
            } else continue;

            let detected = null;
            let pivotPrice = null;
            let slPrice = null;

            // -------------------------------------------------------------
            // ENGINE 1A: CUP AND HANDLE (Rank 1 Priority)
            // -------------------------------------------------------------
            for (let clen of [35, 45, 55, 65, 75, 90, 105, 120]) {
                for (let hlen of [5, 8, 10, 15]) {
                    const tot = clen + hlen;
                    if (i < tot) continue;
                    const cs = i - tot;
                    const ce = i - hlen;

                    let lr = -Infinity, lIdx = cs;
                    for (let b = cs; b < cs + 15; b++) {
                        if (highs[b] > lr) { lr = highs[b]; lIdx = b; }
                    }
                    let rr = -Infinity, rIdx = ce - 10;
                    for (let b = ce - 10; b <= ce; b++) {
                        if (highs[b] > rr) { rr = highs[b]; rIdx = b; }
                    }
                    if (rIdx - lIdx < 18 || Math.abs(rr - lr) / lr > 0.038) continue;
                    const rim = Math.max(lr, rr);
                    let cupBot = Infinity;
                    for (let b = lIdx; b <= rIdx; b++) {
                        if (lows[b] < cupBot) cupBot = lows[b];
                    }
                    const depth = (rim - cupBot) / rim;
                    if (depth < 0.10 || depth > 0.36) continue;

                    let hBot = Infinity;
                    for (let b = ce; b < i; b++) {
                        if (lows[b] < hBot) hBot = lows[b];
                    }
                    if ((rim - hBot) / rim > depth * 0.45) continue;

                    // Volume Dry-Up (VDU)
                    let cupV = 0, hV = 0;
                    for (let b = cs; b < ce; b++) cupV += vols[b];
                    for (let b = ce; b < i; b++) hV += vols[b];
                    const cupVol = cupV / (ce - cs);
                    const hVol = hV / (i - ce);
                    if (hVol > cupVol * 1.05) continue;

                    if (cNow > rim && closes[i - 1] <= rim * 1.008) {
                        detected = 'CUP_AND_HANDLE';
                        pivotPrice = rim;
                        slPrice = hBot * 0.995;
                        break;
                    }
                }
                if (detected) break;
            }

            // ---------------------------------------------------------
            // ENGINE 1B: INSTITUTIONAL MULTI-MONTH ASCENDING TRIANGLE (PF 2.02)
            // 45-90 Bar Base + Gentle Slope (2°-16°) + 52W Leader (<12%) + Apex VDU
            // ---------------------------------------------------------
            if (!detected && vNow >= avgV * 1.50) {
                const upperShadow = (highs[i] - cNow) / rng;
                if (upperShadow <= 0.25) {
                    let high52w = -Infinity;
                    const start52w = Math.max(0, i - 250);
                    for (let b = start52w; b <= i; b++) if (highs[b] > high52w) high52w = highs[b];
                    const dist52w = (high52w - cNow) / high52w;

                    if (dist52w <= 0.12) {
                        for (let winLen of [45, 60, 75, 90]) {
                            const startIdx = i - winLen;
                            if (startIdx < 10) continue;

                            const peaks = [];
                            for (let p = startIdx + 2; p < i - 2; p++) {
                                if (highs[p] >= highs[p - 1] && highs[p] >= highs[p - 2] &&
                                    highs[p] >= highs[p + 1] && highs[p] >= highs[p + 2]) {
                                    peaks.push({ bar: p, high: highs[p] });
                                }
                            }
                            if (peaks.length < 2) continue;

                            let resCeiling = -Infinity;
                            for (let pk of peaks) if (pk.high > resCeiling) resCeiling = pk.high;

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

                            // Gentle Accumulation Angle (2° to 16° ATR-normalized)
                            const deltaBars = validL2.bar - l1.bar;
                            const curAtr = atr14[i] || (cNow * 0.02);
                            const atrRise = (validL2.low - l1.low) / curAtr;
                            const angleDeg = (Math.atan2(atrRise, deltaBars) * 180) / Math.PI;
                            if (angleDeg < 2.0 || angleDeg > 16.0) continue;

                            const depth1 = (resCeiling - l1.low) / resCeiling;
                            const depth2 = (resCeiling - validL2.low) / resCeiling;
                            if (depth2 > depth1 * 0.70) continue;
                            if (depth1 < 0.06 || depth1 > 0.32) continue;

                            // Apex Volume Dry-Up
                            const midIdx = Math.floor((startIdx + i) / 2);
                            let baseV = 0, apexV = 0;
                            for (let b = startIdx; b < midIdx; b++) baseV += vols[b];
                            for (let b = midIdx; b < i; b++) apexV += vols[b];
                            const baseVol = baseV / (midIdx - startIdx);
                            const apexVol = apexV / (i - midIdx);
                            if (baseVol > 0 && apexVol > baseVol * 1.05) continue;

                            if (cNow > resCeiling && closes[i - 1] <= resCeiling * 1.010) {
                                detected = 'ASCENDING_TRIANGLE';
                                pivotPrice = resCeiling;
                                slPrice = Math.max(validL2.low * 0.995, cNow * 0.955);
                                break;
                            }
                        }
                    }
                }
            }

            if (!detected || pivotPrice === null || slPrice === null) continue;

            // ==============================================================
            // VERSION C REALISTIC EXECUTION ENGINE
            // ==============================================================
            const nextO = opens[i + 1];
            const entryP = nextO > pivotPrice * 1.030 ? pivotPrice * 1.018 : nextO;
            const entryPFric = entryP * (1.0 + FRICTION / 2.0);
            let curStop = Math.max(slPrice, entryPFric * 0.955);

            const t1 = entryPFric * 1.065;
            const t2 = entryPFric * 1.160;
            let t1Hit = false;
            let tradePnl = null;
            let exitReason = null;
            let bars = 0;
            let gapLoss = false;
            let exitDate = null;
            let exitPriceActual = null;

            for (let k = i + 1; k < Math.min(i + 26, n); k++) {
                bars++;
                const oK = opens[k], hK = highs[k], lK = lows[k], cK = closes[k];

                // Day 1 Conservative Intraday Stop
                if (k === i + 1) {
                    if (lK <= curStop) {
                        exitPriceActual = Math.min(curStop, cK);
                        const exitP = exitPriceActual * (1.0 - FRICTION / 2.0);
                        tradePnl = (exitP - entryPFric) / entryPFric;
                        exitReason = 'DAY1_INTRADAY_STOP';
                        exitDate = dates[k];
                        break;
                    }
                    continue;
                }

                // Day 2+ Gap Down Stop
                if (oK < curStop) {
                    gapLoss = true;
                    exitPriceActual = oK;
                    const exitP = oK * (1.0 - FRICTION / 2.0);
                    tradePnl = (exitP - entryPFric) / entryPFric;
                    exitReason = 'GAP_DOWN_STOP';
                    exitDate = dates[k];
                    break;
                }

                // Target 1
                if (!t1Hit && hK >= t1) {
                    t1Hit = true;
                    curStop = Math.max(curStop, entryPFric * 1.0028);
                }

                // Normal Stop
                if (lK <= curStop) {
                    exitPriceActual = curStop;
                    const exitP = curStop * (1.0 - FRICTION / 2.0);
                    tradePnl = t1Hit ? (0.5 * ((t1 - entryPFric) / entryPFric) + 0.5 * ((exitP - entryPFric) / entryPFric))
                                     : ((exitP - entryPFric) / entryPFric);
                    exitReason = 'NORMAL_STOP';
                    exitDate = dates[k];
                    break;
                }

                // Trailing runner
                if (t1Hit) {
                    let trailLow = Infinity;
                    for (let b = Math.max(0, k - 3); b < k; b++) {
                        if (lows[b] < trailLow) trailLow = lows[b];
                    }
                    if (trailLow > curStop) curStop = trailLow;
                }

                if (hK >= t2) {
                    exitPriceActual = t2;
                    const exitP = t2 * (1.0 - FRICTION / 2.0);
                    tradePnl = 0.5 * ((t1 - entryPFric) / entryPFric) + 0.5 * ((exitP - entryPFric) / entryPFric);
                    exitReason = 'TARGET_2';
                    exitDate = dates[k];
                    break;
                }
            }

            if (tradePnl === null) {
                const lastK = Math.min(i + 25, n - 1);
                exitDate = dates[lastK];
                exitPriceActual = closes[lastK];
                const exitP = exitPriceActual * (1.0 - FRICTION / 2.0);
                tradePnl = t1Hit ? (0.5 * ((t1 - entryPFric) / entryPFric) + 0.5 * ((exitP - entryPFric) / entryPFric))
                                 : ((exitP - entryPFric) / entryPFric);
                exitReason = 'TIME_EXIT';
            }

            signals.push({
                sym, pattern: detected,
                entry_date: dates[i + 1],
                entry_price: +entryP.toFixed(2),
                stop_price: +curStop.toFixed(2),
                exit_date: exitDate,
                exit_price: +exitPriceActual.toFixed(2),
                pnl_pct: +(tradePnl * 100).toFixed(2),
                win: tradePnl > 0,
                was_gap_loss: gapLoss,
                bars_held: bars,
                exit_reason: exitReason
            });
            lastTradeIdx = i;
        }

        return signals;
    } catch (e) {
        return [];
    }
}

function runBacktest() {
    console.log("===============================================================================================");
    console.log("  RUNNING UNIFIED QUANTITATIVE BACKTEST: VERSION C (REALISTIC EXECUTION ENGINE) [NODE.JS]");
    console.log("  997 NSE STOCKS | 3 YEARS (2023-2026) | REALISTIC ZERODHA FRICTION 0.28%");
    console.log("===============================================================================================");

    const t0 = Date.now();
    const files = fs.readdirSync(OHLCV_DIR)
        .filter(f => f.endsWith(".json") && !f.includes("NIFTYBEES"))
        .map(f => path.join(OHLCV_DIR, f));

    let allTrades = [];
    for (const file of files) {
        const tr = scanSymbolVersionC(file);
        if (tr && tr.length) allTrades.push(...tr);
    }
    allTrades.sort((a, b) => a.entry_date.localeCompare(b.entry_date));

    const tot = allTrades.length;
    const wins = allTrades.filter(t => t.win);
    const losses = allTrades.filter(t => !t.win);
    const wr = (wins.length / tot) * 100;

    const pnls = allTrades.map(t => t.pnl_pct);
    let gg = 0, gl = 0;
    for (let p of pnls) {
        if (p > 0) gg += p;
        else gl += Math.abs(p);
    }
    const pf = gl > 0 ? gg / gl : 999.0;
    const aw = wins.length ? wins.reduce((s, t) => s + t.pnl_pct, 0) / wins.length : 0;
    const al = losses.length ? losses.reduce((s, t) => s + t.pnl_pct, 0) / losses.length : 0;
    const exp = (wr / 100 * aw) - ((100 - wr) / 100 * Math.abs(al));
    const gapLosses = allTrades.filter(t => t.was_gap_loss).length;
    const gapFreq = (gapLosses / tot) * 100;
    const netReturn = pnls.reduce((a, b) => a + b, 0);

    console.log(`Executed across ${files.length} stocks in ${((Date.now() - t0) / 1000).toFixed(2)}s | Total trades: ${tot}`);
    console.log("\n===============================================================================================");
    console.log("  PORTFOLIO PERFORMANCE SUMMARY (VERSION C REALISTIC EXECUTION)");
    console.log("===============================================================================================");
    console.log(`  Executed Trades (3 Years) : ${tot} (~${(tot / 3).toFixed(0)}/year | ~${(tot / 150).toFixed(1)} calls/week)`);
    console.log(`  Win Rate                  : ${wr.toFixed(2)}% (${wins.length} Wins / ${losses.length} Losses)`);
    console.log(`  Profit Factor             : ${pf.toFixed(2)}`);
    console.log(`  Average Winner            : +${aw.toFixed(2)}%`);
    console.log(`  Average Loser             : ${al.toFixed(2)}%`);
    console.log(`  Win/Loss Payoff Ratio     : ${(Math.abs(aw / al)).toFixed(2)}x`);
    console.log(`  Net Expectancy E(R)       : +${exp.toFixed(2)}% per trade`);
    console.log(`  Gap-Loss Frequency        : ${gapFreq.toFixed(2)}% of trades`);
    console.log(`  Cumulative Net Return     : +${netReturn.toFixed(1)}%`);
    console.log("===============================================================================================");

    return allTrades;
}

if (require.main === module) {
    runBacktest();
}

module.exports = { runBacktest, scanSymbolVersionC };
