'use strict';

/**
 * backtest/chartCalls.js — draw the GROW calls so they can be looked at, not just tabulated.
 *
 * For each call it renders a candle chart with:
 *   - the 20-session base window shaded (the window GROW measures its ceiling from)
 *   - the base ceiling as a red line
 *   - the decision bar circled, the entry/stop/T1/T2 as horizontal levels
 *   - what actually happened, in R
 *
 * The point is to answer "was that a breakout, or just a 20-day high?" by eye, next to the
 * numbers the engine reported.
 *
 * USAGE  node backtest/chartCalls.js
 *        node backtest/chartCalls.js --picks=SANSERA:2026-04-10,MCX:2026-03-17
 */

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const DAILY_DIR = path.join(ROOT, 'data', 'ohlcv_3y');
const CALLS = path.join(ROOT, 'data', 'backtests', 'grow_calls.json');
const OUT = path.join(ROOT, 'data', 'backtests', 'grow_calls_chart.html');

const argv = process.argv.slice(2);
const arg = (n, d) => {
  const hit = argv.find((a) => a.startsWith('--' + n + '='));
  return hit ? hit.split('=').slice(1).join('=') : d;
};

const PICKS = String(arg('picks', 'SANSERA:2026-04-10,MCX:2026-03-17,TORNTPOWER:2026-04-22'))
  .split(',').map((s) => s.trim()).filter(Boolean).map((s) => {
    const [sym, day] = s.split(':');
    return { sym, day };
  });

const BEFORE = Number(arg('before', 45)) || 45;
const AFTER = Number(arg('after', 35)) || 35;

const j = JSON.parse(fs.readFileSync(CALLS, 'utf8'));
const trades = (j.engines.find((e) => Array.isArray(e.trades)) || {}).trades || [];

function bars(sym) {
  const raw = JSON.parse(fs.readFileSync(path.join(DAILY_DIR, sym + '.json'), 'utf8'));
  return raw.candles.map((c) => ({
    date: String(c[0]).slice(0, 10),
    open: +c[1], high: +c[2], low: +c[3], close: +c[4], volume: +c[5],
  }));
}

const W = 1180;
const PANEL = 360;
const PAD_L = 8;
const PAD_R = 92;
const PAD_T = 54;
const PAD_B = 26;

