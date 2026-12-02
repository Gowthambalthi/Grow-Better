const fs = require('fs');
const vm = require('vm');

let code = fs.readFileSync('public/js/scalping-app.js', 'utf8');

// 1. Update getCatalystProbability(c)
const oldProbFunc = `function getCatalystProbability(c) {
  if (!c) return 0;
  const paperText = String(c.title || "") + " " + String(c.kind || "") + " " + String(c.category || "") + " " + String(c.description || "");
  const isPaper = /regulation\\s*30|listing\\s+obligations?|newspaper\\s+publication|postal\\s+ballot|transcript|audio\\s+recording|trading\\s+window|shareholding\\s+pattern|compliance\\s+certificate|investor\\s+presentation|investor\\s+meet|institutional\\s+investor|\\banalyst\\b|con\\.?\\s*call|earnings\\s+call|book\\s+closure|record\\s+date|loss\\s+of\\s+share|duplicate\\s+share|\\bdemat\\b|esop|esos|annual\\s+report|scrutinizer|voting\\s+results|code\\s+of\\s+(?:conduct|practices)|familiarisation|shareholding/i.test(paperText);
  const hasHardNews = /order\\s+(?:win|bagged|received)|\\bbags?\\b|contract|acquisition|merger|amalgamation|dividend|buyback|bonus\\s+issue|rights\\s+issue|usfda|\\bfda\\b|penalty|raid|investigation|sebi\\s+(?:probe|order)|net\\s+profit|\\bpat\\b|revenue|crore|capacity|expansion|plant|shutdown|fire|cyber|hack|breach|approval|\\bdeal\\b|mou/i.test(paperText);
  if (isPaper && !hasHardNews) return 0;
  const labelStr = String((c.badge || "") + " " + (c.actionBtnLabel || "") + " " + (c.tradeStatus || ""));
  if (/priced\\s+in|do\\s+not\\s+chase|stale|routine|untradeable/i.test(labelStr)) {
    return 0;
  }
  const compWinRate = Number(c.historicalCompanyWinRate || 0);
  if (compWinRate > 0 && compWinRate <= 100) {
    return Math.round(compWinRate);
  }
  const catWinRate = Number(c.historicalCategoryWinRate || 0);
  if (catWinRate > 0 && catWinRate <= 100) {
    return Math.round(catWinRate);
  }
  const mlProb = Number(c.mlProb || 0);
  if (mlProb > 0 && mlProb <= 100) {
    return Math.round(mlProb);
  }
  const tradeMatch = labelStr.match(/(?:buy|sell|long|short)\\s*(\\d+)%/i);
  if (tradeMatch) {
    return parseInt(tradeMatch[1], 10);
  }
  if (c.financialComparison && c.financialComparison.convictionProb) {
    const grade = c.financialComparison.strengthGrade;
    if (grade === "BLOWOUT_BEAT" || grade === "STRONG_BEAT" || grade === "SEVERE_MISS") {
      return Number(c.financialComparison.convictionProb);
    }
  }
  const bias = getBiasInfo(c);
  if (bias.isUntradeable || bias.isRoutine || bias.isStaleYesterday) {
    return 0;
  }

  // TAPE SUPREMACY & REAL-TIME VELOCITY CALIBRATION
  const movePct = Number(c.dayMovePct != null ? c.dayMovePct : c.movePct != null ? c.movePct : 0);
  const isTapeRed = movePct < 0;
  const text = ((c.title || "") + " " + (c.description || "") + " " + (c.kind || "")).toLowerCase();
  const isBearishNews = c.direction === "DOWN" || c.bias === "BEARISH" || /loss\\s+widens|net\\s+loss|profit\\s+plunges|pat\\s+falls|miss|severe\\s+miss|fraud|raid|penalty|nclt|insolvency/i.test(text);

  // 1. TAPE IS IN THE RED (dayMovePct < 0):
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
  // Stock only moved 0.2% - 0.3%. Cannot claim +90% conviction on dead flat noise!
  if (movePct >= 0 && movePct < 0.8) {
    return Math.max(30, Math.min(50, Math.round(35 + movePct * 20)));
  }

  // 3. TAPE HAS CONFIRMED BREAKOUT VELOCITY (>= +1.5% with positive expansion):
  if (movePct >= 1.5) {
    let base = 80;
    if (bias.isBlowoutBeat || /blowout|huge\\s+beat|massive\\s+order|\\d+x\\s+profit/i.test(text)) base = 88;
    return Math.min(95, Math.round(base + Math.min(movePct, 5) * 2));
  }

  // 4. Intermediate move (0.8% to 1.5%):
  if (bias.takeTrade || bias.isBull || c.tradeStatus === "TAKE_TRADE_BUY") {
    return Math.round(60 + (movePct - 0.8) * 25);
  }
  return 50;
}`;

