/**
 * scripts/study_headline_keyword_failures.js
 *
 * Microstructural Text Mining across 8,232 measured news event pairs.
 * Isolates exact headline phrases that systematically FAIL (bleed / trap)
 * versus phrases that systematically WIN (expand / run).
 */

const fs = require('fs');
const path = require('path');
const store = require('../news/newsStore');

const COMPANY_MOVES_FILE = path.join(__dirname, '..', 'data', 'news', 'company_moves.json');
const OUTPUT_FILE = path.join(__dirname, '..', 'data', 'news', 'keyword_failure_study.json');

function calculateWilsonCI(k, n, confidence = 0.95) {
  if (n === 0) return { lower: 0, upper: 0, center: 0 };
  const z = confidence === 0.95 ? 1.95996 : 2.576;
  const p = k / n;
  const denom = 1 + (z * z) / n;
  const center = (p + (z * z) / (2 * n)) / denom;
  const half = (z * Math.sqrt((p * (1 - p) + (z * z) / (4 * n)) / n)) / denom;
  return {
    lower: +(Math.max(0, center - half) * 100).toFixed(1),
    upper: +(Math.min(1, center + half) * 100).toFixed(1),
    center: +(center * 100).toFixed(1)
  };
}

function calculateTStat(arr) {
  if (!arr || arr.length < 2) return 0;
  const n = arr.length;
  const mean = arr.reduce((a, b) => a + b, 0) / n;
  const variance = arr.reduce((acc, x) => acc + Math.pow(x - mean, 2), 0) / (n - 1);
  const std = Math.sqrt(variance);
  if (std === 0) return 0;
  return +(mean / (std / Math.sqrt(n))).toFixed(2);
}

function runKeywordStudy() {
  console.log('Loading 98,517 stored headlines and 8,232 measured pairs...');
  const allHeadlines = store.readItems();
  const headlineMap = new Map();
  for (const h of allHeadlines) {
    if (h.id) headlineMap.set(h.id, h);
  }

  const movesRaw = JSON.parse(fs.readFileSync(COMPANY_MOVES_FILE, 'utf8'));
  const pairs = movesRaw.byPair || {};
  const pairKeys = Object.keys(pairs);

  const events = [];
  for (const key of pairKeys) {
    const [hId, sym] = key.split('|');
    const pairData = pairs[key];
    const headline = headlineMap.get(hId);
    if (!headline) continue;

    events.push({
      symbol: sym,
      date: pairData.s,
      title: (headline.title || '').toLowerCase(),
      p: pairData.p,
      a: pairData.a,
      p1: pairData.p1,
      a1: pairData.a1
    });
  }

  console.log(`Enriched ${events.length} event pairs with full text.\n`);

  const patterns = [
    // Negative / Trap patterns
    { name: 'CEO / CFO Resignation', test: t => t.includes('resignation') || t.includes('steps down') || t.includes('quits') },
    { name: 'Regulatory Order / Notice / Penalty / GST', test: t => t.includes('penalty') || t.includes('tax') || t.includes('gst') || t.includes('show cause') || t.includes('order passed') },
    { name: 'Search / Raid / CBI / ED / IT Dept', test: t => t.includes('search') || t.includes('raid') || t.includes('cbi') || t.includes('enforcement directorate') || t.includes('income tax') },
    { name: 'Credit Rating Downgrade', test: t => t.includes('downgrade') || (t.includes('rating') && t.includes('revised down')) },
    { name: 'Promoter Stake Sale / Block / Offer for Sale', test: t => t.includes('ofs') || t.includes('stake sale') || t.includes('divests') || t.includes('dilution') },
    { name: 'Lowest Bidder (L1) [NOT contract award]', test: t => (t.includes('l1') || t.includes('lowest bidder')) && !t.includes('received order') && !t.includes('bags order') },
    { name: 'Board Meeting / Dividend / Split Notice', test: t => t.includes('board meeting') || t.includes('dividend') || t.includes('bonus') || t.includes('split') },

    // Positive / Runner patterns
    { name: 'Firm Contract / Order Award (Bags / Wins / Secured)', test: t => (t.includes('bags order') || t.includes('wins order') || t.includes('secures order') || t.includes('contract worth')) && !t.includes('l1') },
    { name: 'Demerger / Scheme of Arrangement / Amalgamation', test: t => t.includes('demerger') || t.includes('amalgamation') || t.includes('restructuring') || t.includes('scheme of arrangement') },
    { name: 'USFDA / Regulatory Clearance / Inspection Zero Observations', test: t => t.includes('usfda') || t.includes('eir') || t.includes('zero 483') || t.includes('zero observation') || t.includes('approval') },
    { name: 'Patent Grant / Exclusive License', test: t => t.includes('patent') || t.includes('exclusive license') || t.includes('intellectual property') },
    { name: 'Quality Earnings: Margin / EBITDA Beat / Record High', test: t => (t.includes('margin') || t.includes('ebitda') || t.includes('record profit') || t.includes('all-time high')) && !t.includes('drop') && !t.includes('fall') }
  ];

  const results = [];

  console.log('------------------------------------------------------------------------------------------------------------------');
  console.log('EMPIRICAL TEXT PATTERN AUDIT ACROSS 8,232 EVENT DAYS: WHAT SYSTEMATICALLY WINS VS FAILS');
  console.log('Keyword Pattern                                  |   N   | Win Rate (95% CI)         | Day 0 Ret | Abnormal  | Day 1 Ret | t-stat');
  console.log('-------------------------------------------------|-------|---------------------------|-----------|-----------|-----------|-------');

  for (const p of patterns) {
    const matched = events.filter(e => p.test(e.title));
    const n = matched.length;
    if (n === 0) continue;
    const wins = matched.filter(e => e.p > 0).length;
    const ci = calculateWilsonCI(wins, n);
    const day0Mean = +(matched.reduce((a, b) => a + b.p, 0) / n).toFixed(2);
    const abnMean = +(matched.reduce((a, b) => a + (b.a || b.p), 0) / n).toFixed(2);
    const day1Mean = +(matched.reduce((a, b) => a + (b.p1 || 0), 0) / n).toFixed(2);
    const t = calculateTStat(matched.map(e => e.p));

    results.push({
      name: p.name,
      n,
      winRate: ci.center,
      ci: [ci.lower, ci.upper],
      day0Mean,
      abnMean,
      day1Mean,
      t
    });

    console.log(`${p.name.padEnd(48)} | ${String(n).padStart(5)} | ${String(ci.center + '%').padStart(6)} [${ci.lower}%-${ci.upper}%] | ${((day0Mean >= 0 ? '+' : '') + day0Mean.toFixed(2) + '%').padStart(9)} | ${((abnMean >= 0 ? '+' : '') + abnMean.toFixed(2) + '%').padStart(9)} | ${((day1Mean >= 0 ? '+' : '') + day1Mean.toFixed(2) + '%').padStart(9)} | ${String(t).padStart(5)}`);
  }
  console.log('------------------------------------------------------------------------------------------------------------------\n');

  fs.writeFileSync(OUTPUT_FILE, JSON.stringify(results, null, 2));
  console.log(`Saved text mining analysis to ${OUTPUT_FILE}`);
}

runKeywordStudy();
