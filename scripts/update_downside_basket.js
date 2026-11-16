const fs = require('fs');
let s = fs.readFileSync('src/scalping-app.jsx', 'utf8');

const hasCRLF = s.includes('\r\n');
if (hasCRLF) s = s.replace(/\r\n/g, '\n');

const target1 = `            })
          )
        );
      })`;

const replacement1 = `            }),
            /* Downside Basket Money & PnL Calculation Bar for Each Index */
            (() => {
              const marginNum = c.symbol === 'BANKNIFTY' ? 55000 : 48500;
              const marginStr = c.marginRequiredHedged || (c.symbol === 'BANKNIFTY' ? '₹55,000' : '₹48,500');
              const netCredit = Number(c.totalPremiumCollected || (c.symbol === 'BANKNIFTY' ? 6753 : 2630));
              const pnlVal = idxLivePnl != null ? Number(idxLivePnl) : 0;
              const isPos = pnlVal >= 0;
              const roiPct = marginNum > 0 ? (pnlVal / marginNum * 100) : 0;

              return /*#__PURE__*/React.createElement("div", {
                style: {
                  background: isPos ? 'rgba(16, 185, 129, 0.08)' : 'rgba(239, 68, 68, 0.08)',
                  border: isPos ? '1.5px solid rgba(16, 185, 129, 0.35)' : '1.5px solid rgba(239, 68, 68, 0.35)',
                  borderRadius: '8px',
                  padding: '10px 14px',
                  marginTop: '10px',
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  flexWrap: 'wrap',
                  gap: '8px'
                }
              },
                /* Left: Capital & Total Money in Basket */
                /*#__PURE__*/React.createElement("div", {
                  style: { display: 'flex', alignItems: 'center', gap: '8px', fontSize: '11px', color: 'var(--text-muted)' }
                },
                  /*#__PURE__*/React.createElement("span", { style: { fontSize: '14px' } }, "🧺"),
                  /*#__PURE__*/React.createElement("div", null,
                    /*#__PURE__*/React.createElement("div", { style: { fontWeight: 700, color: 'var(--text, #0f172a)' } },
                      \`\${c.symbol} 4-LEG BASKET CAPITAL: \`,
                      /*#__PURE__*/React.createElement("span", { style: { color: '#2563eb', fontWeight: 800 } }, marginStr)
                    ),
                    /*#__PURE__*/React.createElement("div", { style: { fontSize: '10.5px', marginTop: '2px' } },
                      \`Total Net Credit: ₹\${netCredit.toLocaleString('en-IN')} (Sold Legs - Hedges)\`
                    )
                  )
                ),
                /* Right: Live Basket Money Made (PnL) and ROI */
                /*#__PURE__*/React.createElement("div", {
                  style: { textAlign: 'right' }
                },
                  /*#__PURE__*/React.createElement("div", { style: { fontSize: '10px', fontWeight: 700, color: 'var(--text-muted)', textTransform: 'uppercase' } },
                    \`\${c.symbol} BASKET LIVE P&L\`
                  ),
                  /*#__PURE__*/React.createElement("div", {
                    style: { display: 'flex', alignItems: 'center', gap: '6px', justifyContent: 'flex-end', marginTop: '2px' }
                  },
                    /*#__PURE__*/React.createElement("span", {
                      style: { fontSize: '15px', fontWeight: 900, color: isPos ? '#10b981' : '#ef4444' }
                    }, \`\${isPos ? '+' : ''}₹\${Number(pnlVal).toLocaleString('en-IN')}\`),
                    /*#__PURE__*/React.createElement("span", {
                      style: {
                        fontSize: '11px',
                        fontWeight: 800,
                        background: isPos ? 'rgba(16, 185, 129, 0.18)' : 'rgba(239, 68, 68, 0.18)',
                        color: isPos ? '#059669' : '#dc2626',
                        padding: '2px 6px',
                        borderRadius: '4px'
                      }
                    }, \`(\${roiPct >= 0 ? '+' : ''}\${roiPct.toFixed(1)}% ROI)\`)
                  )
                )
              );
            })()
          )
        );
      })`;

if (s.includes(target1)) {
  s = s.replace(target1, replacement1);
  console.log('Target 1 replaced!');
} else {
  console.error('Target 1 NOT found!');
}

const target2 = `      /* Right: PnL pills */
      /*#__PURE__*/React.createElement("div", {
        style: { display: 'flex', alignItems: 'center', gap: '16px', flexWrap: 'wrap' }
      },
        /*#__PURE__*/React.createElement("div", { style: { textAlign: 'right' } },
          /*#__PURE__*/React.createElement("div", { style: { fontSize: '10.5px', color: 'var(--text-muted)', fontWeight: 700 } }, "NIFTY LIVE P&L"),
          /*#__PURE__*/React.createElement("div", {
            style: { fontSize: '16px', fontWeight: 800, color: (trk.nifty && trk.nifty.netPnl >= 0 ? '#10b981' : '#ef4444') }
          }, trk.nifty && trk.nifty.netPnl != null ? \`₹\${trk.nifty.netPnl >= 0 ? '+' : ''}\${Number(trk.nifty.netPnl).toLocaleString('en-IN')}\` : '₹0')
        ),
        /*#__PURE__*/React.createElement("div", { style: { textAlign: 'right' } },
          /*#__PURE__*/React.createElement("div", { style: { fontSize: '10.5px', color: 'var(--text-muted)', fontWeight: 700 } }, "BANKNIFTY LIVE P&L"),
          /*#__PURE__*/React.createElement("div", {
            style: { fontSize: '16px', fontWeight: 800, color: (trk.bankNifty && trk.bankNifty.netPnl >= 0 ? '#10b981' : '#ef4444') }
          }, trk.bankNifty && trk.bankNifty.netPnl != null ? \`₹\${trk.bankNifty.netPnl >= 0 ? '+' : ''}\${Number(trk.bankNifty.netPnl).toLocaleString('en-IN')}\` : '₹0')
        ),
        /*#__PURE__*/React.createElement("div", {
          style: {
            background: '#10b981',
            color: '#ffffff',
            borderRadius: '8px',
            padding: '8px 16px',
            textAlign: 'right'
          }
        },
          /*#__PURE__*/React.createElement("div", { style: { fontSize: '10px', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.5px' } }, "TOTAL LIVE PROFIT"),
          /*#__PURE__*/React.createElement("div", { style: { fontSize: '20px', fontWeight: 900 } },
            \`₹\${Number(trk.combinedPnl || 0) >= 0 ? '+' : ''}\${Number(trk.combinedPnl || 0).toLocaleString('en-IN')}\`
          )
        )
      )`;

