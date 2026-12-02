import { r as l, j as e } from "./vendor-react-N3r3K0OR.js";
import { O as b } from "./OrderContext-BAwKce9n.js";
import { B as w } from "./useBrokerStatus-hWWI7LxJ.js";
import { C as v } from "./useConfirm-C52oP1fi.js";
import { T as x } from "./TradePlanCreator-R5fDRcIi.js";
import { A as C } from "./AIAnalysis-DToU3OYR.js";
import { D as E } from "./DeepResearchContext-B8JzoXHe.js";
import { OrderFlowUI as S } from "./OrderFlow-79MJWPzI.js";

function ChartModal({ symbol, timeframe = "day", rsiDivergence, highlightTrade, mentor, mentorReplay, onClose }) {
  return e.jsx("div", {
    className: "fixed inset-0 z-50 bg-slate-950 flex flex-col w-screen h-screen overflow-hidden",
    children: e.jsx(w, {
      children: e.jsx(v, {
        children: e.jsx(x, {
          children: e.jsx(C, {
            children: e.jsx(E, {
              children: e.jsx(b, {
                children: e.jsx(S, {
                  initialSymbol: symbol || "NIFTY 50",
                  initialTimeframe: timeframe || "day",
                  initialRsiDivergence: rsiDivergence || null,
                  initialHighlightTrade: highlightTrade || null,
                  mentor: !!mentor,
                  mentorReplay: mentorReplay || null,
                  standalone: true,
                  onClose: onClose
                })
              })
            })
          })
        })
      })
    })
  });
}

export default ChartModal;
