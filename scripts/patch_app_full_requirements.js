const fs = require('fs');
let code = fs.readFileSync('src/scalping-app.jsx', 'utf8');

// 1. UPDATE TopNewsSquareBox Card Layout
// Target the left row 2 (LTP and Day Move) and right side (Buy on top, After-news below)
const oldTopNewsCardLeftAndRight = `    /* Row 2: LTP Price and Day Move % (In Next Line, like Image 2: price ▲/▼ point_change (pct%), ALL IN A LINE with SAME COLORING) */
    ltp > 0 && (() => {
      const isPos = movePct > 0;
      const isNeg = movePct < 0;
      const moveColor = isPos ? '#16a34a' : (isNeg ? '#dc2626' : 'var(--text-muted, #64748b)');
      const formattedLtp = ltp.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
      
      let dayChgVal = c.change != null ? Number(c.change) : (c.dayChange != null ? Number(c.dayChange) : null);
      if (dayChgVal == null && ltp > 0 && Math.abs(movePct) >= 0.001) {
        const prevClose = ltp / (1 + movePct / 100);
        dayChgVal = ltp - prevClose;
      }
      
      const hasPointChg = dayChgVal != null && Math.abs(dayChgVal) >= 0.01;
      const chgStr = hasPointChg
        ? \`\${isPos ? '+' : (isNeg ? '-' : '')}\${Math.abs(dayChgVal).toFixed(2)} (\${isPos ? '+' : (isNeg ? '-' : '')}\${Math.abs(movePct).toFixed(2)}%)\`
        : \`\${isPos ? '+' : (isNeg ? '-' : '')}\${Math.abs(movePct).toFixed(1)}%\`;

      return /*#__PURE__*/React.createElement("div", {
        style: {
          display: 'flex',
          alignItems: 'center',
          gap: '4px',
          color: moveColor,
          lineHeight: 1.2
        },
        title: \`Full Day session move: \${isPos ? '+' : (isNeg ? '-' : '')}\${Math.abs(movePct).toFixed(2)}%\`
      },
        /* LTP Price in matching color */
        /*#__PURE__*/React.createElement("span", {
          style: {
            fontWeight: 700,
            fontSize: '12px',
            color: moveColor,
            fontVariantNumeric: 'tabular-nums'
          }
        }, \`₹\${formattedLtp}\`),
        /* Triangle indicator in matching color */
        (isPos || isNeg) && /*#__PURE__*/React.createElement("span", {
          style: {
            fontSize: '8px',
            color: moveColor,
            lineHeight: 1
          }
        }, isPos ? '▲' : '▼'),
        /* Day Change & % in matching color */
        /*#__PURE__*/React.createElement("span", {
          style: {
            fontSize: '11px',
            fontWeight: 600,
            color: moveColor,
            fontVariantNumeric: 'tabular-nums',
            whiteSpace: 'nowrap'
          }
        }, chgStr)
      );
    })()),
    /* Right side: Two percentages at UP (NO background boxes) */
    /*#__PURE__*/React.createElement("div", {
      className: "top-news-item-right",
      style: {
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'flex-end',
        gap: '6px',
        flexShrink: 0,
        textAlign: 'right'
      }
    },
    /* Value 1 (Above Buy): After-news percentage changed */
    (() => {
      const effAfterNews = c.postNewsMovePct != null ? Number(c.postNewsMovePct) : (timingAI && timingAI.postNewsMovePct != null ? Number(timingAI.postNewsMovePct) : postNewsMove);
      const isAfterPos = effAfterNews > 0;
      const isAfterNeg = effAfterNews < 0;
      const afterColor = isAfterPos ? '#16a34a' : (isAfterNeg ? '#dc2626' : 'var(--text-muted, #64748b)');
      const afterSign = isAfterPos ? '+' : '';
      const afterLabel = \`\${afterSign}\${effAfterNews.toFixed(1)}%\`;

      return /*#__PURE__*/React.createElement("span", {
        style: {
          fontSize: '11px',
          fontWeight: 700,
          color: afterColor,
          background: 'none',
          border: 'none',
          padding: 0,
          margin: 0,
          fontVariantNumeric: 'tabular-nums',
          whiteSpace: 'nowrap',
          lineHeight: 1.2
        },
        title: \`Stock move after news announcement: \${afterSign}\${effAfterNews.toFixed(2)}%\`
      }, afterLabel);
    })(),

    /* Value 2: Trade action / probability / move % (Clean text, NO box) */
    (() => {
      const isRoutineBtn = /routine|watch|stale|already|untradeable/i.test(btnLabel);
      const isSellAction = !isRoutineBtn && (isBear || c.tradeStatus === 'TAKE_TRADE_SHORT' || (/sell|short/i.test(btnLabel) && !isBull)) && !isBull;
      const isBuyAction = !isRoutineBtn && !isSellAction && (isBull || c.tradeStatus === 'TAKE_TRADE_BUY' || /buy|long/i.test(btnLabel));
      const safeBtnLabel = (isBull && /fade|short|sell/i.test(btnLabel)) ? \`Buy \${conf}%\` : btnLabel;
      const pClass = isSellAction ? 'sell' : (isBuyAction ? 'buy' : 'watch');
      const txtColor = isSellAction ? '#dc2626' : (isBuyAction ? '#16a34a' : 'var(--text-muted, #64748b)');

      return /*#__PURE__*/React.createElement("span", {
        className: \`top-news-trade-pill \${pClass}\`,
        style: {
          fontSize: '11px',
          fontWeight: 700,
          color: txtColor,
          background: 'none',
          border: 'none',
          padding: 0,
          margin: 0,
          letterSpacing: '0.01em',
          whiteSpace: 'nowrap',
          lineHeight: 1.2
        }
      }, safeBtnLabel);
    })()
    ))`;

