'use strict';

const fs = require('fs');
const vm = require('vm');
const code = fs.readFileSync('public/js/scalping-app.js', 'utf8');

// Extract getBiasInfo function
const fnMatch = code.match(/function getBiasInfo\(c\) \{[\s\S]*?\n\}/);
if (!fnMatch) throw new Error('getBiasInfo not found');

const sandbox = {};
vm.runInNewContext(fnMatch[0], sandbox);
const getBiasInfo = sandbox.getBiasInfo;

console.log('=== TEST 1: APOLLO (-5.41% plunge, open offer) ===');
const apollo = {
  symbol: 'APOLLO',
  title: "AMS Update on Open Offer made to public shareholders of Premier Explosives Ltd'.",
  bias: 'NEUTRAL',
  prediction: 'NEUTRAL / ROUTINE',
  tradeStatus: 'ROUTINE_DISCLOSURE',
  confidence: 15,
  takeTrade: false,
  movePct: -5.41,
  ltp: 398.75,
  auctionAssessment: {
    status: 'ALREADY_MOVED',
    badge: '⚠️ DUMP EXHAUSTED',
    actionBtnLabel: 'Avoid Chase Short',
    confirmed: false
  }
};
const infoApollo = getBiasInfo(apollo);
console.log('Apollo isBull:', infoApollo.isBull, 'isBear:', infoApollo.isBear, 'boxLabel:', infoApollo.boxLabel);

console.log('\n=== TEST 2: IOLCP (-3.94% drop, investor presentation) ===');
const iolcp = {
  symbol: 'IOLCP',
  title: 'Investor Presentation- Q2 H1 FY27',
  bias: 'NEUTRAL',
  prediction: 'NEUTRAL / ROUTINE',
  tradeStatus: 'ROUTINE_DISCLOSURE',
  confidence: 15,
  takeTrade: false,
  movePct: -3.94,
  ltp: 177.65,
  auctionAssessment: {
    status: 'ALREADY_MOVED',
    badge: '⚠️ DUMP EXHAUSTED',
    actionBtnLabel: 'Avoid Chase Short',
    confirmed: false
  }
};
const infoIolcp = getBiasInfo(iolcp);
console.log('IOLCP isBull:', infoIolcp.isBull, 'isBear:', infoIolcp.isBear, 'boxLabel:', infoIolcp.boxLabel);

console.log('\n=== TEST 3: CONFIRMED SWEET SPOT CATALYST (+1.4% gap, major order win) ===');
const confirmedStock = {
  symbol: 'LT',
  title: 'Secured Rs 4,200 Cr mega defence contract',
  bias: 'BULLISH',
  prediction: 'BUY / GO UP',
  tradeStatus: 'TAKE_TRADE',
  confidence: 88,
  takeTrade: true,
  movePct: 1.4,
  ltp: 3620.00,
  auctionAssessment: {
    status: 'SWEET_SPOT_GAP',
    badge: '🎯 09:08 BUY CONFIRMED',
    actionBtnLabel: '🎯 09:08 Confirmed (+1.4%)',
    confirmed: true
  }
};
const infoConfirmed = getBiasInfo(confirmedStock);
console.log('LT isBull:', infoConfirmed.isBull, 'isBear:', infoConfirmed.isBear, 'boxLabel:', infoConfirmed.boxLabel);
