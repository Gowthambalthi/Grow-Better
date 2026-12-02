import { r as React, j as jsx } from "./vendor-react-N3r3K0OR.js";

function NiftyLivePanel({ index, chartSymbol = "NIFTY 50", timeframe = "5m", language = "en", onClose }) {
  const [activeTab, setActiveTab] = React.useState("pulse");
  const [pulseUpdates, setPulseUpdates] = React.useState([
    {
      time: "15:25 IST",
      type: "CLOSING",
      title: "Session Settlement",
      text: "NIFTY 50 closed the cash session at 25,799.48 (-0.49 pts). Balanced market profile observed with heavy institutional absorption at the 25,780 support block.",
      tag: "CASH_CLOSE"
    },
    {
      time: "15:00 IST",
      type: "POWER_HOUR",
      title: "Power Hour Volume Expansion",
      text: "F&O expiry roll-over pressure contained within narrow 40-point range. Cumulative Delta flattened, indicating two-way absorption by domestic institutions.",
      tag: "ORDER_FLOW"
    },
    {
      time: "13:30 IST",
      type: "MIDDAY",
      title: "European Open Rebalance",
      text: "Global risk cues steady. GIFT NIFTY tape holding at 25,475 (+0.14%) while US futures trade in narrow compression.",
      tag: "GLOBAL_CUES"
    }
  ]);

  return jsx.jsxs("div", {
    className: "nifty-live-panel-container fixed inset-y-0 right-0 w-[420px] bg-slate-950 border-l border-slate-800 shadow-2xl z-50 flex flex-col font-sans",
    style: { zIndex: 1000 },
    children: [
      jsx.jsxs("div", {
        className: "p-4 border-b border-slate-800 flex items-center justify-between bg-slate-900/80 backdrop-blur",
        children: [
          jsx.jsxs("div", {
            className: "flex items-center gap-2.5",
            children: [
              jsx.jsx("span", {
                className: "w-2.5 h-2.5 rounded-full bg-emerald-400 animate-pulse",
                "aria-hidden": "true"
              }),
              jsx.jsxs("div", {
                children: [
                  jsx.jsxs("h2", {
                    className: "text-sm font-bold text-white tracking-wide uppercase flex items-center gap-2",
                    children: [
                      chartSymbol,
                      jsx.jsx("span", {
                        className: "text-[10px] px-1.5 py-0.5 rounded bg-emerald-500/10 text-emerald-400 font-medium normal-case border border-emerald-500/20",
                        children: "Live Session Pulse"
                      })
                    ]
                  }),
                  jsx.jsx("p", {
                    className: "text-[11px] text-slate-400 mt-0.5",
                    children: "5-minute candle tape narrative & structural order flow"
                  })
                ]
              })
            ]
          }),
          jsx.jsx("button", {
            onClick: onClose,
            className: "w-7 h-7 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 grid place-items-center transition-colors text-base font-semibold",
            "aria-label": "Close NIFTY Live panel",
            children: "×"
          })
        ]
      }),
      jsx.jsxs("div", {
        className: "px-4 py-2.5 bg-slate-900/40 border-b border-slate-800/80 flex items-center justify-between text-xs text-slate-400",
        children: [
          jsx.jsxs("span", {
            children: [
              "Tape Status: ",
              jsx.jsx("span", { className: "text-amber-400 font-medium", children: "Weekend Golden Window" })
            ]
          }),
          jsx.jsxs("span", {
            children: [
              "Timeframe: ",
              jsx.jsx("span", { className: "text-slate-200 font-mono", children: timeframe })
            ]
          })
        ]
      }),
      jsx.jsx("div", {
        className: "flex-1 overflow-y-auto p-4 space-y-3.5",
        children: pulseUpdates.map((item, idx) =>
          jsx.jsxs("div", {
            key: idx,
            className: "p-3.5 rounded-xl bg-slate-900/60 border border-slate-800/80 hover:border-slate-700 transition-colors space-y-1.5",
            children: [
              jsx.jsxs("div", {
                className: "flex items-center justify-between",
                children: [
                  jsx.jsx("span", {
                    className: "text-[10px] font-mono font-semibold px-2 py-0.5 rounded bg-sky-500/10 text-sky-400 border border-sky-500/20",
                    children: item.time
                  }),
                  jsx.jsx("span", {
                    className: "text-[10px] tracking-wider uppercase font-semibold text-slate-400",
                    children: item.tag
                  })
                ]
              }),
              jsx.jsx("h4", {
                className: "text-xs font-semibold text-slate-200",
                children: item.title
              }),
              jsx.jsx("p", {
                className: "text-xs text-slate-400 leading-relaxed",
                children: item.text
              })
            ]
          })
        )
      }),
      jsx.jsxs("div", {
        className: "p-3.5 border-t border-slate-800 bg-slate-900/60 text-center text-[11px] text-slate-400",
        children: [
          "Capturing all session and golden window disclosures · ",
          jsx.jsx("span", { className: "text-emerald-400 font-semibold", children: "Connected" })
        ]
      })
    ]
  });
}

export { NiftyLivePanel as default };