const newTopNewsCardLeftAndRight = `    /* Row 2: Price ▲/▼ point_change (pct%) — exactly matching user image: 7,054.50 ▲ +131.50 (+1.90%), ALL IN A LINE with SAME COLORING */
    ltp > 0 && (() => {
      const isPos = movePct > 0;
      const isNeg = movePct < 0;
      const moveColor = isPos ? '#059669' : (isNeg ? '#dc2626' : 'var(--text-muted, #64748b)');
      const formattedLtp = ltp.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
      
      let dayChgVal = c.change != null ? Number(c.change) : (c.dayChange != null ? Number(c.dayChange) : null);
      if (dayChgVal == null && ltp > 0 && Math.abs(movePct) >= 0.001) {
        const prevClose = ltp / (1 + movePct / 100);
        dayChgVal = ltp - prevClose;
      }
      
      const hasPointChg = dayChgVal != null && Math.abs(dayChgVal) >= 0.01;
      const pointStr = hasPointChg ? \`\${isPos ? '+' : (isNeg ? '-' : '')}\${Math.abs(dayChgVal).toFixed(2)}\` : '';
      const pctStr = \`(\${isPos ? '+' : (isNeg ? '-' : '')}\${Math.abs(movePct).toFixed(2)}%)\`;
      const chgCombined = hasPointChg ? \`\${pointStr} \${pctStr}\` : \`\${isPos ? '+' : (isNeg ? '-' : '')}\${Math.abs(movePct).toFixed(1)}%\`;

      return /*#__PURE__*/React.createElement("div", {
        style: {
          display: 'flex',
          alignItems: 'center',
          gap: '5px',
          color: moveColor,
          lineHeight: 1.2
        },
        title: \`Full Day session move: \${isPos ? '+' : (isNeg ? '-' : '')}\${Math.abs(movePct).toFixed(2)}%\`
      },
        /* Price without ₹ symbol (exact match to Image 2: 7,054.50) */
        /*#__PURE__*/React.createElement("span", {
          style: {
            fontWeight: 700,
            fontSize: '12px',
            color: moveColor,
            fontVariantNumeric: 'tabular-nums'
          }
        }, formattedLtp),
        /* Triangle indicator in matching color */
        (isPos || isNeg) && /*#__PURE__*/React.createElement("span", {
          style: {
            fontSize: '8px',
            color: moveColor,
            lineHeight: 1
          }
        }, isPos ? '▲' : '▼'),
        /* Point change & percentage in parentheses */
        /*#__PURE__*/React.createElement("span", {
          style: {
            fontSize: '11px',
            fontWeight: 600,
            color: moveColor,
            fontVariantNumeric: 'tabular-nums',
            whiteSpace: 'nowrap'
          }
        }, chgCombined)
      );
    })()),
    /* Right side: Row 1 = Buy Signal, Row 2 (BELOW BUY) = After-News Moved % */
    /*#__PURE__*/React.createElement("div", {
      className: "top-news-item-right",
      style: {
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'flex-end',
        justifyContent: 'center',
        gap: '2px',
        flexShrink: 0,
        textAlign: 'right'
      }
    },
      /* Row 1: Trade action / Buy Signal (e.g. Buy 92%) */
      (() => {
        const isRoutineBtn = /routine|watch|stale|already|untradeable/i.test(btnLabel);
        const isSellAction = !isRoutineBtn && (isBear || c.tradeStatus === 'TAKE_TRADE_SHORT' || (/sell|short/i.test(btnLabel) && !isBull)) && !isBull;
        const isBuyAction = !isRoutineBtn && !isSellAction && (isBull || c.tradeStatus === 'TAKE_TRADE_BUY' || /buy|long/i.test(btnLabel));
        const safeBtnLabel = (isBull && /fade|short|sell/i.test(btnLabel)) ? \`Buy \${conf}%\` : btnLabel;
        const pClass = isSellAction ? 'sell' : (isBuyAction ? 'buy' : 'watch');
        const txtColor = isSellAction ? '#dc2626' : (isBuyAction ? '#059669' : 'var(--text-muted, #64748b)');

        return /*#__PURE__*/React.createElement("span", {
          className: \`top-news-trade-pill \${pClass}\`,
          style: {
            fontSize: '11px',
            fontWeight: 700,
            color: txtColor,
            background: 'none',
            border: 'none',
            padding: 0,
            margin: 0,
            letterSpacing: '0.01em',
            whiteSpace: 'nowrap',
            lineHeight: 1.2
          }
        }, safeBtnLabel);
      })(),

      /* Row 2 (BELOW BUY): After-news percentage changed (e.g. +1.9%) */
      (() => {
        const effAfterNews = c.postNewsMovePct != null ? Number(c.postNewsMovePct) : (timingAI && timingAI.postNewsMovePct != null ? Number(timingAI.postNewsMovePct) : postNewsMove);
        const isAfterPos = effAfterNews > 0;
        const isAfterNeg = effAfterNews < 0;
        const afterColor = isAfterPos ? '#059669' : (isAfterNeg ? '#dc2626' : 'var(--text-muted, #64748b)');
        const afterSign = isAfterPos ? '+' : '';
        const afterLabel = \`\${afterSign}\${effAfterNews.toFixed(1)}%\`;

        return /*#__PURE__*/React.createElement("span", {
          style: {
            fontSize: '11px',
            fontWeight: 700,
            color: afterColor,
            background: 'none',
            border: 'none',
            padding: 0,
            margin: 0,
            fontVariantNumeric: 'tabular-nums',
            whiteSpace: 'nowrap',
            lineHeight: 1.2
          },
          title: \`Stock move after news announcement: \${afterSign}\${effAfterNews.toFixed(2)}%\`
        }, afterLabel);
      })()
    ))`;

if (code.includes('/* Value 1 (Above Buy): After-news percentage changed */')) {
  code = code.replace(oldTopNewsCardLeftAndRight, newTopNewsCardLeftAndRight);
  console.log('1. Updated TopNewsSquareBox layout (Price line without ₹, Buy on Row 1, After-news on Row 2 below Buy)');
} else {
  console.log('TopNewsSquareBox pattern not found directly, checking...');
}

fs.writeFileSync('src/scalping-app.jsx', code, 'utf8');
