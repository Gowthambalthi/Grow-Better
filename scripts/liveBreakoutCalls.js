'use strict';

/**
 * scripts/liveBreakoutCalls.js — emit today's VERSION C calls from live daily bars.
 *
 * WHY THIS IS NOT A RE-IMPLEMENTATION.
 * The single biggest problem in this repo has been numbers produced by a second,
 * subtly different engine. So this file never re-states a single entry rule. It
 * copies strategies/mine/backtest.js to a temp path with two constants redirected
 * at the live corpus, then calls that module's own scanSymbolVersionC().
 * Every filter (volume, EMA stack, 200EMA ceiling, 20% prior gain, cup-and-handle,
 * NIFTY regime gate) therefore runs as the production code, not as a paraphrase.
 *
 * THE FORWARD-BAR PROBLEM.
 * scanSymbolVersionC loops `for (let i = 85; i < n - 26; i++)` because it needs up
 * to 26 bars AFTER a signal to simulate the exit. That means the newest bar can
 * never emit a call — the live bar is always excluded. We append 26 synthetic
 * flat bars at the last close, which lets the real final bar be reached as `i`.
 * This is exact for detection: EMA/ATR/volume-SMA are causal (appending bars
 * cannot change values at an earlier index), and every pattern test reads only
 * bars <= i. Only the simulated exit touches the synthetic bars, and for a live
 * call we discard the exit entirely.
 *
 *   node scripts/liveBreakoutCalls.js
 *   node scripts/liveBreakoutCalls.js --dir=data/ohlcv_angel --json=out.json
 */

const fs = require('fs');
const os = require('os');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const argv = process.argv.slice(2);
const arg = (n, d) => {
    const h = argv.find((a) => a.startsWith('--' + n + '='));
    return h ? h.split('=')[1] : d;
};

const CORPUS = path.resolve(ROOT, arg('dir', path.join('data', 'ohlcv_angel')));
const ENGINE = path.join(ROOT, 'strategies', 'mine', 'backtest.js');
const JSON_OUT = arg('json', '');
const PAD = 26;

// Friction and targets as they are hardcoded in the production engine.
const FRICTION = 0.0028;
const T1_MULT = 1.065;
const T2_MULT = 1.160;

if (!fs.existsSync(CORPUS)) {
    console.error('live corpus not found: ' + CORPUS);
    process.exit(1);
}

/* ------------------------------------------------------------------ *
 * 1. Private copy of the production engine, pointed at the live corpus
 * ------------------------------------------------------------------ */
function buildEngine() {
    let src = fs.readFileSync(ENGINE, 'utf8');

    const ohlcvNeedle = 'const OHLCV_DIR = "data/ohlcv_3y";';
    const niftyNeedle = 'const NIFTY_PATH = "data/ohlcv_3y/NIFTYBEES.json";';
    if (!src.includes(ohlcvNeedle) || !src.includes(niftyNeedle)) {
        throw new Error('production engine constants changed — update the redirects in this file');
    }

    const niftyLive = path.join(CORPUS, 'NIFTYBEES.json');
    if (!fs.existsSync(niftyLive)) {
        throw new Error('no live NIFTYBEES.json in corpus — the regime gate cannot be evaluated');
    }

    src = src
        .replace(ohlcvNeedle, 'const OHLCV_DIR = ' + JSON.stringify(CORPUS) + ';')
        .replace(niftyNeedle, 'const NIFTY_PATH = ' + JSON.stringify(niftyLive) + ';');

    const out = path.join(os.tmpdir(), 'live_engine_' + process.pid + '.js');
    fs.writeFileSync(out, src);
    return out;
}

/* ------------------------------------------------------------------ *
 * 2. Forward-pad a series so its final real bar becomes scannable
 * ------------------------------------------------------------------ */
function nextTradingDays(lastDate, count) {
    const out = [];
    let d = new Date(lastDate + 'T00:00:00Z');
    while (out.length < count) {
        d = new Date(d.getTime() + 86400000);
        const dow = d.getUTCDay();
        if (dow !== 0 && dow !== 6) out.push(d.toISOString().slice(0, 10));
    }
    return out;
}

