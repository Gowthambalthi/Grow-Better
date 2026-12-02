const fs = require('fs');

let code = fs.readFileSync('public/js/scalping-app.js', 'utf8');
const isCrlf = code.includes('\r\n');
if (isCrlf) {
  code = code.replace(/\r\n/g, '\n');
}

// 1. Add isSupportBounce definition
const target1 = "const isPreBreakout = call.status === 'PRE_BREAKOUT' || (call.stage && call.stage.includes('Near Breakout'));";
const rep1 = `const isPreBreakout = call.status === 'PRE_BREAKOUT' || (call.stage && call.stage.includes('Near Breakout'));
  const isSupportBounce = call.setup === 'SUPPORT_BOUNCE' || call.status === 'SUPPORT_BOUNCE' || (call.patternName && (call.patternName.includes('Support') || call.patternName.includes('Polarity')));`;

if (!code.includes(target1)) {
  console.error('Target 1 not found!');
  process.exit(1);
}
code = code.replace(target1, rep1);

// 2. Add Branch 1B for isSupportBounce right after Branch 1
const target2 = `  // =========================================================================
  // BRANCH 2: CURRENT ACTIVE BREAKOUT CARD (Triggered inside buy pocket)
  // =========================================================================`;

const rep2 = `  // =========================================================================
  // BRANCH 1B: SUPPORT BOUNCE CARD (Re-accumulation Held at Structural Demand)
  // =========================================================================
  if (isSupportBounce) {
    const floor = Number(call.supportFloor || call.pivot || entry);
    const patternTitle = call.patternName || 'Prior Breakout Pivot (Polarity Flip)';

    return /*#__PURE__*/React.createElement("div", {
      className: "scalp-card",
      id: \`card-\${sym}\`
    },
      /* Card Top: Symbol + Clean Setup Tag + Neutral Support Badge */
      /*#__PURE__*/React.createElement("div", {
        className: "card-top"
      },
        /*#__PURE__*/React.createElement("div", null,
          /*#__PURE__*/React.createElement("div", {
            className: "sym-row"
          },
            /*#__PURE__*/React.createElement("span", {
              className: \`sym-name \${isCopied ? 'copied-flash' : ''}\`,
              onClick: () => onCopy(sym),
              title: \`Tap to copy \${sym}\`
            }, sym, isCopied && /*#__PURE__*/React.createElement("span", {
              style: { fontSize: '10px', color: 'var(--gain)', fontWeight: 800, marginLeft: '4px' }
            }, "COPIED! ✓")),
            /*#__PURE__*/React.createElement("span", {
              className: "setup-tag",
              style: {
                background: '#f1f5f9',
                borderColor: '#e2e8f0',
                color: '#475569',
                fontWeight: 600,
                fontSize: '10.5px'
              }
            }, \`🛡️ \${patternTitle}\`)
          ),
          /* Subtitle: Clean neutral metadata */
          /*#__PURE__*/React.createElement("div", {
            style: { fontSize: '11px', color: '#64748b', marginTop: '2px' }
          },
            /*#__PURE__*/React.createElement("span", null, \`Support Held: ₹\${floor.toFixed(2)} · Stage 2 Trend (Above 50 & 200 EMA)\`),
            scannedTime && /*#__PURE__*/React.createElement("span", {
              style: { background: "#f1f5f9", border: "1px solid #e2e8f0", padding: "1px 5px", borderRadius: "3px", color: "#64748b", fontSize: "10px", marginLeft: "6px" }
            }, \`🕒 \${scannedTime}\`)
          )
        ),
        /* Top Right: Neutral Support Badge */
        /*#__PURE__*/React.createElement("div", {
          style: { display: 'flex', flexDirection: 'column', alignItems: 'flex-end', gap: '3px' }
        },
          /*#__PURE__*/React.createElement("span", {
            className: "action-badge",
            style: {
              background: '#f8fafc',
              color: '#0f172a',
              border: '1px solid #cbd5e1',
              fontWeight: 800,
              fontSize: '10.5px',
              padding: '2.5px 8px',
              borderRadius: '4px'
            }
          }, "🛡️ SUPPORT HELD"),
          /*#__PURE__*/React.createElement("div", {
            className: "timer-pill",
            style: { fontSize: '10px', color: '#64748b' }
          }, "Swing Hold: 3-10d")
        )
      ),

      /* 4 Metric Boxes: Unified typography, zero color circus */
      /*#__PURE__*/React.createElement("div", {
        className: "levels-row"
      },
        /* Box 1: Support Floor */
        /*#__PURE__*/React.createElement("div", { className: "level-item" },
          /*#__PURE__*/React.createElement("span", { className: "lbl" }, "Support Floor"),
          /*#__PURE__*/React.createElement("span", { className: "val", style: { fontWeight: 800, color: 'var(--text, #0f172a)' } }, \`₹\${floor.toFixed(2)}\`)
        ),
        /* Box 2: Live Price */
        /*#__PURE__*/React.createElement("div", { className: "level-item" },
          /*#__PURE__*/React.createElement("span", { className: "lbl" }, \`Live Price (\${dayChangeStr})\`),
          /*#__PURE__*/React.createElement("span", {
            className: \`val card-ltp \${flash}\`,
            style: { fontWeight: 800, color: 'var(--text, #0f172a)' }
          }, \`₹\${ltp.toFixed(2)}\`)
        ),
        /* Box 3: Planned Stop Loss */
        /*#__PURE__*/React.createElement("div", { className: "level-item" },
          /*#__PURE__*/React.createElement("span", { className: "lbl" }, \`Stop Loss (-\${call.riskPct || 4.5}%)\`),
          /*#__PURE__*/React.createElement("span", { className: "val", style: { color: 'var(--loss, #dc2626)', fontWeight: 800 } }, \`₹\${sl.toFixed(2)}\`)
        ),
        /* Box 4: Target 1 */
        /*#__PURE__*/React.createElement("div", { className: "level-item", style: { textAlign: 'right' } },
          /*#__PURE__*/React.createElement("span", { className: "lbl" }, "Target 1 (+6.5%)"),
          /*#__PURE__*/React.createElement("span", { className: "val", style: { color: 'var(--gain, #16a34a)', fontWeight: 800 } }, \`₹\${target.toFixed(2)}\`)
        )
      ),

      /* Institutional Confirmation Checklist (Clean neutral box) */
      /*#__PURE__*/React.createElement("div", {
        style: {
          background: '#f8fafc',
          border: '1px solid #e2e8f0',
          borderRadius: '6px',
          padding: '8px 10px',
          margin: '8px 0',
          display: 'flex',
          flexDirection: 'column',
          gap: '4px',
          fontSize: '11px',
          color: '#475569'
        }
      },
        /* Row 1: Demand Floor */
        /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '6px' } },
          /*#__PURE__*/React.createElement("span", { style: { fontWeight: 700, color: '#334155', minWidth: '82px' } }, "Demand Floor:"),
          /*#__PURE__*/React.createElement("span", null, \`Retested ₹\${floor.toFixed(2)} with buyers stepping in\`)
        ),
        /* Row 2: Volume Surge */
        /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '6px' } },
          /*#__PURE__*/React.createElement("span", { style: { fontWeight: 700, color: '#334155', minWidth: '82px' } }, "Volume Reversal:"),
          /*#__PURE__*/React.createElement("span", null, \`\${call.volumeSurge ? Number(call.volumeSurge).toFixed(2) + 'x' : '1.5x'} surge on bounce candle · Institutional Accumulation\`)
        ),
        /* Row 3: Planned Targets */
        /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '6px' } },
          /*#__PURE__*/React.createElement("span", { style: { fontWeight: 700, color: '#334155', minWidth: '82px' } }, "Risk / Target:"),
          /*#__PURE__*/React.createElement("span", null, \`Planned SL ₹\${sl.toFixed(2)} (-\${call.riskPct || 4.5}%) · T1 ₹\${target.toFixed(2)} (+6.5%) · T2 ₹\${(call.target2 || (entry * 1.16)).toFixed(2)} (+16%)\`)
        )
      ),

      /* Card Footer: Clean text + Broker Buttons */
      /*#__PURE__*/React.createElement("div", {
        className: "card-footer"
      },
        /*#__PURE__*/React.createElement("span", {
          style: { fontSize: '11px', color: '#16a34a', fontWeight: 700 }
        }, \`🛡️ \${call.volumeSurge ? Number(call.volumeSurge).toFixed(1) + 'x Vol' : 'Support Confirmed'} · Buying Active\`),
        /*#__PURE__*/React.createElement("div", { style: { display: 'flex', gap: '6px' } },
          /*#__PURE__*/React.createElement("a", {
            href: \`https://groww.in/stocks/\${sym.toLowerCase()}\`,
            target: "_blank",
            rel: "noreferrer",
            className: "btn-broker groww"
          }, "Groww"),
          /*#__PURE__*/React.createElement("a", {
            href: "https://trade.angelone.in",
            target: "_blank",
            rel: "noreferrer",
            className: "btn-broker angel"
          }, "Angel One")
        )
      )
    );
  }

  // =========================================================================
  // BRANCH 2: CURRENT ACTIVE BREAKOUT CARD (Triggered inside buy pocket)
  // =========================================================================`;

if (!code.includes(target2)) {
  console.error('Target 2 not found!');
  process.exit(1);
}
code = code.replace(target2, rep2);

// 3. Add supportCalls to useMemo dependency array
const target3 = '}, [breakoutTab, currentCalls, preCalls, allBreakoutCalls, activeFilter]);';
const rep3 = '}, [breakoutTab, supportCalls, currentCalls, preCalls, allBreakoutCalls, activeFilter]);';

if (!code.includes(target3)) {
  console.error('Target 3 not found!');
  process.exit(1);
}
code = code.replace(target3, rep3);

if (isCrlf) {
  code = code.replace(/\n/g, '\r\n');
}

fs.writeFileSync('public/js/scalping-app.js', code, 'utf8');
console.log('Successfully enhanced public/js/scalping-app.js with dedicated Support Bounce cards!');
