'use strict';

/**
 * backtest/chartCallsPng.js — render the GROW calls to an actual PNG file, no browser needed.
 *
 * The preview tab cannot be captured while the Freebuff window is not visible, so this draws
 * the same panels straight into a pixel buffer and writes a PNG with zlib. Self-contained: no
 * dependencies, no network, no browser.
 *
 * Same annotations as chartCalls.js: shaded base window, base ceiling, decision bar, and the
 * entry / stop / T1 / T2 the engine reported.
 *
 * USAGE  node backtest/chartCallsPng.js [--picks=SYM:YYYY-MM-DD,...] [--out=path.png]
 */

const fs = require('fs');
const path = require('path');
const zlib = require('zlib');

const ROOT = path.resolve(__dirname, '..');
const DAILY_DIR = path.join(ROOT, 'data', 'ohlcv_3y');


const argv = process.argv.slice(2);
const arg = (n, d) => {
  const hit = argv.find((a) => a.startsWith('--' + n + '='));
  return hit ? hit.split('=').slice(1).join('=') : d;
};

const FILE = path.join(ROOT, String(arg('file', 'data/backtests/grow_calls.json')));
const DEFAULT_PICKS = FILE.includes('breakout_v3')
  ? 'PANAMAPET:2026-06-10,MARUTI:2026-01-02,RATNAVEER:2026-08-13'
  : 'SANSERA:2026-04-10,MCX:2026-03-17,TORNTPOWER:2026-04-22';
const PICKS = String(arg('picks', DEFAULT_PICKS))
  .split(',').map((s) => s.trim()).filter(Boolean).map((s) => {
    const [sym, day] = s.split(':');
    return { sym, day };
  });
const OUT = path.join(ROOT, String(arg('out', 'screenshots/grow-calls-check.png')));
const BEFORE = Number(arg('before', 45)) || 45;
const AFTER = Number(arg('after', 35)) || 35;

// ---------------------------------------------------------------------------
// 5x7 bitmap font — uppercase, digits and the few symbols the labels need
// ---------------------------------------------------------------------------
const FONT = {
  A: '.###./#...#/#...#/#####/#...#/#...#/#...#',
  B: '####./#...#/#...#/####./#...#/#...#/####.',
  C: '.###./#...#/#..../#..../#..../#...#/.###.',
  D: '####./#...#/#...#/#...#/#...#/#...#/####.',
  E: '#####/#..../#..../####./#..../#..../#####',
  F: '#####/#..../#..../####./#..../#..../#....',
  G: '.###./#...#/#..../#.###/#...#/#...#/.###.',
  H: '#...#/#...#/#...#/#####/#...#/#...#/#...#',
  I: '#####/..#../..#../..#../..#../..#../#####',
  J: '..###/...#./...#./...#./...#./#..#./.##..',
  K: '#...#/#..#./#.#../##.../#.#../#..#./#...#',
  L: '#..../#..../#..../#..../#..../#..../#####',
  M: '#...#/##.##/#.#.#/#...#/#...#/#...#/#...#',
  N: '#...#/##..#/#.#.#/#..##/#...#/#...#/#...#',
  O: '.###./#...#/#...#/#...#/#...#/#...#/.###.',
  P: '####./#...#/#...#/####./#..../#..../#....',
  Q: '.###./#...#/#...#/#...#/#.#.#/#..#./.##.#',
  R: '####./#...#/#...#/####./#.#../#..#./#...#',
  S: '.####/#..../#..../.###./....#/....#/####.',
  T: '#####/..#../..#../..#../..#../..#../..#..',
  U: '#...#/#...#/#...#/#...#/#...#/#...#/.###.',
  V: '#...#/#...#/#...#/#...#/#...#/.#.#./..#..',
  W: '#...#/#...#/#...#/#.#.#/#.#.#/##.##/#...#',
  X: '#...#/#...#/.#.#./..#../.#.#./#...#/#...#',
  Y: '#...#/#...#/.#.#./..#../..#../..#../..#..',
  Z: '#####/....#/...#./..#../.#.../#..../#####',
  0: '.###./#...#/#..##/#.#.#/##..#/#...#/.###.',
  1: '..#../.##../..#../..#../..#../..#../.###.',
  2: '.###./#...#/....#/...#./..#../.#.../#####',
  3: '####./....#/....#/.###./....#/....#/####.',
  4: '...#./..##./.#.#./#..#./#####/...#./...#.',
  5: '#####/#..../####./....#/....#/#...#/.###.',
  6: '.###./#..../#..../####./#...#/#...#/.###.',
  7: '#####/....#/...#./..#../.#.../.#.../.#...',
  8: '.###./#...#/#...#/.###./#...#/#...#/.###.',
  9: '.###./#...#/#...#/.####/....#/....#/.###.',
  '.': '...../...../...../...../...../.##../.##..',
  ',': '...../...../...../...../.##../.##../..#..',
  '%': '##..#/##.#./..#../.#.../#..##/...##/.....',
  '+': '...../..#../..#../#####/..#../..#../.....',
  '-': '...../...../...../#####/...../...../.....',
  '/': '....#/...#./..#../..#../.#.../#..../#....',
  '(': '...#./..#../.#.../.#.../.#.../..#../...#.',
  ')': '.#.../..#../...#./...#./...#./..#../.#...',
  ':': '...../.##../.##../...../.##../.##../.....',
  ' ': '...../...../...../...../...../...../.....',
};
const GW = 5;
const GH = 7;