function main() {
    const enginePath = buildEngine();
    const engine = require(enginePath);

    const files = fs.readdirSync(CORPUS)
        .filter((f) => f.endsWith('.json') && !f.toUpperCase().includes('NIFTYBEES'))
        .sort();

    const padDir = fs.mkdtempSync(path.join(os.tmpdir(), 'livepad-'));
    const calls = [];
    const scanned = [];
    let skipped = 0;
    let lastBarDate = null;
    const dateTally = {};

    for (const f of files) {
        const src = path.join(CORPUS, f);
        let raw;
        try {
            raw = JSON.parse(fs.readFileSync(src, 'utf8'));
        } catch (e) {
            skipped++;
            continue;
        }
        const candles = raw.candles;
        if (!candles || candles.length < 220) { skipped++; continue; }

        const lastReal = String(candles[candles.length - 1][0]).slice(0, 10);
        const lastClose = parseFloat(candles[candles.length - 1][4]);
        const lastVol = parseFloat(candles[candles.length - 1][5]);
        if (!lastBarDate || lastReal > lastBarDate) lastBarDate = lastReal;
        dateTally[lastReal] = (dateTally[lastReal] || 0) + 1;

        const future = nextTradingDays(lastReal, PAD);
        const padded = candles.slice();
        for (const d of future) {
            padded.push([d + 'T00:00:00+05:30', lastClose, lastClose, lastClose, lastClose, lastVol]);
        }

        const tmpFile = path.join(padDir, f);
        fs.writeFileSync(tmpFile, JSON.stringify({ candles: padded }));

        const sig = engine.scanSymbolVersionC(tmpFile);
        scanned.push(path.basename(f, '.json'));

        const live = (sig || []).filter((s) => s.entry_date === future[0]);
        for (const s of live) {
            const entryFric = s.entry_price * (1 + FRICTION / 2);
            calls.push({
                symbol: s.sym,
                pattern: s.pattern,
                signal_date: lastReal,
                entry_date: s.entry_date,
                entry_price: s.entry_price,
                stop_price: s.stop_price,
                risk_pct: +(((s.stop_price - s.entry_price) / s.entry_price) * 100).toFixed(2),
                target1: +(entryFric * T1_MULT).toFixed(2),
                target2: +(entryFric * T2_MULT).toFixed(2)
            });
        }
    }

    try { fs.rmSync(padDir, { recursive: true, force: true }); } catch (e) { /* temp */ }

    // Regime gate, evaluated on the live NIFTY series exactly as the engine does it.
    const nC = JSON.parse(fs.readFileSync(path.join(CORPUS, 'NIFTYBEES.json'), 'utf8')).candles;
    const nCloses = nC.map((c) => parseFloat(c[4]));
    const k = 2 / 51;
    let prev = nCloses[0];
    const ema = [prev];
    for (let i = 1; i < nCloses.length; i++) {
        prev = nCloses[i] * k + prev * (1 - k);
        ema.push(prev);
    }
    const nLastDate = String(nC[nC.length - 1][0]).slice(0, 10);
    const nLastClose = nCloses[nCloses.length - 1];
    const nLastEma = ema[ema.length - 1];
    const gateOpen = nLastClose > nLastEma;

    const universeWithLatest = dateTally[lastBarDate] || 0;

    console.log('===============================================================================================');
    console.log('  LIVE VERSION C CALLS  ·  engine: strategies/mine/backtest.js (unmodified logic)');
    console.log('===============================================================================================');
    console.log('  corpus          : ' + path.relative(ROOT, CORPUS));
    console.log('  symbols scanned : ' + scanned.length + (skipped ? '  (skipped ' + skipped + ' short/unreadable)' : ''));
    console.log('  newest bar      : ' + lastBarDate + '  (' + universeWithLatest + ' symbols current)');
    console.log('  NIFTY close     : ' + nLastClose.toFixed(2) + '  EMA50 ' + nLastEma.toFixed(2) +
        '  on ' + nLastDate + '  -> regime gate ' + (gateOpen ? 'OPEN' : 'CLOSED'));
    console.log('===============================================================================================');

    if (!calls.length) {
        console.log('  No symbol satisfied every filter on the newest bar.');
        if (!gateOpen) {
            console.log('  The regime gate is CLOSED, so the engine would reject every candidate.');
        }
        console.log('===============================================================================================');
        if (JSON_OUT) fs.writeFileSync(path.join(ROOT, JSON_OUT), JSON.stringify({ as_of: lastBarDate, gate_open: gateOpen, calls: [] }, null, 2));
        return;
    }

    calls.sort((a, b) => a.risk_pct - b.risk_pct);
    console.log('  ' + calls.length + ' CALL(S) FOR ' + calls[0].entry_date + ' (next session)');
    console.log('----------------------------------------------------------------------------------------------');
    const hdr = '  #  SYMBOL       PATTERN           ENTRY     STOP      RISK%   T1       T2';
    console.log(hdr);
    calls.forEach((c, i) => {
        console.log(
            '  ' + String(i + 1).padStart(2) + ' ' +
            c.symbol.padEnd(12) + ' ' +
            c.pattern.padEnd(17) + ' ' +
            String(c.entry_price).padStart(8) + '  ' +
            String(c.stop_price).padStart(8) + '  ' +
            String(c.risk_pct).padStart(6) + '  ' +
            String(c.target1).padStart(8) + ' ' +
            String(c.target2).padStart(8)
        );
    });
    console.log('----------------------------------------------------------------------------------------------');
    const byPattern = {};
    for (const c of calls) byPattern[c.pattern] = (byPattern[c.pattern] || 0) + 1;
    console.log('  by pattern: ' + Object.entries(byPattern).map(([p, n]) => p + '=' + n).join(', '));
    console.log('  avg risk to stop: ' + (calls.reduce((a, c) => a + c.risk_pct, 0) / calls.length).toFixed(2) + '%');
    console.log('===============================================================================================');

    if (JSON_OUT) {
        fs.writeFileSync(
            path.join(ROOT, JSON_OUT),
            JSON.stringify({ as_of: lastBarDate, gate_open: gateOpen, calls }, null, 2)
        );
        console.log('  written: ' + JSON_OUT);
    }
}

main();
