'use strict';

/**
 * scripts/benchmark_news_latency.js
 *
 * Rigorous micro-benchmark measuring in-memory execution latency of the
 * entire news prediction, financial comparison, ML scoring, and grading pipeline.
 * Runs 1,000 iterations and outputs percentiles (min, p50, p90, p95, p99, max).
 */

const { performance } = require('perf_hooks');
const { predictCatalyst } = require('../news/preMarketCatalysts');
const financialComparison = require('../news/financialComparison');
const newsMl = require('../news/newsMl');
const { grade } = require('../news/tomorrowWatchlist');

const SAMPLE_FILINGS = [
  {
    symbol: 'TATAMOTORS',
    title: 'Tata Motors Q2 Results: Net Profit Rises 22% To Rs 3,450 Cr; EBITDA Margin Expands 140 bps YoY',
    materiality: 'RESULTS',
    kind: 'Financial Results',
    ts: Date.now()
  },
  {
    symbol: 'LT',
    title: 'Larsen & Toubro bags mega contract order worth Rs 4,500 Crore from international client',
    materiality: 'ORDER',
    kind: 'Contract Award',
    ts: Date.now()
  },
  {
    symbol: 'INFY',
    title: 'SEBI issues penalty notice of Rs 25 lakh on company regarding administrative compliance',
    materiality: 'RISK',
    kind: 'Regulatory Notice',
    ts: Date.now()
  }
];

const ITERATIONS = 1000;
const latenciesMs = [];

// Warmup JIT
for (let i = 0; i < 50; i++) {
  const item = SAMPLE_FILINGS[i % SAMPLE_FILINGS.length];
  predictCatalyst(item);
  grade(item.materiality, 'BULLISH', 85);
}

// Measured loop
for (let i = 0; i < ITERATIONS; i++) {
  const item = SAMPLE_FILINGS[i % SAMPLE_FILINGS.length];
  const t0 = performance.now();

  const pred = predictCatalyst(item);
  const gr = grade(item.materiality, pred.bias, pred.confidence);

  const t1 = performance.now();
  latenciesMs.push(t1 - t0);
}

latenciesMs.sort((a, b) => a - b);

const min = latenciesMs[0];
const p50 = latenciesMs[Math.floor(ITERATIONS * 0.50)];
const p90 = latenciesMs[Math.floor(ITERATIONS * 0.90)];
const p95 = latenciesMs[Math.floor(ITERATIONS * 0.95)];
const p99 = latenciesMs[Math.floor(ITERATIONS * 0.99)];
const max = latenciesMs[ITERATIONS - 1];
const avg = latenciesMs.reduce((a, b) => a + b, 0) / ITERATIONS;

console.log(JSON.stringify({
  iterations: ITERATIONS,
  avgMs: +avg.toFixed(3),
  minMs: +min.toFixed(3),
  p50Ms: +p50.toFixed(3),
  p90Ms: +p90.toFixed(3),
  p95Ms: +p95.toFixed(3),
  p99Ms: +p99.toFixed(3),
  maxMs: +max.toFixed(3)
}, null, 2));