const newProbFunc = `function getCatalystProbability(c) {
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

  // TAPE SUPREMACY & REAL-TIME VELOCITY CALIBRATION (MUST GOVERN FIRST!)
  const movePct = Number(c.dayMovePct != null ? c.dayMovePct : c.movePct != null ? c.movePct : 0);
  const isTapeRed = movePct < -0.05;
  const text = ((c.title || "") + " " + (c.description || "") + " " + (c.kind || "")).toLowerCase();
  const isBearishNews = c.direction === "DOWN" || c.bias === "BEARISH" || /loss\\s+widens|net\\s+loss|profit\\s+plunges|pat\\s+falls|miss|severe\\s+miss|fraud|raid|penalty|nclt|insolvency/i.test(text);

  // 1. TAPE IS IN THE RED (dayMovePct < 0):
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
  // Stock only moved 0.2% - 0.3%. Cannot claim +90% conviction on dead flat noise!
  if (movePct >= 0 && movePct < 0.8) {
    return Math.max(30, Math.min(45, Math.round(35 + movePct * 15)));
  }

  // 3. TAPE HAS CONFIRMED EXPANSION (movePct >= 0.8%):
  const compWinRate = Number(c.historicalCompanyWinRate || 0);
  if (compWinRate > 0 && compWinRate <= 100) {
    return Math.round(compWinRate);
  }
  const catWinRate = Number(c.historicalCategoryWinRate || 0);
  if (catWinRate > 0 && catWinRate <= 100) {
    return Math.round(catWinRate);
  }
  const mlProb = Number(c.mlProb || 0);
  if (mlProb > 0 && mlProb <= 100) {
    return Math.round(mlProb);
  }
  if (c.financialComparison && c.financialComparison.convictionProb) {
    const grade = c.financialComparison.strengthGrade;
    if (grade === "BLOWOUT_BEAT" || grade === "STRONG_BEAT" || grade === "SEVERE_MISS") {
      return Number(c.financialComparison.convictionProb);
    }
  }

  if (movePct >= 1.5) {
    let base = 80;
    if (bias.isBlowoutBeat || /blowout|huge\\s+beat|massive\\s+order|\\d+x\\s+profit/i.test(text)) base = 88;
    return Math.min(95, Math.round(base + Math.min(movePct, 5) * 2));
  }

  return Math.round(60 + (movePct - 0.8) * 25);
}`;

code = code.replace(oldProbFunc, newProbFunc);
console.log('1. Updated getCatalystProbability with Tape Supremacy first');

// 2. Add liveStockQuotes state
const oldStateAnchor = '  const [catalysts, setCatalysts] = useState(';
const newStateAnchor = '  const [liveStockQuotes, setLiveStockQuotes] = useState({});\n  const [catalysts, setCatalysts] = useState(';
if (!code.includes('const [liveStockQuotes, setLiveStockQuotes]')) {
  code = code.replace(oldStateAnchor, newStateAnchor);
  console.log('2. Added liveStockQuotes state');
}

// 3. In stock-tick event listener, update liveStockQuotes
const oldStockTick = 'es.addEventListener("stock-tick", (e) => {\n          try {\n            const stock = JSON.parse(e.data);\n            if (stock && stock.symbol) {\n              const symUpper2 = stock.symbol.toUpperCase();';
const newStockTick = 'es.addEventListener("stock-tick", (e) => {\n          try {\n            const stock = JSON.parse(e.data);\n            if (stock && stock.symbol) {\n              const symUpper2 = stock.symbol.toUpperCase();\n              setLiveStockQuotes((prev) => ({ ...prev, [symUpper2]: stock }));';
if (!code.includes('setLiveStockQuotes((prev) => ({ ...prev, [symUpper2]: stock }))')) {
  code = code.replace(oldStockTick, newStockTick);
  console.log('3. Added setLiveStockQuotes in stock-tick handler');
}

// 4. Pass liveQuote to CatalystCard in top5DisplayList.map
const oldCardMap = 'top5DisplayList.map((c) => /* @__PURE__ */ React.createElement(CatalystCard, {\n      key: c.symbol,\n      c,\n      onCopy: triggerCopy,\n      isCopied: copiedSymbol === c.symbol\n    }))';
const newCardMap = 'top5DisplayList.map((c) => /* @__PURE__ */ React.createElement(CatalystCard, {\n      key: c.symbol,\n      c,\n      liveQuote: liveStockQuotes[c.symbol] || liveStockQuotes[c.symbol && c.symbol.toUpperCase()],\n      onCopy: triggerCopy,\n      isCopied: copiedSymbol === c.symbol\n    }))';
if (code.includes('isCopied: copiedSymbol === c.symbol')) {
  code = code.replace(oldCardMap, newCardMap);
  console.log('4. Passed liveQuote to CatalystCard');
}

// 5. In CatalystCard, accept liveQuote and use it reactively
const oldCardSig = 'const CatalystCard = React.memo(function CatalystCard2({\n  c,\n  onCopy,\n  isCopied\n}) {\n  const ltp = Number(c.ltp || 0);';
const newCardSig = `const CatalystCard = React.memo(function CatalystCard2({
  c,
  onCopy,
  isCopied,
  liveQuote
}) {
  const quote = liveQuote || null;
  const ltp = Number((quote && quote.ltp > 0) ? quote.ltp : (c.ltp || c.price || 0));`;

if (code.includes('const CatalystCard = React.memo(function CatalystCard2({')) {
  code = code.replace(oldCardSig, newCardSig);
  console.log('5. Updated CatalystCard signature and reactive ltp');
}

// 6. In CatalystCard, update movePct to use liveQuote
const oldMovePct = '  const movePct = Number(c.dayMovePct ?? c.movePct ?? 0);';
const newMovePct = '  const movePct = Number((quote && quote.changePct != null) ? quote.changePct : (c.dayMovePct ?? c.movePct ?? 0));';
code = code.replace(oldMovePct, newMovePct);
console.log('6. Updated CatalystCard reactive movePct');

// 7. Verify script syntax
try {
  new vm.Script(code);
  console.log('Syntax verification PASSED!');
  fs.writeFileSync('public/js/scalping-app.js', code, 'utf8');
  console.log('Successfully saved public/js/scalping-app.js');
} catch (err) {
  console.error('Syntax verification FAILED:', err);
}
