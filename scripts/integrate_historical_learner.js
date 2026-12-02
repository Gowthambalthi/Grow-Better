'use strict';

const fs = require('fs');
const path = require('path');

const PMC_FILE = path.join(__dirname, '..', 'news', 'preMarketCatalysts.js');
let pmcSrc = fs.readFileSync(PMC_FILE, 'utf8');

// Update enrichCatalystTradeGeometry in PMC to respect HISTORICAL_FADE
pmcSrc = pmcSrc.replace(
  "if (res.tradeStatus !== 'ALREADY_MOVED') {",
  "if (res.tradeStatus !== 'ALREADY_MOVED' && res.tradeStatus !== 'HISTORICAL_FADE') {"
);
// replace second occurrence
pmcSrc = pmcSrc.replace(
  "if (res.tradeStatus !== 'ALREADY_MOVED') {",
  "if (res.tradeStatus !== 'ALREADY_MOVED' && res.tradeStatus !== 'HISTORICAL_FADE') {"
);

// Update else recommendation
const oldRec = "res.recommendation = (res.tradeStatus === 'ALREADY_MOVED' || (res.prediction && res.prediction.includes('ALREADY MOVED')))\r\n      ? 'DO NOT CHASE / ALREADY MOVED'\r\n      : 'AVOID / WATCH';";
const newRec = "res.recommendation = (res.tradeStatus === 'ALREADY_MOVED' || (res.prediction && res.prediction.includes('ALREADY MOVED')))\r\n      ? 'DO NOT CHASE / ALREADY MOVED'\r\n      : ((res.tradeStatus === 'HISTORICAL_FADE' || (res.prediction && res.prediction.includes('HISTORICAL FADE')))\r\n        ? 'DO NOT CHASE / HISTORICAL FADE'\r\n        : 'AVOID / WATCH');";

if (pmcSrc.includes(oldRec)) {
  pmcSrc = pmcSrc.replace(oldRec, newRec);
} else {
  // Try normalized
  const normOld = oldRec.replace(/\r\n/g, '\n');
  const normNew = newRec.replace(/\r\n/g, '\n');
  if (pmcSrc.replace(/\r\n/g, '\n').includes(normOld)) {
    pmcSrc = pmcSrc.replace(/\r\n/g, '\n').replace(normOld, normNew).replace(/\n/g, '\r\n');
  }
}

// Add guard in enrichCatalystTradeGeometry before return
const enrichEndOld = '  return res;\r\n}\r\n\r\nfunction predictCatalyst';
const enrichEndNew = `  if (res.tradeStatus === 'HISTORICAL_FADE') {
    res.takeTrade = false;
    res.recommendation = 'DO NOT CHASE / HISTORICAL FADE';
  }
  return res;
}\r\n\r\nfunction predictCatalyst`;

if (pmcSrc.includes(enrichEndOld)) {
  pmcSrc = pmcSrc.replace(enrichEndOld, enrichEndNew.replace(/\n/g, '\r\n'));
} else {
  const normOld = enrichEndOld.replace(/\r\n/g, '\n');
  const normNew = enrichEndNew.replace(/\r\n/g, '\n');
  if (pmcSrc.replace(/\r\n/g, '\n').includes(normOld)) {
    pmcSrc = pmcSrc.replace(/\r\n/g, '\n').replace(normOld, normNew).replace(/\n/g, '\r\n');
  }
}

fs.writeFileSync(PMC_FILE, pmcSrc, 'utf8');
console.log('Updated PMC tradeStatus guards for HISTORICAL_FADE.');