function panel(t, all, idx) {
  const from = Math.max(0, idx - BEFORE);
  const to = Math.min(all.length - 1, idx + AFTER);
  const view = all.slice(from, to + 1);

  let hi = -Infinity;
  let lo = Infinity;
  for (const b of view) { if (b.high > hi) hi = b.high; if (b.low < lo) lo = b.low; }
  for (const v of [t.entry, t.t1, t.t2, t.entry, t.entry - (t.entry - all[idx].low)]) {
    if (Number.isFinite(v)) { hi = Math.max(hi, v); lo = Math.min(lo, v); }
  }
  const stopPx = all[idx].low;
  hi = Math.max(hi, t.t2) * 1.02;
  lo = Math.min(lo, stopPx) * 0.98;

  const plotW = W - PAD_L - PAD_R;
  const plotH = PANEL - PAD_T - PAD_B;
  const yOf = (px) => PAD_T + (hi - px) / (hi - lo) * plotH;
  const cw = plotW / view.length;
  const xOf = (i) => PAD_L + i * cw + cw / 2;

  const baseHigh = Math.max(...all.slice(idx - 20, idx).map((b) => b.high));
  const baseLow = Math.min(...all.slice(idx - 20, idx).map((b) => b.low));
  const baseRangePct = ((baseHigh - baseLow) / baseLow) * 100;

  let s = '';
  s += `<rect x="0" y="${idx - 20 >= from ? PAD_T : 0}" width="0" height="0" fill="none"/>`;

  // base window shading
  const bStart = Math.max(from, idx - 20);
  if (idx - 20 >= from) {
    const x0 = PAD_L + (bStart - from) * cw;
    const x1 = PAD_L + (idx - from) * cw;
    s += `<rect x="${x0.toFixed(1)}" y="${PAD_T}" width="${(x1 - x0).toFixed(1)}" height="${plotH}" fill="#1d2b3a" opacity="0.85"/>`;
    s += `<text x="${(x0 + 4).toFixed(1)}" y="${PAD_T + 12}" fill="#5d7ea0" font-size="10">base window (20 sessions)</text>`;
  }

  // grid + price labels
  for (let g = 0; g <= 4; g++) {
    const px = lo + (hi - lo) * (g / 4);
    const y = yOf(px);
    s += `<line x1="${PAD_L}" y1="${y.toFixed(1)}" x2="${PAD_L + plotW}" y2="${y.toFixed(1)}" stroke="#22303d" stroke-width="1"/>`;
    s += `<text x="${PAD_L + plotW + 6}" y="${(y + 3).toFixed(1)}" fill="#7c8b99" font-size="10">${px.toFixed(1)}</text>`;
  }

  // candles
  for (let i = 0; i < view.length; i++) {
    const b = view[i];
    const x = xOf(i);
    const up = b.close >= b.open;
    const col = up ? '#26a69a' : '#ef5350';
    const yH = yOf(b.high);
    const yL = yOf(b.low);
    const yO = yOf(b.open);
    const yC = yOf(b.close);
    s += `<line x1="${x.toFixed(1)}" y1="${yH.toFixed(1)}" x2="${x.toFixed(1)}" y2="${yL.toFixed(1)}" stroke="${col}" stroke-width="1.2"/>`;
    const top = Math.min(yO, yC);
    const h = Math.max(1.2, Math.abs(yC - yO));
    s += `<rect x="${(x - cw * 0.32).toFixed(1)}" y="${top.toFixed(1)}" width="${(cw * 0.64).toFixed(1)}" height="${h.toFixed(1)}" fill="${col}"/>`;
  }

  // levels
  const level = (px, col, label, dash) => {
    if (!Number.isFinite(px)) return '';
    const y = yOf(px);
    return `<line x1="${PAD_L}" y1="${y.toFixed(1)}" x2="${PAD_L + plotW}" y2="${y.toFixed(1)}" stroke="${col}" stroke-width="1.6" stroke-dasharray="${dash || '0'}"/>` +
      `<text x="${PAD_L + 4}" y="${(y - 4).toFixed(1)}" fill="${col}" font-size="10" font-weight="600">${label} ${px.toFixed(2)}</text>`;
  };
  s += level(baseHigh, '#ef5350', 'base ceiling');
  s += level(t.entry, '#42a5f5', 'entry');
  s += level(stopPx, '#ffa726', 'stop');
  s += level(t.t1, '#66bb6a', 'T1 +8%');
  s += level(t.t2, '#43a047', 'T2 +10%', '5 4');

  // mark the decision bar
  const dx = xOf(idx - from);
  s += `<circle cx="${dx.toFixed(1)}" cy="${yOf(all[idx].high).toFixed(1)}" r="6" fill="none" stroke="#fff59d" stroke-width="2"/>`;
  s += `<text x="${(dx + 9).toFixed(1)}" y="${(yOf(all[idx].high) - 8).toFixed(1)}" fill="#fff59d" font-size="10" font-weight="700">signal bar</text>`;

  // header
  const riskPct = ((t.entry - stopPx) / t.entry) * 100;
  const verdict = t.outcome === 'STOP' ? 'FAILED' : t.outcome === 'MAX_HOLD' ? 'TIME EXIT' : 'WORKED';
  const vcol = t.outcome === 'STOP' ? '#ef5350' : t.outcome === 'MAX_HOLD' ? '#ffca28' : '#66bb6a';
  s += `<text x="${PAD_L + 2}" y="20" fill="#e6edf3" font-size="14" font-weight="700">${t.symbol} — signal ${t.decisionDay}</text>`;
  s += `<text x="${PAD_L + 2}" y="38" fill="#8b9bab" font-size="11">` +
    `base range ${baseRangePct.toFixed(1)}% · closed ${(((all[idx].close - baseHigh) / baseHigh) * 100).toFixed(2)}% above the ceiling · ` +
    `risk ${riskPct.toFixed(2)}% · T1 = +8% = ${(8 / riskPct).toFixed(2)}R</text>`;
  s += `<text x="${PAD_L + plotW}" y="20" fill="${vcol}" font-size="14" font-weight="700" text-anchor="end">${verdict}  ${t.r > 0 ? '+' : ''}${t.r.toFixed(2)}R</text>`;
  s += `<text x="${PAD_L + plotW}" y="38" fill="#8b9bab" font-size="11" text-anchor="end">` +
    `${t.outcome} · entry ${t.entry} (session open) · held ${t.sessionsHeld}d</text>`;

  return `<g transform="translate(0,${panelOffset})">${s}</g>`;
}

let panelOffset = 0;
const panels = [];
for (const p of PICKS) {
  const t = trades.find((x) => x.symbol === p.sym && x.decisionDay === p.day);
  if (!t) { console.error('no trade for ' + p.sym + ' ' + p.day); continue; }
  const all = bars(p.sym);
  const idx = all.findIndex((b) => b.date === p.day);
  if (idx < 21) { console.error('not enough history for ' + p.sym); continue; }
  panels.push(panel(t, all, idx));
  panelOffset += PANEL;
}

const html = `<!doctype html>
<html><head><meta charset="utf-8"><title>GROW calls — visual check</title>
<style>
  body { margin:0; background:#0d1117; font-family:-apple-system,Segoe UI,Roboto,sans-serif; }
  .wrap { padding:10px 2px; }
  .note { color:#8b9bab; font-size:12px; padding:0 12px 8px; line-height:1.5; }
  .note b { color:#e6edf3; }
</style></head>
<body><div class="wrap">
<div class="note">
<b>GROW engine — visual check of individual calls.</b>
The shaded block is the 20 sessions GROW measures its ceiling from. Red line = that ceiling.
A real breakout closes above a base that was being respected; a 20-day high inside a 20–27%
wide window is just volatility. Compare the shaded width to the distance the price travels above it.
</div>
<svg width="${W}" height="${panelOffset}" xmlns="http://www.w3.org/2000/svg">
${panels.join('\n')}
</svg></div></body></html>`;

fs.writeFileSync(OUT, html);
console.log('wrote ' + path.relative(ROOT, OUT) + '  (' + panels.length + ' panels)');
console.log('open: file:///' + OUT.replace(/\\/g, '/'));
