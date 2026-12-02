'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const appPath = path.join(__dirname, '..', 'public', 'js', 'scalping-app.js');
let raw = fs.readFileSync(appPath, 'utf8');
const isCRLF = raw.includes('\r\n');
let content = raw.replace(/\r\n/g, '\n');

// 1. In getCatalystProbability, replace function body with Tape Supremacy first
const startMarker = "function getCatalystProbability(c) {";
const endMarker = "function TopNewsSquareBox({";
const startIndex = content.indexOf(startMarker);
const endIndex = content.indexOf(endMarker);

if (startIndex === -1 || endIndex === -1) {
  console.error('Markers not found!');
  process.exit(1);
}

const replacementProb = `function getCatalystProbability(c, liveQuote) {
  if (!c) return 0;
  const paperText = String(c.title || "") + " " + String(c.kind || "") + " " + String(c.category || "") + " " + String(c.description || "");
  const isPaper = /regulation\\s*30|listing\\s+obligations?|newspaper\\s+publication|postal\\s+ballot|transcript|audio\\s+recording|trading\\s+window|shareholding\\s+pattern|compliance\\s+certificate|investor\\s+presentation|investor\\s+meet|institutional\\s+investor|\\banalyst\\b|con\\.?\\s*call|earnings\\s+call|book\\s+closure|record\\s+date|loss\\s+of\\s+share|duplicate\\s+share|\\bdemat\\b|esop|esos|annual\\s+report|scrutinizer|voting\\s+results|code\\s+of\\s+(?:conduct|practices)|familiarisation|shareholding/i.test(paperText);
  const hasHardNews = /order\\s+(?:win|bagged|received)|\\bbags?\\b|contract|acquisition|merger|amalgamation|dividend|buyback|bonus\\s+issue|rights\\s+issue|usfda|\\bfda\\b|penalty|raid|investigation|sebi\\s+(?:probe|order)|net\\s+profit|\\bpat\\b|revenue|crore|capacity|expansion|plant|shutdown|fire|cyber|hack|breach|approval|\\bdeal\\b|mou/i.test(paperText);
  if (isPaper && !hasHardNews) return 0;
  const labelStr = String((c.badge || "") + " " + (c.actionBtnLabel || "") + " " + (c.tradeStatus || ""));
  if (/priced\\s+in|do\\s+not\\s+chase|stale|routine|untradeable/i.test(labelStr)) {
    return 0;
  }
  const bias = getBiasInfo(c);
  if (bias.isUntradeable || bias.isRoutine || bias.isStaleYesterday) {
    return 0;
  }

  // TAPE SUPREMACY (Runs BEFORE any historical win rate or ML probability)
  const qMove = (liveQuote && liveQuote.changePct != null) ? Number(liveQuote.changePct) : null;
  const movePct = qMove != null ? qMove : Number(c.dayMovePct != null ? c.dayMovePct : c.movePct != null ? c.movePct : 0);
  const isTapeRed = movePct < 0;
  const text = ((c.title || "") + " " + (c.description || "") + " " + (c.kind || "")).toLowerCase();
  const isBearishNews = c.direction === "DOWN" || c.bias === "BEARISH" || /loss\\s+widens|net\\s+loss|profit\\s+plunges|pat\\s+falls|miss|severe\\s+miss|fraud|raid|penalty|nclt|insolvency/i.test(text);

  // 1. TAPE IS IN THE RED (movePct < 0):
  if (isTapeRed) {
    if (isBearishNews) {
      // Genuine bearish short catalyst confirmed by falling tape:
      return Math.min(93, Math.max(72, Math.round(70 + Math.abs(movePct) * 4)));
    } else {
      // POSITIVE NEWS THAT FAILED & REVERSED (Bull Trap / Dump on Retail):
      // Strict rule: NEVER show +90% Up when stock is in the red!
      return 15;
    }
  }

  // 2. FLAT / NO VELOCITY (0.0% to 0.7%):
  // Stock only moved 0.1% - 0.3%. Strictly capped at 30% - 45% (AWAITING BREAKOUT).
  if (movePct >= 0 && movePct < 0.8) {
    return Math.max(30, Math.min(45, Math.round(35 + movePct * 15)));
  }

  // 3. TAPE HAS CONFIRMED BREAKOUT VELOCITY (>= +1.5% with positive expansion):
  if (movePct >= 1.5) {
    let base = 82;
    if (bias.isBlowoutBeat || /blowout|huge\\s+beat|massive\\s+order|\\d+x\\s+profit/i.test(text)) base = 88;
    return Math.min(95, Math.round(base + Math.min(movePct, 5) * 2));
  }

  // 4. Intermediate move (0.8% to 1.5%):
  const compWinRate = Number(c.historicalCompanyWinRate || 0);
  if (compWinRate >= 60 && compWinRate <= 95) return Math.round(compWinRate);
  const catWinRate = Number(c.historicalCategoryWinRate || 0);
  if (catWinRate >= 60 && catWinRate <= 95) return Math.round(catWinRate);
  const mlProb = Number(c.mlProb || 0);
  if (mlProb >= 60 && mlProb <= 95) return Math.round(mlProb);

  if (c.financialComparison && c.financialComparison.convictionProb) {
    const grade = c.financialComparison.strengthGrade;
    if (grade === "BLOWOUT_BEAT" || grade === "STRONG_BEAT" || grade === "SEVERE_MISS") {
      return Number(c.financialComparison.convictionProb);
    }
  }

  return Math.round(55 + (movePct - 0.8) * 30);
}
`;

