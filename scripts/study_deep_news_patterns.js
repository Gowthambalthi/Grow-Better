'use strict';

const fs = require('fs');
const path = require('path');
const readline = require('readline');

const ITEMS = path.join(__dirname, '..', 'data', 'news', 'items.jsonl');
const MOVES = path.join(__dirname, '..', 'data', 'news', 'company_moves.json');

async function run() {
  const moves = JSON.parse(fs.readFileSync(MOVES, 'utf8'));
  const byPair = moves.byPair || {};
  console.log(`Loaded ${Object.keys(byPair).length} measured (headline, company) pairs.`);

  const titlesById = new Map();
  const rl = readline.createInterface({ input: fs.createReadStream(ITEMS), crlfDelay: Infinity });
  for await (const line of rl) {
    if (!line) continue;
    let j; try { j = JSON.parse(line); } catch(_) { continue; }
    if (j.id && j.title) {
      titlesById.set(j.id, {
        title: j.title,
        date: j.date,
        cat: j.category,
        dir: j.direction,
      });
    }
  }
  console.log(`Loaded ${titlesById.size} titles from items.jsonl.`);

  // Enrich pairs
  const enriched = [];
  for (const [key, m] of Object.entries(byPair)) {
    const id = key.split('|')[0];
    const sym = key.split('|')[1];
    const meta = titlesById.get(id);
    if (!meta) continue;
    enriched.push({
      id,
      sym,
      ...meta,
      day0Move: m.p,
      abnormalReturn: m.a,
      day1Move: m.p1,
      day1Abnormal: m.a1
    });
  }

  console.log(`Successfully joined ${enriched.length} pairs with full headline metadata.`);

  // 1. Crore Size Analysis for DEALS
  const dealsWithCrore = [];
  for (const e of enriched) {
    if (e.cat === 'deals' && e.dir === 'UP') {
      const match = e.title.match(/(?:inr|rs\.?|₹)?\s*([\d,]+(?:\.\d+)?)\s*(?:cr|crore)/i);
      if (match && match[1]) {
        const cr = Number(String(match[1]).replace(/,/g, ''));
        dealsWithCrore.push({ crore: cr, ...e });
      }
    }
  }

  console.log(`Found ${dealsWithCrore.length} UP deals with stated crore values.`);

  const mega = dealsWithCrore.filter(d => d.crore >= 1000);
  const mid = dealsWithCrore.filter(d => d.crore >= 200 && d.crore < 1000);
  const small = dealsWithCrore.filter(d => d.crore < 200);

  const meanP = a => a.length ? a.reduce((s, x) => s + x.day0Move, 0) / a.length : 0;
  const meanA = a => a.length ? a.reduce((s, x) => s + (x.abnormalReturn || 0), 0) / a.length : 0;
  const winP = a => a.length ? (a.filter(x => x.day0Move > 0).length / a.length) * 100 : 0;
  const meanP1 = a => a.length ? a.reduce((s, x) => s + (x.day1Move || 0), 0) / a.length : 0;

  console.log('\n--- CRORE VALUE DISCOVERY (ORDER WINS) ---');
  console.log(`Mega Orders (>= ₹1,000 Cr) [n=${mega.length}]: Day0 Move = +${meanP(mega).toFixed(2)}% (Abnormal = +${meanA(mega).toFixed(2)}%, Win Rate = ${winP(mega).toFixed(1)}%) | Day1 Move = +${meanP1(mega).toFixed(2)}%`);
  console.log(`Mid Orders  (₹200 - ₹1,000 Cr)[n=${mid.length}]: Day0 Move = +${meanP(mid).toFixed(2)}% (Abnormal = +${meanA(mid).toFixed(2)}%, Win Rate = ${winP(mid).toFixed(1)}%) | Day1 Move = +${meanP1(mid).toFixed(2)}%`);
  console.log(`Small Orders (< ₹200 Cr)      [n=${small.length}]: Day0 Move = +${meanP(small).toFixed(2)}% (Abnormal = +${meanA(small).toFixed(2)}%, Win Rate = ${winP(small).toFixed(1)}%) | Day1 Move = +${meanP1(small).toFixed(2)}%`);

  // 2. Keyword Quality Analysis for RESULTS (Beats vs Guidance)
  const resultsUp = enriched.filter(e => e.cat === 'results' && e.dir === 'UP');
  const marginExpanded = resultsUp.filter(r => /margin|ebitda/i.test(r.title));
  const recordPat = resultsUp.filter(r => /record|all-time/i.test(r.title));
  const genericJump = resultsUp.filter(r => /jump|rise|surge|up/i.test(r.title) && !/margin|ebitda|record/i.test(r.title));

  console.log('\n--- EARNINGS BEAT KEYWORD QUALIFIERS ---');
  console.log(`Margin / EBITDA Expansion [n=${marginExpanded.length}]: Day0 Move = +${meanP(marginExpanded).toFixed(2)}% (Abnormal = +${meanA(marginExpanded).toFixed(2)}%, Win Rate = ${winP(marginExpanded).toFixed(1)}%)`);
  console.log(`Record / All-Time High PAT[n=${recordPat.length}]: Day0 Move = +${meanP(recordPat).toFixed(2)}% (Abnormal = +${meanA(recordPat).toFixed(2)}%, Win Rate = ${winP(recordPat).toFixed(1)}%)`);
  console.log(`Generic "PAT Rises/Jumps" [n=${genericJump.length}]: Day0 Move = +${meanP(genericJump).toFixed(2)}% (Abnormal = +${meanA(genericJump).toFixed(2)}%, Win Rate = ${winP(genericJump).toFixed(1)}%)`);

  // 3. Day of Week Effect
  const byDow = { Mon: [], Tue: [], Wed: [], Thu: [], Fri: [] };
  const dows = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  for (const e of enriched) {
    const dow = dows[new Date(e.date + 'T00:00:00Z').getUTCDay()];
    if (byDow[dow]) byDow[dow].push(e);
  }

  console.log('\n--- DAY OF WEEK PATTERNS ACROSS ALL EVENTS ---');
  for (const [d, list] of Object.entries(byDow)) {
    console.log(`${d} [n=${list.length}]: Day0 Mean = ${meanP(list).toFixed(2)}%, Abnormal = ${meanA(list).toFixed(2)}%, Win Rate = ${winP(list).toFixed(1)}%`);
  }
}

run();
