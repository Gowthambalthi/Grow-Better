const fs = require('fs');
const path = require('path');

const filePath = path.join(__dirname, '..', 'src', 'scalping-app.jsx');
let content = fs.readFileSync(filePath, 'utf8');

// 1. Replace topbar single slot with multi-index slot (NIFTY + BANKNIFTY + GIFT NIFTY)
const targetStr = `/* Unified NIFTY + BANKNIFTY Indices Display matching institutional terminal */
      /*#__PURE__*/React.createElement("div", {
        className: "topbar-indices-display"
      },
        /* Primary Slot: NIFTY (Market Open) / GIFT NIFTY (Market Close) */
        /*#__PURE__*/React.createElement("div", {
          className: "topbar-index-col",
          title: primaryTooltip
        },
          /* Top row: NIFTY or GIFT NIFTY */
          /*#__PURE__*/React.createElement("span", {
            className: "topbar-index-title",
            style: { fontWeight: 500, fontSize: '12px', color: '#1E293B', textTransform: 'uppercase' }
          }, primaryTitle),
          /* Bottom row: Live price & change, or lines (—) if not live */
          /*#__PURE__*/React.createElement("div", {
            className: \`topbar-index-data \${hasPrimaryChg ? (isPrimaryPos ? 'positive' : 'negative') : ''}\`
          },
            /* Main price */
            /*#__PURE__*/React.createElement("span", {
              className: "index-price",
              style: {
                color: hasPrimaryChg ? (isPrimaryPos ? '#10B981' : '#D64D4D') : 'var(--text, #1E293B)',
                fontWeight: 600,
                fontSize: '12.5px'
              }
            }, primaryPrice),
            /* Triangle */
            hasPrimaryChg && /*#__PURE__*/React.createElement("span", {
              className: "topbar-index-triangle",
              style: { display: "inline-flex", alignItems: "center" }
            }, /*#__PURE__*/React.createElement(ArrowMeter, {
              percent: Math.min(100, Math.max(10, Math.round(Math.abs(bankPct || 0) * 100))),
              isDown: !isBankPos,
              color: isBankPos ? "#10B981" : "#D64D4D",
              id: "topbar-banknifty",
              size: 13
            })),
            /* Change & Percentage */
            /*#__PURE__*/React.createElement("span", {
              className: "index-change",
              style: {
                color: 'var(--text-muted, #64748b)',
                fontWeight: 500,
                fontSize: '11.5px',
                marginLeft: hasBankChg ? '3px' : '0'
              }
            }, bankSub)
          )
        ),`;

