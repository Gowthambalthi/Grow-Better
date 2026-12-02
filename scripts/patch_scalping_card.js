const fs = require('fs');
let code = fs.readFileSync('public/js/scalping-app.js', 'utf8');

const target1 = `          let effMove = hasPostNewsMove && Math.abs(postNewsMove) >= 0.01 ? postNewsMove : movePct;
          let dayChgVal = c.change != null ? Number(c.change) : c.dayChange != null ? Number(c.dayChange) : null;`;

const replace1 = `          let effMove = hasPostNewsMove && Math.abs(postNewsMove) >= 0.01 ? postNewsMove : movePct;
          let dayChgVal = (quote && quote.change != null) ? Number(quote.change) : (c.change != null ? Number(c.change) : c.dayChange != null ? Number(c.dayChange) : null);`;

const target2 = `    (() => {
      const isTapeRed = Number(c.dayMovePct != null ? c.dayMovePct : c.movePct != null ? c.movePct : 0) < 0;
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

const replace2 = `    (() => {
      const isTapeRed = movePct < -0.05;
      const isSellAction = isTapeRed || /sell|short|tape red|sold on tape/i.test(finalBtnLabel) || c.bias === "BEARISH" || c.direction === "DOWN" || isBear;
      let explicitPct = getCatalystProbability({ ...c, ltp, dayMovePct: movePct, movePct });
      if (!explicitPct || explicitPct <= 0) {
        explicitPct = isTapeRed ? 15 : Number(c.confidence || c.probability || 50);
      }
      const catEntry = Number(c.priceAtFiling || c.entryPrice || c.pivot || c.basePrice || c.price || ltp);
      const catLtp = ltp;
      const catPts = isSellAction ? catEntry - catLtp : catLtp - catEntry;
      const catPct = catEntry > 0 ? (catPts / catEntry) * 100 : 0;
      const moveIsPos = catPts >= 0 && !isTapeRed;
      const showArrowDown = isSellAction || isTapeRed || !moveIsPos;
      const meterColor = (showArrowDown || isTapeRed) ? "#dc2626" : (explicitPct >= 75 ? "#059669" : "#64748b");`;

code = code.replace(target1, replace1);
code = code.replace(target2, replace2);

const target3 = `React.createElement("span", {
            style: {
              fontSize: "10.5px",
              fontWeight: 800,
              color: meterColor,
              lineHeight: 1
            }
          }, \`\${explicitPct}%\`)`;

const replace3 = `React.createElement("span", {
            style: {
              fontSize: "10.5px",
              fontWeight: 800,
              color: meterColor,
              lineHeight: 1
            }
          }, isTapeRed && !isSellAction ? \`\${explicitPct}% Trap\` : \`\${explicitPct}%\`)`;

code = code.replace(target3, replace3);

fs.writeFileSync('public/js/scalping-app.js', code, 'utf8');
console.log('Successfully updated CatalystCard dayChgVal and Tape Red formatting');
