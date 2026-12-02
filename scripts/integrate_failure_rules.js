const fs = require('fs');
const path = require('path');

const targetFile = path.join(__dirname, '..', 'news', 'historicalReactionLearner.js');
let code = fs.readFileSync(targetFile, 'utf8');

// Update JSDoc and signature
code = code.replace(
  "function evaluateHistoricalMove({ symbol, category, direction = 'UP', materiality, title = '', priorMovePct = 0, preLeakagePct = 0, vwapDistPct = 0, eventDate = null }) {",
  "function evaluateHistoricalMove({ symbol, category, direction = 'UP', materiality, title = '', priorMovePct = 0, preLeakagePct = 0, vwapDistPct = 0, eventDate = null, volSurgeRatio = null, prior5dRunup = null, openGapPct = null, isStage2 = null, isStage4 = null }) {"
);

// Add the new empirical factors after section 7
const targetInsertionPoint = "  // Cap confidence adjustments";
const newFactorsCode = `  // --- 8. Volume Surge Expansion Multiplier (n=793, t=+5.52) ---
  const vSurge = volSurgeRatio !== null ? Number(volSurgeRatio) : null;
  if (vSurge !== null && vSurge > 0) {
    if (vSurge >= 3.0 && dir === 'UP') {
      confidenceDelta += 10;
      isRunner = true;
      rationaleParts.push(\`Massive volume surge (\${vSurge.toFixed(1)}x 20d avg): Strong institutional accumulation (Day 0 +1.21%, Day 1 +1.14%, t=+5.52, n=793)\`);
    } else if (vSurge >= 1.5 && dir === 'UP') {
      confidenceDelta += 5;
      rationaleParts.push(\`Solid volume expansion (\${vSurge.toFixed(1)}x 20d avg): Institutional participation confirmed (Day 0 +0.29%, Day 1 +0.51%)\`);
    } else if (vSurge < 0.8) {
      confidenceDelta -= 8;
      isFade = true;
      rationaleParts.push(\`Volume vacuum (\${vSurge.toFixed(1)}x 20d avg): Low volume news events historically bleed into close (-0.28%, t=-2.26, n=1,245)\`);
    }
  }

  // --- 9. Opening Gap Calibration (Sweet Spot vs Gap-Down Trap) ---
  const oGap = openGapPct !== null ? Number(openGapPct) : null;
  if (oGap !== null) {
    if (oGap < 0 && dir === 'UP') {
      confidenceDelta -= 15;
      isFade = true;
      rationaleParts.push(\`Gap-down trap on good news (\${oGap.toFixed(1)}%): 66% failure rate, Day 0 -1.50% (t=-10.65, n=1,224). Refuse BUY.\`);
    } else if (oGap >= 0.8 && oGap <= 3.5 && dir === 'UP') {
      confidenceDelta += 6;
      rationaleParts.push(\`Sweet spot opening gap (+\${oGap.toFixed(1)}%): Win rate 72.0%, Day 0 +1.77%, Day 1 +1.75% (t=+14.19, n=793)\`);
    }
  }

  // --- 10. Prior 5-day Runup Exhaustion ---
  const p5d = prior5dRunup !== null ? Number(prior5dRunup) : null;
  if (p5d !== null) {
    if (p5d >= 8.0 && dir === 'UP') {
      confidenceDelta -= 10;
      isFade = true;
      rationaleParts.push(\`Severe pre-event runup (+\${p5d.toFixed(1)}% in 5d): Overheating / profit-taking drag (Win rate 50.8%, t=+1.09)\`);
    } else if (p5d <= 3.0 && p5d >= -2.0 && dir === 'UP') {
      confidenceDelta += 4;
      rationaleParts.push(\`Unextended base (5d move \${p5d.toFixed(1)}%): Clean unexhausted setup ahead of catalyst\`);
    }
  }

  // --- 11. Trend Stage & Stage 4 Trap ---
  if (isStage4 === true && dir === 'UP') {
    confidenceDelta -= 6;
    rationaleParts.push('Stage 4 downtrend below 200 EMA: Heavy institutional overhead supply resistance');
  }

  // --- 12. Executive Resignation Short Edge (71.5% consistency) ---
  if ((cat === 'ceo' || cleanTitle.includes('resignation') || cleanTitle.includes('steps down')) && dir === 'DOWN') {
    confidenceDelta += 12;
    isRunner = true;
    rationaleParts.push('Executive Resignation Short Edge: 71.5% negative consistency, Day 0 -0.80%, Day 1 -1.35% (t=-2.61, n=80)');
  }

  // --- 13. Institutional Golden Confluence Badge ---
  let isGoldenConfluence = false;
  if (isStage2 === true && (p5d === null || p5d < 4.0) && (oGap === null || (oGap >= 0.5 && oGap <= 3.5)) && (vSurge === null || vSurge >= 1.5) && dir === 'UP' && !isFade && !isCompanyFader) {
    isGoldenConfluence = true;
    confidenceDelta += 8;
    isRunner = true;
    rationaleParts.push('⭐ INSTITUTIONAL GOLDEN CONFLUENCE: Stage 2 + Clean Base + Sweet Spot Gap + Volume Surge (Empirical Win Rate 68.9%, Day 0 +2.09%, Abnormal +1.83%, t=+7.85, n=221)');
  }

`;

if (!code.includes('Volume Surge Expansion Multiplier')) {
  code = code.replace(targetInsertionPoint, newFactorsCode + '\n' + targetInsertionPoint);
}

// Update badge assignment if isGoldenConfluence
code = code.replace(
  "badge = '🚀 HISTORICAL RUNNER (CONTINUATION)';",
  "badge = isGoldenConfluence ? '⭐ INSTITUTIONAL GOLDEN CONFLUENCE' : '🚀 HISTORICAL RUNNER (CONTINUATION)';"
);

fs.writeFileSync(targetFile, code);
console.log('Successfully updated news/historicalReactionLearner.js with deep empirical failure & alpha rules.');

// Sync to common/news/
fs.copyFileSync(targetFile, path.join(__dirname, '..', 'common', 'news', 'historicalReactionLearner.js'));
console.log('Synced to common/news/historicalReactionLearner.js');