const replaceStr = `/* Unified NIFTY + BANKNIFTY Indices Display matching institutional terminal */
      /*#__PURE__*/React.createElement("div", {
        className: "topbar-indices-display",
        style: { display: 'flex', alignItems: 'center', gap: '16px' }
      },
        /* Slot 1: NIFTY 50 */
        /*#__PURE__*/React.createElement("div", {
          className: "topbar-index-col",
          title: "NIFTY 50 Live Index Quote"
        },
          /* Top row: NIFTY */
          /*#__PURE__*/React.createElement("span", {
            className: "topbar-index-title",
            style: { fontWeight: 500, fontSize: '12px', color: '#1E293B', textTransform: 'uppercase' }
          }, "NIFTY"),
          /* Bottom row: Live price & change */
          /*#__PURE__*/React.createElement("div", {
            className: \`topbar-index-data \${hasNiftyChg ? (isNiftyPos ? 'positive' : 'negative') : ''}\`
          },
            /* Main price */
            /*#__PURE__*/React.createElement("span", {
              className: "index-price",
              style: {
                color: hasNiftyChg ? (isNiftyPos ? '#10B981' : '#D64D4D') : 'var(--text, #1E293B)',
                fontWeight: 600,
                fontSize: '12.5px'
              }
            }, niftyPrice),
            /* Triangle */
            hasNiftyChg && /*#__PURE__*/React.createElement("span", {
              className: "topbar-index-triangle",
              style: { display: "inline-flex", alignItems: "center" }
            }, /*#__PURE__*/React.createElement(ArrowMeter, {
              percent: Math.min(100, Math.max(10, Math.round(Math.abs(niftyPct || 0) * 100))),
              isDown: !isNiftyPos,
              color: isNiftyPos ? "#10B981" : "#D64D4D",
              id: "topbar-nifty",
              size: 13
            })),
            /* Change & Percentage */
            /*#__PURE__*/React.createElement("span", {
              className: "index-change",
              style: {
                color: 'var(--text-muted, #64748b)',
                fontWeight: 500,
                fontSize: '11.5px',
                marginLeft: hasNiftyChg ? '3px' : '0'
              }
            }, niftySub)
          )
        ),

        /* Slot 2: BANKNIFTY */
        /*#__PURE__*/React.createElement("div", {
          className: "topbar-index-col",
          title: "BANKNIFTY Live Index Quote"
        },
          /* Top row: BANKNIFTY */
          /*#__PURE__*/React.createElement("span", {
            className: "topbar-index-title",
            style: { fontWeight: 500, fontSize: '12px', color: '#1E293B', textTransform: 'uppercase' }
          }, "BANKNIFTY"),
          /* Bottom row: Live price & change */
          /*#__PURE__*/React.createElement("div", {
            className: \`topbar-index-data \${hasBankChg ? (isBankPos ? 'positive' : 'negative') : ''}\`
          },
            /* Main price */
            /*#__PURE__*/React.createElement("span", {
              className: "index-price",
              style: {
                color: hasBankChg ? (isBankPos ? '#10B981' : '#D64D4D') : 'var(--text, #1E293B)',
                fontWeight: 600,
                fontSize: '12.5px'
              }
            }, bankPrice),
            /* Triangle */
            hasBankChg && /*#__PURE__*/React.createElement("span", {
              className: "topbar-index-triangle",
              style: { display: "inline-flex", alignItems: "center" }
            }, /*#__PURE__*/React.createElement(ArrowMeter, {
              percent: Math.min(100, Math.max(10, Math.round(Math.abs(bankPct || 0) * 100))),
              isDown: !isBankPos,
              color: isBankPos ? "#10B981" : "#D64D4D",
              id: "topbar-banknifty",
              size: 13
            })),
            /* Change & Percentage */
            /*#__PURE__*/React.createElement("span", {
              className: "index-change",
              style: {
                color: 'var(--text-muted, #64748b)',
                fontWeight: 500,
                fontSize: '11.5px',
                marginLeft: hasBankChg ? '3px' : '0'
              }
            }, bankSub)
          )
        ),

        /* Slot 3: GIFT NIFTY (Shown outside market hours) */
        !isMarketOpen && hasLiveGift && /*#__PURE__*/React.createElement("div", {
          className: "topbar-index-col",
          title: "GIFT NIFTY Live Index Quote (NSE IFSC) — Gap vs 15:30 Cash Close"
        },
          /* Top row: GIFT NIFTY */
          /*#__PURE__*/React.createElement("span", {
            className: "topbar-index-title",
            style: { fontWeight: 500, fontSize: '12px', color: '#1E293B', textTransform: 'uppercase' }
          }, "GIFT NIFTY"),
          /* Bottom row: Live price & change */
          /*#__PURE__*/React.createElement("div", {
            className: \`topbar-index-data \${hasGiftChg ? (isGiftPos ? 'positive' : 'negative') : ''}\`
          },
            /* Main price */
            /*#__PURE__*/React.createElement("span", {
              className: "index-price",
              style: {
                color: hasGiftChg ? (isGiftPos ? '#10B981' : '#D64D4D') : 'var(--text, #1E293B)',
                fontWeight: 600,
                fontSize: '12.5px'
              }
            }, giftPrice),
            /* Triangle */
            hasGiftChg && /*#__PURE__*/React.createElement("span", {
              className: "topbar-index-triangle",
              style: { display: "inline-flex", alignItems: "center" }
            }, /*#__PURE__*/React.createElement(ArrowMeter, {
              percent: Math.min(100, Math.max(10, Math.round(Math.abs(giftPct || 0) * 100))),
              isDown: !isGiftPos,
              color: isGiftPos ? "#10B981" : "#D64D4D",
              id: "topbar-giftnifty",
              size: 13
            })),
            /* Change & Percentage */
            /*#__PURE__*/React.createElement("span", {
              className: "index-change",
              style: {
                color: 'var(--text-muted, #64748b)',
                fontWeight: 500,
                fontSize: '11.5px',
                marginLeft: hasGiftChg ? '3px' : '0'
              }
            }, giftSub)
          )
        ),`;

// Normalize \r\n to \n for matching
const normContent = content.replace(/\r\n/g, '\n');
const normTarget = targetStr.replace(/\r\n/g, '\n');

if (!normContent.includes(normTarget)) {
  console.error('Could not find targetStr in scalping-app.jsx');
  process.exit(1);
}

const updatedNorm = normContent.replace(normTarget, replaceStr);

// 2. Fix the leg decay / points formatting string
const legPointsOld = `(liveLeg && liveLeg.slHit) ? '▲ SL HIT (+25%)' : isSell ? (decayPts >= 0 ? \`▼ -\${Number(decayPts || 0).toFixed(1)} pts (\${Number(decayPct || 0).toFixed(0)}%)\` : \`▲ +\${Math.abs(Number(decayPts || 0)).toFixed(1)} pts\`) : ((livePrem - entryPrem) >= 0 ? \`▲ +\${(livePrem - entryPrem).toFixed(1)} pts\` : \`▼ -\${Math.abs(livePrem - entryPrem).toFixed(1)} pts\`)`;

const legPointsNew = `(liveLeg && liveLeg.slHit) ? '▲ SL HIT (+25%)' : isSell ? (decayPts >= 0 ? \`▲ +\${Number(decayPts || 0).toFixed(1)} pts (+\${Number(decayPct || 0).toFixed(0)}% decay)\` : \`▼ -\${Math.abs(Number(decayPts || 0)).toFixed(1)} pts\`) : ((livePrem - entryPrem) >= 0 ? \`▲ +\${(livePrem - entryPrem).toFixed(1)} pts\` : \`▼ -\${Math.abs(livePrem - entryPrem).toFixed(1)} pts\`)`;

const finalContent = updatedNorm.replace(legPointsOld, legPointsNew);

fs.writeFileSync(filePath, finalContent, 'utf8');
console.log('✅ Successfully updated Topbar multi-index layout and leg points formatting!');