// ---------------------------------------------------------------------------
// a tiny RGB canvas
// ---------------------------------------------------------------------------
class Canvas {
  constructor(w, h, bg) {
    this.w = w; this.h = h;
    this.px = Buffer.alloc(w * h * 3);
    this.fillRect(0, 0, w, h, bg);
  }
  set(x, y, c) {
    if (x < 0 || y < 0 || x >= this.w || y >= this.h) return;
    const i = (y * this.w + x) * 3;
    this.px[i] = c[0]; this.px[i + 1] = c[1]; this.px[i + 2] = c[2];
  }
  fillRect(x, y, w, h, c) {
    for (let yy = y; yy < y + h; yy++) for (let xx = x; xx < x + w; xx++) this.set(xx, yy, c);
  }
  line(x0, y0, x1, y1, c, thick = 1) {
    x0 = Math.round(x0); y0 = Math.round(y0); x1 = Math.round(x1); y1 = Math.round(y1);
    const dx = Math.abs(x1 - x0), dy = Math.abs(y1 - y0);
    const sx = x0 < x1 ? 1 : -1, sy = y0 < y1 ? 1 : -1;
    let err = dx - dy;
    for (;;) {
      for (let t = 0; t < thick; t++) this.set(x0, y0 + t, c);
      if (x0 === x1 && y0 === y1) break;
      const e2 = 2 * err;
      if (e2 > -dy) { err -= dy; x0 += sx; }
      if (e2 < dx) { err += dx; y0 += sy; }
    }
  }
  text(x, y, str, c, scale = 1, tracking = 1) {
    let cx = x;
    for (const chRaw of String(str).toUpperCase()) {
      const g = FONT[chRaw] || FONT[' '];
      const rows = g.split('/');
      for (let r = 0; r < GH; r++) {
        for (let k = 0; k < GW; k++) {
          if (rows[r][k] === '#') {
            this.fillRect(cx + k * scale, y + r * scale, scale, scale, c);
          }
        }
      }
      cx += (GW + tracking) * scale;
    }
    return cx;
  }
  png() {
    const raw = Buffer.alloc((this.w * 3 + 1) * this.h);
    for (let y = 0; y < this.h; y++) {
      raw[y * (this.w * 3 + 1)] = 0;
      this.px.copy(raw, y * (this.w * 3 + 1) + 1, y * this.w * 3, (y + 1) * this.w * 3);
    }
    const idat = zlib.deflateSync(raw, { level: 9 });
    const chunks = [];
    const sig = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
    const chunk = (type, data) => {
      const len = Buffer.alloc(4); len.writeUInt32BE(data.length);
      const body = Buffer.concat([Buffer.from(type, 'ascii'), data]);
      const crcTable = Canvas.crcTable || (Canvas.crcTable = (() => {
        const t = new Int32Array(256);
        for (let n = 0; n < 256; n++) {
          let c = n;
          for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1;
          t[n] = c;
        }
        return t;
      })());
      let crc = -1;
      for (const b of body) crc = crcTable[(crc ^ b) & 0xff] ^ (crc >>> 8);
      const c = Buffer.alloc(4); c.writeUInt32BE((crc ^ -1) >>> 0);
      return Buffer.concat([len, body, c]);
    };
    const ihdr = Buffer.alloc(13);
    ihdr.writeUInt32BE(this.w, 0); ihdr.writeUInt32BE(this.h, 4);
    ihdr[8] = 8; ihdr[9] = 2; ihdr[10] = 0; ihdr[11] = 0; ihdr[12] = 0;
    chunks.push(sig, chunk('IHDR', ihdr), chunk('IDAT', idat), chunk('IEND', Buffer.alloc(0)));
    return Buffer.concat(chunks);
  }
}

// ---------------------------------------------------------------------------
// data
// ---------------------------------------------------------------------------
/**
 * Two call-file formats are read: the harness output (engines[].trades) and the flat
 * breakout_v3_calls.json. They are normalised to one shape here so the renderer stays simple.
 */
