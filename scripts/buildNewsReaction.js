#!/usr/bin/env node
'use strict';

/**
 * DO THE LABELS ACTUALLY POINT THE RIGHT WAY? Measured on 1-minute candles.
 *
 * The feed labels a headline UP or DOWN. The owner's complaint is that the stock then moves
 * the other way. That is a testable claim, and the data to test it has been sitting here:
 * every symbol-linked headline has a timestamp, and data/ohlcv_1m_full has its minute bars.
 *
 * For each headline this measures the move from the first bar at/after publication to
 * +15, +30, +60 and +120 minutes (same session only), then aggregates by (category,
 * direction). What comes out is the honest answer to two questions:
 *
 *   1. is a "DOWN" headline followed by a fall?  (hit rate, and the mean move)
 *   2. after how many MINUTES does that move actually appear?  (the horizon)
 *
 * Writes data/news/reaction_stats.json for the predictor, and prints the calibration.
 *
 *   node docs/measurements/scratch/news_reaction_study.js
 */

const fs = require('fs');
const path = require('path');
const readline = require('readline');

const ROOT = path.join(__dirname, '..');
const ITEMS = path.join(ROOT, 'data', 'news', 'items.jsonl');
const FLASH = path.join(ROOT, 'data', 'news', 'flash.jsonl');
const CORPUS = path.join(ROOT, 'data', 'ohlcv_1m_full');
const OUT = path.join(ROOT, 'data', 'news', 'reaction_stats.json');

const HORIZONS = [15, 30, 60, 120];
const MIN_N = 25;                       // a group smaller than this is not a prediction
const istStamp = (ms) => new Date(Number(ms) + 330 * 60000).toISOString().slice(0, 16).replace('T', ' ');

async function loadNews() {
  const bySymbol = new Map();
  const add = (o, category, direction) => {
    const syms = Array.isArray(o.symbols) && o.symbols.length ? o.symbols : (o.symbol ? [o.symbol] : []);
    const ts = Number(o.ts) || (o.published ? Date.parse(o.published) : 0);
    if (!syms.length || !ts) return 0;
    const cat = String(category || o.category || 'other').toLowerCase();
    const dir = String(direction || o.direction || '').toUpperCase();
    if (dir !== 'UP' && dir !== 'DOWN') return 0;
    let n = 0;
    for (const s of syms) {
      const sym = String(s).trim().toUpperCase();
      if (!sym) continue;
      if (!bySymbol.has(sym)) bySymbol.set(sym, []);
      bySymbol.get(sym).push({ ts, cat, dir, id: o.id || null });
      n++;
    }
    return n;
  };

  let counted = 0;
  for (const file of [ITEMS, FLASH]) {
    if (!fs.existsSync(file)) continue;
    const rl = readline.createInterface({ input: fs.createReadStream(file), crlfDelay: Infinity });
    for await (const line of rl) {
      if (!line) continue;
      let o; try { o = JSON.parse(line); } catch (_) { continue; }
      counted += add(o, o.category, o.direction);
    }
  }
  return { bySymbol, counted };
}

/** Offsets of a symbol's 1m bars, indexed by their IST stamp for a binary search. */
function timeIndexOf(candles) {
  return (stamp) => {
    let lo = 0, hi = candles.length - 1, ans = -1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (String(candles[mid][0]).slice(0, 16) >= stamp) { ans = mid; hi = mid - 1; } else lo = mid + 1;
    }
    return ans;
  };
}

