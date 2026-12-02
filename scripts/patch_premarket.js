const fs = require('fs');
let code = fs.readFileSync('common/news/preMarketCatalysts.js', 'utf8');

const target = `  res.probability = res.confidence || 50;



  if (res.bias === 'BULLISH' && res.takeTrade) {`;

const replacement = `  // REAL-TIME TAPE SUPREMACY & VELOCITY CALIBRATION
  const isTapeDown = priorMove < -0.15 || c5Net < -0.30;
  if (isTapeDown) {
    if (res.bias === 'BULLISH') {
      // Stock fell despite bullish news -> Failed Bull Trap / Dump on Retail
      res.takeTrade = false;
      res.confidence = 15;
      res.probability = 15;
      res.prediction = 'BULL TRAP / FAILED ON TAPE';
      res.tradeStatus = 'FAILED_ON_TAPE';
      res.recommendation = 'AVOID / BULL TRAP';
      res.actionBtnLabel = 'Tape Red (Trap)';
      res.badge = 'Dumped On Tape';
      res.actionBtnClass = 'btn-trade-avoid';
    }
  } else if (res.bias === 'BULLISH' && priorMove >= 0 && priorMove < 0.8) {
    // Stock is dead flat (0.0% to 0.7%) -> Has not broken out yet!
    // Cannot claim 85% or 90% conviction on 0.2% - 0.3% noise!
    res.confidence = Math.min(res.confidence || 50, Math.round(35 + priorMove * 15));
    res.probability = res.confidence;
    res.prediction = 'AWAITING BREAKOUT / FLAT TAPE';
    res.tradeStatus = 'AWAITING_BREAKOUT';
    res.recommendation = 'AWAIT BREAKOUT';
    res.actionBtnLabel = 'Flat (+' + priorMove.toFixed(1) + '%)';
  }

  res.probability = res.confidence || 50;

  if (res.bias === 'BULLISH' && res.takeTrade) {`;

if (!code.includes('// REAL-TIME TAPE SUPREMACY & VELOCITY CALIBRATION')) {
  // Use regex to handle \r\n vs \n
  const regex = /res\.probability\s*=\s*res\.confidence\s*\|\|\s*50;\s+if\s*\(res\.bias\s*===\s*'BULLISH'\s*&&\s*res\.takeTrade\)/;
  if (regex.test(code)) {
    code = code.replace(regex, replacement);
    fs.writeFileSync('common/news/preMarketCatalysts.js', code, 'utf8');
    console.log('Successfully updated preMarketCatalysts.js with Tape Supremacy Calibration');
  } else {
    console.error('Could not find target pattern in preMarketCatalysts.js');
  }
} else {
  console.log('Already updated');
}
