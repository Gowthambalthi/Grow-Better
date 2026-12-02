const fs = require('fs');
const path = require('path');

const filePath = path.join(__dirname, '..', 'src', 'scalping-app.jsx');
let content = fs.readFileSync(filePath, 'utf8');

// Normalize line endings temporarily or match with regex
const sectionIdx = content.indexOf('function StrangleSection(');
if (sectionIdx === -1) {
  console.error('Could not find StrangleSection');
  process.exit(1);
}

const nullReturnStr = 'return null;\n  }\n';
const nullReturnStrCRLF = 'return null;\r\n  }\r\n';

let insertPos = -1;
let delimLen = 0;
if (content.indexOf(nullReturnStrCRLF, sectionIdx) !== -1) {
  insertPos = content.indexOf(nullReturnStrCRLF, sectionIdx);
  delimLen = nullReturnStrCRLF.length;
} else if (content.indexOf(nullReturnStr, sectionIdx) !== -1) {
  insertPos = content.indexOf(nullReturnStr, sectionIdx);
  delimLen = nullReturnStr.length;
}

if (insertPos === -1) {
  console.error('Could not find return null in StrangleSection');
  process.exit(1);
}

const stateInjection = `  const [catalystVerdict, setCatalystVerdict] = React.useState(null);

  React.useEffect(() => {
    let active = true;
    const fetchVerdict = async () => {
      try {
        const res = await fetch('/api/options/catalyst-verdict?_t=' + Date.now());
        if (res.ok) {
          const d = await res.json();
          if (active) setCatalystVerdict(d);
        }
      } catch (_) {}
    };
    fetchVerdict();
    const interval = setInterval(fetchVerdict, 10000);
    return () => { active = false; clearInterval(interval); };
  }, []);\n\n`;

content = content.slice(0, insertPos + delimLen) + stateInjection + content.slice(insertPos + delimLen);

// 2. Add banner right before Grid of Index Calls
const gridPattern = '/* Grid of Index Calls */';
const gridIdx = content.indexOf(gridPattern);
if (gridIdx === -1) {
  console.error('Could not find /* Grid of Index Calls */');
  process.exit(1);
}

