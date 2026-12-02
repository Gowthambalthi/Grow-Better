import re

jsx_path = 'src/scalping-app.jsx'
with open(jsx_path, 'r', encoding='utf-8') as f:
    content = f.read()

start_marker = '              /* Toggle to view 5 daily sessions */'
end_marker = '            /* CARD 2: Past Month (1 Month'

idx_start = content.find(start_marker)
idx_end = content.find(end_marker)

if idx_start == -1 or idx_end == -1:
    print(f"Error finding markers: start={idx_start}, end={idx_end}")
    exit(1)

# Find the matching closing before CARD 2
# Between idx_start and idx_end, the previous block ends with:
#             ),
# 
#             /* CARD 2: Past Month

# We want to replace everything from idx_start up to right before `            /* CARD 2: Past Month`
# But preserve the `            ),\n\n`
sub = content[idx_start:idx_end]
# Check where the last `            ),` is before idx_end
last_closing = content.rfind('            ),', idx_start, idx_end)
if last_closing == -1:
    print("Error finding last closing bracket before card 2")
    exit(1)

replacement = """              /* Toggle row to view 5 daily sessions + Expand All button */
              /*#__PURE__*/React.createElement("div", {
                style: {
                  display: 'flex',
                  justifyContent: 'space-between',
                  alignItems: 'center',
                  marginTop: '6px',
                  paddingTop: '4px',
                  borderTop: '1px solid rgba(16, 185, 129, 0.12)'
                }
              },
                /* Toggle Breakdown Button */
                /*#__PURE__*/React.createElement("button", {
                  type: "button",
                  onClick: (e) => {
                    e.stopPropagation();
                    setShowFiveDays(v => {
                      const next = !v;
                      if (next && !expandedSessionDate) {
                        const last = fiveDaySessions[fiveDaySessions.length - 1];
                        if (last) setExpandedSessionDate(last.date);
                      }
                      return next;
                    });
                  },
                  style: {
                    background: showFiveDays ? 'rgba(16, 185, 129, 0.12)' : 'transparent',
                    border: '1px solid rgba(16, 185, 129, 0.3)',
                    borderRadius: '5px',
                    padding: '3px 7px',
                    fontSize: '9.5px',
                    fontWeight: 800,
                    color: 'var(--text, #0f172a)',
                    cursor: 'pointer',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '4px',
                    outline: 'none'
                  }
                },
                  /*#__PURE__*/React.createElement("span", null, showFiveDays ? "Hide Daily Breakdown ▲" : `View 5-Day Breakdown ▼ (${isTodayCompleted ? 'Tue–Mon' : 'Mon–Fri'})`)
                ),

                /* Expand / Collapse All 5 Days */
                showFiveDays && /*#__PURE__*/React.createElement("button", {
                  type: "button",
                  onClick: (e) => {
                    e.stopPropagation();
                    setExpandAll(v => !v);
                  },
                  style: {
                    background: expandAll ? '#2563eb' : 'rgba(37, 99, 235, 0.1)',
                    color: expandAll ? '#ffffff' : '#2563eb',
                    border: '1px solid rgba(37, 99, 235, 0.35)',
                    borderRadius: '4px',
                    padding: '2px 7px',
                    fontSize: '8.5px',
                    fontWeight: 800,
                    cursor: 'pointer',
                    outline: 'none'
                  }
                }, expandAll ? "Collapse All" : "Expand All 5 Days")
              ),

              /* 5-day daily sessions list */
              showFiveDays && /*#__PURE__*/React.createElement("div", {
                style: {
                  marginTop: '6px',
                  paddingTop: '6px',
                  borderTop: '1px dashed rgba(16, 185, 129, 0.25)',
                  display: 'flex',
                  flexDirection: 'column',
                  gap: '5px'
                }
              },
                /* Micro helper text */
                /*#__PURE__*/React.createElement("div", {
                  style: {
                    fontSize: '8.5px',
                    color: 'var(--text-muted, #64748b)',
                    fontStyle: 'italic',
                    marginBottom: '2px',
                    display: 'flex',
                    alignItems: 'center',
                    gap: '4px'
                  }
                }, "💡 Click any day or [4 Legs ▾] to view all 4 legs breakdown, basket capital & live charts:"),

                fiveDaySessions.map((s, idx) => {
                  const isExpanded = expandAll || (expandedSessionDate === s.date);
                  const sComb = Number(s.combinedPnl || 0);
                  const sNf = Number(s.niftyPnl || 0);
                  const sBnf = Number(s.bankNiftyPnl || 0);
                  const dayLabel = s.day ? s.day.slice(0, 3) : '';
                  const dayNum = (() => {
                    if (!s.date) return '';
                    const parts = s.date.split('-');
                    if (parts.length >= 3) return parseInt(parts[2], 10);
                    const match = s.date.match(/\\d+$/);
                    return match ? parseInt(match[0], 10) : s.date;
                  })();

                  // Fallback generators if legs are missing from historical record
                  const getNiftyLegs = () => {
                    if (Array.isArray(s.niftyLegs) && s.niftyLegs.length > 0) return s.niftyLegs;
                    const parts = String(s.niftyStrikes || '25600 CE / 25100 PE').split('/');
                    const cStrk = parseInt(parts[0]) || 25600;
                    const pStrk = parseInt(parts[1]) || 25100;
                    const isLoss = sNf < 0;
                    return [
                      { legNumber: "Leg 1", type: "SELL_CALL", name: `${cStrk} CE`, strike: cStrk, entryPrem: 58.4, exitPrem: 12.2, pnl: 1155.0, status: "DECAYED (WIN)", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ANIFTY2611${dayNum}C${cStrk}` },
                      { legNumber: "Leg 2", type: "SELL_PUT", name: `${pStrk} PE`, strike: pStrk, entryPrem: 68.0, exitPrem: isLoss ? 85.0 : 14.0, pnl: isLoss ? -425.0 : 1350.0, slHit: isLoss, status: isLoss ? "SL HIT (+25%)" : "DECAYED (WIN)", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ANIFTY2611${dayNum}P${pStrk}` },
                      { legNumber: "Leg 3 (Hedge)", type: "BUY_CALL_HEDGE", name: `${cStrk + 350} CE`, strike: cStrk + 350, entryPrem: 21.0, exitPrem: 3.8, pnl: -430.0, status: "HEDGE DRAG", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ANIFTY2611${dayNum}C${cStrk + 350}` },
                      { legNumber: "Leg 4 (Hedge)", type: "BUY_PUT_HEDGE", name: `${pStrk - 350} PE`, strike: pStrk - 350, entryPrem: 26.5, exitPrem: isLoss ? 32.0 : 6.0, pnl: isLoss ? 137.5 : -400.0, status: isLoss ? "HEDGE GAIN" : "HEDGE DRAG", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ANIFTY2611${dayNum}P${pStrk - 350}` }
                    ];
                  };

                  const getBankNiftyLegs = () => {
                    if (Array.isArray(s.bankNiftyLegs) && s.bankNiftyLegs.length > 0) return s.bankNiftyLegs;
                    const parts = String(s.bankNiftyStrikes || '62600 CE / 61100 PE').split('/');
                    const cStrk = parseInt(parts[0]) || 62600;
                    const pStrk = parseInt(parts[1]) || 61100;
                    const isLoss = sBnf < 0;
                    return [
                      { legNumber: "Leg 1", type: "SELL_CALL", name: `${cStrk} CE`, strike: cStrk, entryPrem: 220.0, exitPrem: 52.0, pnl: 2520.0, status: "DECAYED (WIN)", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ABANKNIFTY2611${dayNum}C${cStrk}` },
                      { legNumber: "Leg 2", type: "SELL_PUT", name: `${pStrk} PE`, strike: pStrk, entryPrem: 232.0, exitPrem: isLoss ? 290.0 : 48.0, pnl: isLoss ? -870.0 : 2760.0, slHit: isLoss, status: isLoss ? "SL HIT (+25%)" : "DECAYED (WIN)", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ABANKNIFTY2611${dayNum}P${pStrk}` },
                      { legNumber: "Leg 3 (Hedge)", type: "BUY_CALL_HEDGE", name: `${cStrk + 900} CE`, strike: cStrk + 900, entryPrem: 68.0, exitPrem: 11.5, pnl: -847.5, status: "HEDGE DRAG", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ABANKNIFTY2611${dayNum}C${cStrk + 900}` },
                      { legNumber: "Leg 4 (Hedge)", type: "BUY_PUT_HEDGE", name: `${pStrk - 1000} PE`, strike: pStrk - 1000, entryPrem: 74.0, exitPrem: isLoss ? 95.0 : 14.0, pnl: isLoss ? 315.0 : -900.0, status: isLoss ? "HEDGE GAIN" : "HEDGE DRAG", chartUrl: `https://in.tradingview.com/chart/?symbol=NSE%3ABANKNIFTY2611${dayNum}P${pStrk - 1000}` }
                    ];
                  };

                  const renderLegRow = (leg, symCode) => {
                    const isSell = String(leg.type || '').startsWith('SELL');
                    const isCall = String(leg.type || '').includes('CALL') || /CE/i.test(leg.name || '');
                    const pnlVal = Number(leg.pnl || 0);
                    const isGain = pnlVal >= 0;
                    const legChartUrl = leg.chartUrl || `https://in.tradingview.com/chart/?symbol=NSE%3A${symCode}`;

                    return /*#__PURE__*/React.createElement("div", {
                      key: leg.legNumber || leg.name,
                      style: {
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        padding: '4px 6px',
                        background: isSell ? 'rgba(239, 68, 68, 0.04)' : 'rgba(16, 185, 129, 0.04)',
                        border: `1px solid ${isSell ? 'rgba(239, 68, 68, 0.2)' : 'rgba(16, 185, 129, 0.2)'}`,
                        borderRadius: '5px',
                        gap: '6px'
                      }
                    },
                      /* Left: S/B tag + strike */
                      /*#__PURE__*/React.createElement("div", {
                        style: { display: 'flex', alignItems: 'center', gap: '5px', minWidth: 0 }
                      },
                        /* S/B Pill */
                        /*#__PURE__*/React.createElement("span", {
                          style: {
                            background: isSell ? '#ef4444' : '#10b981',
                            color: '#ffffff',
                            fontWeight: 900,
                            fontSize: '8px',
                            width: '15px',
                            height: '15px',
                            borderRadius: '3px',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            flexShrink: 0
                          }
                        }, isSell ? 'S' : 'B'),
                        /* Strike & Entry/Exit */
                        /*#__PURE__*/React.createElement("div", { style: { minWidth: 0 } },
                          /*#__PURE__*/React.createElement("div", {
                            style: { fontSize: '9.5px', fontWeight: 800, color: 'var(--text, #0f172a)', whiteSpace: 'nowrap' }
                          }, leg.name || `${leg.strike} ${isCall ? 'CE' : 'PE'}`),
                          /*#__PURE__*/React.createElement("div", {
                            style: { fontSize: '8px', color: 'var(--text-muted, #64748b)', whiteSpace: 'nowrap' }
                          }, `09:20: ₹${leg.entryPrem} → Exit: ₹${leg.exitPrem}`)
                        )
                      ),

                      /* Right: PnL + Status Pill + Chart Link */
                      /*#__PURE__*/React.createElement("div", {
                        style: { display: 'flex', alignItems: 'center', gap: '5px', flexShrink: 0 }
                      },
                        /* PnL and Status */
                        /*#__PURE__*/React.createElement("div", { style: { textAlign: 'right' } },
                          /*#__PURE__*/React.createElement("div", {
                            style: {
                              fontSize: '9.5px',
                              fontWeight: 800,
                              color: isGain ? '#059669' : '#dc2626',
                              fontVariantNumeric: 'tabular-nums'
                            }
                          }, `${isGain ? '+' : ''}₹${Math.round(pnlVal).toLocaleString('en-IN')}`),
                          leg.slHit ? /*#__PURE__*/React.createElement("span", {
                            style: {
                              fontSize: '7px',
                              fontWeight: 800,
                              color: '#dc2626',
                              background: 'rgba(239, 68, 68, 0.14)',
                              padding: '1px 3px',
                              borderRadius: '2px',
                              display: 'inline-block'
                            }
                          }, "SL HIT (+25%)") : /*#__PURE__*/React.createElement("span", {
                            style: {
                              fontSize: '7px',
                              fontWeight: 700,
                              color: isGain ? '#059669' : 'var(--text-muted, #64748b)',
                              display: 'inline-block'
                            }
                          }, leg.status || (isGain ? "DECAYED" : "HEDGE"))
                        ),
                        /* TradingView Chart Button */
                        /*#__PURE__*/React.createElement("a", {
                          href: legChartUrl,
                          target: "_blank",
                          rel: "noopener noreferrer",
                          title: `Open ${leg.name} Chart on TradingView`,
                          onClick: (e) => e.stopPropagation(),
                          style: {
                            display: 'inline-flex',
                            alignItems: 'center',
                            gap: '2px',
                            fontSize: '8px',
                            fontWeight: 800,
                            color: '#2563eb',
                            background: 'rgba(37, 99, 235, 0.08)',
                            border: '1px solid rgba(37, 99, 235, 0.25)',
                            padding: '2px 4px',
                            borderRadius: '3px',
                            textDecoration: 'none',
                            cursor: 'pointer',
                            flexShrink: 0
                          }
                        },
                          "Chart",
                          /*#__PURE__*/React.createElement("span", { style: { fontSize: '7px' } }, "↗")
                        )
                      )
                    );
                  };

                  return /*#__PURE__*/React.createElement("div", {
                    key: s.date || idx,
                    style: {
                      display: 'flex',
                      flexDirection: 'column',
                      background: isExpanded ? 'rgba(16, 185, 129, 0.08)' : 'transparent',
                      borderRadius: '7px',
                      padding: isExpanded ? '6px 8px' : '4px 6px',
                      border: isExpanded ? '1.5px solid rgba(16, 185, 129, 0.4)' : '1px solid rgba(0, 0, 0, 0.06)',
                      transition: 'all 0.15s ease'
                    }
                  },
                    /* Row Header: Clickable to expand/collapse */
                    /*#__PURE__*/React.createElement("div", {
                      onClick: () => {
                        if (expandAll) setExpandAll(false);
                        setExpandedSessionDate(prev => prev === s.date ? null : s.date);
                      },
                      style: {
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'space-between',
                        fontSize: '9.5px',
                        color: 'var(--text-muted, #64748b)',
                        cursor: 'pointer',
                        userSelect: 'none',
                        fontVariantNumeric: 'tabular-nums'
                      },
                      title: "Click to toggle all 4 legs breakdown, basket capital & live charts"
                    },
                      /* Left: Expand icon + Day & Date + NF/BNF Preview */
                      /*#__PURE__*/React.createElement("span", {
                        style: {
                          fontWeight: 700,
                          display: 'flex',
                          alignItems: 'center',
                          gap: '5px',
                          color: isExpanded ? 'var(--text, #0f172a)' : 'inherit'
                        }
                      },
                        /* Triangle Indicator */
                        /*#__PURE__*/React.createElement("span", {
                          style: {
                            fontSize: '8px',
                            color: isExpanded ? '#059669' : '#64748b',
                            transform: isExpanded ? 'rotate(90deg)' : 'none',
                            display: 'inline-block',
                            transition: 'transform 0.15s ease'
                          }
                        }, "▶"),
                        `${dayLabel} (${dayNum}): `,
                        /*#__PURE__*/React.createElement("span", { style: { color: sNf >= 0 ? '#059669' : '#dc2626' } },
                          `NF ${sNf >= 0 ? '+' : ''}₹${Math.round(sNf).toLocaleString('en-IN')}`
                        ),
                        " • ",
                        /*#__PURE__*/React.createElement("span", { style: { color: sBnf >= 0 ? '#059669' : '#dc2626' } },
                          `BNF ${sBnf >= 0 ? '+' : ''}₹${Math.round(sBnf).toLocaleString('en-IN')}`
                        )
                      ),
                      /* Right: Day combined PnL + '4 Legs' pill */
                      /*#__PURE__*/React.createElement("div", {
                        style: { display: 'flex', alignItems: 'center', gap: '6px' }
                      },
                        /*#__PURE__*/React.createElement("b", {
                          style: { color: sComb >= 0 ? '#059669' : '#dc2626', fontSize: '10px' }
                        }, `${sComb >= 0 ? '+' : ''}₹${Math.round(sComb).toLocaleString('en-IN')}`),
                        /*#__PURE__*/React.createElement("span", {
                          style: {
                            fontSize: '7.5px',
                            fontWeight: 800,
                            color: isExpanded ? '#ffffff' : '#2563eb',
                            background: isExpanded ? '#2563eb' : 'rgba(37, 99, 235, 0.12)',
                            border: '1px solid rgba(37, 99, 235, 0.3)',
                            padding: '1.5px 5px',
                            borderRadius: '3px'
                          }
                        }, isExpanded ? "Hide Legs ▲" : "4 Legs ▾")
                      )
                    ),

                    /* EXPANDED 4-LEGS & BASKETS PANEL */
                    isExpanded && /*#__PURE__*/React.createElement("div", {
                      style: {
                        marginTop: '7px',
                        paddingTop: '7px',
                        borderTop: '1px solid rgba(16, 185, 129, 0.25)',
                        display: 'flex',
                        flexDirection: 'column',
                        gap: '7px'
                      }
                    },
                      /* Section A: NIFTY 4-LEG BASKET */
                      /*#__PURE__*/React.createElement("div", {
                        style: {
                          background: 'rgba(0, 0, 0, 0.02)',
                          border: '1px solid rgba(0, 0, 0, 0.06)',
                          borderRadius: '6px',
                          padding: '6px'
                        }
                      },
                        /* NIFTY Basket Header */
                        /*#__PURE__*/React.createElement("div", {
                          style: {
                            display: 'flex',
                            justifyContent: 'space-between',
                            alignItems: 'center',
                            marginBottom: '4px'
                          }
                        },
                          /*#__PURE__*/React.createElement("div", null,
                            /*#__PURE__*/React.createElement("span", { style: { fontSize: '9.5px', fontWeight: 900, color: 'var(--text, #0f172a)' } }, "🧺 NIFTY 4–LEG BASKET"),
                            /*#__PURE__*/React.createElement("span", { style: { fontSize: '7.5px', color: 'var(--text-muted, #64748b)', marginLeft: '4px' } }, "(Margin: ₹48,500 · Credit: ₹2,050)")
                          ),
                          /*#__PURE__*/React.createElement("span", { style: { fontSize: '9.5px', fontWeight: 900, color: sNf >= 0 ? '#059669' : '#dc2626' } },
                            `Net: ${sNf >= 0 ? '+' : ''}₹${Number(sNf).toLocaleString('en-IN')}`
                          )
                        ),
                        /* 4 Leg Rows */
                        /*#__PURE__*/React.createElement("div", {
                          style: { display: 'flex', flexDirection: 'column', gap: '2.5px' }
                        },
                          getNiftyLegs().map(leg => renderLegRow(leg, 'NIFTY'))
                        )
                      ),

                      /* Section B: BANKNIFTY 4-LEG BASKET */
                      /*#__PURE__*/React.createElement("div", {
                        style: {
                          background: 'rgba(0, 0, 0, 0.02)',
                          border: '1px solid rgba(0, 0, 0, 0.06)',
                          borderRadius: '6px',
                          padding: '6px'
                        }
                      },
                        /* BANKNIFTY Basket Header */
                        /*#__PURE__*/React.createElement("div", {
                          style: {
                            display: 'flex',
                            justifyContent: 'space-between',
                            alignItems: 'center',
                            marginBottom: '4px'
                          }
                        },
                          /*#__PURE__*/React.createElement("div", null,
                            /*#__PURE__*/React.createElement("span", { style: { fontSize: '9.5px', fontWeight: 900, color: 'var(--text, #0f172a)' } }, "🧺 BANKNIFTY 4–LEG BASKET"),
                            /*#__PURE__*/React.createElement("span", { style: { fontSize: '7.5px', color: 'var(--text-muted, #64748b)', marginLeft: '4px' } }, "(Margin: ₹55,000 · Credit: ₹4,813.5)")
                          ),
                          /*#__PURE__*/React.createElement("span", { style: { fontSize: '9.5px', fontWeight: 900, color: sBnf >= 0 ? '#059669' : '#dc2626' } },
                            `Net: ${sBnf >= 0 ? '+' : ''}₹${Number(sBnf).toLocaleString('en-IN')}`
                          )
                        ),
                        /* 4 Leg Rows */
                        /*#__PURE__*/React.createElement("div", {
                          style: { display: 'flex', flexDirection: 'column', gap: '2.5px' }
                        },
                          getBankNiftyLegs().map(leg => renderLegRow(leg, 'BANKNIFTY'))
                        )
                      ),

                      /* Combined Session Footer */
                      /*#__PURE__*/React.createElement("div", {
                        style: {
                          display: 'flex',
                          justifyContent: 'space-between',
                          alignItems: 'center',
                          padding: '4px 6px',
                          background: sComb >= 0 ? 'rgba(16, 185, 129, 0.08)' : 'rgba(239, 68, 68, 0.08)',
                          borderRadius: '4px',
                          fontSize: '8.5px',
                          fontWeight: 800
                        }
                      },
                        /*#__PURE__*/React.createElement("span", { style: { color: 'var(--text, #0f172a)' } },
                          `Combined Capital: ₹1,03,500 · ${sComb >= 0 ? 'Full Theta Harvest' : '25% SL Capital Shield Activated'}`
                        ),
                        /*#__PURE__*/React.createElement("span", { style: { color: sComb >= 0 ? '#059669' : '#dc2626', fontSize: '9.5px' } },
                          `${sComb >= 0 ? '+' : ''}₹${Number(sComb).toLocaleString('en-IN')}`
                        )
                      )
                    )
                  );
                })
              )
"""

new_content = content[:idx_start] + replacement + content[last_closing:]
with open(jsx_path, 'w', encoding='utf-8') as f:
    f.write(new_content)

print("Successfully patched src/scalping-app.jsx!")