content = content.slice(0, startIndex) + replacementProb + content.slice(endIndex);

// 2. In CatalystCard2, use effectiveMovePct & effectiveLtp reactively and pass to getCatalystProbability
const targetCatRow = `      const isTapeRed = Number(c.dayMovePct != null ? c.dayMovePct : c.movePct != null ? c.movePct : 0) < 0;
      const isSellAction = isTapeRed || /sell|short|tape red|sold on tape/i.test(finalBtnLabel) || c.bias === "BEARISH" || c.direction === "DOWN" || isBear;
      let explicitPct = getCatalystProbability(c);
      if (!explicitPct || explicitPct <= 0) {
        explicitPct = Number(c.confidence || c.probability || 50);
      }
      const catEntry = Number(c.priceAtFiling || c.entryPrice || c.pivot || c.basePrice || c.price || ltp);
      const catLtp = Number(c.ltp || ltp || catEntry);
      const catPts = isSellAction ? catEntry - catLtp : catLtp - catEntry;
      const catPct = catEntry > 0 ? (catPts / catEntry) * 100 : 0;
      const moveIsPos = catPts >= 0 && !isTapeRed;
      const showArrowDown = isSellAction || isTapeRed || !moveIsPos;
      const meterColor = showArrowDown ? "#dc2626" : (explicitPct >= 75 ? "#059669" : "#64748b");`;

const replacementCatRow = `      const effectiveMovePct = Number((quote && quote.changePct != null) ? quote.changePct : (c.dayMovePct ?? c.movePct ?? 0));
      const isTapeRed = effectiveMovePct < 0;
      const isSellAction = isTapeRed || /sell|short|tape red|sold on tape/i.test(finalBtnLabel) || c.bias === "BEARISH" || c.direction === "DOWN" || isBear;
      let explicitPct = getCatalystProbability(c, quote);
      if (!explicitPct || explicitPct <= 0) {
        explicitPct = Number(c.confidence || c.probability || 50);
      }
      const catEntry = Number(c.priceAtFiling || c.entryPrice || c.pivot || c.basePrice || c.price || ltp);
      const catLtp = Number((quote && quote.ltp > 0) ? quote.ltp : (c.ltp || ltp || catEntry));
      const catPts = isSellAction ? catEntry - catLtp : catLtp - catEntry;
      const catPct = catEntry > 0 ? (catPts / catEntry) * 100 : 0;
      const moveIsPos = catPts >= 0 && !isTapeRed;
      const showArrowDown = isSellAction || isTapeRed || !moveIsPos;
      const meterColor = showArrowDown ? "#dc2626" : (explicitPct >= 75 ? "#059669" : "#64748b");`;

if (!content.includes(targetCatRow)) {
  console.error('Target cat row not found in scalping-app.js!');
  process.exit(1);
}
content = content.replace(targetCatRow, replacementCatRow);

// 3. In stock-tick event listener, update liveStockQuotes state
const targetStockTick = `        es.addEventListener("stock-tick", (e) => {
          try {
            const stock = JSON.parse(e.data);
            if (stock && stock.symbol) {
              const symUpper2 = stock.symbol.toUpperCase();`;

const replacementStockTick = `        es.addEventListener("stock-tick", (e) => {
          try {
            const stock = JSON.parse(e.data);
            if (stock && stock.symbol) {
              const symUpper2 = stock.symbol.toUpperCase();
              setLiveStockQuotes((prev) => ({
                ...prev,
                [symUpper2]: stock,
                [stock.symbol]: stock
              }));`;

if (!content.includes(targetStockTick)) {
  console.error('Target stock tick not found in scalping-app.js!');
  process.exit(1);
}
content = content.replace(targetStockTick, replacementStockTick);

// 4. In top5DisplayList.map, pass liveQuote prop to CatalystCard
const targetTop5Map = `top5DisplayList.map((c) => /* @__PURE__ */ React.createElement(CatalystCard, {
      key: c.symbol,
      c,
      onCopy: triggerCopy,
      isCopied: copiedSymbol === c.symbol
    }))`;

const replacementTop5Map = `top5DisplayList.map((c) => /* @__PURE__ */ React.createElement(CatalystCard, {
      key: c.symbol,
      c,
      onCopy: triggerCopy,
      isCopied: copiedSymbol === c.symbol,
      liveQuote: liveStockQuotes[c.symbol] || liveStockQuotes[c.symbol?.toUpperCase()]
    }))`;

if (!content.includes(targetTop5Map)) {
  console.error('Target top 5 map not found in scalping-app.js!');
  process.exit(1);
}
content = content.replace(targetTop5Map, replacementTop5Map);

if (isCRLF) {
  content = content.replace(/\n/g, '\r\n');
}

// Verify with VM syntax check
new vm.Script(content);
fs.writeFileSync(appPath, content, 'utf8');
console.log('Successfully patched scalping-app.js with Tape Supremacy & Live Quote Reactivity!');
