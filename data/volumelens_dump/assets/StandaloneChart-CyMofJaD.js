import{l as g,k as f,r as l,j as e}from"./vendor-react-N3r3K0OR.js";import{O as b}from"./OrderContext-BAwKce9n.js";import{B as w}from"./useBrokerStatus-hWWI7LxJ.js";import{C as v}from"./useConfirm-C52oP1fi.js";import{T as x}from"./TradePlanCreator-R5fDRcIi.js";import{A as C}from"./AIAnalysis-DToU3OYR.js";import{D as E}from"./DeepResearchContext-B8JzoXHe.js";import{OrderFlowUI as S}from"./OrderFlow-79MJWPzI.js";import{a as T}from"./index-BoKXV38K.js";import{G as k}from"./GuestConversionModal-CODcS0kG.js";import"./socket-BnI8VOnR.js";import"./vendor-socketio-CA1CrNgP.js";import"./ConfirmDialog-Cq6-vGku.js";import"./vendor-icons-CDhNHmlj.js";import"./ModalChunkFallback-BJNObC6j.js";import"./useMentorEverywhere-5xsHLcnG.js";import"./MentorButton-DbrPiASg.js";import"./ChartViewer-DaFtDjoR.js";import"./useCoins-CE5T_NuA.js";import"./CoinIcon-FAF80NxI.js";import"./useLiveQuotes-z0KDSvEx.js";import"./liveDayChange-VYAGvEcQ.js";import"./OrderFlowV2-C698SF2D.js";import"./useChartData-CYeGNGEf.js";import"./feedbackPrompt-C087PBkm.js";import"./useMarketStatus-Cy-09pfj.js";import"./colors-DDdR59QW.js";import"./formatters-Bai_Z5sq.js";import"./useServerChartLevels-BXjk7Han.js";import"./alertMeCopy-CeDLY02R.js";import"./ShareAction-BMCOq8p7.js";import"./useShareV2-D8HtXV63.js";import"./shareNudge-Ccyl8QTX.js";import"./aiRouting-BRwuqK6g.js";import"./speechEngine-Dzz-Fsyp.js";import"./CommentaryPanel-DISNbtJm.js";import"./alertFeed-gYpaPKe4.js";import"./vendor-axios-B9ygI19o.js";import"./useChartSidePanel-WOV5hm6R.js";import"./DeepViewReport-CAqFyFS9.js";import"./StockActions-BmpWC5J1.js";import"./EmptyState-CLO7Ayox.js";import"./WatchButton-fBMtJss1.js";import"./useAlertSlots-CxpY-_H-.js";import"./TelegramConnect-BXLXxwpJ.js";import"./AlertSlotToggle-BzEC4vrr.js";import"./useAlertMe-BAeK9IYb.js";import"./AlertMeButton-q4Mvrjnf.js";import"./DrawingToolbar-Dv-pDbmb.js";import"./SymbolSearch-BNNo5YL6.js";import"./useDebounce-CgvLtRrx.js";import"./useMobileChartV2-C9NZjU40.js";import"./zerodhaSymbolMap-DqEzPyWi.js";import"./chartTimeframes-CSdW_NbB.js";import"./WelcomeScanBanner-DhCKX9V1.js";import"./useMediaQuery-RmLVSPEo.js";import"./useLocalStorage-BvmywzD4.js";const P=`
    /* KEEP VISIBLE: ticker/OHLC header, AI Mentor + Market Eye buttons, indicator legend.
       These give the screenshot context and product branding. */

    /* Indicator legend: hide only the hover-on eye/x control icons, keep the text labels */
    .nexus-ind-legend-controls { display: none !important; }

    /* AI Mentor price-range callout tooltip ("Click the button, then drag…")
       — this is the onboarding prompt, not the button itself */
    .nexus-ai-callout,
    .nexus-ai-idle-nudge { display: none !important; }

    /* Left DOM ladder + right trading panel */
    .resizable-panel.left-panel,
    .resizable-panel.right-panel,
    .dom-section,
    .deepcharts-trade-panel,
    [class*="TradingPanel"],
    [class*="trading-panel"],
    .panel-divider { display: none !important; }

    /* Left drawing toolbar */
    .drawing-toolbar,
    .toolbar-container { display: none !important; }

    /* CVD bottom pane */
    .cvd-container,
    [class*="cvd-"] { display: none !important; }

    /* Standalone popout chrome: close button + prev/next chevron arrows */
    [data-standalone-chrome] { display: none !important; }

    /* Chart center watermark (e.g. "TRITURBINE • 15minute") */
    .chart-watermark,
    [class*="watermark"] { display: none !important; }

    /* Mentor showcase shorts crop the right 1080px of the 1920px viewport so
       the cursor + play-forward candles stay visible. The mentor-orb loader
       and the .nexus-mentor-player are anchored at left: 50% by default —
       that puts them at x=960 in the original chart, which after right-align
       crop lands at x=120 in the 1080px output (way off to the left edge).
       Re-anchor both so the panels sit at the horizontal center of the
       cropped frame: center_orig = 840 + 540 = 1380px → 1380/1920 = 71.875%. */
    .mentor-orb-loader { left: 71.875% !important; }
    .nexus-mentor-player {
        left: 71.875% !important;
        transform: translateX(-50%) !important;
    }

    /* Tutorials, promos, guest conversion prompts */
    [class*="OrderFlowTutorial"],
    .orderflow-tutorial,
    [class*="tutorial-modal"],
    [class*="tutorial-tooltip"],
    [class*="onboarding"],
    [class*="PromoBanner"],
    [class*="GuestConversionModal"],
    [class*="guest-conversion"] { display: none !important; }

    /* Mobile-only controls on desktop viewport */
    .md\\:hidden { display: none !important; visibility: hidden !important; pointer-events: none !important; }

    /* Let the chart fill the viewport once side panels are gone */
    .chart-section-with-toolbar,
    [class*="chart-container"] { width: 100vw !important; }

    /* Hide scrollbars */
    ::-webkit-scrollbar { display: none !important; }
    html, body { overflow: hidden !important; }
`,R=`
    /* Reuse the mode=screenshot strip-down */
    .nexus-ind-legend-controls { display: none !important; }
    .nexus-ai-callout,
    .nexus-ai-idle-nudge { display: none !important; }
    .resizable-panel.left-panel,
    .resizable-panel.right-panel,
    .dom-section,
    .deepcharts-trade-panel,
    [class*="TradingPanel"],
    [class*="trading-panel"],
    .panel-divider { display: none !important; }
    .drawing-toolbar,
    .toolbar-container { display: none !important; }
    .cvd-container,
    [class*="cvd-"] { display: none !important; }
    [data-standalone-chrome] { display: none !important; }
    .chart-watermark,
    [class*="watermark"] { display: none !important; }
    [class*="OrderFlowTutorial"],
    .orderflow-tutorial,
    [class*="tutorial-modal"],
    [class*="tutorial-tooltip"],
    [class*="onboarding"],
    [class*="PromoBanner"],
    [class*="GuestConversionModal"],
    [class*="guest-conversion"] { display: none !important; }
    .md\\:hidden { display: none !important; visibility: hidden !important; pointer-events: none !important; }
    .chart-section-with-toolbar,
    [class*="chart-container"] { width: 100vw !important; }
    ::-webkit-scrollbar { display: none !important; }
    html, body { overflow: hidden !important; }
`;function j(a){if(!a)return null;const t=String(a).split(","),i=Number(t[0]),r=Number(t[1]);return!Number.isFinite(i)||!Number.isFinite(r)||i<=0||r<=0?null:{ts:i,price:r,side:t[2]==="sell"?"sell":"buy",label:t[3]?decodeURIComponent(t[3]):""}}const Ft=()=>{const{symbol:a}=g(),[t]=f(),{user:i}=T(),r=!i,s=t.get("mode")==="screenshot",o=t.get("screenshotReady")==="1",p=t.get("entryPrice"),d=p!==null&&!Number.isNaN(parseFloat(p))?parseFloat(p):null,c=t.get("entryDate")||null,[h,u]=l.useState(!1);l.useEffect(()=>{if(!o)return;let n=!1;const m=()=>{if(n)return;if(document.querySelector(".chart-section-with-toolbar canvas")){setTimeout(()=>{n||u(!0)},500);return}setTimeout(m,200)};return m(),()=>{n=!0}},[o]);const y=l.useCallback(()=>{window.close(),setTimeout(()=>window.history.back(),100)},[]);return l.useEffect(()=>{if(s||o||!window.opener)return;window.history.pushState({standaloneChart:!0},"");const n=()=>window.close();return window.addEventListener("popstate",n),()=>window.removeEventListener("popstate",n)},[s,o]),e.jsx(w,{children:e.jsx(v,{children:e.jsx(x,{children:e.jsx(C,{children:e.jsx(E,{children:e.jsx(b,{children:e.jsxs(e.Fragment,{children:[s&&e.jsx("style",{children:P}),o&&e.jsx("style",{children:R}),e.jsx(S,{initialSymbol:decodeURIComponent(a||"RELIANCE"),initialTimeframe:t.get("tf")||(t.get("mentor")==="cached"||t.get("mentor")==="autoplay"?"5minute":"day"),initialChartType:t.get("type")||"time",initialTickCount:parseInt(t.get("ticks"))||4,initialSide:t.get("side")||null,initialRsiDivergence:t.get("rsidiv")||null,initialHighlightTrade:j(t.get("bt")),standalone:!0,isGuest:r,onClose:y}),o&&d!==null&&e.jsx("div",{"aria-hidden":"true",style:{position:"fixed",left:0,right:0,top:"50%",transform:"translateY(-50%)",borderTop:"1.5px solid #22c55e",pointerEvents:"none",zIndex:60},children:e.jsxs("span",{style:{position:"absolute",right:12,top:-12,padding:"2px 8px",background:"#22c55e",color:"#052e16",fontSize:12,fontWeight:700,fontFamily:"Inter, system-ui",borderRadius:4},children:["Entry ₹",d.toFixed(2),c?` · ${c}`:""]})}),o&&h&&e.jsx("div",{"data-testid":"chart-ready",style:{position:"fixed",top:0,left:0,width:1,height:1,opacity:0,pointerEvents:"none"}}),r&&!s&&!o&&e.jsx(k,{pageKey:"chart",initialDelay:1e4,idleDelay:3e4})]})})})})})})})};export{Ft as default};
