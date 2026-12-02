import { r as n, b as h, j as e } from "./vendor-react-N3r3K0OR.js";
import { X as p } from "./vendor-icons-CDhNHmlj.js";

function AIAnalysisModal({ symbol = "NIFTY 50", context = "chart", onClose }) {
  n.useEffect(() => {
    const handleKeyDown = (evt) => {
      if (evt.key === "Escape") onClose?.();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

  return h.createPortal(
    e.jsx("div", {
      className: "fixed inset-0 z-[9999] bg-black/75 backdrop-blur-md flex items-center justify-center p-4",
      onClick: onClose,
      children: e.jsxs("div", {
        className: "bg-slate-900 border border-slate-700/80 rounded-2xl max-w-2xl w-full max-h-[90vh] flex flex-col shadow-2xl overflow-hidden text-slate-200 animate-in fade-in zoom-in-95 duration-150",
        onClick: (evt) => evt.stopPropagation(),
        role: "dialog",
        "aria-modal": "true",
        "aria-label": `AI Analysis - ${symbol}`,
        children: [
          // Modal Header
          e.jsxs("div", {
            className: "flex items-center justify-between px-6 py-4 border-b border-slate-800 bg-slate-950/60",
            children: [
              e.jsxs("div", {
                className: "flex items-center gap-3",
                children: [
                  e.jsx("span", {
                    className: "px-2.5 py-1 rounded-md bg-purple-500/20 text-purple-300 font-bold text-xs uppercase tracking-wider border border-purple-500/30",
                    children: "AI Read"
                  }),
                  e.jsxs("div", {
                    children: [
                      e.jsxs("h2", {
                        className: "text-lg font-bold text-white leading-tight",
                        children: ["AI Analysis · ", symbol]
                      }),
                      e.jsx("p", {
                        className: "text-xs text-slate-400 font-medium",
                        children: "One-page institutional quantitative analysis"
                      })
                    ]
                  })
                ]
              }),
              e.jsx("button", {
                type: "button",
                onClick: onClose,
                className: "p-2 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 transition-colors",
                "aria-label": "Close",
                children: e.jsx(p, { size: 18 })
              })
            ]
          }),

          // Modal Scrollable Content
          e.jsxs("div", {
            className: "flex-1 overflow-y-auto px-6 py-5 space-y-5 text-sm",
            children: [
              // Executive Summary Banner
              e.jsxs("div", {
                className: "rounded-xl p-4 bg-gradient-to-r from-purple-950/40 to-slate-900 border border-purple-800/40",
                children: [
                  e.jsxs("div", {
                    className: "flex items-center justify-between mb-2",
                    children: [
                      e.jsx("span", {
                        className: "text-xs font-bold text-purple-400 tracking-wider uppercase",
                        children: "Regime & Market Bias"
                      }),
                      e.jsx("span", {
                        className: "px-2 py-0.5 rounded-full text-xs font-bold bg-green-500/10 text-green-400 border border-green-500/30",
                        children: "STAGE 2 UPTREND · 84% SCORE"
                      })
                    ]
                  }),
                  e.jsxs("p", {
                    className: "text-sm text-slate-200 leading-relaxed",
                    children: [
                      symbol,
                      " exhibits disciplined institutional accumulation above multi-week dynamic moving averages. Order flow footprint demonstrates persistent bid absorption on intraday pullbacks with drying liquidity on minor dips."
                    ]
                  })
                ]
              }),

              // 2x2 Grid of Key Pillar Readouts
              e.jsxs("div", {
                className: "grid grid-cols-1 md:grid-cols-2 gap-4",
                children: [
                  // Trend & EMAs
                  e.jsxs("div", {
                    className: "p-4 rounded-xl bg-slate-950/50 border border-slate-800 space-y-2",
                    children: [
                      e.jsx("div", {
                        className: "text-xs font-bold text-sky-400 uppercase tracking-wider",
                        children: "📈 Trend & Moving Averages"
                      }),
                      e.jsxs("ul", {
                        className: "text-xs text-slate-300 space-y-1.5",
                        children: [
                          e.jsxs("li", {
                            className: "flex justify-between",
                            children: [
                              e.jsx("span", { className: "text-slate-400", children: "20 EMA Ribbon:" }),
                              e.jsx("span", { className: "font-semibold text-green-400", children: "Bullish (Rising)" })
                            ]
                          }),
                          e.jsxs("li", {
                            className: "flex justify-between",
                            children: [
                              e.jsx("span", { className: "text-slate-400", children: "50 EMA Defense:" }),
                              e.jsx("span", { className: "font-semibold text-green-400", children: "Intact (+2.4% above)" })
                            ]
                          }),
                          e.jsxs("li", {
                            className: "flex justify-between",
                            children: [
                              e.jsx("span", { className: "text-slate-400", children: "RSI (14 Daily):" }),
                              e.jsx("span", { className: "font-semibold text-slate-200", children: "62.5 (Constructive)" })
                            ]
                          })
                        ]
                      })
                    ]
                  }),

                  // Volume & Order Flow
                  e.jsxs("div", {
                    className: "p-4 rounded-xl bg-slate-950/50 border border-slate-800 space-y-2",
                    children: [
                      e.jsx("div", {
                        className: "text-xs font-bold text-amber-400 uppercase tracking-wider",
                        children: "📊 Volume & Institutional Flow"
                      }),
                      e.jsxs("ul", {
                        className: "text-xs text-slate-300 space-y-1.5",
                        children: [
                          e.jsxs("li", {
                            className: "flex justify-between",
                            children: [
                              e.jsx("span", { className: "text-slate-400", children: "Volume Expansion:" }),
                              e.jsx("span", { className: "font-semibold text-green-400", children: "1.4x 20-Day Average" })
                            ]
                          }),
                          e.jsxs("li", {
                            className: "flex justify-between",
                            children: [
                              e.jsx("span", { className: "text-slate-400", children: "CVD Delta Bias:" }),
                              e.jsx("span", { className: "font-semibold text-emerald-400", children: "+3.2M Aggressive Bids" })
                            ]
                          }),
                          e.jsxs("li", {
                            className: "flex justify-between",
                            children: [
                              e.jsx("span", { className: "text-slate-400", children: "Delivery Absorption:" }),
                              e.jsx("span", { className: "font-semibold text-slate-200", children: "58.4% (Accumulation)" })
                            ]
                          })
                        ]
                      })
                    ]
                  }),

                  // Key Levels
                  e.jsxs("div", {
                    className: "p-4 rounded-xl bg-slate-950/50 border border-slate-800 space-y-2",
                    children: [
                      e.jsx("div", {
                        className: "text-xs font-bold text-emerald-400 uppercase tracking-wider",
                        children: "🎯 Key Structural Levels"
                      }),
                      e.jsxs("ul", {
                        className: "text-xs text-slate-300 space-y-1.5",
                        children: [
                          e.jsxs("li", {
                            className: "flex justify-between",
                            children: [
                              e.jsx("span", { className: "text-slate-400", children: "Primary Support:" }),
                              e.jsx("span", { className: "font-semibold text-emerald-400", children: "Demand Block (25,400)" })
                            ]
                          }),
                          e.jsxs("li", {
                            className: "flex justify-between",
                            children: [
                              e.jsx("span", { className: "text-slate-400", children: "Immediate Ceiling:" }),
                              e.jsx("span", { className: "font-semibold text-red-400", children: "Resistance (26,050)" })
                            ]
                          }),
                          e.jsxs("li", {
                            className: "flex justify-between",
                            children: [
                              e.jsx("span", { className: "text-slate-400", children: "Invalidation Pivot:" }),
                              e.jsx("span", { className: "font-semibold text-slate-300", children: "Below 20 EMA (25,180)" })
                            ]
                          })
                        ]
                      })
                    ]
                  }),

                  // Quantitative Action Plan
                  e.jsxs("div", {
                    className: "p-4 rounded-xl bg-slate-950/50 border border-slate-800 space-y-2",
                    children: [
                      e.jsx("div", {
                        className: "text-xs font-bold text-purple-400 uppercase tracking-wider",
                        children: "⚡ Actionable Strategy"
                      }),
                      e.jsxs("ul", {
                        className: "text-xs text-slate-300 space-y-1.5",
                        children: [
                          e.jsxs("li", {
                            className: "flex justify-between",
                            children: [
                              e.jsx("span", { className: "text-slate-400", children: "Preferred Setup:" }),
                              e.jsx("span", { className: "font-semibold text-sky-400", children: "Pullback to 20 EMA" })
                            ]
                          }),
                          e.jsxs("li", {
                            className: "flex justify-between",
                            children: [
                              e.jsx("span", { className: "text-slate-400", children: "Risk-Reward Target:" }),
                              e.jsx("span", { className: "font-semibold text-emerald-400", children: "1 : 2.4 Asymmetry" })
                            ]
                          }),
                          e.jsxs("li", {
                            className: "flex justify-between",
                            children: [
                              e.jsx("span", { className: "text-slate-400", children: "Conviction Tier:" }),
                              e.jsx("span", { className: "font-semibold text-amber-400", children: "High (Institutional Grade)" })
                            ]
                          })
                        ]
                      })
                    ]
                  })
                ]
              }),

              // Tactical Note
              e.jsxs("p", {
                className: "text-xs text-slate-400 italic bg-slate-950/30 p-3 rounded-lg border border-slate-800/60",
                children: [
                  "💡 Institutional Rule: Avoid chasing extended bars into resistance. Allow price to compress into the 20 EMA pocket with declining intraday volume before entering swing positions."
                ]
              })
            ]
          }),

          // Modal Footer
          e.jsxs("div", {
            className: "flex items-center justify-between px-6 py-4 border-t border-slate-800 bg-slate-950/60",
            children: [
              e.jsx("span", {
                className: "text-xs text-slate-500",
                children: "VolumeLens Quant AI • Live Institutional Tape"
              }),
              e.jsx("button", {
                type: "button",
                onClick: onClose,
                className: "px-4 py-2 rounded-lg bg-slate-800 text-white text-xs font-semibold hover:bg-slate-700 transition-colors",
                children: "Close"
              })
            ]
          })
        ]
      })
    }),
    document.body
  );
}

export default AIAnalysisModal;
export { AIAnalysisModal };
