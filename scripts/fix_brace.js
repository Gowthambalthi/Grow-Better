const fs = require('fs');
let s = fs.readFileSync('common/news/preMarketCatalysts.js', 'utf8');
s = s.replace("if (res.bias === 'BULLISH' && res.takeTrade) { {", "if (res.bias === 'BULLISH' && res.takeTrade) {");
fs.writeFileSync('common/news/preMarketCatalysts.js', s, 'utf8');
console.log('Fixed double brace in preMarketCatalysts.js');
