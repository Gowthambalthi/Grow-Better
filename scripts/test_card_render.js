const fs = require('fs');
const vm = require('vm');

let code = fs.readFileSync('public/js/scalping-app.js', 'utf8');
const startIdx = code.indexOf('const CatalystCard = React.memo');
const endIdx = code.indexOf('const GrowwMoverCard = React.memo');
let fnCode = code.slice(startIdx, endIdx).replace('const CatalystCard', 'var CatalystCard');

const React = {
  memo: fn => fn,
  createElement: (tag, props, ...children) => ({ tag, props, children }),
  Fragment: 'Fragment',
  useState: init => [init, () => {}],
  useEffect: () => {},
  useRef: init => ({ current: init }),
  useMemo: fn => fn()
};

const ctx = {
  React,
  useState: React.useState,
  useEffect: React.useEffect,
  useRef: React.useRef,
  useMemo: React.useMemo,
  ArrowMeter: () => ({ tag: 'ArrowMeter' }),
  getBiasInfo: () => ({}),
  getCatalystProbability: () => 85,
  sweetAndShortRationale: () => 'Short explanation',
  formatCategory: () => 'Order',
  getCompanyTier: () => ({ name: 'MICROCAP' }),
  console
};

vm.createContext(ctx);
vm.runInContext(fnCode, ctx);

const dbl = {
  symbol: 'DBL',
  title: 'Dilip Buildcon: Bags ₹419.47 Cr order',
  ltp: 397.35,
  dayMovePct: 2.9,
  marketCapCategory: 'MICROCAP'
};

const card = ctx.CatalystCard({ c: dbl });

function inspect(node, depth = 0) {
  if (!node) return;
  const indent = ' '.repeat(depth * 2);
  const tag = node.tag || 'unknown';
  const cls = node.props?.className || '';
  console.log(`${indent}<${tag} class="${cls}">`);
  if (Array.isArray(node.children)) {
    for (const ch of node.children) {
      if (typeof ch === 'object') inspect(ch, depth + 1);
      else if (ch) console.log(`${indent}  ${String(ch).slice(0, 40)}`);
    }
  }
}

console.log('--- DBL TREE ---');
inspect(card);