function run() {
  return loadNews().then(({ bySymbol, counted }) => {
    console.log('directional, symbol-linked headlines : ' + counted.toLocaleString('en-IN'));
    console.log('symbols carrying them                : ' + bySymbol.size.toLocaleString('en-IN'));

    const groups = new Map();       // cat|dir -> { rets: {15:[],30:[],60:[],120:[]}, n }
    const add = (key, h, r) => {
      if (!groups.has(key)) groups.set(key, { n: 0, rets: {} });
      const g = groups.get(key);
      (g.rets[h] = g.rets[h] || []).push(r);
    };

    const files = fs.readdirSync(CORPUS).filter((f) => f.endsWith('.json'));
    let measured = 0, skippedNoBars = 0, skippedNoSession = 0;
    const perSymbolItems = [];

    for (const file of files) {
      const sym = file.replace('.json', '');
      const items = bySymbol.get(sym);
      if (!items || !items.length) continue;
      let data;
      try { data = JSON.parse(fs.readFileSync(path.join(CORPUS, file), 'utf8')); } catch (_) { continue; }
      const candles = data.candles || [];
      if (candles.length < 30) continue;
      const idxOf = timeIndexOf(candles);

      for (const it of items) {
        const stamp = istStamp(it.ts);
        const i0 = idxOf(stamp);
        if (i0 < 0) { skippedNoBars++; continue; }
        const day = String(candles[i0][0]).slice(0, 10);
        const base = Number(candles[i0][4]);
        if (!(base > 0)) { skippedNoBars++; continue; }
        // Same session only: a horizon that would cross the close is not measurable.
        const lastOfDay = (() => {
          let j = i0;
          while (j + 1 < candles.length && String(candles[j + 1][0]).slice(0, 10) === day) j++;
          return j;
        })();
        if (lastOfDay - i0 < 5) { skippedNoSession++; continue; }
        measured++;
        perSymbolItems.push({ sym, stamp, day });
        for (const h of HORIZONS) {
          const j = Math.min(i0 + h, lastOfDay);
          if (j <= i0) continue;
          const px = Number(candles[j][4]);
          if (!(px > 0)) continue;
          add(it.cat + '|' + it.dir, h, ((px - base) / base) * 100);
        }
      }
    }

    console.log('headlines joined to candles          : ' + measured.toLocaleString('en-IN') +
      '  (no bars ' + skippedNoBars + ', session too short ' + skippedNoSession + ')');

    const mean = (a) => a.length ? a.reduce((s, x) => s + x, 0) / a.length : null;
    const median = (a) => {
      if (!a.length) return null;
      const s = a.slice().sort((x, y) => x - y);
      const m = s.length >> 1;
      return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
    };
    const upShare = (a) => a.length ? (a.filter((x) => x > 0).length / a.length) * 100 : null;
    // A t-statistic on the mean, so a "lean" with 25 samples is not mistaken for an edge.
    const tStat = (a) => {
      if (a.length < 3) return null;
      const m = mean(a);
      const v = a.reduce((s, x) => s + (x - m) * (x - m), 0) / (a.length - 1);
      const se = Math.sqrt(v / a.length);
      return se > 0 ? m / se : null;
    };

    const rows = [];
    for (const [key, g] of groups.entries()) {
      const [cat, dir] = key.split('|');
      const best = HORIZONS.map((h) => {
        const a = g.rets[h] || [];
        return { h, n: a.length, mean: mean(a), median: median(a), up: upShare(a), t: tStat(a) };
      }).filter((r) => r.n >= MIN_N);
      if (!best.length) continue;
      // The horizon the label is supposed to pay off in: the one with the largest |mean|.
      const lead = best.slice().sort((a, b) => Math.abs(b.mean) - Math.abs(a.mean))[0];
      rows.push({ cat, dir, n: lead.n, best, lead });
    }
    rows.sort((a, b) => Math.abs(b.lead.mean) - Math.abs(a.lead.mean));

    console.log('\n=== WHAT EACH LABEL ACTUALLY DID (%, from the first bar after publication) ===');
    console.log('category     label  n     +15m   +30m   +60m  +120m   %up   t(best)  read');
    for (const r of rows) {
      const at = (h) => {
        const b = r.best.find((x) => x.h === h);
        return b ? b.mean.toFixed(2).padStart(7) : '      —';
      };
      // "read" answers the owner's question directly: does the label point the right way?
      const rightWay = r.dir === 'UP' ? r.lead.mean > 0 : r.lead.mean < 0;
      const strong = Math.abs(r.lead.t || 0) >= 2;
      const read = !rightWay ? (strong ? 'CONTRADICTED' : 'contradicted?') : (strong ? 'holds' : 'weak');
      console.log(r.cat.padEnd(12) + r.dir.padEnd(6) + String(r.n).padStart(5) +
        at(15) + at(30) + at(60) + at(120) +
        (r.lead.up == null ? '     —' : r.lead.up.toFixed(0).padStart(6)) +
        (r.lead.t == null ? '      —' : r.lead.t.toFixed(2).padStart(8)) + '  ' + read);
    }

    // The predictor table: for every group with enough samples, the measured sign and the
    // horizon it is measured over. A group whose lead is contradicted carries the flipped
    // read, because that is what the history says the stock does.
    const predict = {};
    for (const r of rows) {
      if (Math.abs(r.lead.t || 0) < 1.5) continue;     // not signal, just noise
      const key = r.cat + '|' + r.dir;
      predict[key] = {
        n: r.n,
        minutes: r.lead.h,
        pct: +r.lead.mean.toFixed(3),
        upShare: r.lead.up == null ? null : +r.lead.up.toFixed(1),
        t: r.lead.t == null ? null : +r.lead.t.toFixed(2),
        expectedDir: r.lead.mean > 0 ? 'UP' : 'DOWN',
        labelAgrees: (r.dir === 'UP') === (r.lead.mean > 0),
      };
    }

    const out = {
      builtAt: new Date().toISOString(),
      method: 'first 1m bar at/after publication -> close at +15/+30/+60/+120 min, same session',
      horizons: HORIZONS,
      minN: MIN_N,
      measured,
      groups: Object.keys(predict).length,
      predict,
    };
    fs.writeFileSync(OUT, JSON.stringify(out, null, 2));
    console.log('\ngroups with a usable lean : ' + Object.keys(predict).length + ' of ' + rows.length);
    console.log('written: ' + path.relative(ROOT, OUT));
    return out;
  });
}

run().catch((e) => { console.error(e); process.exit(1); });
