const fs = require('fs');

let code = fs.readFileSync('public/js/scalping-app.js', 'utf8');
const isCrlf = code.includes('\r\n');
if (isCrlf) code = code.replace(/\r\n/g, '\n');

// 1. Add isTrendFollow definition
const target1 = "const isSupportBounce = call.setup === 'SUPPORT_BOUNCE' || call.status === 'SUPPORT_BOUNCE' || (call.patternName && (call.patternName.includes('Support') || call.patternName.includes('Polarity')));";
const rep1 = `const isSupportBounce = call.setup === 'SUPPORT_BOUNCE' || call.status === 'SUPPORT_BOUNCE' || (call.patternName && (call.patternName.includes('Support') || call.patternName.includes('Polarity')));
  const isTrendFollow = call.setup === 'TREND_FOLLOW' || call.status === 'TREND_FOLLOW' || (call.patternName && call.patternName.includes('Trend Follow'));`;

if (!code.includes(target1)) {
  console.error('Target 1 not found in scalping-app.js');
  process.exit(1);
}
code = code.replace(target1, rep1);

// 2. Add Branch 1C for isTrendFollow right before Branch 2
const target2 = `  // =========================================================================
  // BRANCH 2: CURRENT ACTIVE BREAKOUT CARD (Triggered inside buy pocket)
  // =========================================================================`;