function loadTrades(file) {
  const j = JSON.parse(fs.readFileSync(file, 'utf8'));
  const raw = Array.isArray(j.trades)
    ? j.trades
    : (j.engines.find((e) => Array.isArray(e.trades)) || {}).trades || [];
  return raw.map((t) => (t.decisionDay ? t : {
    symbol: t.symbol,
    decisionDay: t.decision,
    entryDay: t.entry,
    entry: t.entryPx,
    stopPx: t.stopPx,
    t1: null,
    t2: t.targetPx,
    ceiling: t.ceiling,
    r: t.netR,
    sessionsHeld: t.barsHeld,
    outcome: t.outcome,
    mfe: t.mfe,
    mae: t.mae,
  }));
}
const trades = loadTrades(FILE);

function bars(sym) {
  const raw = JSON.parse(fs.readFileSync(path.join(DAILY_DIR, sym + '.json'), 'utf8'));
  return raw.candles.map((c) => ({
    date: String(c[0]).slice(0, 10),
    open: +c[1], high: +c[2], low: +c[3], close: +c[4], volume: +c[5],
  }));
}

const BG = [13, 17, 23];
const GRID = [30, 42, 55];
const TEXT = [230, 237, 243];
const MUTED = [124, 139, 153];
const UP = [38, 166, 154];
const DOWN = [239, 83, 80];
const CEIL = [239, 83, 80];
const ENTRY = [66, 165, 245];
const STOP = [255, 167, 38];
const T1C = [102, 187, 106];
const T2C = [67, 160, 71];
const SHADE = [25, 36, 48];
const MARK = [255, 245, 157];

const W = 1200;
const PANEL = 380;
const PAD_L = 10;
const PAD_R = 96;
const PAD_T = 64;
const PAD_B = 28;
const HEAD = 66;

const resolved = [];
for (const p of PICKS) {
  const t = trades.find((x) => x.symbol === p.sym && x.decisionDay === p.day);
  if (!t) { console.error('no trade for ' + p.sym + ' ' + p.day); continue; }
  const all = bars(p.sym);
  const idx = all.findIndex((b) => b.date === p.day);
  if (idx < 21) { console.error('not enough history: ' + p.sym); continue; }
  resolved.push({ t, all, idx });
}

const H = HEAD + resolved.length * PANEL;
const cv = new Canvas(W, H, BG);

const HDR = FILE.includes('breakout_v3')
  ? ['BREAKOUT + TREND, 3R - VISUAL CHECK OF CALLS',
     'SHADED BLOCK = THE 20 BARS THE CEILING IS MEASURED FROM. RED = THAT CEILING. STOP 1.5 ATR. TARGET 3R.']
  : ['GROW ENGINE - VISUAL CHECK OF INDIVIDUAL CALLS',
     'SHADED BLOCK = THE 20 SESSIONS GROW MEASURES ITS CEILING FROM. RED = THAT CEILING.'];
cv.text(PAD_L, 16, HDR[0], TEXT, 2);
cv.text(PAD_L, 40, HDR[1], MUTED, 1);

