/**
 * scripts/dedupeWireStore.js — collapse syndicated duplicates the wire lane already wrote.
 *
 * WHY. The store's id is sha1(date + FULL title), so the same story syndicated with a different
 * tail ("...Q2 profit surges" / "...Q2 profit surges, EBITDA up 20%") is two rows. `fastWire.js`
 * now refuses a near-duplicate title at write time, but it cannot remove rows written before that
 * rule existed: on 2026-10-29 the news tab showed 28 duplicate rows in its top 50.
 *
 * SCOPE. Only rows whose `lane` is `wire` are touched — the archive harvest's history is left
 * exactly as it is, because changing what the store already recorded is not this script's job.
 * Within a group the OLDEST firstSeenAt wins (the first sighting is the real one; a later copy is
 * the duplicate).
 *
 *   node scripts/dedupeWireStore.js            # dry run: report only
 *   node scripts/dedupeWireStore.js --apply    # rewrite items.jsonl
 */
'use strict';

const fs = require('fs');
const path = require('path');

const ROOT = path.resolve(__dirname, '..');
const STORE = path.join(ROOT, 'data', 'news', 'items.jsonl');
const APPLY = process.argv.includes('--apply');

const keyOf = (t) => String(t || '').toLowerCase().replace(/[^a-z0-9]+/g, '').slice(0, 60);

function main() {
  if (!fs.existsSync(STORE)) { console.log('no store at ' + STORE); process.exit(2); }
  const lines = fs.readFileSync(STORE, 'utf8').split('\n');
  const keep = new Array(lines.length).fill(true);
  const byKey = new Map();
  let wireRows = 0;

  lines.forEach((line, i) => {
    if (!line.trim()) return;
    let row;
    try { row = JSON.parse(line); } catch (_) { return; }          // a torn line is left alone
    if (!row || row.lane !== 'wire') return;
    wireRows += 1;
    const k = keyOf(row.title);
    if (!k) return;
    const seen = byKey.get(k);
    if (!seen) { byKey.set(k, { i, at: Number(row.firstSeenAt) || Number(row.ts) || 0, title: row.title }); return; }
    const at = Number(row.firstSeenAt) || Number(row.ts) || 0;
    if (at < seen.at) { keep[seen.i] = false; byKey.set(k, { i, at, title: row.title }); }
    else keep[i] = false;
  });

  const dropped = keep.filter((k) => !k).length;
  console.log('store rows  : ' + (lines.length - 1));
  console.log('wire rows   : ' + wireRows);
  console.log('duplicates  : ' + dropped);
  if (!APPLY) { console.log('dry run — pass --apply to rewrite'); return; }
  if (!dropped) { console.log('nothing to remove'); return; }

  const backup = STORE.replace(/\.jsonl$/, '.dedupe-backup.jsonl');
  fs.copyFileSync(STORE, backup);
  fs.writeFileSync(STORE, lines.filter((_, i) => keep[i]).join('\n'), 'utf8');
  console.log('rewritten   : ' + STORE);
  console.log('backup      : ' + path.relative(ROOT, backup));
}

if (require.main === module) main();