const bannerCode = `/* Institutional GIFT NIFTY & Constituent Catalyst Verdict Banner */
    catalystVerdict && /*#__PURE__*/React.createElement("div", {
      style: {
        background: catalystVerdict.nifty?.regime === 'CLEAN_NEUTRAL_HARVEST' ? '#f0fdf4' : (catalystVerdict.nifty?.regime?.includes('NO_TRADE') ? '#fefce8' : '#f8fafc'),
        border: \`1.5px solid \${catalystVerdict.nifty?.regime === 'CLEAN_NEUTRAL_HARVEST' ? '#10b981' : (catalystVerdict.nifty?.regime?.includes('NO_TRADE') ? '#f59e0b' : '#3b82f6')}\`,
        borderRadius: '10px',
        padding: '14px 18px',
        marginBottom: '18px',
        boxShadow: '0 2px 8px rgba(0, 0, 0, 0.04)'
      }
    },
      /* Header Row: Title on Left, Regime Action Badge on Right */
      /*#__PURE__*/React.createElement("div", {
        style: {
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '10px',
          borderBottom: '1px solid rgba(0, 0, 0, 0.08)',
          paddingBottom: '10px',
          marginBottom: '10px'
        }
      },
        /* Left: Title + Subtitle */
        /*#__PURE__*/React.createElement("div", { style: { display: 'flex', alignItems: 'center', gap: '8px' } },
          /*#__PURE__*/React.createElement("span", { style: { fontSize: '16px' } }, "🌐"),
          /*#__PURE__*/React.createElement("div", null,
            /*#__PURE__*/React.createElement("div", {
              style: {
                fontSize: '13px',
                fontWeight: 800,
                color: 'var(--text, #0f172a)',
                fontFamily: "'Inter', sans-serif"
              }
            }, "GIFT NIFTY & Heavyweight Catalyst Consensus"),
            /*#__PURE__*/React.createElement("div", {
              style: {
                fontSize: '10px',
                color: 'var(--text-muted, #64748b)'
              }
            }, "Constituent-Weighted News Analysis (HDFC 29%, ICICI 23%, RIL 9.5%) · 09:20 Entry Intelligence")
          )
        ),
        /* Right: Regime Badge */
        /*#__PURE__*/React.createElement("div", {
          style: {
            fontSize: '11px',
            fontWeight: 800,
            padding: '4px 10px',
            borderRadius: '6px',
            background: catalystVerdict.nifty?.regime === 'CLEAN_NEUTRAL_HARVEST' ? '#059669' : (catalystVerdict.nifty?.regime?.includes('NO_TRADE') ? '#d97706' : '#2563eb'),
            color: '#ffffff',
            letterSpacing: '0.4px',
            display: 'inline-flex',
            alignItems: 'center',
            gap: '6px',
            boxShadow: '0 2px 4px rgba(0,0,0,0.1)'
          }
        },
          /*#__PURE__*/React.createElement("span", null, catalystVerdict.nifty?.regime === 'CLEAN_NEUTRAL_HARVEST' ? "🟢" : (catalystVerdict.nifty?.regime?.includes('NO_TRADE') ? "⚠️" : "🚀")),
          /*#__PURE__*/React.createElement("span", null, catalystVerdict.nifty?.action || "HARVEST THETA (09:20 STRANGLE)")
        )
      ),

      /* Middle Metrics Row: GIFT NIFTY Live Quote + Heavyweights Summary */
      /*#__PURE__*/React.createElement("div", {
        style: {
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
          flexWrap: 'wrap',
          gap: '12px',
          fontSize: '11px',
          color: 'var(--text, #0f172a)'
        }
      },
        /* GIFT NIFTY Live Tape */
        catalystVerdict.giftNifty && /*#__PURE__*/React.createElement("div", {
          style: {
            display: 'inline-flex',
            alignItems: 'center',
            gap: '6px',
            background: 'rgba(0, 0, 0, 0.04)',
            padding: '4px 8px',
            borderRadius: '5px',
            fontWeight: 700
          }
        },
          /*#__PURE__*/React.createElement("span", { style: { color: 'var(--text-muted, #64748b)' } }, "GIFT NIFTY:"),
          /*#__PURE__*/React.createElement("span", { style: { fontFamily: 'monospace', fontWeight: 800 } }, Number(catalystVerdict.giftNifty.price || 0).toLocaleString('en-IN', { minimumFractionDigits: 1 })),
          /*#__PURE__*/React.createElement("span", {
            style: {
              color: (catalystVerdict.giftNifty.changePct || 0) >= 0 ? '#059669' : '#dc2626',
              fontWeight: 800
            }
          }, \`\${(catalystVerdict.giftNifty.changePct || 0) >= 0 ? '+' : ''}\${(catalystVerdict.giftNifty.change || 0).toFixed(1)} (\${(catalystVerdict.giftNifty.changePct || 0).toFixed(2)}%)\`),
          /*#__PURE__*/React.createElement("span", {
            style: {
              fontSize: '9px',
              padding: '1px 5px',
              borderRadius: '3px',
              background: '#e2e8f0',
              color: '#334155'
            }
          }, catalystVerdict.giftNifty.bias?.replace('_', ' ') || "BALANCED")
        ),

        /* Top 4 Heavyweights Sentiment Badges */
        /*#__PURE__*/React.createElement("div", {
          style: {
            display: 'flex',
            alignItems: 'center',
            gap: '8px',
            flexWrap: 'wrap'
          }
        },
          (catalystVerdict.bankNifty?.heavyweights || []).slice(0, 3).concat((catalystVerdict.nifty?.heavyweights || []).filter(h => h.symbol === 'RELIANCE')).map(hw => /*#__PURE__*/React.createElement("div", {
            key: hw.symbol,
            style: {
              fontSize: '10px',
              padding: '2px 7px',
              borderRadius: '4px',
              background: hw.bias === 'BULLISH' ? 'rgba(5, 150, 105, 0.12)' : (hw.bias === 'BEARISH' ? 'rgba(220, 38, 38, 0.12)' : 'rgba(100, 116, 139, 0.1)'),
              border: \`1px solid \${hw.bias === 'BULLISH' ? '#059669' : (hw.bias === 'BEARISH' ? '#dc2626' : '#cbd5e1')}\`,
              color: hw.bias === 'BULLISH' ? '#059669' : (hw.bias === 'BEARISH' ? '#dc2626' : '#475569'),
              fontWeight: 700
            }
          },
            \`\${hw.symbol}: \${hw.bias}\`
          ))
        )
      ),

      /* Bottom Explanation Text */
      /*#__PURE__*/React.createElement("div", {
        style: {
          fontSize: '11px',
          lineHeight: '1.45',
          marginTop: '8px',
          paddingTop: '8px',
          borderTop: '1px dashed rgba(0, 0, 0, 0.08)',
          color: 'var(--text-muted, #475569)'
        }
      },
        /*#__PURE__*/React.createElement("b", { style: { color: 'var(--text, #0f172a)' } }, "Institutional Advisory: "),
        catalystVerdict.nifty?.explanation || "Neutral pre-market tape. Rangebound theta harvest confirmed."
      )
    ),\n\n    `;

content = content.slice(0, gridIdx) + bannerCode + content.slice(gridIdx);

fs.writeFileSync(filePath, content, 'utf8');
console.log('✅ Successfully added GIFT NIFTY & Catalyst Consensus banner to scalping-app.jsx');