resolved.forEach(({ t, all, idx }, n) => {
  const top = HEAD + n * PANEL;
  const from = Math.max(0, idx - BEFORE);
  const to = Math.min(all.length - 1, idx + AFTER);
  const view = all.slice(from, to + 1);

  const baseHigh = t.ceiling != null ? t.ceiling : Math.max(...all.slice(idx - 20, idx).map((b) => b.high));
  const baseLow = Math.min(...all.slice(idx - 20, idx).map((b) => b.low));
  const stopPx = t.stopPx != null ? t.stopPx : all[idx].low;

  let hi = -Infinity, lo = Infinity;
  for (const b of view) { hi = Math.max(hi, b.high); lo = Math.min(lo, b.low); }
  hi = Math.max(hi, t.t2) * 1.02;
  lo = Math.min(lo, stopPx) * 0.98;

  const plotW = W - PAD_L - PAD_R;
  const plotH = PANEL - PAD_T - PAD_B;
  const yOf = (px) => top + PAD_T + (hi - px) / (hi - lo) * plotH;
  const cw = plotW / view.length;
  const xOf = (i) => PAD_L + i * cw + cw / 2;

  // base window shading
  if (idx - 20 >= from) {
    const x0 = Math.round(PAD_L + (Math.max(from, idx - 20) - from) * cw);
    const x1 = Math.round(PAD_L + (idx - from) * cw);
    cv.fillRect(x0, top + PAD_T, x1 - x0, plotH, SHADE);
    cv.text(x0 + 4, top + PAD_T + 6, 'BASE 20', [93, 126, 160], 1);
  }

  // grid + price axis
  for (let g = 0; g <= 4; g++) {
    const px = lo + (hi - lo) * (g / 4);
    const y = Math.round(yOf(px));
    cv.line(PAD_L, y, PAD_L + plotW, y, GRID, 1);
    cv.text(PAD_L + plotW + 6, y - 3, px.toFixed(1), MUTED, 1);
  }

  // candles
  for (let i = 0; i < view.length; i++) {
    const b = view[i];
    const x = Math.round(xOf(i));
    const col = b.close >= b.open ? UP : DOWN;
    cv.line(x, yOf(b.high), x, yOf(b.low), col, 1);
    const yO = yOf(b.open), yC = yOf(b.close);
    const bodyTop = Math.min(yO, yC);
    const bodyH = Math.max(2, Math.abs(yC - yO));
    cv.fillRect(x - Math.max(1, Math.round(cw * 0.32)), bodyTop, Math.max(2, Math.round(cw * 0.64)), bodyH, col);
  }

  // levels
  const level = (px, col, label, dashed) => {
    const y = Math.round(yOf(px));
    if (dashed) {
      for (let x = PAD_L; x < PAD_L + plotW; x += 8) cv.line(x, y, Math.min(x + 4, PAD_L + plotW), y, col, 1);
    } else {
      cv.line(PAD_L, y, PAD_L + plotW, y, col, 1);
    }
    cv.text(PAD_L + 4, y - 10, label, col, 1);
  };
  level(baseHigh, CEIL, 'CEILING ' + baseHigh.toFixed(1));
  level(t.entry, ENTRY, 'ENTRY ' + t.entry.toFixed(1));
  level(stopPx, STOP, 'STOP ' + stopPx.toFixed(1));
  // T1 only exists in the older call files; the measured breakout has a single 3R target
  if (Number.isFinite(t.t1)) level(t.t1, T1C, 'T1 ' + t.t1.toFixed(1));
  if (Number.isFinite(t.t2)) level(t.t2, T2C, (Number.isFinite(t.t1) ? 'T2 ' : 'TARGET ') + t.t2.toFixed(1), true);

  // decision bar marker
  const dx = Math.round(xOf(idx - from));
  const dy = Math.round(yOf(all[idx].high));
  for (let a = 0; a < 12; a++) {
    cv.set(dx + Math.round(Math.cos(a / 12 * Math.PI * 2) * 7), dy + Math.round(Math.sin(a / 12 * Math.PI * 2) * 7), MARK);
    cv.set(dx + Math.round(Math.cos(a / 12 * Math.PI * 2) * 8), dy + Math.round(Math.sin(a / 12 * Math.PI * 2) * 8), MARK);
  }
  cv.text(dx + 11, dy - 16, 'SIGNAL', MARK, 1);

  // header for this panel
  const riskPct = ((t.entry - stopPx) / t.entry) * 100;
  const baseRangePct = ((baseHigh - baseLow) / baseLow) * 100;
  const abovePct = ((all[idx].close - baseHigh) / baseHigh) * 100;
  const verdict = t.outcome === 'STOP' ? 'FAILED' : t.outcome === 'MAX_HOLD' ? 'TIME EXIT' : 'WORKED';
  const vcol = t.outcome === 'STOP' ? DOWN : t.outcome === 'MAX_HOLD' ? [255, 202, 40] : T1C;

  cv.text(PAD_L, top + 6, t.symbol + '  SIGNAL ' + t.decisionDay, TEXT, 2);
  const rrText = t.t1 != null ? 'T1 = +8% = ' + (8 / riskPct).toFixed(2) + 'R' : 'TARGET 3R';
  cv.text(PAD_L, top + 26, 'BASE RANGE ' + baseRangePct.toFixed(1) + '%   CLOSED ' + abovePct.toFixed(2) +
    '% ABOVE CEILING   RISK ' + riskPct.toFixed(2) + '%   ' + rrText, MUTED, 1);
  const vtext = verdict + '  ' + (t.r > 0 ? '+' : '') + t.r.toFixed(2) + 'R';
  cv.text(W - PAD_R - vtext.length * 12, top + 6, vtext, vcol, 2);
  cv.text(W - PAD_R - ('ENTRY ' + t.entry + ' OPEN  HELD ' + t.sessionsHeld + 'D').length * 6, top + 26,
    'ENTRY ' + t.entry + ' OPEN  HELD ' + t.sessionsHeld + 'D', MUTED, 1);
});

fs.mkdirSync(path.dirname(OUT), { recursive: true });
fs.writeFileSync(OUT, cv.png());
console.log('wrote ' + path.relative(ROOT, OUT) + '  ' + W + 'x' + H + '  (' + resolved.length + ' panels)');