const rep2 = `  // =========================================================================
  // BRANCH 1C: TREND FOLLOW CARD (Stage 2 Leader with High-Tight Base Breakout)
  // =========================================================================
  if (isTrendFollow) {
    const baseLow = Number(call.baseLow || call.stopLoss || (entry * 0.96));
    const target1 = Number(call.target1 || (entry * 1.08));
    const target2 = Number(call.target2 || (entry * 1.18));

    return /*#__PURE__*/React.createElement("div", {
      className: "scalp-card",
      id: \`card-\${sym}\`
    },
      /* Card Top: Symbol + Clean Setup Tag + Neutral Trend Badge */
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
            }, "📈 Institutional Trend Follow")
          ),
          /* Subtitle: Clean neutral metadata */
          /*#__PURE__*/React.createElement("div", {
            style: { fontSize: '11px', color: '#64748b', marginTop: '2px' }
          },
            /*#__PURE__*/React.createElement("span", null, \`Stage 2 Leader · -\${call.distTo52w || 5.0}% to 52w High · 3M Gain: +\${call.perf3m || 15.0}%\`),
            scannedTime && /*#__PURE__*/React.createElement("span", {
              style: { background: "#f1f5f9", border: "1px solid #e2e8f0", padding: "1px 5px", borderRadius: "3px", color: "#64748b", fontSize: "10px", marginLeft: "6px" }
            }, \`🕒 \${scannedTime}\`)
          )
        ),
        /* Top Right: Neutral Trend Badge */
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
          }, "📈 TREND RIDER"),
          /*#__PURE__*/React.createElement("div", {
            className: "timer-pill",
            style: { fontSize: '10px', color: '#64748b' }
          }, "Swing Hold: 5-25d")
        )
      ),

      /* 4 Metric Boxes: Unified typography, zero color circus */
      /*#__PURE__*/React.createElement("div", {
        className: "levels-row"
      },
        /* Box 1: Base Support */
        /*#__PURE__*/React.createElement("div", { className: "level-item" },
          /*#__PURE__*/React.createElement("span", { className: "lbl" }, "Base Support"),
          /*#__PURE__*/React.createElement("span", { className: "val", style: { fontWeight: 800, color: 'var(--text, #0f172a)' } }, \`₹\${baseLow.toFixed(2)}\`)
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
          /*#__PURE__*/React.createElement("span", { className: "lbl" }, \`Stop Loss (-\${call.riskPct || 3.5}%)\`),
          /*#__PURE__*/React.createElement("span", { className: "val", style: { color: 'var(--loss, #dc2626)', fontWeight: 800 } }, \`₹\${sl.toFixed(2)}\`)
        ),
        /* Box 4: Target 1 */
        /*#__PURE__*/React.createElement("div", { className: "level-item", style: { textAlign: 'right' } },
          /*#__PURE__*/React.createElement("span", { className: "lbl" }, "Target 1 (+8.0%)"),
          /*#__PURE__*/React.createElement("span", { className: "val", style: { color: 'var(--gain, #16a34a)', fontWeight: 800 } }, \`₹\${target1.toFixed(2)}\`)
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
        /* Row 1: Trend Dominance */
        /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '6px' } },
          /*#__PURE__*/React.createElement("span", { style: { fontWeight: 700, color: '#334155', minWidth: '82px' } }, "Trend Power:"),
          /*#__PURE__*/React.createElement("span", null, "Stage 2 Leader (Close > 50 & 200 SMA) · ADX Directional Dominance")
        ),
        /* Row 2: Volume Flow */
        /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '6px' } },
          /*#__PURE__*/React.createElement("span", { style: { fontWeight: 700, color: '#334155', minWidth: '82px' } }, "Volume Flow:"),
          /*#__PURE__*/React.createElement("span", null, \`Up/Down Vol Ratio \${call.upDnVolRatio || 1.4}x · \${call.volumeSurge ? Number(call.volumeSurge).toFixed(2) + 'x Vol' : 'Accumulation Active'}\`)
        ),
        /* Row 3: 2-Stage Exit Plan */
        /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '6px' } },
          /*#__PURE__*/React.createElement("span", { style: { fontWeight: 700, color: '#334155', minWidth: '82px' } }, "Exit Rule:"),
          /*#__PURE__*/React.createElement("span", null, \`Book 50% at T1 ₹\${target1.toFixed(2)} (+8%), move SL to Breakeven (+0.3%), trail runner to T2 ₹\${target2.toFixed(2)} (+18%)\`)
        )
      ),

      /* Card Footer: Clean text + Broker Buttons */
      /*#__PURE__*/React.createElement("div", {
        className: "card-footer"
      },
        /*#__PURE__*/React.createElement("span", {
          style: { fontSize: '11px', color: '#16a34a', fontWeight: 700 }
        }, \`📈 -\${call.distTo52w || 5.0}% to 52w High · Blue Sky\`),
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
  console.error('Target 2 not found in scalping-app.js');
  process.exit(1);
}
code = code.replace(target2, rep2);

// 3. Add trendCalls memo and set default tab to 'TREND'
const target3 = `  const supportCalls = useMemo(() => {
    return boardData.supportBounces || [];
  }, [boardData.supportBounces]);



  const [breakoutTab, setBreakoutTab] = useState('SUPPORT');`;

const rep3 = `  const supportCalls = useMemo(() => {
    return boardData.supportBounces || [];
  }, [boardData.supportBounces]);

  const trendCalls = useMemo(() => {
    return boardData.trendFollowCalls || [];
  }, [boardData.trendFollowCalls]);

  const [breakoutTab, setBreakoutTab] = useState('TREND');`;

if (!code.includes(target3)) {
  console.error('Target 3 not found in scalping-app.js');
  process.exit(1);
}
code = code.replace(target3, rep3);

// 4. Update filteredActiveCalls logic
const target4 = "let base = breakoutTab === 'SUPPORT' ? supportCalls : breakoutTab === 'CURRENT' ? currentCalls : breakoutTab === 'PRE' ? preCalls : [...supportCalls, ...allBreakoutCalls];";
const rep4 = "let base = breakoutTab === 'TREND' ? trendCalls : breakoutTab === 'SUPPORT' ? supportCalls : breakoutTab === 'CURRENT' ? currentCalls : breakoutTab === 'PRE' ? preCalls : [...trendCalls, ...supportCalls, ...allBreakoutCalls];";

if (!code.includes(target4)) {
  console.error('Target 4 not found in scalping-app.js');
  process.exit(1);
}
code = code.replace(target4, rep4);

// 5. Update useMemo dependency array
const target5 = "}, [breakoutTab, supportCalls, currentCalls, preCalls, allBreakoutCalls, activeFilter]);";
const rep5 = "}, [breakoutTab, trendCalls, supportCalls, currentCalls, preCalls, allBreakoutCalls, activeFilter]);";

if (!code.includes(target5)) {
  console.error('Target 5 not found in scalping-app.js');
  process.exit(1);
}
code = code.replace(target5, rep5);

// 6. Update Section Header & Pill filters
const target6 = `  }, \`All (\${allBreakoutCalls.length + supportCalls.length})\`), /*#__PURE__*/React.createElement("button", {
    className: \`filter-pill \${breakoutTab === 'SUPPORT' ? 'active' : ''}\`,
    onClick: () => setBreakoutTab('SUPPORT'),
    style: breakoutTab === 'SUPPORT' ? { background: '#0f172a', borderColor: '#0f172a', color: '#fff', fontWeight: 700 } : { fontWeight: 600 }
  }, \`🛡️ Support Bounces (\${supportCalls.length})\`),`;