const replacement2 = `      /* Right: PnL pills with Total Basket Capital & ROI */
      /*#__PURE__*/React.createElement("div", {
        style: { display: 'flex', alignItems: 'center', gap: '14px', flexWrap: 'wrap' }
      },
        /* Basket Capital Pill */
        /*#__PURE__*/React.createElement("div", { style: { textAlign: 'right' } },
          /*#__PURE__*/React.createElement("div", { style: { fontSize: '10px', color: 'var(--text-muted)', fontWeight: 700 } }, "TOTAL BASKET CAPITAL"),
          /*#__PURE__*/React.createElement("div", { style: { fontSize: '15px', fontWeight: 800, color: 'var(--text, #0f172a)' } }, "₹1,03,500"),
          /*#__PURE__*/React.createElement("div", { style: { fontSize: '9.5px', color: 'var(--text-muted)' } }, "₹48.5k NF + ₹55k BNF")
        ),
        /* Nifty Basket Pill */
        /*#__PURE__*/React.createElement("div", { style: { textAlign: 'right' } },
          /*#__PURE__*/React.createElement("div", { style: { fontSize: '10px', color: 'var(--text-muted)', fontWeight: 700 } }, "NIFTY BASKET P&L"),
          /*#__PURE__*/React.createElement("div", {
            style: { fontSize: '15px', fontWeight: 800, color: (trk.nifty && trk.nifty.netPnl >= 0 ? '#10b981' : '#ef4444') }
          }, trk.nifty && trk.nifty.netPnl != null ? \`₹\${trk.nifty.netPnl >= 0 ? '+' : ''}\${Number(trk.nifty.netPnl).toLocaleString('en-IN')}\` : '₹0'),
          /*#__PURE__*/React.createElement("div", { style: { fontSize: '9.5px', color: '#059669', fontWeight: 700 } },
            trk.nifty && trk.nifty.netPnl != null ? \`+\${((trk.nifty.netPnl / 48500) * 100).toFixed(1)}% on ₹48.5k\` : ''
          )
        ),
        /* BankNifty Basket Pill */
        /*#__PURE__*/React.createElement("div", { style: { textAlign: 'right' } },
          /*#__PURE__*/React.createElement("div", { style: { fontSize: '10px', color: 'var(--text-muted)', fontWeight: 700 } }, "BANKNIFTY BASKET P&L"),
          /*#__PURE__*/React.createElement("div", {
            style: { fontSize: '15px', fontWeight: 800, color: (trk.bankNifty && trk.bankNifty.netPnl >= 0 ? '#10b981' : '#ef4444') }
          }, trk.bankNifty && trk.bankNifty.netPnl != null ? \`₹\${trk.bankNifty.netPnl >= 0 ? '+' : ''}\${Number(trk.bankNifty.netPnl).toLocaleString('en-IN')}\` : '₹0'),
          /*#__PURE__*/React.createElement("div", { style: { fontSize: '9.5px', color: '#059669', fontWeight: 700 } },
            trk.bankNifty && trk.bankNifty.netPnl != null ? \`+\${((trk.bankNifty.netPnl / 55000) * 100).toFixed(1)}% on ₹55k\` : ''
          )
        ),
        /* Combined Live Profit & Total ROI Pill */
        /*#__PURE__*/React.createElement("div", {
          style: {
            background: '#10b981',
            color: '#ffffff',
            borderRadius: '8px',
            padding: '8px 16px',
            textAlign: 'right'
          }
        },
          /*#__PURE__*/React.createElement("div", { style: { fontSize: '10px', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.5px' } },
            \`TOTAL BASKET LIVE PROFIT (\${((Number(trk.combinedPnl || 0) / 103500) * 100).toFixed(1)}% ROI)\`
          ),
          /*#__PURE__*/React.createElement("div", { style: { fontSize: '20px', fontWeight: 900 } },
            \`₹\${Number(trk.combinedPnl || 0) >= 0 ? '+' : ''}\${Number(trk.combinedPnl || 0).toLocaleString('en-IN')}\`
          )
        )
      )`;

if (s.includes(target2)) {
  s = s.replace(target2, replacement2);
  console.log('Target 2 replaced!');
} else {
  console.error('Target 2 NOT found!');
}

if (hasCRLF) s = s.replace(/\n/g, '\r\n');
fs.writeFileSync('src/scalping-app.jsx', s, 'utf8');
console.log('Saved src/scalping-app.jsx successfully!');