const rep6 = `  }, \`All (\${allBreakoutCalls.length + supportCalls.length + trendCalls.length})\`), /*#__PURE__*/React.createElement("button", {
    className: \`filter-pill \${breakoutTab === 'TREND' ? 'active' : ''}\`,
    onClick: () => setBreakoutTab('TREND'),
    style: breakoutTab === 'TREND' ? { background: '#0f172a', borderColor: '#0f172a', color: '#fff', fontWeight: 700 } : { fontWeight: 600 }
  }, \`📈 Trend Follow (\${trendCalls.length})\`), /*#__PURE__*/React.createElement("button", {
    className: \`filter-pill \${breakoutTab === 'SUPPORT' ? 'active' : ''}\`,
    onClick: () => setBreakoutTab('SUPPORT'),
    style: breakoutTab === 'SUPPORT' ? { background: '#0f172a', borderColor: '#0f172a', color: '#fff', fontWeight: 700 } : { fontWeight: 600 }
  }, \`🛡️ Support Bounces (\${supportCalls.length})\`),`;

if (!code.includes(target6)) {
  console.error('Target 6 not found in scalping-app.js');
  process.exit(1);
}
code = code.replace(target6, rep6);

// 7. Update Header title text
const target7 = "breakoutTab === 'SUPPORT' ? \"🛡️ High-Conviction Support Bounces (Re-accumulation Held)\" : breakoutTab === 'CURRENT' ? \"⚡ Actionable Current Breakouts (In Buy Pocket)\" : breakoutTab === 'PRE' ? \"🎯 Pre-Breakout Watchlist for Tomorrow\" : \"🏛️ Institutional Swing Opportunities for Tomorrow\"";
const rep7 = "breakoutTab === 'TREND' ? \"📈 Institutional Trend Follow (Stage 2 Relative Strength Leaders)\" : breakoutTab === 'SUPPORT' ? \"🛡️ High-Conviction Support Bounces (Re-accumulation Held)\" : breakoutTab === 'CURRENT' ? \"⚡ Actionable Current Breakouts (In Buy Pocket)\" : breakoutTab === 'PRE' ? \"🎯 Pre-Breakout Watchlist for Tomorrow\" : \"🏛️ Institutional Swing Opportunities for Tomorrow\"";

if (!code.includes(target7)) {
  console.error('Target 7 not found in scalping-app.js');
  process.exit(1);
}
code = code.replace(target7, rep7);

if (isCrlf) code = code.replace(/\n/g, '\r\n');
fs.writeFileSync('public/js/scalping-app.js', code, 'utf8');
console.log('Successfully added Trend Follow system to frontend UI!');
