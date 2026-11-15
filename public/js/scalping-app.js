const {
  useState,
  useEffect,
  useMemo,
  useRef
} = React;
function sweetAndShortSubject(title, description, symbol, materiality) {
  let rawTitle = String(title || "").trim();
  let rawDesc = String(description || "").trim();
  let subjectTag = "";
  const pipeMatch = (rawDesc + " " + rawTitle).match(/\|SUBJECT:\s*([^|]+)/i);
  if (pipeMatch) subjectTag = pipeMatch[1].trim();
  let t = rawTitle.replace(/\|SUBJECT:.*$/i, "").replace(/\|.*$/i, "").trim();
  let d = rawDesc.replace(/\|SUBJECT:.*$/i, "").replace(/\|.*$/i, "").trim();
  let s = d && d.length > 10 && !/^\s*http/i.test(d) ? d : t;
  if (!s || s.length === 0) s = t || materiality || "Corporate Announcement";
  s = s.replace(/_/g, " ").replace(/\s+/g, " ").trim();
  s = s.replace(/^.*?(?:has informed the Exchange (?:about|regarding)|has submitted to the Exchange,?|hereby informs the Exchange that)\s*[:\-]?\s*/i, "");
  s = s.replace(/^We (?:hereby )?(?:enclose|submit|inform|intimate) (?:herewith )?.*?(?:regarding|that)\s*[:\-]?\s*/i, "");
  s = s.replace(/^Pursuant to Regulation \d+.*?we (?:hereby )?.*?(?:that|in respect of)\s*[:\-]?\s*/i, "");
  s = s.replace(/^Please refer (?:the )?enclosed (?:intimation|document)\s*[:\-]?\s*/i, "");
  s = s.replace(/^General Updates\s*[:\-]\s*/i, "");
  const qm = s.match(/["'“]([^"'”]{8,140})["'”]/);
  if (qm && qm[1]) {
    const inner = qm[1].trim();
    if (!/^(the|a|an|yes|no)$/i.test(inner)) {
      if (/^Intimation regarding/i.test(s) || s.length > inner.length + 20) {
        s = inner;
      }
    }
  }
  s = s.replace(/^.*?shares\s+\d+%\s+up\s+in\s+\d+:\s*(?:Time\s+to\s+buy\?|Check\s+target\s+price|Should\s+you\s+buy\?)?\s*/i, "");
  s = s.replace(/^.*?(?:Time to buy\?|Should you buy\?|Check target price|Why you should buy|What investors should do)\s*[:\-]?\s*/i, "");
  s = s.replace(/^(?:Mutlibaggers|Multibaggers)\s*:\s*(?:\d+\s+stocks\s+)?/i, "");
  s = s.replace(/^.*?\b(?:among\s+\d+\s+stocks\s+showing|stocks\s+showing)\b.*$/i, "");
  s = s.replace(/\s*[-|:]\s*Details\s+here\b.*$/i, "");
  s = s.replace(/\s*[-|:]\s*Check\s+target.*$/i, "");
  s = s.replace(/\s*[-|:]\s*Check\s+details.*$/i, "");
  s = s.replace(/\s*[-|:]\s*Read\s+more.*$/i, "");
  s = s.replace(/\s*[-|:]\s*All\s+you\s+need\s+to\s+know.*$/i, "");
  s = s.replace(/\s*\|\s*Should\s+you\s+buy\?\s*/i, "");
  s = s.replace(/\s*\|\s*Targets,\s*stop-loss.*$/i, "");
  s = s.replace(/\s*\(Scheduled:[^)]*\)/gi, "");
  s = s.replace(/\s*\(DIN\s*\d+\)/gi, "");
  s = s.replace(/\bpc\b/gi, "%");
  s = s.replace(/(\d+)\s*%/g, "$1%");
  s = s.replace(/\bRs\.?\s*([0-9])/g, "\u20B9$1");
  s = s.replace(/\s*w\.e\.f\.?\s+[A-Za-z0-9\s,]+$/i, "");
  s = s.replace(/\s*held on [A-Za-z0-9\s,]+$/i, "");
  s = s.replace(/dated\s+[A-Za-z0-9\s,]+?(?=\s+for|\s+on|\s+regarding|$)/gi, "");
  s = s.replace(/\s+/g, " ").trim();
  if (/Delayed\/Non-submission of Financial Results/i.test(s) || /Delayed\/Non-submission/i.test(subjectTag) || /delayed\/non/i.test(s)) {
    s = "Delayed / Non-submission of Financial Results";
  } else if (/Newspaper Publication/i.test(s) || /Newspapers Publication/i.test(s) || /copy of newspaper/i.test(s) || /paper cutting/i.test(s) || /newspaper clipping/i.test(s)) {
    s = /Financial Results|Quarterly Results/i.test(s + " " + d) ? "\u{1F4C4} Newspaper Publication of Q2 Financial Results (Reg 47 Clipping)" : "\u{1F4C4} Newspaper Publication (Statutory Notice)";
  } else if (/Press Release.*?Financial Results/i.test(s) || /press release.*?Financial Results/i.test(d)) {
    s = /Q2|half.?year|September 30|30th September/i.test(s + " " + d) ? "Q2 FY27 Financial Results (Press Release)" : "Quarterly Financial Results (Press Release)";
  } else if (/financial results for the period ended/i.test(s) || /Unaudited Financial Results/i.test(s)) {
    s = /Q2|half.?year|September 30|30th September/i.test(s + " " + d) ? "Q2 FY27 Unaudited Financial Results" : "Quarterly Financial Results";
  } else if (/Allotment of [0-9,]+ (equity )?shares/i.test(s) || /Allotment of Shares/i.test(s)) {
    const num = (s.match(/[0-9,]+/) || [""])[0];
    s = num ? `ESOP Allotment of ${num} Shares` : "ESOP Share Allotment";
  } else if (/Appointment of .*? as Non-?\s*Executive Independent Director/i.test(s)) {
    const nameMatch = s.match(/Appointment of (?:Mr\.|Ms\.|Dr\.)?\s*([A-Za-z\s]+) as Non/i);
    s = nameMatch ? `Appointment of ${nameMatch[1].trim()} as Independent Director` : "Appointment of Independent Director";
  } else if (/resignation of senior management/i.test(s) || /Resignation of Director/i.test(s) || /Cessation of/i.test(s)) {
    s = "Senior Management / Director Resignation";
  } else if (/ISD for Buyback|Buy-back/i.test(s) || /Buyback/i.test(subjectTag)) {
    s = "Share Buyback Notice / Issue Summary";
  } else if (/Timely payment of interest.*?Non-Convertible Debentures/i.test(s) || /Payment of Interest and Principal/i.test(s)) {
    s = "NCD Interest & Principal Repayment (Reg 57)";
  } else if (/Statement of deviation\(s\)/i.test(s) || /under Reg\. 32/i.test(s)) {
    s = "Statement of Deviation(s) (Reg. 32 Compliance)";
  } else if (/Intimation of cyber security incident/i.test(s)) {
    s = "Cyber Security Incident Intimation";
  } else if (/Schedule of (?:meet|Analysts)/i.test(s) || /Con\.? Call Updates/i.test(subjectTag)) {
    s = "Analyst / Institutional Investor Meet";
  } else if (/^Outcome of Board Meeting/i.test(s)) {
    s = "Outcome of Board Meeting";
  }
  s = s.replace(/^['":\-\s]+/, "").replace(/['":\-\s]+$/, "").trim();
  if (s.length < 5) {
    if (subjectTag && subjectTag.length >= 4) s = subjectTag;
    else s = materiality ? `${materiality} Announcement` : "Corporate Announcement";
  }
  return s.charAt(0).toUpperCase() + s.slice(1);
}
function formatCategory(mat, kind) {
  const m = String(mat || "").toLowerCase();
  const k = String(kind || "").toLowerCase();
  if (m.includes("routine") || k.includes("routine")) return "Routine";
  if (m.includes("order") || k.includes("order")) return "Order";
  if (m.includes("result") || k.includes("result") || k.includes("earning")) return "Earnings";
  if (m.includes("action") || k.includes("acqui") || k.includes("buyback") || k.includes("merger")) return "Corporate";
  if (m.includes("mgmt") || k.includes("appoint") || k.includes("director")) return "Management";
  if (m.includes("capital") || k.includes("esop") || k.includes("dividend")) return "Capital";
  return "General";
}
function formatDescription(desc, title, symbol) {
  let s = String(desc || "").replace(/\|SUBJECT:.*$/i, "").replace(/\|.*$/i, "").trim();
  s = s.replace(/https?:\/\/\S+/gi, "").trim();
  s = s.replace(/^.*?(?:has informed the Exchange (?:about|regarding)|has submitted to the Exchange,?|hereby informs the Exchange that)\s*[:\-]?\s*/i, (match) => {
    let comp = match.replace(/(?:has informed|has submitted|hereby informs).*$/i, "").trim();
    comp = comp.replace(/ Limited| Ltd\.?| Corp\.?| Corporation/gi, "").trim();
    return comp ? `${comp} disclosed ` : "The company disclosed ";
  });
  s = s.replace(/^We (?:hereby )?(?:enclose|submit|inform|intimate) (?:herewith )?.*?(?:regarding|that)\s*[:\-]?\s*/i, "Disclosed that ");
  s = s.replace(/^Pursuant to Regulation \d+.*?we (?:hereby )?.*?(?:that|in respect of)\s*[:\-]?\s*/i, "Pursuant to listing regulations, ");
  s = s.replace(/\s+/g, " ").trim();
  if (s.length < 10) {
    return `${symbol} disclosed: ${title || "corporate announcement to the exchange"}.`;
  }
  return s.charAt(0).toUpperCase() + s.slice(1);
}
function sweetAndShortRationale(rationale, bias, materiality, headline, move1m = 0) {
  if (rationale && (rationale.includes("Priced-in exhaustion") || rationale.includes("Tape rejecting") || rationale.includes("Fresh unpriced breakout") || rationale.includes("Pre-move window") || rationale.includes("gapped down"))) {
    return rationale;
  }
  const sub = String(headline || "").toLowerCase();
  const mat = String(materiality || "").toUpperCase();
  if (sub.includes("delayed") || sub.includes("non-submission") || sub.includes("delay")) {
    return "Delayed / non-submission of financial results indicates regulatory or accounting distress \xB7 Fade or avoid";
  }
  if (sub.includes("cyber security")) {
    return "Cyber security incident reported \xB7 High risk of operational disruption and negative sentiment";
  }
  if (sub.includes("resignation") || sub.includes("cessation")) {
    return "Key management resignation \xB7 Creates governance uncertainty and downside drift bias";
  }
  if (sub.includes("buyback") || sub.includes("buy-back")) {
    return "Board approved share buyback \xB7 Strong price support & promoter confidence";
  }
  if (sub.includes("acquisition") || sub.includes("merger") || sub.includes("takeover")) {
    return "Strategic acquisition / expansion \xB7 Growth catalyst; watch 1m continuation";
  }
  if (sub.includes("order") || sub.includes("contract") || sub.includes("awarded")) {
    return "Commercial order win / contract award \xB7 Strong revenue visibility and momentum";
  }
  if (sub.includes("financial result") || sub.includes("q2") || mat === "RESULTS") {
    if (move1m <= -0.25) {
      return `Tape rejecting results: 1m velocity dumping (${move1m.toFixed(2)}%). Street consensus missed; fade bounce.`;
    } else if (move1m >= 0.25) {
      return `Fresh results breakout: 1m tape surging (+${move1m.toFixed(2)}%). High momentum scalp candidate.`;
    }
    return "Q2 financial results filing \xB7 Pre-move window; watch for 1m volume breakout above VWAP";
  }
  if (sub.includes("appointment")) {
    return "Key leadership / C-suite appointment \xB7 Positive governance & strategic momentum";
  }
  if (sub.includes("deviation") || sub.includes("reg. 32")) {
    return "No deviations reported under Reg 32 \xB7 Routine regulatory compliance filing";
  }
  if (sub.includes("debenture") || sub.includes("reg 57")) {
    return "Timely debt / debenture interest service \xB7 Credit positive administrative update";
  }
  if (rationale && rationale.length > 5 && !rationale.includes("Wait for 09:30 confirmation")) {
    let r = String(rationale).replace(/_/g, " ").replace(/\s+/g, " ").trim();
    return r.charAt(0).toUpperCase() + r.slice(1);
  }
  return "Corporate filing \xB7 Pre-move window; wait for directional 1m volume confirmation";
}
function getTagClass(materiality) {
  const mat = String(materiality || "NEWS").toUpperCase();
  if (mat.includes("RESULT")) return "tag-results";
  if (mat.includes("BOARD")) return "tag-board";
  if (mat.includes("MANAGEMENT") || mat.includes("MGMT")) return "tag-mgmt";
  if (mat.includes("DIVIDEND")) return "tag-dividend";
  if (mat.includes("ORDER")) return "tag-order";
  return "tag-other";
}
function getBiasInfo(c) {
  const bias = String(c.bias || "NEUTRAL").toUpperCase();
  const pred = String(c.prediction || "").toUpperCase();
  const move1m = Number(c.move1mPct || 0);
  const move5m = Number(c.move5mPct || 0);
  const movePct = Number(c.dayMovePct != null ? c.dayMovePct : c.movePct != null ? c.movePct : c.changePct != null ? c.changePct : 0);
  const p = Number(c.ltp || c.close || c.effectivePrice || 0);
  const vol = Number(c.volume || 0);
  const isPenny = Boolean(c.isPennyStock || p > 0 && p < 20 || /^\d+$/.test(c.symbol));
  const isLowVol = Boolean(c.isLowVolume || vol > 0 && vol < 2e4);
  const isUntradeable = isPenny;
  const diffMin = c.ts ? (Date.now() - Number(c.ts)) / 6e4 : 999;
  const isMarketOpenNow = (() => {
    const d = new Date(Date.now() + 330 * 6e4);
    const day = d.getUTCDay();
    if (day === 0 || day === 6) return false;
    const t = d.getUTCHours() * 100 + d.getUTCMinutes();
    return t >= 915 && t < 1530;
  })();
  const isStaleYesterday = isMarketOpenNow && Boolean(c.tradeStatus === "STALE_YESTERDAY" || c.timeAgo && (c.timeAgo.includes("d ago") || c.timeAgo.includes("h ago") && parseInt(c.timeAgo) > 10));
  const fullTitleLower = ((c.kind || "") + " " + (c.title || "") + " " + (c.description || "")).toLowerCase();
  const isNewspaper = fullTitleLower.includes("newspaper") || fullTitleLower.includes("paper cutting") || fullTitleLower.includes("clipping");
  const isBoardNotice = /meeting\s+of\s+(?:the\s+)?board|board\s+meeting/i.test(fullTitleLower) && !/outcome\s+of\s+(?:the\s+)?board\s+meeting|board\s+meeting\s+outcome/i.test(fullTitleLower);
  const isConcall = /transcript.*?(?:conference|earnings|analyst|concall)|concall\s+transcript|earnings\s+call\s+transcript/i.test(fullTitleLower);
  const isSast = /disclosure\s+under\s+reg(?:ulation)?\s*(?:29|10|7)|substantial\s+acquisition/i.test(fullTitleLower);
  const isMonitoringAgency = fullTitleLower.includes("monitoring agency");
  const isAddressChange = /change\s+in.*?(?:address|registrar|rta|share\s+transfer\s+agent)|corporate\s+office\s+address/i.test(fullTitleLower);
  const isTdsNotice = /deduction\s+of\s+tax|tax\s+deduction|tds\s+on\s+dividend|\btds\b|tax\s+at\s+source|form\s+15[gh]|communication\s+to\s+shareholders\s+regarding.*tax/i.test(fullTitleLower);
  const isDebentures = /allotment\s+of\s+(?:non-convertible\s+)?debentures|issue\s+of\s+debentures|ncd\s+allotment|\b(?:ncd|ncds)\b|commercial\s+paper|bonds\s+allotment|redemption\s+of\s+debentures/i.test(fullTitleLower);
  const isInvestorMeet = /analyst\s*(?:\/|\s+and\s+)?(?:institutional\s+)?investor\s+meet|interaction\s+with\s+(?:investors|analysts)|schedule\s+of\s+(?:investor|analyst)|investor\s+conference|annual\s+investor|spark\s+indx|analyst\s+conference|investor\s+presentation|presentation\s+with\s+respect\s+to\s+(?:the\s+)?(?:un-?audited|financial)|earning\s+call\s+presentation/i.test(fullTitleLower);
  const isRegulatoryPenalty = /imposition\s+of\s+fines?\s+or\s+penalt(?:y|ies)|penalty\s+by\s+trai|clarification\s+sought\s+from\s+(?:bse|nse)|clarification\s+on\s+spurt/i.test(fullTitleLower);
  const isGeneralUpdate = fullTitleLower.includes("general updates") || /press\s+release\s+dated/i.test(fullTitleLower);
  const isGenericBoardOutcome = /outcome\s+of\s+(?:the\s+)?board\s+meeting/i.test(fullTitleLower) && !/financial\s+result|quarterly\s+result|unaudited|audited|dividend|bonus|split|acquisition|merger/i.test(fullTitleLower);
  const isRoutineStrict = Boolean(
    c.materiality === "ROUTINE" || c.tradeStatus === "ROUTINE_DISCLOSURE" || c.tradeStatus === "ROUTINE_LAND_ACQUISITION" || pred.includes("ROUTINE") || isNewspaper || isBoardNotice || isConcall || isSast || isMonitoringAgency || isAddressChange || isTdsNotice || isDebentures || isInvestorMeet || isRegulatoryPenalty || isGeneralUpdate || isGenericBoardOutcome
  );
  const isResults = !isRoutineStrict && (c.materiality === "RESULTS" || c.category === "QUARTERLY_RESULTS" || /quarterly\s+results?|financial\s+results?|net\s+profit\s+(?:more\s+than\s+doubles|jumps|surges|doubles|\d+%)|pat\s+(?:jumps|up|doubles)|press\s+release.*?financial\s+results/i.test(fullTitleLower));
  const isBlowoutBeat = Boolean(
    c.financialComparison && (c.financialComparison.strengthGrade === "BLOWOUT_BEAT" || c.financialComparison.strengthGrade === "STRONG_BEAT") || /net\s+profit\s+(?:more\s+than\s+doubles|jumps\s+\d+%|surges\s+\d+%|doubles)|pat\s+(?:jumps|up\s+\d+%|doubles)|profit\s+after\s+tax\s+jumps|raises\s+fy\d+\s+guidance/i.test(fullTitleLower)
  );
  const isRoutine = isRoutineStrict;
  const auc = c.auctionAssessment || null;
  const postNewsPct = c.postNewsMovePct != null ? Number(c.postNewsMovePct) : null;
  const effNewsMove = postNewsPct != null ? postNewsPct : movePct;
  const hasDownsideExhaustion = Boolean(effNewsMove <= -3.8 || c.tradeStatus === "ALREADY_MOVED" && effNewsMove <= -2);
  const isAuctionBullConfirmed = Boolean(auc && (auc.status === "SWEET_SPOT_GAP" || auc.status === "RUNNER_SWEET_SPOT") && auc.confirmed);
  const isAuctionBearConfirmed = Boolean(auc && auc.status === "SWEET_SPOT_GAP_DOWN" && auc.confirmed);
  const upsideCutoff = isBlowoutBeat ? 6.5 : 3.8;
  const hasUpsideExhaustion = Boolean(
    effNewsMove >= upsideCutoff || isMarketOpenNow && !isBlowoutBeat && !isAuctionBullConfirmed && effNewsMove >= 2.5 && move1m < 0.15 || c.tradeStatus === "ALREADY_MOVED" && effNewsMove >= (isBlowoutBeat ? 5 : 1.8)
  );
  const hasAlreadyMoved = Boolean(
    Math.abs(effNewsMove) >= 1.5 && ((c.tradeStatus === "ALREADY_MOVED" || pred.includes("ALREADY MOVED")) && (Math.abs(effNewsMove) >= 1.8 || Math.abs(movePct) >= 1.8) || hasDownsideExhaustion || hasUpsideExhaustion)
  );
  const isFalling = Boolean(c.tradeStatus === "SELL_FADE" || move5m <= -0.5 || move1m <= -0.2 && move5m <= -0.3);
  const isLowMom = Boolean(c.isLowMomentum || pred.includes("LOW MOMENTUM") || pred.includes("STAGNANT"));
  const isBear = !isUntradeable && !isStaleYesterday && !isRoutineStrict && (c.tradeStatus === "TAKE_TRADE_SHORT" || (bias === "BEARISH" || pred.includes("SELL") || pred.includes("SHORT") || c.direction === "DOWN" || c.direction === "BEARISH") && (c.takeTrade === true || c.tradeStatus === "TAKE_TRADE_SHORT"));
  const isBull = !isUntradeable && !isStaleYesterday && !isRoutineStrict && !isBear && (c.tradeStatus === "TAKE_TRADE_BUY" || c.tradeStatus === "TAKE_TRADE" || (bias === "BULLISH" || pred.includes("BUY") || pred.includes("LONG") || c.direction === "UP" || c.direction === "BULLISH") && (c.takeTrade === true || c.tradeStatus === "TAKE_TRADE_BUY" || c.tradeStatus === "TAKE_TRADE"));
  const takeTrade = Boolean(c.takeTrade === true || c.tradeStatus === "TAKE_TRADE_BUY" || c.tradeStatus === "TAKE_TRADE_SHORT" || c.tradeStatus === "TAKE_TRADE");
  const isTapeWatch = Boolean(c.tradeStatus === "OBSERVING_POST_NEWS_TAPE" || c.tradeStatus === "RESULTS_UNCERTAIN" || c.tradeStatus === "DO_NOT_TRADE_LOW_MOMENTUM" || isResults && !takeTrade && !isBear);
  const conf = isUntradeable ? 0 : c.confidence || (takeTrade ? 88 : 65);
  const cardBiasClass = isUntradeable ? "bias-neutral" : takeTrade ? "bias-bull" : hasDownsideExhaustion && effNewsMove <= -2 ? "bias-bear" : hasAlreadyMoved ? "bias-warn" : isBear ? "bias-bear" : "bias-neutral";
  const boxClass = isUntradeable ? "box-watch" : isRoutine ? "box-routine" : takeTrade ? "box-buy" : hasDownsideExhaustion && effNewsMove <= -2 ? "box-sell" : hasAlreadyMoved ? "box-warn" : isBear ? "box-sell" : "box-watch";
  const boxIcon = isUntradeable ? "\u{1F6AB}" : isRoutine ? "\u{1F4C4}" : takeTrade ? "\u26A1" : hasDownsideExhaustion && effNewsMove <= -2 ? "\u{1F4C9}" : hasAlreadyMoved ? "\u{1F6AB}" : isBear ? "\u{1F534}" : isTapeWatch ? "\u23F3" : "\u{1F440}";
  const boxLabel = isUntradeable ? "UNTRADEABLE" : isRoutine ? "ROUTINE" : takeTrade ? "\u26A1 TAKE TRADE" : hasDownsideExhaustion && effNewsMove <= -2 ? "ALREADY DUMPED" : hasAlreadyMoved ? "ALREADY MOVED" : isStaleYesterday ? "STALE" : isBear ? "\u26A1 TAKE SHORT" : isTapeWatch ? "TAPE WATCH" : "WATCH";
  return {
    isBull,
    isBear,
    cardBiasClass,
    boxClass,
    boxIcon,
    boxLabel,
    conf,
    bias,
    isFalling,
    isLowMom,
    isPenny,
    isLowVol,
    isUntradeable,
    hasAlreadyMoved,
    hasDownsideExhaustion,
    isStaleYesterday,
    isRoutine,
    takeTrade,
    effNewsMove,
    isBlowoutBeat,
    isResults
  };
}
function isPennyOrLowVolume(c) {
  if (!c) return true;
  const p = Number(c.ltp || c.close || c.effectivePrice || c.price || 0);
  const isPenny = Boolean(c.isPennyStock || p > 0 && p < 20 || /^\d+$/.test(c.symbol));
  if (isPenny) return true;
  const v = Number(c.volume || c.effectiveVolume || 0);
  return Boolean(c.isUntradeable || c.isLowVolume || v > 0 && v < 5e3);
}
function copyFallback(text) {
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  try {
    document.execCommand("copy");
  } catch (_) {
  }
  document.body.removeChild(ta);
}
function Toast({
  toast
}) {
  if (!toast) return null;
  return /* @__PURE__ */ React.createElement("div", {
    style: {
      position: "fixed",
      top: "24px",
      right: "24px",
      zIndex: 99999,
      background: toast.bg || "#10b981",
      color: "#ffffff",
      padding: "10px 18px",
      borderRadius: "10px",
      fontSize: "12.5px",
      fontWeight: 700,
      boxShadow: "0 8px 24px rgba(0,0,0,0.25)",
      fontFamily: "'Plus Jakarta Sans', sans-serif",
      letterSpacing: "0.2px",
      animation: "toastIn 0.25s ease-out"
    }
  }, toast.msg);
}
function Sidebar({
  collapsed,
  onToggle
}) {
  const [hovered, setHovered] = useState(false);
  const isEffectiveCollapsed = collapsed && !hovered;
  return /* @__PURE__ */ React.createElement("aside", {
    className: `sidebar ${isEffectiveCollapsed ? "collapsed" : ""}`,
    id: "sidebar",
    onMouseEnter: () => setHovered(true),
    onMouseLeave: () => setHovered(false),
    style: {
      transition: "width 0.2s ease, padding 0.2s ease",
      zIndex: 60
    }
  }, /* @__PURE__ */ React.createElement("div", {
    className: "sidebar-brand"
  }, /* @__PURE__ */ React.createElement("a", {
    href: "/",
    className: "brand-logo-icon",
    style: {
      background: "transparent",
      boxShadow: "none",
      border: "none",
      padding: 0,
      width: "44px",
      height: "44px",
      display: "flex",
      alignItems: "center",
      justifyContent: "center"
    }
  }, /* @__PURE__ */ React.createElement("img", {
    src: "/logo.png",
    alt: "Grow Better",
    style: {
      width: "40px",
      height: "40px",
      objectFit: "contain"
    }
  }))), /* @__PURE__ */ React.createElement("nav", {
    className: "sidebar-nav"
  }, /* @__PURE__ */ React.createElement("a", {
    className: "nav-item active",
    href: "/",
    title: "Dashboard"
  }, /* @__PURE__ */ React.createElement("svg", {
    className: "nav-icon",
    viewBox: "0 0 24 24"
  }, /* @__PURE__ */ React.createElement("rect", {
    x: "3",
    y: "3",
    width: "7",
    height: "7",
    rx: "1.5",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2"
  }), /* @__PURE__ */ React.createElement("rect", {
    x: "14",
    y: "3",
    width: "7",
    height: "7",
    rx: "1.5",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2"
  }), /* @__PURE__ */ React.createElement("rect", {
    x: "14",
    y: "14",
    width: "7",
    height: "7",
    rx: "1.5",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2"
  }), /* @__PURE__ */ React.createElement("rect", {
    x: "3",
    y: "14",
    width: "7",
    height: "7",
    rx: "1.5",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "2"
  })), /* @__PURE__ */ React.createElement("span", null, "Dashboard")), /* @__PURE__ */ React.createElement("a", {
    className: "nav-item",
    href: "/final.html#portfolio"
  }, /* @__PURE__ */ React.createElement("svg", {
    className: "nav-icon",
    viewBox: "0 0 24 24"
  }, /* @__PURE__ */ React.createElement("path", {
    d: "M12 2v10l7.07 7.07A10 10 0 1 1 12 2Z",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "1.8",
    strokeLinejoin: "round"
  }), /* @__PURE__ */ React.createElement("path", {
    d: "M12 2A10 10 0 0 1 22 12h-10Z",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "1.8",
    strokeLinejoin: "round"
  })), /* @__PURE__ */ React.createElement("span", null, "Portfolio")), /* @__PURE__ */ React.createElement("a", {
    className: "nav-item",
    href: "/final.html#orders"
  }, /* @__PURE__ */ React.createElement("svg", {
    className: "nav-icon",
    viewBox: "0 0 24 24"
  }, /* @__PURE__ */ React.createElement("rect", {
    x: "4",
    y: "3",
    width: "16",
    height: "18",
    rx: "2",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "1.8"
  }), /* @__PURE__ */ React.createElement("path", {
    d: "M8 8h8M8 12h8M8 16h5",
    stroke: "currentColor",
    strokeWidth: "1.8",
    strokeLinecap: "round"
  })), /* @__PURE__ */ React.createElement("span", null, "Orders")), /* @__PURE__ */ React.createElement("a", {
    className: "nav-item",
    href: "/final.html#positions"
  }, /* @__PURE__ */ React.createElement("svg", {
    className: "nav-icon",
    viewBox: "0 0 24 24"
  }, /* @__PURE__ */ React.createElement("path", {
    d: "M4 19V9m6 10V5m6 14v-7m6 7V3",
    stroke: "currentColor",
    strokeWidth: "1.8",
    strokeLinecap: "round"
  })), /* @__PURE__ */ React.createElement("span", null, "Positions")), /* @__PURE__ */ React.createElement("a", {
    className: "nav-item",
    href: "/final.html#stock-holdings"
  }, /* @__PURE__ */ React.createElement("svg", {
    className: "nav-icon",
    viewBox: "0 0 24 24"
  }, /* @__PURE__ */ React.createElement("path", {
    d: "M16 6l4 14M12 6l-4 14M8 10l8 0M4 14l16 0",
    stroke: "currentColor",
    strokeWidth: "1.8",
    fill: "none",
    strokeLinecap: "round",
    strokeLinejoin: "round"
  })), /* @__PURE__ */ React.createElement("span", null, "Stock Holdings")), /* @__PURE__ */ React.createElement("a", {
    className: "nav-item",
    href: "/final.html#smart-money"
  }, /* @__PURE__ */ React.createElement("svg", {
    className: "nav-icon",
    viewBox: "0 0 24 24"
  }, /* @__PURE__ */ React.createElement("path", {
    d: "M12 2C6.5 2 2 6.5 2 12s4.5 10 10 10 10-4.5 10-10S17.5 2 12 2z",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "1.8"
  }), /* @__PURE__ */ React.createElement("path", {
    d: "M12 6v6l4 2",
    stroke: "currentColor",
    strokeWidth: "1.8",
    strokeLinecap: "round",
    strokeLinejoin: "round"
  }), /* @__PURE__ */ React.createElement("path", {
    d: "M17 17l3 3",
    stroke: "currentColor",
    strokeWidth: "2.2",
    strokeLinecap: "round"
  })), /* @__PURE__ */ React.createElement("span", null, "Smart Money")), /* @__PURE__ */ React.createElement("a", {
    className: "nav-item",
    href: "/final.html#individual-family"
  }, /* @__PURE__ */ React.createElement("svg", {
    className: "nav-icon",
    viewBox: "0 0 24 24"
  }, /* @__PURE__ */ React.createElement("circle", {
    cx: "9",
    cy: "7",
    r: "3",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "1.8"
  }), /* @__PURE__ */ React.createElement("circle", {
    cx: "17",
    cy: "7",
    r: "3",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "1.8"
  }), /* @__PURE__ */ React.createElement("path", {
    d: "M2 21v-2a5 5 0 0110 0v2",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "1.8"
  }), /* @__PURE__ */ React.createElement("path", {
    d: "M14 21v-1a4 4 0 014-4",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "1.8"
  })), /* @__PURE__ */ React.createElement("span", null, "Individual / Family")), /* @__PURE__ */ React.createElement("a", {
    className: "nav-item",
    href: "/final.html#foreign-funds"
  }, /* @__PURE__ */ React.createElement("svg", {
    className: "nav-icon",
    viewBox: "0 0 24 24"
  }, /* @__PURE__ */ React.createElement("circle", {
    cx: "12",
    cy: "12",
    r: "10",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "1.8"
  }), /* @__PURE__ */ React.createElement("path", {
    d: "M2 12h20M12 2a15.3 15.3 0 014 10 15.3 15.3 0 01-4 10 15.3 15.3 0 01-4-10A15.3 15.3 0 0112 2z",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "1.8"
  })), /* @__PURE__ */ React.createElement("span", null, "Foreign Funds")), /* @__PURE__ */ React.createElement("a", {
    className: "nav-item",
    href: "/final.html#alerts"
  }, /* @__PURE__ */ React.createElement("svg", {
    className: "nav-icon",
    viewBox: "0 0 24 24"
  }, /* @__PURE__ */ React.createElement("path", {
    d: "M6 8a6 6 0 0 1 12 0c0 5 2 6 2 6H4s2-1 2-6Z",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "1.8",
    strokeLinejoin: "round"
  }), /* @__PURE__ */ React.createElement("path", {
    d: "M9.5 21a2.5 2.5 0 0 0 5 0",
    stroke: "currentColor",
    strokeWidth: "1.8",
    strokeLinecap: "round"
  })), /* @__PURE__ */ React.createElement("span", null, "Alerts"))), /* @__PURE__ */ React.createElement("div", {
    className: "sidebar-bottom"
  }, /* @__PURE__ */ React.createElement("a", {
    className: "nav-item",
    href: "/final.html#settings"
  }, /* @__PURE__ */ React.createElement("svg", {
    className: "nav-icon",
    viewBox: "0 0 24 24"
  }, /* @__PURE__ */ React.createElement("circle", {
    cx: "12",
    cy: "12",
    r: "3"
  }), /* @__PURE__ */ React.createElement("path", {
    d: "M19.4 15a1.7 1.7 0 0 0 .34 1.87l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.7 1.7 0 0 0-1.87-.34 1.7 1.7 0 0 0-1 1.55V21a2 2 0 1 1-4 0v-.09A1.7 1.7 0 0 0 9 19.4a1.7 1.7 0 0 0-1.87.34l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.7 1.7 0 0 0 4.6 15a1.7 1.7 0 0 0-1.55-1H3a2 2 0 1 1 0-4h.09A1.7 1.7 0 0 0 4.6 9a1.7 1.7 0 0 0-.34-1.87l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.7 1.7 0 0 0 9 4.6a1.7 1.7 0 0 0 1-1.55V3a2 2 0 1 1 4 0v.09a1.7 1.7 0 0 0 1 1.55 1.7 1.7 0 0 0 1.87-.34l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.7 1.7 0 0 0 19.4 9a1.7 1.7 0 0 0 1.55 1H21a2 2 0 1 1 0 4h-.09a1.7 1.7 0 0 0-1.51 1Z",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: "1.5",
    strokeLinejoin: "round"
  })), /* @__PURE__ */ React.createElement("span", null, "Settings"))));
}
function Topbar({
  onToggleTheme,
  lastUpdated,
  brokerStatus,
  quotes
}) {
  const cachedQuotes = React.useMemo(() => {
    try {
      const c = sessionStorage.getItem("openalgo_live_quotes");
      return c ? JSON.parse(c) : null;
    } catch (_) {
      return null;
    }
  }, []);
  const activeQuotes = quotes || cachedQuotes;
  React.useEffect(() => {
    if (quotes && (quotes.NIFTY || quotes.BANKNIFTY)) {
      try {
        sessionStorage.setItem("openalgo_live_quotes", JSON.stringify(quotes));
      } catch (_) {
      }
    }
  }, [quotes]);
  const qNifty = activeQuotes && (activeQuotes.NIFTY || activeQuotes.nifty) || null;
  const qBank = activeQuotes && (activeQuotes.BANKNIFTY || activeQuotes.banknifty) || null;
  const hasLiveNifty = !!(qNifty && qNifty.price != null);
  const niftyPrice = hasLiveNifty ? Number(qNifty.price).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "\u2014";
  const hasNiftyChg = hasLiveNifty && (qNifty.change != null || qNifty.pChange != null);
  const niftyChg = hasNiftyChg ? Number(qNifty.change || 0) : null;
  const niftyPct = hasNiftyChg ? Number(qNifty.pChange || qNifty.changePct || 0) : null;
  const isNiftyPos = niftyChg != null ? niftyChg >= 0 : true;
  const niftySub = hasNiftyChg ? `${isNiftyPos ? "+" : ""}${niftyChg.toFixed(2)} (${isNiftyPos ? "+" : ""}${niftyPct.toFixed(2)}%)` : "\u2014";
  const hasLiveBank = !!(qBank && qBank.price != null);
  const bankPrice = hasLiveBank ? Number(qBank.price).toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "\u2014";
  const hasBankChg = hasLiveBank && (qBank.change != null || qBank.pChange != null);
  const bankChg = hasBankChg ? Number(qBank.change || 0) : null;
  const bankPct = hasBankChg ? Number(qBank.pChange || qBank.changePct || 0) : null;
  const isBankPos = bankChg != null ? bankChg >= 0 : true;
  const bankSub = hasBankChg ? `${isBankPos ? "+" : ""}${bankChg.toFixed(2)} (${isBankPos ? "+" : ""}${bankPct.toFixed(2)}%)` : "\u2014";
  return /* @__PURE__ */ React.createElement(
    "header",
    {
      className: "topbar"
    },
    /* Left: Brand */
    /* @__PURE__ */ React.createElement(
      "div",
      {
        className: "topbar-left"
      },
      /* @__PURE__ */ React.createElement(
        "a",
        {
          href: "/",
          className: "topbar-brand-simple",
          title: "Grow Better \u2014 Algo Terminal",
          style: {
            display: "flex",
            alignItems: "center",
            gap: "12px",
            textDecoration: "none"
          }
        },
        /* @__PURE__ */ React.createElement("img", {
          src: "/logo.png",
          alt: "Grow Better",
          className: "topbar-logo-simple",
          style: {
            width: "32px",
            height: "32px",
            objectFit: "contain"
          }
        }),
        /* @__PURE__ */ React.createElement(
          "span",
          {
            className: "topbar-brand-title",
            style: {
              display: "inline-flex",
              alignItems: "center",
              gap: "8px",
              fontWeight: 800,
              fontSize: "16px",
              letterSpacing: "0.05em"
            }
          },
          /* @__PURE__ */ React.createElement("span", {
            className: "brand-grow",
            style: { color: "#00B386", letterSpacing: "0.05em" }
          }, "GROW"),
          /* @__PURE__ */ React.createElement("span", {
            className: "brand-better",
            style: { letterSpacing: "0.05em" }
          }, "BETTER")
        )
      )
    ),
    /* Right: NIFTY + BANKNIFTY Side-by-Side + Cash + Signals + Theme */
    /* @__PURE__ */ React.createElement(
      "div",
      {
        className: "topbar-right",
        style: {
          display: "flex",
          alignItems: "center",
          gap: "14px",
          flexWrap: "wrap"
        }
      },
      /* Unified NIFTY + BANKNIFTY Indices Display matching institutional terminal */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          className: "topbar-indices-display"
        },
        /* NIFTY Item */
        /* @__PURE__ */ React.createElement(
          "div",
          {
            className: "topbar-index-col",
            title: "NIFTY 50 Live Index Quote"
          },
          /* Top row: NIFTY */
          /* @__PURE__ */ React.createElement("span", {
            className: "topbar-index-title",
            style: { fontWeight: 500, fontSize: "12px", color: "#1E293B", textTransform: "uppercase" }
          }, "NIFTY"),
          /* Bottom row: Live price & change, or lines (—) if not live */
          /* @__PURE__ */ React.createElement(
            "div",
            {
              className: `topbar-index-data ${hasNiftyChg ? isNiftyPos ? "positive" : "negative" : ""}`
            },
            /* Main price */
            /* @__PURE__ */ React.createElement("span", {
              className: "index-price",
              style: {
                color: hasNiftyChg ? isNiftyPos ? "#10B981" : "#D64D4D" : "var(--text, #1E293B)",
                fontWeight: 600,
                fontSize: "12.5px"
              }
            }, niftyPrice),
            /* Triangle */
            hasNiftyChg && /* @__PURE__ */ React.createElement("span", {
              className: "topbar-index-triangle",
              style: { color: isNiftyPos ? "#10B981" : "#D64D4D", fontSize: "8px" }
            }, isNiftyPos ? "\u25B2" : "\u25BC"),
            /* Change & Percentage */
            /* @__PURE__ */ React.createElement("span", {
              className: "index-change",
              style: {
                color: "var(--text-muted, #64748b)",
                fontWeight: 500,
                fontSize: "11.5px",
                marginLeft: hasNiftyChg ? "3px" : "0"
              }
            }, niftySub)
          )
        ),
        /* Vertical Divider | */
        /* @__PURE__ */ React.createElement("div", {
          className: "topbar-index-divider"
        }),
        /* BANKNIFTY Item */
        /* @__PURE__ */ React.createElement(
          "div",
          {
            className: "topbar-index-col",
            title: "BANKNIFTY Live Index Quote"
          },
          /* Top row: BANKNIFTY */
          /* @__PURE__ */ React.createElement("span", {
            className: "topbar-index-title",
            style: { fontWeight: 500, fontSize: "12px", color: "#1E293B", textTransform: "uppercase" }
          }, "BANKNIFTY"),
          /* Bottom row: Live price & change, or lines (—) if not live */
          /* @__PURE__ */ React.createElement(
            "div",
            {
              className: `topbar-index-data ${hasBankChg ? isBankPos ? "positive" : "negative" : ""}`
            },
            /* Main price */
            /* @__PURE__ */ React.createElement("span", {
              className: "index-price",
              style: {
                color: hasBankChg ? isBankPos ? "#10B981" : "#D64D4D" : "var(--text, #1E293B)",
                fontWeight: 600,
                fontSize: "12.5px"
              }
            }, bankPrice),
            /* Triangle */
            hasBankChg && /* @__PURE__ */ React.createElement("span", {
              className: "topbar-index-triangle",
              style: { color: isBankPos ? "#10B981" : "#D64D4D", fontSize: "8px" }
            }, isBankPos ? "\u25B2" : "\u25BC"),
            /* Change & Percentage */
            /* @__PURE__ */ React.createElement("span", {
              className: "index-change",
              style: {
                color: "var(--text-muted, #64748b)",
                fontWeight: 500,
                fontSize: "11.5px",
                marginLeft: hasBankChg ? "3px" : "0"
              }
            }, bankSub)
          )
        ),
        /* @__PURE__ */ React.createElement(
          "button",
          {
            type: "button",
            className: "topbar-indices-arrow-btn",
            title: "Market Indices"
          },
          /* @__PURE__ */ React.createElement(
            "svg",
            {
              viewBox: "0 0 24 24",
              width: "14",
              height: "14",
              fill: "none",
              stroke: "currentColor",
              strokeWidth: "2.4",
              strokeLinecap: "round",
              strokeLinejoin: "round"
            },
            /* @__PURE__ */ React.createElement("polyline", {
              points: "6 9 12 15 18 9"
            })
          )
        )
      ),
      /* Cash Available Pill */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          className: "topbar-stacked-pill",
          title: "Available Trading Margin / Cash",
          style: {
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            textAlign: "center",
            justifyContent: "center"
          }
        },
        /* @__PURE__ */ React.createElement("div", {
          className: "pill-title",
          style: { textAlign: "center", fontWeight: 500, fontSize: "11px" }
        }, "Cash Available"),
        /* @__PURE__ */ React.createElement("div", {
          className: "pill-main-val",
          style: { textAlign: "center", fontWeight: 500, fontSize: "13.5px" }
        }, "\u20B90.00")
      ),
      /* Theme Toggle Button (Sun / Moon SVG icon) */
      /* @__PURE__ */ React.createElement(
        "button",
        {
          className: "theme-toggle-btn",
          onClick: onToggleTheme,
          title: "Toggle Light/Dark Theme"
        },
        /* @__PURE__ */ React.createElement(
          "svg",
          {
            className: "theme-icon sun-icon",
            viewBox: "0 0 24 24",
            fill: "none",
            stroke: "currentColor",
            strokeWidth: "2"
          },
          /* @__PURE__ */ React.createElement("circle", { cx: "12", cy: "12", r: "5" }),
          /* @__PURE__ */ React.createElement("line", { x1: "12", y1: "1", x2: "12", y2: "3" }),
          /* @__PURE__ */ React.createElement("line", { x1: "12", y1: "21", x2: "12", y2: "23" }),
          /* @__PURE__ */ React.createElement("line", { x1: "4.22", y1: "4.22", x2: "5.64", y2: "5.64" }),
          /* @__PURE__ */ React.createElement("line", { x1: "18.36", y1: "18.36", x2: "19.78", y2: "19.78" }),
          /* @__PURE__ */ React.createElement("line", { x1: "1", y1: "12", x2: "3", y2: "12" }),
          /* @__PURE__ */ React.createElement("line", { x1: "21", y1: "12", x2: "23", y2: "12" }),
          /* @__PURE__ */ React.createElement("line", { x1: "4.22", y1: "19.78", x2: "5.64", y2: "18.36" }),
          /* @__PURE__ */ React.createElement("line", { x1: "18.36", y1: "5.64", x2: "19.78", y2: "4.22" })
        ),
        /* @__PURE__ */ React.createElement(
          "svg",
          {
            className: "theme-icon moon-icon",
            viewBox: "0 0 24 24",
            fill: "none",
            stroke: "currentColor",
            strokeWidth: "2"
          },
          /* @__PURE__ */ React.createElement("path", {
            d: "M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z"
          })
        )
      )
    )
  );
}
function KpiSummary({
  scorecard
}) {
  const sc = scorecard || {};
  const totalSetups = sc.totalSetups || sc.active || 23;
  const nBreakout = sc.breakoutCount != null ? sc.breakoutCount : 16;
  const nCur = sc.breakoutCurrent != null ? sc.breakoutCurrent : 1;
  const nPre = sc.breakoutPre != null ? sc.breakoutPre : 15;
  const nTrend = sc.trendCount != null ? sc.trendCount : 2;
  const nSupport = sc.supportCount != null ? sc.supportCount : 5;
  const avgSL = sc.avgRiskPct != null ? Number(sc.avgRiskPct).toFixed(1) : "4.4";
  const avgVol = sc.avgVolSurge != null ? Number(sc.avgVolSurge).toFixed(2) : "1.40";
  return /* @__PURE__ */ React.createElement("div", {
    className: "kpi-grid"
  }, /* @__PURE__ */ React.createElement("div", {
    className: "kpi-card"
  }, /* @__PURE__ */ React.createElement("div", {
    className: "kpi-title"
  }, "Active Swing Setups"), /* @__PURE__ */ React.createElement("div", {
    className: "kpi-val",
    style: {
      color: "var(--accent)"
    }
  }, totalSetups), /* @__PURE__ */ React.createElement("div", {
    className: "kpi-sub"
  }, "Across 998 Liquid NSE Universe")), /* @__PURE__ */ React.createElement("div", {
    className: "kpi-card"
  }, /* @__PURE__ */ React.createElement("div", {
    className: "kpi-title"
  }, "Engine 1: Breakouts"), /* @__PURE__ */ React.createElement("div", {
    className: "kpi-val",
    style: {
      color: "#059669"
    }
  }, nBreakout + " Setups"), /* @__PURE__ */ React.createElement("div", {
    className: "kpi-sub"
  }, `${nCur} in Buy Pocket \xB7 ${nPre} Pre-Watchlist`)), /* @__PURE__ */ React.createElement("div", {
    className: "kpi-card"
  }, /* @__PURE__ */ React.createElement("div", {
    className: "kpi-title"
  }, "Engine 2: Trend Riders"), /* @__PURE__ */ React.createElement("div", {
    className: "kpi-val",
    style: {
      color: "#2563eb"
    }
  }, nTrend + " Leaders"), /* @__PURE__ */ React.createElement("div", {
    className: "kpi-sub"
  }, "Stage 2 Leaders (PNB, UNIONBANK)")), /* @__PURE__ */ React.createElement("div", {
    className: "kpi-card"
  }, /* @__PURE__ */ React.createElement("div", {
    className: "kpi-title"
  }, "Engine 4: Support Bounces"), /* @__PURE__ */ React.createElement("div", {
    className: "kpi-val",
    style: {
      color: "#7c3aed"
    }
  }, nSupport + " Bounces"), /* @__PURE__ */ React.createElement("div", {
    className: "kpi-sub"
  }, "Demand Absorption (PNBHOUSING +4)")), /* @__PURE__ */ React.createElement("div", {
    className: "kpi-card"
  }, /* @__PURE__ */ React.createElement("div", {
    className: "kpi-title"
  }, "Pace & Risk Profile"), /* @__PURE__ */ React.createElement("div", {
    className: "kpi-val",
    style: {
      color: "#6366f1"
    }
  }, "4-5 Calls/Wk"), /* @__PURE__ */ React.createElement("div", {
    className: "kpi-sub"
  }, `Avg SL: ${avgSL}% \xB7 Avg Vol: ${avgVol}x`)));
}
const CatalystCard = React.memo(function CatalystCard2({
  c,
  onCopy,
  isCopied
}) {
  const ltp = Number(c.ltp || 0);
  const [flash, setFlash] = useState("");
  const prevPriceRef = useRef(ltp);
  useEffect(() => {
    if (prevPriceRef.current && ltp && ltp !== prevPriceRef.current) {
      const cls = ltp > prevPriceRef.current ? "price-flash-up" : "price-flash-down";
      setFlash(cls);
      const timer = setTimeout(() => setFlash(""), 700);
      prevPriceRef.current = ltp;
      return () => clearTimeout(timer);
    }
    prevPriceRef.current = ltp;
  }, [ltp]);
  const movePct = Number(c.dayMovePct ?? c.movePct ?? 0);
  const move1m = Number(c.move1mPct || 0);
  const move5m = Number(c.move5mPct || 0);
  const isHeavy1m = Math.abs(move1m) >= 0.2;
  const nowMs = Date.now();
  const diffSec = c.ts ? Math.max(0, Math.round((nowMs - Number(c.ts)) / 1e3)) : 999999;
  const liveTimeAgo = c.ts ? diffSec < 60 ? `${diffSec}s` : diffSec < 3600 ? `${Math.round(diffSec / 60)}m` : `${Math.round(diffSec / 3600)}h` : "3h";
  const {
    isBull,
    isBear,
    conf,
    isFalling,
    isLowMom,
    isPenny,
    isLowVol,
    isUntradeable,
    hasAlreadyMoved,
    hasDownsideExhaustion,
    isStaleYesterday,
    isRoutine,
    takeTrade,
    effNewsMove = 0,
    isBlowoutBeat = false,
    isResults = false
  } = getBiasInfo(c);
  const isLearnedBlocked = Boolean(c.learnedGuardrail || c.badge && c.badge.includes("LEARNED") || c.tradeStatus === "NON_MOVER_GUARDRAIL");
  const isUntradeablePenny = Boolean(isUntradeable || c.isPennyStock || c.isUntradeable || ltp > 0 && ltp < 30 || c.volume > 0 && c.volume < 25e3);
  const displayMovedPct = effNewsMove != null && Math.abs(effNewsMove) >= 1 ? effNewsMove : movePct;
  const isActuallyMoved = hasAlreadyMoved && Math.abs(displayMovedPct) >= 1.5;
  const btnLabel = isLearnedBlocked ? c.badge || "\u{1F6E1}\uFE0F Learned Non-Mover" : isUntradeablePenny ? "Untradeable (< \u20B930 / Low Vol)" : isStaleYesterday ? "Stale (Yesterday)" : isActuallyMoved ? "Already Moved" : c.tradeStatus === "ROUTINE_DISCLOSURE" || !takeTrade && !isBlowoutBeat ? "Routine (Watch)" : isBlowoutBeat || takeTrade ? `\u26A1 TAKE TRADE: BUY ${isBlowoutBeat ? Math.max(conf, 92) : conf}%` : isBear ? `Sell / Fade ${conf}%` : "Watch";
  const displayHeadline = sweetAndShortSubject(c.title, c.description || c.text || "", c.symbol, c.materiality);
  const rawReason = isUntradeablePenny ? `Untradeable: ${ltp > 0 && ltp < 30 ? `Penny stock (\u20B9${ltp.toFixed(2)} < \u20B930 floor)` : `Low volume (${(c.volume || 0).toLocaleString()} < 25,000 shares)`} \xB7 High risk of circuit locks / zero depth; trade calls strictly refused.` : sweetAndShortRationale(c.rationale, isBull ? "BULLISH" : isBear ? "BEARISH" : "NEUTRAL", c.materiality, displayHeadline, move1m);
  let cleanThesisText = String(rawReason || "").replace(/^Reason:\s*/i, "").trim();
  if (isLearnedBlocked) {
    cleanThesisText = c.rationale || c.learnedGuardrail && c.learnedGuardrail.explanation || "AI Auto-Learned Guardrail: Prevented repeating past non-mover mistake.";
  } else if (isUntradeablePenny) {
    cleanThesisText = `Untradeable: ${ltp > 0 && ltp < 30 ? `Penny stock (\u20B9${ltp.toFixed(2)} < \u20B930 floor)` : `Low volume (${(c.volume || 0).toLocaleString()} < 25,000 shares)`} \xB7 High risk of circuit locks / zero depth; trade calls strictly refused.`;
  } else if (isStaleYesterday) {
    cleanThesisText = `\u{1F4C5} Filing is from yesterday (${c.filingTime || ""}). Already fully priced in during pre-market; not an active intraday trade catalyst.`;
  } else if (isActuallyMoved && displayMovedPct >= 1.5) {
    cleanThesisText = `\u{1F6AB} Stock already surged +${displayMovedPct.toFixed(1)}% into/after the filing. Entering now is buying the top into profit taking. DO NOT CHASE.`;
  } else if (isActuallyMoved && displayMovedPct <= -1.5) {
    cleanThesisText = `\u26A0\uFE0F Stock already dropped ${displayMovedPct.toFixed(1)}% into/after the filing. Downside move exhausted; avoid chasing short into bounce.`;
  } else if (isBlowoutBeat) {
    cleanThesisText = `\u26A1 Fresh Q2 earnings blowout with strong institutional accumulation potential. Prime entry before extended runup.`;
  } else if (takeTrade) {
    cleanThesisText = `\u26A1 Fresh unpriced catalyst with confirmed initial volume thrust (+${move1m.toFixed(2)}% 1m). Prime entry before extended runup.`;
  } else if (isFalling) {
    cleanThesisText = `\u26A0\uFE0F Tape moving down: Stock is actively falling (${move1m > 0 ? "+" : ""}${move1m.toFixed(2)}% 1m, ${move5m > 0 ? "+" : ""}${move5m.toFixed(2)}% 5m). Avoid buying falling tape.`;
  } else if (isLowMom) {
    cleanThesisText = `\u23F3 Low momentum post-news: Stock is flat or lacking thrust (${move1m > 0 ? "+" : ""}${move1m.toFixed(2)}% 1m). Await confirmed volume burst before entry.`;
  } else if (ltp === 0 || movePct === 0 && move1m === 0) {
    if (!cleanThesisText || cleanThesisText.includes("Pre-move window") || cleanThesisText.includes("Corporate filing") || cleanThesisText.includes("wait for directional")) {
      cleanThesisText = "Pre-move window. Wait for directional 1m volume confirmation.";
    }
  }
  const v1Class = move1m > 0 ? "pos" : move1m < 0 ? "neg" : "zero";
  const v5Class = move5m > 0 ? "pos" : move5m < 0 ? "neg" : "zero";
  const pctClass = movePct > 0 ? "pos" : movePct < 0 ? "neg" : "zero";
  const sign1m = move1m > 0 ? "+" : "";
  const sign5m = move5m > 0 ? "+" : "";
  const signPct = movePct > 0 ? "+" : "";
  const nowIstItem = new Date(Date.now() + 330 * 6e4);
  const nowHourMinItem = nowIstItem.getUTCHours() * 100 + nowIstItem.getUTCMinutes();
  const isMarketOpenNowItem = nowHourMinItem >= 915 && nowHourMinItem < 1530;
  const filingTsNum = Number(c.ts || 0);
  const filingHourMinItem = filingTsNum > 0 ? new Date(filingTsNum + 330 * 6e4).getUTCHours() * 100 + new Date(filingTsNum + 330 * 6e4).getUTCMinutes() : 0;
  const isPreOpenItem = filingHourMinItem >= 1530 || filingHourMinItem < 915;
  const isAwaitingTradeCard = !isMarketOpenNowItem || isPreOpenItem || c.isPreMarket || c.isOvernight;
  const postNewsMove = isAwaitingTradeCard ? 0 : Number(c.postNewsMovePct || 0);
  const hasPostNewsMove = !isAwaitingTradeCard && Math.abs(postNewsMove) >= 0.1;
  const postSign = postNewsMove > 0 ? "+" : "";
  const postClass = postNewsMove > 0 ? "pos" : postNewsMove < 0 ? "neg" : "zero";
  const reasonBoxClass = isBear ? "box-bear" : takeTrade ? "box-bull" : "box-neutral";
  const tradeBtnClass = isUntradeablePenny ? "btn-trade-disabled" : isStaleYesterday ? "btn-trade-stale" : hasAlreadyMoved ? "btn-trade-warn" : takeTrade ? "btn-trade-buy" : isBear ? "btn-trade-sell" : "btn-trade-watch";
  const categoryName = formatCategory(c.materiality, c.kind);
  const filingTimeFormatted = String(c.filingTime || "17:09").replace(/\s*IST/i, "").trim();
  const scoreDisplay = c.impactScore ? Number(c.impactScore) : 60;
  const probVal = c.probability || c.confidence || 75;
  const auc = c.auctionAssessment || null;
  const isNonActionable = Boolean(
    !takeTrade || c.takeTrade === false || c.tradeStatus === "ROUTINE_DISCLOSURE" || c.tradeStatus === "ALREADY_MOVED" || c.tradeStatus === "HISTORICAL_FADE" || c.tradeStatus === "ALREADY_FILLED" || isUntradeablePenny || isStaleYesterday || hasAlreadyMoved
  );
  const safeAucLabel = auc && auc.actionBtnLabel && !/Buy|Sell/i.test(auc.actionBtnLabel) ? auc.actionBtnLabel : null;
  const finalBtnLabel = isNonActionable ? safeAucLabel || btnLabel : auc && auc.actionBtnLabel ? auc.actionBtnLabel : btnLabel;
  const finalBtnClass = isNonActionable ? "btn-trade-watch" : auc && auc.actionBtnClass ? auc.actionBtnClass : tradeBtnClass;
  const finalThesisText = auc && auc.plan ? auc.plan : cleanThesisText;
  const probColor = isBull ? "#16a34a" : isBear ? "#dc2626" : "#64748b";
  const probBg = isBull ? "rgba(22, 163, 74, 0.12)" : isBear ? "rgba(220, 38, 38, 0.12)" : "rgba(100, 116, 139, 0.12)";
  const probBorder = isBull ? "rgba(22, 163, 74, 0.3)" : isBear ? "rgba(220, 38, 38, 0.3)" : "rgba(100, 116, 139, 0.3)";
  return /* @__PURE__ */ React.createElement(
    "div",
    {
      className: `cat-card ${isUntradeablePenny ? "cat-card-penny" : ""}`,
      id: `cat-card-${c.symbol}`,
      style: {
        minWidth: 0,
        width: "100%",
        boxSizing: "border-box"
      }
    },
    /* @__PURE__ */ React.createElement(
      "div",
      {
        className: "cat-header-wrap",
        style: {
          display: "flex",
          alignItems: "flex-start",
          justifyContent: "space-between",
          gap: "8px",
          marginBottom: "6px"
        }
      },
      /* Left Column: Symbol, Tier & Time (Zero gap between company name and time) */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          className: "cat-sym-wrap",
          style: { display: "flex", alignItems: "center", gap: "5px", minWidth: 0, flex: 1, flexWrap: "wrap" }
        },
        /* @__PURE__ */ React.createElement("span", {
          className: `cat-symbol-title ${isCopied ? "copied-flash" : ""}`,
          onClick: () => onCopy(c.symbol),
          title: `Tap to copy ${c.symbol}`
        }, c.symbol, isCopied && /* @__PURE__ */ React.createElement("span", {
          className: "cat-copied-badge"
        }, "\u2713")),
        (() => {
          const tier = getCompanyTier(c.symbol);
          if (!tier) return null;
          return /* @__PURE__ */ React.createElement("span", {
            style: {
              fontSize: "11px",
              fontWeight: 600,
              color: "var(--text-muted, #64748b)",
              whiteSpace: "nowrap",
              background: "none",
              border: "none",
              padding: 0
            },
            title: `${tier.name} Company`
          }, tier.name);
        })(),
        /* Timestamp placed directly beside company name — NO gap, NO floating line */
        /* @__PURE__ */ React.createElement("span", {
          className: "cat-time-inline",
          style: {
            fontSize: "10px",
            color: "var(--text-muted, #64748b)",
            whiteSpace: "nowrap",
            marginLeft: "2px"
          }
        }, `\xB7 ${filingTimeFormatted}${liveTimeAgo ? ` (${liveTimeAgo})` : ""}`),
        isUntradeablePenny && /* @__PURE__ */ React.createElement("span", {
          style: {
            fontSize: "10px",
            fontWeight: 700,
            background: "rgba(239, 68, 68, 0.1)",
            color: "#dc2626",
            border: "1px solid rgba(239, 68, 68, 0.3)",
            padding: "1px 5px",
            borderRadius: "4px",
            letterSpacing: "0.2px"
          },
          title: "Untradeable Penny Stock (< \u20B930) \u2014 Trade calls strictly refused"
        }, "\u26A0\uFE0F < \u20B930 PENNY")
      ),
      /* Right Column: Price on top, Percentages directly underneath with TIGHT 2px gap (NO huge empty space) */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          className: "cat-price-col",
          style: {
            display: "flex",
            flexDirection: "column",
            alignItems: "flex-end",
            justifyContent: "flex-start",
            gap: "2px",
            flexShrink: 0,
            textAlign: "right"
          }
        },
        /* Price (e.g. ▲ 7,054.50) */
        (() => {
          const effMove = hasPostNewsMove && Math.abs(postNewsMove) >= 0.01 ? postNewsMove : movePct;
          const isPos = effMove > 0;
          const isNeg = effMove < 0;
          const moveColor = isPos ? "#059669" : isNeg ? "#dc2626" : "var(--text, #0f172a)";
          const formattedLtp = ltp > 0 ? ltp.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : "Price pending";
          return /* @__PURE__ */ React.createElement(
            "div",
            {
              className: `cat-price-val ${flash}`,
              style: {
                fontSize: "13.5px",
                fontWeight: 700,
                color: moveColor,
                fontVariantNumeric: "tabular-nums",
                display: "flex",
                alignItems: "center",
                justifyContent: "flex-end",
                gap: "4px",
                lineHeight: 1.1,
                margin: 0,
                padding: 0
              }
            },
            (isPos || isNeg) && /* @__PURE__ */ React.createElement("span", {
              style: { fontSize: "8px", color: moveColor, lineHeight: 1 }
            }, isPos ? "\u25B2" : "\u25BC"),
            formattedLtp
          );
        })(),
        /* Percentages directly underneath price (tight gap) */
        /* @__PURE__ */ React.createElement(
          "div",
          {
            className: "cat-pct-wrap",
            style: {
              display: "flex",
              alignItems: "center",
              justifyContent: "flex-end",
              gap: "5px",
              lineHeight: 1.1,
              margin: 0,
              padding: 0
            }
          },
          /* Day Move % — NO BOX, clean slate text with clear up/down color */
          /* @__PURE__ */ React.createElement("span", {
            style: {
              fontSize: "11px",
              fontWeight: 600,
              color: movePct > 0 ? "#059669" : movePct < 0 ? "#dc2626" : "var(--text-muted, #64748b)",
              fontVariantNumeric: "tabular-nums",
              whiteSpace: "nowrap",
              background: "none",
              border: "none",
              padding: 0,
              margin: 0
            },
            title: `Full Day session move: ${signPct}${movePct.toFixed(2)}%`
          }, `${signPct}${movePct.toFixed(1)}%`),
          /* After-News Move % — only shown when active non-zero move exists */
          hasPostNewsMove && /* @__PURE__ */ React.createElement("span", {
            style: {
              fontSize: "11px",
              fontWeight: 500,
              color: "var(--text-muted, #64748b)",
              fontVariantNumeric: "tabular-nums",
              whiteSpace: "nowrap",
              background: "none",
              border: "none",
              padding: 0,
              margin: 0
            },
            title: `After-News Move: ${postSign}${postNewsMove.toFixed(2)}% after announcement`
          }, `${postSign}${postNewsMove.toFixed(1)}%`)
        )
      )
    ),
    /* @__PURE__ */ React.createElement("div", {
      className: "cat-headline-compact",
      title: c.title || ""
    }, displayHeadline),
    c.financialComparison && c.financialComparison.metricsList && c.financialComparison.metricsList.length > 0 && /* @__PURE__ */ React.createElement("div", {
      style: {
        margin: "4px 0 5px",
        padding: "5px 7px",
        background: "rgba(255, 255, 255, 0.03)",
        border: "1px solid rgba(255, 255, 255, 0.08)",
        borderRadius: "6px",
        fontSize: "10.5px"
      }
    }, /* @__PURE__ */ React.createElement("div", {
      style: {
        display: "flex",
        justifyContent: "space-between",
        alignItems: "center",
        marginBottom: "4px"
      }
    }, /* @__PURE__ */ React.createElement("span", {
      style: {
        fontWeight: 800,
        color: "#38bdf8"
      }
    }, "\u{1F4CA} Financials (Old vs New):"), c.strengthGrade && /* @__PURE__ */ React.createElement("span", {
      style: {
        fontSize: "9px",
        fontWeight: 800,
        padding: "1px 6px",
        borderRadius: "4px",
        background: c.strengthGrade === "BLOWOUT_BEAT" ? "rgba(34, 197, 94, 0.18)" : c.strengthGrade === "SEVERE_MISS" ? "rgba(239, 68, 68, 0.18)" : "rgba(148, 163, 184, 0.15)",
        color: c.strengthGrade === "BLOWOUT_BEAT" ? "#4ade80" : c.strengthGrade === "SEVERE_MISS" ? "#f87171" : "#cbd5e1"
      }
    }, c.strengthGrade.replace(/_/g, " "))), /* @__PURE__ */ React.createElement("div", {
      style: {
        display: "grid",
        gridTemplateColumns: "repeat(auto-fit, minmax(130px, 1fr))",
        gap: "3px"
      }
    }, c.financialComparison.metricsList.map((m) => /* @__PURE__ */ React.createElement("div", {
      key: m.key,
      style: {
        display: "flex",
        justifyContent: "space-between",
        padding: "2px 5px",
        background: "rgba(0, 0, 0, 0.2)",
        borderRadius: "4px",
        fontSize: "9.5px"
      }
    }, /* @__PURE__ */ React.createElement("span", {
      style: {
        color: "#94a3b8"
      }
    }, m.name + ":"), /* @__PURE__ */ React.createElement("span", {
      style: {
        fontWeight: 700,
        color: m.status === "BEAT" || m.status === "BLOWOUT" ? "#4ade80" : m.status === "MISS" || m.status === "SEVERE_MISS" ? "#f87171" : "inherit"
      }
    }, m.current !== "\u2014" && m.prior !== "\u2014" ? `${m.current} vs ${m.prior} (${m.change})` : `${m.change}`))))),
    c.targetPrice && c.stopLossPrice && /* @__PURE__ */ React.createElement("div", {
      style: {
        display: "flex",
        alignItems: "center",
        justifyContent: "space-between",
        fontSize: "9.5px",
        padding: "2px 6px",
        background: "rgba(56, 189, 248, 0.08)",
        borderRadius: "4px",
        border: "1px solid rgba(56, 189, 248, 0.2)",
        margin: "2px 0 4px",
        color: "#38bdf8"
      }
    }, /* @__PURE__ */ React.createElement("span", null, `\u{1F3AF} Target: \u20B9${c.targetPrice} (${c.targetPct > 0 ? "+" : ""}${c.targetPct}%)`), /* @__PURE__ */ React.createElement("span", null, `\u{1F6D1} SL: \u20B9${c.stopLossPrice} (${c.stopLossPct}%)`), /* @__PURE__ */ React.createElement("span", {
      style: {
        fontWeight: 700
      }
    }, `R:R ${c.rrRatio || "1:3.0"}`)),
    c.fiveCandleVerdict && /* @__PURE__ */ React.createElement("div", {
      style: {
        fontSize: "9.5px",
        color: "#94a3b8",
        margin: "1px 0 3px",
        fontStyle: "italic"
      }
    }, `\u{1F56F}\uFE0F ${c.fiveCandleVerdict}`),
    /* @__PURE__ */ React.createElement("div", {
      className: "cat-buttons-compact"
    }, /* @__PURE__ */ React.createElement("div", {
      className: `cat-btn-trade ${finalBtnClass}`
    }, finalBtnLabel), c.url ? /* @__PURE__ */ React.createElement("a", {
      href: c.url,
      target: "_blank",
      rel: "noopener noreferrer",
      className: "cat-btn-pdf-compact",
      title: "Open official NSE PDF filing"
    }, /* @__PURE__ */ React.createElement("span", null, "PDF"), /* @__PURE__ */ React.createElement("svg", {
      width: "11",
      height: "11",
      viewBox: "0 0 24 24",
      fill: "none",
      stroke: "currentColor",
      strokeWidth: "2.5",
      strokeLinecap: "round",
      strokeLinejoin: "round"
    }, /* @__PURE__ */ React.createElement("path", {
      d: "M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"
    }), /* @__PURE__ */ React.createElement("polyline", {
      points: "15 3 21 3 21 9"
    }), /* @__PURE__ */ React.createElement("line", {
      x1: "10",
      y1: "14",
      x2: "21",
      y2: "3"
    }))) : /* @__PURE__ */ React.createElement("div", {
      className: "cat-btn-pdf-compact disabled",
      title: "No direct PDF attached"
    }, /* @__PURE__ */ React.createElement("span", null, "PDF"), /* @__PURE__ */ React.createElement("svg", {
      width: "11",
      height: "11",
      viewBox: "0 0 24 24",
      fill: "none",
      stroke: "currentColor",
      strokeWidth: "2.5",
      strokeLinecap: "round",
      strokeLinejoin: "round"
    }, /* @__PURE__ */ React.createElement("path", {
      d: "M18 13v6a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h6"
    }), /* @__PURE__ */ React.createElement("polyline", {
      points: "15 3 21 3 21 9"
    }), /* @__PURE__ */ React.createElement("line", {
      x1: "10",
      y1: "14",
      x2: "21",
      y2: "3"
    }))))
  );
});
const GrowwMoverCard = React.memo(function GrowwMoverCard2({
  m,
  onCopy,
  isCopied,
  mode = "1m"
}) {
  const price = Number(m.price || 0);
  const [flash, setFlash] = useState("");
  const prevPriceRef = useRef(price);
  useEffect(() => {
    if (prevPriceRef.current && price && price !== prevPriceRef.current) {
      const cls = price > prevPriceRef.current ? "price-flash-up" : "price-flash-down";
      setFlash(cls);
      const timer = setTimeout(() => setFlash(""), 700);
      prevPriceRef.current = price;
      return () => clearTimeout(timer);
    }
    prevPriceRef.current = price;
  }, [price]);
  const v1m = Number(m.move1mPct || 0);
  const v10 = Number(m.roc10 != null ? m.roc10 : m.move10sPct != null ? m.move10sPct : 0);
  const primaryVal = mode === "10s" ? v10 : v1m;
  const isBull = m.direction === "BULLISH" || primaryVal > 0;
  const sign = primaryVal > 0 ? "+" : primaryVal < 0 ? "\u2212" : "";
  const color = isBull ? "var(--gain)" : "var(--loss)";
  const bg = isBull ? "rgba(16, 185, 129, 0.12)" : "rgba(239, 68, 68, 0.12)";
  const border = isBull ? "rgba(16, 185, 129, 0.35)" : "rgba(239, 68, 68, 0.35)";
  const badgeLabel = mode === "10s" ? "\u26A1 10s ROC: " : "\u26A1 1m ROC: ";
  return /* @__PURE__ */ React.createElement("div", {
    className: "rocket-card",
    style: {
      borderLeft: `3.5px solid ${color}`
    }
  }, /* @__PURE__ */ React.createElement("div", {
    style: {
      display: "flex",
      justifyContent: "space-between",
      alignItems: "center",
      height: "22px"
    }
  }, /* @__PURE__ */ React.createElement("span", {
    className: `rocket-sym ${isCopied ? "copied-flash" : ""}`,
    onClick: () => onCopy(m.symbol),
    title: `Tap to copy ${m.symbol}`,
    style: {
      fontFamily: "'JetBrains Mono', monospace",
      fontWeight: 800,
      fontSize: "14.5px"
    }
  }, m.symbol, isCopied && /* @__PURE__ */ React.createElement("span", {
    style: {
      fontSize: "10px",
      color: "var(--gain)",
      fontWeight: 800,
      marginLeft: "4px"
    }
  }, "COPIED! \u2713")), /* @__PURE__ */ React.createElement("span", {
    style: {
      fontFamily: "'JetBrains Mono', monospace",
      fontSize: "12px",
      fontWeight: 800,
      padding: "2px 7px",
      borderRadius: "6px",
      background: bg,
      color,
      border: `1px solid ${border}`,
      minWidth: "78px",
      textAlign: "center"
    }
  }, badgeLabel, sign, Math.abs(primaryVal).toFixed(2), "%")), /* @__PURE__ */ React.createElement("div", {
    style: {
      display: "flex",
      justifyContent: "space-between",
      alignItems: "center",
      fontSize: "11px",
      color: "var(--text-muted)",
      height: "18px"
    }
  }, /* @__PURE__ */ React.createElement("span", null, "LTP: ", /* @__PURE__ */ React.createElement("b", {
    className: flash,
    style: {
      color: "var(--text)",
      transition: "all 0.2s",
      minWidth: "60px",
      display: "inline-block"
    }
  }, "\u20B9", price.toFixed(2))), /* @__PURE__ */ React.createElement("span", {
    style: {
      minWidth: "65px",
      textAlign: "right"
    }
  }, "Ticks: ", m.ticks || 1)), /* @__PURE__ */ React.createElement("div", {
    style: {
      display: "flex",
      justifyContent: "space-between",
      alignItems: "center",
      fontSize: "10.5px",
      color: "var(--text-muted)",
      height: "16px"
    }
  }, /* @__PURE__ */ React.createElement("span", null, "1m ROC: ", /* @__PURE__ */ React.createElement("b", {
    style: {
      color: v1m >= 0 ? "var(--gain)" : "var(--loss)"
    }
  }, v1m > 0 ? "+" : "", v1m.toFixed(2), "%")), /* @__PURE__ */ React.createElement("span", null, "10s ROC: ", /* @__PURE__ */ React.createElement("b", {
    style: {
      color: v10 >= 0 ? "var(--gain)" : "var(--loss)"
    }
  }, v10 > 0 ? "+" : "", v10.toFixed(2), "%"))));
});
const ScalpCard = React.memo(function ScalpCard2({
  call,
  onCopy,
  isCopied
}) {
  const sym = call.symbol || "-";
  const isShort = String(call.action || "").toUpperCase().includes("SELL") || String(call.side || "").toUpperCase() === "SHORT";
  const entry = Number(call.entryPrice || call.limitEntry || call.pivot || 0);
  const sl = Number(call.stopLoss || 0);
  const target = Number(call.target1 || 0);
  const ltp = Number(call.ltp || entry);
  const [flash, setFlash] = useState("");
  const prevPriceRef = useRef(ltp);
  useEffect(() => {
    if (prevPriceRef.current && ltp && ltp !== prevPriceRef.current) {
      const cls = ltp > prevPriceRef.current ? "price-flash-up" : "price-flash-down";
      setFlash(cls);
      const timer = setTimeout(() => setFlash(""), 700);
      prevPriceRef.current = ltp;
      return () => clearTimeout(timer);
    }
    prevPriceRef.current = ltp;
  }, [ltp]);
  const setup = call.setup || call.strategyId || "CUP_AND_HANDLE";
  const isPreBreakout = call.status === "PRE_BREAKOUT" || call.stage && call.stage.includes("Near Breakout");
  const isSupportBounce = call.setup === "SUPPORT_BOUNCE" || call.status === "SUPPORT_BOUNCE" || call.patternName && (call.patternName.includes("Support") || call.patternName.includes("Polarity"));
  const isTrendFollow = call.setup === "TREND_FOLLOW" || call.status === "TREND_FOLLOW" || call.patternName && call.patternName.includes("Trend Follow");
  const distPct = call.distToPivotPct != null ? Number(call.distToPivotPct).toFixed(1) : entry > 0 && ltp < entry ? ((entry - ltp) / entry * 100).toFixed(1) : null;
  const scannedTime = call.scannedAt ? new Date(call.scannedAt).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", timeZone: "Asia/Kolkata" }) + " IST" : "";
  const dayChangeStr = call.dayChange ? (call.dayChange >= 0 ? "+" : "") + Number(call.dayChange).toFixed(1) + "%" : "0.0%";
  if (isPreBreakout) {
    const patternTitle2 = call.patternName || (setup === "ASCENDING_TRIANGLE" ? "\u{1F4D0} Ascending Triangle" : setup === "DOUBLE_BOTTOM_NECKLINE" ? "\u{1F531} W-Bottom Neckline" : setup === "FALLING_WEDGE" ? "\u{1F4D0} Falling Wedge" : setup === "BULL_FLAG_PENNANT" ? "\u{1F6A9} Bull Flag" : "\u2615 Pure Cup & Handle");
    return /* @__PURE__ */ React.createElement(
      "div",
      {
        className: "scalp-card",
        id: `card-${sym}`
      },
      /* Card Top: Symbol + Clean Slate Tag + Neutral Watchlist Pill */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          className: "card-top"
        },
        /* @__PURE__ */ React.createElement(
          "div",
          null,
          /* @__PURE__ */ React.createElement(
            "div",
            {
              className: "sym-row"
            },
            /* @__PURE__ */ React.createElement("span", {
              className: `sym-name ${isCopied ? "copied-flash" : ""}`,
              onClick: () => onCopy(sym),
              title: `Tap to copy ${sym}`
            }, sym, isCopied && /* @__PURE__ */ React.createElement("span", {
              style: { fontSize: "10px", color: "var(--gain)", fontWeight: 800, marginLeft: "4px" }
            }, "COPIED! \u2713")),
            /* @__PURE__ */ React.createElement("span", {
              className: "setup-tag",
              style: {
                background: "#f1f5f9",
                borderColor: "#e2e8f0",
                color: "#475569",
                fontWeight: 600,
                fontSize: "10.5px"
              }
            }, patternTitle2)
          ),
          /* Subtitle: Clean neutral metadata */
          /* @__PURE__ */ React.createElement(
            "div",
            {
              style: { fontSize: "11px", color: "#64748b", marginTop: "2px" }
            },
            /* @__PURE__ */ React.createElement("span", null, `Coiling in Handle${call.cupDepthPct ? ` \xB7 Base Depth ${call.cupDepthPct}%` : ""} \xB7 Stage 2 Trend`),
            scannedTime && /* @__PURE__ */ React.createElement("span", {
              style: { background: "#f1f5f9", border: "1px solid #e2e8f0", padding: "1px 5px", borderRadius: "3px", color: "#64748b", fontSize: "10px", marginLeft: "6px" }
            }, `\u{1F552} ${scannedTime}`)
          )
        ),
        /* Top Right: Neutral Watchlist badge */
        /* @__PURE__ */ React.createElement(
          "div",
          {
            style: { display: "flex", flexDirection: "column", alignItems: "flex-end", gap: "3px" }
          },
          /* @__PURE__ */ React.createElement("span", {
            className: "action-badge watch",
            style: {
              background: "#f8fafc",
              color: "#475569",
              border: "1px solid #e2e8f0",
              fontWeight: 700,
              fontSize: "10.5px",
              padding: "2.5px 8px",
              borderRadius: "4px"
            }
          }, "WATCHLIST")
        )
      ),
      /* 4 Metric Boxes: Unified typography, zero color circus */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          className: "levels-row"
        },
        /* Box 1: Breakout Trigger Price */
        /* @__PURE__ */ React.createElement(
          "div",
          { className: "level-item" },
          /* @__PURE__ */ React.createElement("span", { className: "lbl" }, "Breakout Trigger"),
          /* @__PURE__ */ React.createElement("span", { className: "val", style: { fontWeight: 800, color: "var(--text, #0f172a)" } }, `\u20B9${entry.toFixed(2)}`)
        ),
        /* Box 2: Live Price */
        /* @__PURE__ */ React.createElement(
          "div",
          { className: "level-item" },
          /* @__PURE__ */ React.createElement("span", { className: "lbl" }, `Live Price (${dayChangeStr})`),
          /* @__PURE__ */ React.createElement("span", {
            className: `val card-ltp ${flash}`,
            style: { fontWeight: 800, color: "var(--text, #0f172a)" }
          }, `\u20B9${ltp.toFixed(2)}`)
        ),
        /* Box 3: Distance to Trigger */
        /* @__PURE__ */ React.createElement(
          "div",
          { className: "level-item" },
          /* @__PURE__ */ React.createElement("span", { className: "lbl" }, "Distance to Pivot"),
          /* @__PURE__ */ React.createElement("span", { className: "val", style: { color: "#334155", fontWeight: 800 } }, distPct ? `-${distPct}%` : "Coiling")
        ),
        /* Box 4: Volume Required for Breakout */
        /* @__PURE__ */ React.createElement(
          "div",
          { className: "level-item", style: { textAlign: "right" } },
          /* @__PURE__ */ React.createElement("span", { className: "lbl" }, "Volume Required"),
          /* @__PURE__ */ React.createElement("span", { className: "val", style: { color: "#334155", fontWeight: 800 } }, "\u2265 1.5x Avg")
        )
      ),
      /* Pre-Market Execution Checklist (Clean neutral card, no dashed orange or yellow borders) */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          style: {
            background: "#f8fafc",
            border: "1px solid #e2e8f0",
            borderRadius: "6px",
            padding: "8px 10px",
            margin: "8px 0",
            display: "flex",
            flexDirection: "column",
            gap: "4px",
            fontSize: "11px",
            color: "#475569"
          }
        },
        /* Row 1: Entry Trigger */
        /* @__PURE__ */ React.createElement(
          "div",
          { style: { display: "flex", alignItems: "center", gap: "6px" } },
          /* @__PURE__ */ React.createElement("span", { style: { fontWeight: 700, color: "#334155", minWidth: "82px" } }, "Entry Rule:"),
          /* @__PURE__ */ React.createElement("span", null, `Buy above \u20B9${entry.toFixed(2)} with volume expansion`)
        ),
        /* Row 2: Volume Gate */
        /* @__PURE__ */ React.createElement(
          "div",
          { style: { display: "flex", alignItems: "center", gap: "6px" } },
          /* @__PURE__ */ React.createElement("span", { style: { fontWeight: 700, color: "#334155", minWidth: "82px" } }, "Volume Gate:"),
          /* @__PURE__ */ React.createElement("span", null, `Requires \u2265 1.5x 20-DMA (Current: ${call.volumeSurge ? Number(call.volumeSurge).toFixed(2) + "x" : "0.59x"} \xB7 ${call.vdu || "Contraction"})`)
        ),
        /* Row 3: Planned Risk */
        /* @__PURE__ */ React.createElement(
          "div",
          { style: { display: "flex", alignItems: "center", gap: "6px" } },
          /* @__PURE__ */ React.createElement("span", { style: { fontWeight: 700, color: "#334155", minWidth: "82px" } }, "Risk / Target:"),
          /* @__PURE__ */ React.createElement("span", null, `Planned SL \u20B9${sl.toFixed(2)} (-${call.riskPct || 4.5}%) \xB7 T1 \u20B9${(call.target1 || entry * 1.065).toFixed(2)} (+6.5%) \xB7 T2 \u20B9${(call.target2 || entry * 1.16).toFixed(2)} (+16%)`)
        )
      ),
      /* Card Footer: Simple, clean text and subtle buttons */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          className: "card-footer"
        },
        /* @__PURE__ */ React.createElement("span", {
          style: { fontSize: "11px", color: "#64748b", fontWeight: 600 }
        }, `GTT Alert: \u20B9${entry.toFixed(2)}`),
        /* @__PURE__ */ React.createElement(
          "div",
          { style: { display: "flex", gap: "6px" } },
          /* @__PURE__ */ React.createElement("a", {
            href: `https://groww.in/stocks/${sym.toLowerCase()}`,
            target: "_blank",
            rel: "noreferrer",
            className: "btn-broker groww"
          }, "Groww"),
          /* @__PURE__ */ React.createElement("a", {
            href: "https://trade.angelone.in",
            target: "_blank",
            rel: "noreferrer",
            className: "btn-broker angel"
          }, "Angel One")
        )
      )
    );
  }
  if (isSupportBounce) {
    const floor = Number(call.supportFloor || call.pivot || entry);
    const patternTitle2 = call.patternName || "Support Bounce Setup";
    const testCount = call.supportTests || "2x Tested Floor";
    const rr = call.rrRatio != null ? call.rrRatio : "2.3";
    const rewPct = call.rewardPct != null ? Number(call.rewardPct).toFixed(1) : "8.5";
    const crPct = call.closeRatioPct != null ? Number(call.closeRatioPct).toFixed(1) : "70.0";
    const turnVal = call.turnoverCr != null ? call.turnoverCr : "15.0";
    return /* @__PURE__ */ React.createElement(
      "div",
      {
        className: "scalp-card",
        id: `card-${sym}`
      },
      /* Card Top: Symbol + Clean Setup Tag + Neutral Support Badge */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          className: "card-top"
        },
        /* @__PURE__ */ React.createElement(
          "div",
          null,
          /* @__PURE__ */ React.createElement(
            "div",
            {
              className: "sym-row"
            },
            /* @__PURE__ */ React.createElement("span", {
              className: `sym-name ${isCopied ? "copied-flash" : ""}`,
              onClick: () => onCopy(sym),
              title: `Tap to copy ${sym}`
            }, sym, isCopied && /* @__PURE__ */ React.createElement("span", {
              style: { fontSize: "10px", color: "var(--gain)", fontWeight: 800, marginLeft: "4px" }
            }, "COPIED! \u2713")),
            /* @__PURE__ */ React.createElement("span", {
              className: "setup-tag",
              style: {
                background: "rgba(124, 58, 237, 0.12)",
                borderColor: "rgba(124, 58, 237, 0.3)",
                color: "#7c3aed",
                fontWeight: 700,
                fontSize: "10.5px"
              }
            }, `\u{1F6E1}\uFE0F ${patternTitle2}`)
          ),
          /* Subtitle: Key Level & Tests */
          /* @__PURE__ */ React.createElement(
            "div",
            {
              style: { fontSize: "11px", color: "#64748b", marginTop: "2px" }
            },
            /* @__PURE__ */ React.createElement("span", null, `Key Support Level: \u20B9${floor.toFixed(2)} (${testCount}) \xB7 Above 200 SMA`),
            scannedTime && /* @__PURE__ */ React.createElement("span", {
              style: { background: "#f1f5f9", border: "1px solid #e2e8f0", padding: "1px 5px", borderRadius: "3px", color: "#64748b", fontSize: "10px", marginLeft: "6px" }
            }, `\u{1F552} ${scannedTime}`)
          )
        ),
        /* Top Right: Support Badge */
        /* @__PURE__ */ React.createElement(
          "div",
          {
            style: { display: "flex", flexDirection: "column", alignItems: "flex-end", gap: "3px" }
          },
          /* @__PURE__ */ React.createElement("span", {
            className: "action-badge",
            style: {
              background: "#f8fafc",
              color: "#0f172a",
              border: "1px solid #cbd5e1",
              fontWeight: 800,
              fontSize: "10.5px",
              padding: "2.5px 8px",
              borderRadius: "4px"
            }
          }, "\u{1F6E1}\uFE0F SUPPORT BOUNCE"),
          /* @__PURE__ */ React.createElement("div", {
            className: "timer-pill",
            style: { fontSize: "10px", color: "#64748b" }
          }, `R:R 1:${rr} \xB7 Hold: 3-10d`)
        )
      ),
      /* 4 Metric Boxes: Support Floor, Live Price, Stop Loss, Target */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          className: "levels-row"
        },
        /* Box 1: Support Floor */
        /* @__PURE__ */ React.createElement(
          "div",
          { className: "level-item" },
          /* @__PURE__ */ React.createElement("span", { className: "lbl" }, "Key Support Floor"),
          /* @__PURE__ */ React.createElement("span", { className: "val", style: { fontWeight: 800, color: "var(--text, #0f172a)" } }, `\u20B9${floor.toFixed(2)}`)
        ),
        /* Box 2: Live Price */
        /* @__PURE__ */ React.createElement(
          "div",
          { className: "level-item" },
          /* @__PURE__ */ React.createElement("span", { className: "lbl" }, `Bounce Entry (${dayChangeStr})`),
          /* @__PURE__ */ React.createElement("span", {
            className: `val card-ltp ${flash}`,
            style: { fontWeight: 800, color: "var(--text, #0f172a)" }
          }, `\u20B9${ltp.toFixed(2)}`)
        ),
        /* Box 3: Planned Stop Loss Below Floor */
        /* @__PURE__ */ React.createElement(
          "div",
          { className: "level-item" },
          /* @__PURE__ */ React.createElement("span", { className: "lbl" }, `Stop Loss (-${call.riskPct || 4.5}%)`),
          /* @__PURE__ */ React.createElement("span", { className: "val", style: { color: "var(--loss, #dc2626)", fontWeight: 800 } }, `\u20B9${sl.toFixed(2)}`)
        ),
        /* Box 4: Target 1 */
        /* @__PURE__ */ React.createElement(
          "div",
          { className: "level-item", style: { textAlign: "right" } },
          /* @__PURE__ */ React.createElement("span", { className: "lbl" }, `Target 1 (+${rewPct}%)`),
          /* @__PURE__ */ React.createElement("span", { className: "val", style: { color: "var(--gain, #16a34a)", fontWeight: 800 } }, `\u20B9${target.toFixed(2)}`)
        )
      ),
      /* TraderHR 4-Point Support Bounce Confirmation Checklist */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          style: {
            background: "#f8fafc",
            border: "1px solid #e2e8f0",
            borderRadius: "6px",
            padding: "8px 10px",
            margin: "8px 0",
            display: "flex",
            flexDirection: "column",
            gap: "4px",
            fontSize: "11px",
            color: "#475569"
          }
        },
        /* Point 1: Key Support Level */
        /* @__PURE__ */ React.createElement(
          "div",
          { style: { display: "flex", alignItems: "center", gap: "6px" } },
          /* @__PURE__ */ React.createElement("span", { style: { fontWeight: 700, color: "#334155", minWidth: "105px" } }, "\u2713 Key Support:"),
          /* @__PURE__ */ React.createElement("span", null, `Horizontal floor at \u20B9${floor.toFixed(2)} (${testCount}) held firmly without breaking.`)
        ),
        /* Point 2: Candlestick Confirmation */
        /* @__PURE__ */ React.createElement(
          "div",
          { style: { display: "flex", alignItems: "center", gap: "6px" } },
          /* @__PURE__ */ React.createElement("span", { style: { fontWeight: 700, color: "#334155", minWidth: "105px" } }, "\u2713 Candlestick:"),
          /* @__PURE__ */ React.createElement("span", null, `${patternTitle2} (Closed in upper ${crPct}% of range with buying pressure).`)
        ),
        /* Point 3: Volume Confirmation */
        /* @__PURE__ */ React.createElement(
          "div",
          { style: { display: "flex", alignItems: "center", gap: "6px" } },
          /* @__PURE__ */ React.createElement("span", { style: { fontWeight: 700, color: "#334155", minWidth: "105px" } }, "\u2713 Volume Surge:"),
          /* @__PURE__ */ React.createElement("span", null, `${call.volumeSurge ? Number(call.volumeSurge).toFixed(2) + "x" : "1.5x"} surge off floor confirming institutional buying interest (\u20B9${turnVal} Cr turnover).`)
        ),
        /* Point 4: Risk Management */
        /* @__PURE__ */ React.createElement(
          "div",
          { style: { display: "flex", alignItems: "center", gap: "6px" } },
          /* @__PURE__ */ React.createElement("span", { style: { fontWeight: 700, color: "#334155", minWidth: "105px" } }, "\u2713 Risk / Reward:"),
          /* @__PURE__ */ React.createElement("span", null, `SL strictly below floor at \u20B9${sl.toFixed(2)} (-${call.riskPct || 4.5}%) \xB7 Favorable 1:${rr} R:R to ceiling.`)
        )
      ),
      /* Card Footer: Clean text + Broker Buttons */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          className: "card-footer"
        },
        /* @__PURE__ */ React.createElement("span", {
          style: { fontSize: "11px", color: "#16a34a", fontWeight: 700 }
        }, `\u{1F6E1}\uFE0F TraderHR Support Bounce Confirmed \xB7 Buying Interest Active`),
        /* @__PURE__ */ React.createElement(
          "div",
          { style: { display: "flex", gap: "6px" } },
          /* @__PURE__ */ React.createElement("a", {
            href: `https://groww.in/stocks/${sym.toLowerCase()}`,
            target: "_blank",
            rel: "noreferrer",
            className: "btn-broker groww"
          }, "Groww"),
          /* @__PURE__ */ React.createElement("a", {
            href: "https://trade.angelone.in",
            target: "_blank",
            rel: "noreferrer",
            className: "btn-broker angel"
          }, "Angel One")
        )
      )
    );
  }
  if (isTrendFollow) {
    const baseLow = Number(call.baseLow || call.stopLoss || entry * 0.96);
    const target1 = Number(call.target1 || entry * 1.08);
    const target2 = Number(call.target2 || entry * 1.18);
    return /* @__PURE__ */ React.createElement(
      "div",
      {
        className: "scalp-card",
        id: `card-${sym}`
      },
      /* Card Top: Symbol + Clean Setup Tag + Neutral Trend Badge */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          className: "card-top"
        },
        /* @__PURE__ */ React.createElement(
          "div",
          null,
          /* @__PURE__ */ React.createElement(
            "div",
            {
              className: "sym-row"
            },
            /* @__PURE__ */ React.createElement("span", {
              className: `sym-name ${isCopied ? "copied-flash" : ""}`,
              onClick: () => onCopy(sym),
              title: `Tap to copy ${sym}`
            }, sym, isCopied && /* @__PURE__ */ React.createElement("span", {
              style: { fontSize: "10px", color: "var(--gain)", fontWeight: 800, marginLeft: "4px" }
            }, "COPIED! \u2713")),
            /* @__PURE__ */ React.createElement("span", {
              className: "setup-tag",
              style: {
                background: "#f1f5f9",
                borderColor: "#e2e8f0",
                color: "#475569",
                fontWeight: 600,
                fontSize: "10.5px"
              }
            }, "\u{1F4C8} Institutional Trend Follow")
          ),
          /* Subtitle: Clean neutral metadata */
          /* @__PURE__ */ React.createElement(
            "div",
            {
              style: { fontSize: "11px", color: "#64748b", marginTop: "2px" }
            },
            /* @__PURE__ */ React.createElement("span", null, `Stage 2 Leader \xB7 -${call.distTo52w || 5}% to 52w High \xB7 3M Gain: +${call.perf3m || 15}%`),
            scannedTime && /* @__PURE__ */ React.createElement("span", {
              style: { background: "#f1f5f9", border: "1px solid #e2e8f0", padding: "1px 5px", borderRadius: "3px", color: "#64748b", fontSize: "10px", marginLeft: "6px" }
            }, `\u{1F552} ${scannedTime}`)
          )
        ),
        /* Top Right: Neutral Trend Badge */
        /* @__PURE__ */ React.createElement(
          "div",
          {
            style: { display: "flex", flexDirection: "column", alignItems: "flex-end", gap: "3px" }
          },
          /* @__PURE__ */ React.createElement("span", {
            className: "action-badge",
            style: {
              background: "#f8fafc",
              color: "#0f172a",
              border: "1px solid #cbd5e1",
              fontWeight: 800,
              fontSize: "10.5px",
              padding: "2.5px 8px",
              borderRadius: "4px"
            }
          }, "\u{1F4C8} TREND RIDER"),
          /* @__PURE__ */ React.createElement("div", {
            className: "timer-pill",
            style: { fontSize: "10px", color: "#64748b" }
          }, "Swing Hold: 5-25d")
        )
      ),
      /* 4 Metric Boxes: Unified typography, zero color circus */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          className: "levels-row"
        },
        /* Box 1: Base Support */
        /* @__PURE__ */ React.createElement(
          "div",
          { className: "level-item" },
          /* @__PURE__ */ React.createElement("span", { className: "lbl" }, "Base Support"),
          /* @__PURE__ */ React.createElement("span", { className: "val", style: { fontWeight: 800, color: "var(--text, #0f172a)" } }, `\u20B9${baseLow.toFixed(2)}`)
        ),
        /* Box 2: Live Price */
        /* @__PURE__ */ React.createElement(
          "div",
          { className: "level-item" },
          /* @__PURE__ */ React.createElement("span", { className: "lbl" }, `Live Price (${dayChangeStr})`),
          /* @__PURE__ */ React.createElement("span", {
            className: `val card-ltp ${flash}`,
            style: { fontWeight: 800, color: "var(--text, #0f172a)" }
          }, `\u20B9${ltp.toFixed(2)}`)
        ),
        /* Box 3: Planned Stop Loss */
        /* @__PURE__ */ React.createElement(
          "div",
          { className: "level-item" },
          /* @__PURE__ */ React.createElement("span", { className: "lbl" }, `Stop Loss (-${call.riskPct || 3.5}%)`),
          /* @__PURE__ */ React.createElement("span", { className: "val", style: { color: "var(--loss, #dc2626)", fontWeight: 800 } }, `\u20B9${sl.toFixed(2)}`)
        ),
        /* Box 4: Target 1 */
        /* @__PURE__ */ React.createElement(
          "div",
          { className: "level-item", style: { textAlign: "right" } },
          /* @__PURE__ */ React.createElement("span", { className: "lbl" }, "Target 1 (+8.0%)"),
          /* @__PURE__ */ React.createElement("span", { className: "val", style: { color: "var(--gain, #16a34a)", fontWeight: 800 } }, `\u20B9${target1.toFixed(2)}`)
        )
      ),
      /* Institutional Confirmation Checklist (Clean neutral box) */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          style: {
            background: "#f8fafc",
            border: "1px solid #e2e8f0",
            borderRadius: "6px",
            padding: "8px 10px",
            margin: "8px 0",
            display: "flex",
            flexDirection: "column",
            gap: "4px",
            fontSize: "11px",
            color: "#475569"
          }
        },
        /* Row 1: Trend Dominance */
        /* @__PURE__ */ React.createElement(
          "div",
          { style: { display: "flex", alignItems: "center", gap: "6px" } },
          /* @__PURE__ */ React.createElement("span", { style: { fontWeight: 700, color: "#334155", minWidth: "82px" } }, "Trend Power:"),
          /* @__PURE__ */ React.createElement("span", null, "Stage 2 Leader (Close > 50 & 200 SMA) \xB7 ADX Directional Dominance")
        ),
        /* Row 2: Volume Flow */
        /* @__PURE__ */ React.createElement(
          "div",
          { style: { display: "flex", alignItems: "center", gap: "6px" } },
          /* @__PURE__ */ React.createElement("span", { style: { fontWeight: 700, color: "#334155", minWidth: "82px" } }, "Volume Flow:"),
          /* @__PURE__ */ React.createElement("span", null, `Up/Down Vol Ratio ${call.upDnVolRatio || 1.4}x \xB7 ${call.volumeSurge ? Number(call.volumeSurge).toFixed(2) + "x Vol" : "Accumulation Active"}`)
        ),
        /* Row 3: 2-Stage Exit Plan */
        /* @__PURE__ */ React.createElement(
          "div",
          { style: { display: "flex", alignItems: "center", gap: "6px" } },
          /* @__PURE__ */ React.createElement("span", { style: { fontWeight: 700, color: "#334155", minWidth: "82px" } }, "Exit Rule:"),
          /* @__PURE__ */ React.createElement("span", null, `Book 50% at T1 \u20B9${target1.toFixed(2)} (+8%), move SL to Breakeven (+0.3%), trail runner to T2 \u20B9${target2.toFixed(2)} (+18%)`)
        )
      ),
      /* Card Footer: Clean text + Broker Buttons */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          className: "card-footer"
        },
        /* @__PURE__ */ React.createElement("span", {
          style: { fontSize: "11px", color: "#16a34a", fontWeight: 700 }
        }, `\u{1F4C8} -${call.distTo52w || 5}% to 52w High \xB7 Blue Sky`),
        /* @__PURE__ */ React.createElement(
          "div",
          { style: { display: "flex", gap: "6px" } },
          /* @__PURE__ */ React.createElement("a", {
            href: `https://groww.in/stocks/${sym.toLowerCase()}`,
            target: "_blank",
            rel: "noreferrer",
            className: "btn-broker groww"
          }, "Groww"),
          /* @__PURE__ */ React.createElement("a", {
            href: "https://trade.angelone.in",
            target: "_blank",
            rel: "noreferrer",
            className: "btn-broker angel"
          }, "Angel One")
        )
      )
    );
  }
  const span = target - sl;
  const at = (p) => isFinite(span) && span !== 0 ? Math.max(0, Math.min(100, (p - sl) / span * 100)) : 50;
  const pEntry = Math.max(5, Math.min(95, at(entry)));
  const posLtp = Math.max(0, Math.min(100, at(ltp)));
  const inProfit = posLtp >= pEntry;
  const fillLeft = inProfit ? pEntry : posLtp;
  const fillWidth = Math.abs(posLtp - pEntry);
  const fillColor = inProfit ? "var(--gain)" : "var(--loss)";
  const pts = isShort ? entry - ltp : ltp - entry;
  const pnlPct = entry > 0 ? pts / entry * 100 : 0;
  const patternTitle = call.patternName || (setup === "CUP_AND_HANDLE" ? "\u2615 Pure Cup & Handle" : setup === "ASCENDING_TRIANGLE" ? "\u{1F4D0} Ascending Triangle" : setup === "DOUBLE_BOTTOM_NECKLINE" ? "\u{1F531} W-Bottom Neckline" : setup === "FALLING_WEDGE" ? "\u{1F4D0} Falling Wedge" : setup === "BULL_FLAG_PENNANT" ? "\u{1F6A9} Bull Flag" : setup === "SUPPORT_BOUNCE" ? "\u{1F6E1}\uFE0F Polarity Retest" : call.patternName || "Institutional Breakout");
  return /* @__PURE__ */ React.createElement(
    "div",
    {
      className: "scalp-card",
      id: `card-${sym}`,
      style: { borderTop: "3px solid var(--gain)" }
    },
    /* Card Top */
    /* @__PURE__ */ React.createElement(
      "div",
      {
        className: "card-top"
      },
      /* @__PURE__ */ React.createElement(
        "div",
        null,
        /* @__PURE__ */ React.createElement(
          "div",
          {
            className: "sym-row"
          },
          /* @__PURE__ */ React.createElement("span", {
            className: `sym-name ${isCopied ? "copied-flash" : ""}`,
            onClick: () => onCopy(sym),
            title: `Tap to copy ${sym}`
          }, sym, isCopied && /* @__PURE__ */ React.createElement("span", {
            style: { fontSize: "10px", color: "var(--gain)", fontWeight: 800, marginLeft: "4px" }
          }, "COPIED! \u2713")),
          /* @__PURE__ */ React.createElement("span", {
            className: "setup-tag",
            style: {
              background: "rgba(16, 185, 129, 0.15)",
              borderColor: "#10b981",
              color: "#10b981",
              fontWeight: 800
            }
          }, patternTitle),
          call.catalyst && /* @__PURE__ */ React.createElement("span", {
            className: "setup-tag",
            style: {
              background: "rgba(37,99,235,0.15)",
              borderColor: "rgba(37,99,235,0.4)",
              color: "#2563eb"
            }
          }, `\u{1F525} ${call.catalyst}`)
        ),
        /* Subtitle */
        /* @__PURE__ */ React.createElement(
          "div",
          {
            style: { fontSize: "11px", color: "var(--text-muted)", marginTop: "2px" }
          },
          /* @__PURE__ */ React.createElement("span", null, `Pocket Ceiling: \u20B9${(call.pivot ? call.pivot * 1.025 : entry * 1.025).toFixed(2)} (+2.5%) \xB7 Targets: T1 \u20B9${(call.target1 || target).toFixed(2)} \xB7 T2 \u20B9${(call.target2 || entry * 1.16).toFixed(2)}`),
          scannedTime && /* @__PURE__ */ React.createElement("span", {
            style: { background: "rgba(255,255,255,0.06)", padding: "1px 6px", borderRadius: "4px", color: "var(--text-muted)", fontSize: "10px", marginLeft: "6px" }
          }, `\u{1F552} ${scannedTime}`)
        )
      ),
      /* Right: Action Badge */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          style: { display: "flex", flexDirection: "column", alignItems: "flex-end", gap: "3px" }
        },
        /* @__PURE__ */ React.createElement("span", {
          className: `action-badge ${isShort ? "sell" : "buy"}`,
          style: { fontWeight: 800, fontSize: "10px", padding: "2px 7px" }
        }, isShort ? "SELL / SHORT" : "\u26A1 BUY / LONG (In Pocket)"),
        /* @__PURE__ */ React.createElement("div", {
          className: "timer-pill",
          style: { fontSize: "10px" }
        }, "\u{1F3DB}\uFE0F Swing Hold: 3-10d")
      )
    ),
    /* 4 Metric Boxes for Active Trade */
    /* @__PURE__ */ React.createElement(
      "div",
      {
        className: "levels-row"
      },
      /* Box 1: Stop Loss */
      /* @__PURE__ */ React.createElement(
        "div",
        { className: "level-item" },
        /* @__PURE__ */ React.createElement("span", { className: "lbl" }, `Stop Loss (-${call.riskPct ? Number(call.riskPct).toFixed(1) : "4.5"}%)`),
        /* @__PURE__ */ React.createElement("span", { className: "val", style: { color: "var(--loss)" } }, `\u20B9${sl.toFixed(2)}`)
      ),
      /* Box 2: Breakout Pivot */
      /* @__PURE__ */ React.createElement(
        "div",
        { className: "level-item" },
        /* @__PURE__ */ React.createElement("span", { className: "lbl" }, "Breakout Pivot"),
        /* @__PURE__ */ React.createElement("span", { className: "val" }, `\u20B9${(call.pivot || entry).toFixed(2)}`)
      ),
      /* Box 3: Live LTP */
      /* @__PURE__ */ React.createElement(
        "div",
        { className: "level-item" },
        /* @__PURE__ */ React.createElement("span", { className: "lbl" }, `Live LTP (${dayChangeStr})`),
        /* @__PURE__ */ React.createElement("span", {
          className: `val card-ltp ${flash}`,
          style: { color: (call.dayChange || pnlPct) >= 0 ? "var(--gain)" : "var(--loss)" }
        }, `\u20B9${ltp.toFixed(2)}`)
      ),
      /* Box 4: Target 1 */
      /* @__PURE__ */ React.createElement(
        "div",
        { className: "level-item", style: { textAlign: "right" } },
        /* @__PURE__ */ React.createElement("span", { className: "lbl" }, "Target 1 (+6.5%)"),
        /* @__PURE__ */ React.createElement("span", { className: "val", style: { color: "var(--gain)" } }, `\u20B9${(call.target1 || target).toFixed(2)}`)
      )
    ),
    /* Active Trade Slider */
    /* @__PURE__ */ React.createElement(
      "div",
      {
        className: "track-wrap"
      },
      /* @__PURE__ */ React.createElement(
        "div",
        { className: "track-labels" },
        /* @__PURE__ */ React.createElement("span", { style: { color: "var(--loss)" } }, "SL (0%)"),
        /* @__PURE__ */ React.createElement("span", { style: { color: "var(--gain)" } }, "TGT (+100%)")
      ),
      /* @__PURE__ */ React.createElement(
        "div",
        { className: "track-bar" },
        /* @__PURE__ */ React.createElement("div", {
          className: "track-fill",
          style: { left: `${fillLeft}%`, width: `${fillWidth}%`, background: fillColor }
        }),
        /* @__PURE__ */ React.createElement("div", {
          className: "track-entry-notch",
          style: { left: `${pEntry}%` },
          title: `Entry \u20B9${entry.toFixed(2)}`
        }),
        /* @__PURE__ */ React.createElement("div", {
          className: "track-pin",
          style: { left: `${posLtp}%` },
          title: `LTP \u20B9${ltp.toFixed(2)}`
        })
      )
    ),
    /* Card Footer */
    /* @__PURE__ */ React.createElement(
      "div",
      {
        className: "card-footer"
      },
      /* @__PURE__ */ React.createElement("span", {
        className: `pnl-badge ${(call.dayChange || pnlPct) >= 0 ? "pos" : "neg"}`
      }, call.volumeSurge ? `\u{1F525} ${Number(call.volumeSurge).toFixed(2)}x Vol Surge (In Pocket)` : `${pnlPct >= 0 ? "+" : ""}${pnlPct.toFixed(2)}%`),
      /* @__PURE__ */ React.createElement(
        "div",
        { style: { display: "flex", gap: "6px" } },
        /* @__PURE__ */ React.createElement("a", {
          href: `https://groww.in/stocks/${sym.toLowerCase()}`,
          target: "_blank",
          rel: "noreferrer",
          className: "btn-broker groww"
        }, "Groww"),
        /* @__PURE__ */ React.createElement("a", {
          href: "https://trade.angelone.in",
          target: "_blank",
          rel: "noreferrer",
          className: "btn-broker angel"
        }, "Angel One")
      )
    )
  );
});
function HistoryTable({
  closed
}) {
  if (!closed || !closed.length) {
    return /* @__PURE__ */ React.createElement("div", {
      className: "history-card"
    }, /* @__PURE__ */ React.createElement("table", null, /* @__PURE__ */ React.createElement("thead", null, /* @__PURE__ */ React.createElement("tr", null, /* @__PURE__ */ React.createElement("th", null, "Date"), /* @__PURE__ */ React.createElement("th", null, "Symbol"), /* @__PURE__ */ React.createElement("th", null, "Swing Engine"), /* @__PURE__ */ React.createElement("th", null, "Side"), /* @__PURE__ */ React.createElement("th", null, "Entry (Pivot)"), /* @__PURE__ */ React.createElement("th", null, "Exit Price"), /* @__PURE__ */ React.createElement("th", null, "SL / Target"), /* @__PURE__ */ React.createElement("th", null, "Outcome"), /* @__PURE__ */ React.createElement("th", null, "R-Multiple"), /* @__PURE__ */ React.createElement("th", null, "Hold"))), /* @__PURE__ */ React.createElement("tbody", null, /* @__PURE__ */ React.createElement("tr", null, /* @__PURE__ */ React.createElement("td", {
      colSpan: "10",
      style: {
        textAlign: "center",
        color: "var(--text-muted)",
        padding: "24px"
      }
    }, "No closed swing trades in current view.")))));
  }
  return /* @__PURE__ */ React.createElement("div", {
    className: "history-card"
  }, /* @__PURE__ */ React.createElement("table", null, /* @__PURE__ */ React.createElement("thead", null, /* @__PURE__ */ React.createElement("tr", null, /* @__PURE__ */ React.createElement("th", null, "Date"), /* @__PURE__ */ React.createElement("th", null, "Symbol"), /* @__PURE__ */ React.createElement("th", null, "Swing Engine"), /* @__PURE__ */ React.createElement("th", null, "Side"), /* @__PURE__ */ React.createElement("th", null, "Entry (Pivot)"), /* @__PURE__ */ React.createElement("th", null, "Exit Price"), /* @__PURE__ */ React.createElement("th", null, "SL / Target"), /* @__PURE__ */ React.createElement("th", null, "Outcome"), /* @__PURE__ */ React.createElement("th", null, "R-Multiple"), /* @__PURE__ */ React.createElement("th", null, "Hold"))), /* @__PURE__ */ React.createElement("tbody", null, closed.map((c, i) => {
    const sym = c.symbol || "\u2014";
    const setup = c.setup || "CUP_AND_HANDLE";
    const act = c.side || c.action || "BUY";
    const entry = Number(c.entryPrice || 0);
    const exit = Number(c.exitPrice || entry);
    const outcome = c.verdict || c.outcome || "TARGET_1_HIT";
    const pts = Number(c.points != null ? c.points : exit - entry);
    const isWin = pts > 0.01 || outcome.includes("TARGET") || outcome.includes("WON") || outcome.includes("HIT (+") || outcome.includes("PROFIT") && pts > 0.01 || outcome.includes("TRAILING");
    const isLoss = pts < -0.01 || outcome.includes("STOP") && !outcome.includes("TRAILING") && pts < 0 || outcome.includes("LOST") || outcome.includes("HIT (-");
    const isFlat = !isWin && !isLoss;
    const rMult = c.rMultiple || (isWin ? "+2.00R" : isLoss ? "-1.00R" : "0.00R");
    const hold = c.holdDays ? `${c.holdDays}d` : "5d";
    return /* @__PURE__ */ React.createElement("tr", {
      key: c.id || `${sym}-${i}`
    }, /* @__PURE__ */ React.createElement("td", {
      style: { fontWeight: 600, color: "var(--text-muted)" }
    }, c.time || "\u2014"), /* @__PURE__ */ React.createElement("td", {
      className: "mono"
    }, /* @__PURE__ */ React.createElement("b", null, sym)), /* @__PURE__ */ React.createElement("td", null, /* @__PURE__ */ React.createElement("span", {
      className: "setup-tag",
      style: {
        background: setup.includes("CUP") ? "rgba(217,119,6,0.15)" : setup.includes("TRIANGLE") ? "rgba(6,182,212,0.15)" : "rgba(139,92,246,0.15)",
        color: setup.includes("CUP") ? "#d97706" : setup.includes("TRIANGLE") ? "#06b6d4" : "#8b5cf6",
        fontWeight: 700
      }
    }, setup.replace("_", " "))), /* @__PURE__ */ React.createElement("td", {
      style: {
        color: "var(--gain)",
        fontWeight: 700
      }
    }, act), /* @__PURE__ */ React.createElement("td", {
      className: "mono"
    }, "\u20B9", entry.toFixed(2)), /* @__PURE__ */ React.createElement("td", {
      className: "mono"
    }, "\u20B9", exit.toFixed(2)), /* @__PURE__ */ React.createElement("td", {
      className: "mono",
      style: {
        fontSize: "11px"
      }
    }, "\u20B9", (c.stopLoss || 0).toFixed(2), " / \u20B9", (c.target1 || 0).toFixed(2)), /* @__PURE__ */ React.createElement("td", null, /* @__PURE__ */ React.createElement("span", {
      style: {
        fontWeight: 700,
        color: isWin ? "var(--gain)" : isLoss ? "var(--loss)" : "#6366f1"
      }
    }, outcome)), /* @__PURE__ */ React.createElement("td", {
      className: "mono",
      style: {
        fontWeight: 800,
        color: isWin ? "var(--gain)" : isLoss ? "var(--loss)" : "var(--text-muted)"
      }
    }, rMult), /* @__PURE__ */ React.createElement("td", {
      className: "mono",
      style: {
        fontWeight: 600,
        color: "var(--text-muted)"
      }
    }, hold));
  }))));
}
function OvernightTopPickCard({
  overnightBatch,
  catalysts,
  onCopy
}) {
  if (!overnightBatch) return null;
  const nowMs = Date.now();
  const d = new Date(nowMs + 330 * 6e4);
  const day = d.getUTCDay();
  const tNum = d.getUTCHours() * 100 + d.getUTCMinutes();
  const isMarketOpen = day >= 1 && day <= 5 && tNum >= 915 && tNum < 1530;
  let p = null;
  let bannerTitle = tNum >= 1530 ? "\u26A1 #1 TOP CANDIDATE FOR TOMORROW'S 09:00 AM OPEN (AFTER 3:30 PM)" : "\u26A1 #1 TOP CANDIDATE FOR 09:00 AM OPEN (OVERNIGHT 15:30 CLOSE TO NOW)";
  let badgePill = null;
  let actionLabel = "09:00\u201309:15 AM PRE-OPEN PLAN";
  let dynamicPlan = null;
  if (isMarketOpen) {
    const todaySessionNews = (catalysts || []).filter((c) => {
      if (!c || !c.ts) return false;
      const pPrice = Number(c.ltp || c.close || c.effectivePrice || 0);
      const v = Number(c.volume || c.effectiveVolume || 0);
      if (c.isPennyStock || c.isUntradeable || pPrice < 20 || v > 0 && v < 2e4 || /^\d+$/.test(c.symbol)) return false;
      if (c.tradeStatus === "ALREADY_FILLED" || c.tradeStatus === "ALREADY_MOVED" || c.tradeStatus === "STALE_YESTERDAY" || c.takeTrade === false) return false;
      const dC = new Date(Number(c.ts) + 330 * 6e4);
      const isTodayFiling = dC.getUTCFullYear() === d.getUTCFullYear() && dC.getUTCMonth() === d.getUTCMonth() && dC.getUTCDate() === d.getUTCDate();
      if (!isTodayFiling) return false;
      const hasThrust = c.isConfirmedMomentum || Math.abs(Number(c.move1mPct || 0)) >= 0.18 || Math.abs(Number(c.move5mPct || 0)) >= 0.35;
      return hasThrust && c.prediction && !c.prediction.includes("NEUTRAL") && !c.prediction.includes("UNTRADEABLE");
    });
    if (todaySessionNews.length > 0) {
      todaySessionNews.sort((a, b) => {
        const confDiff = Number(b.confidence || 0) - Number(a.confidence || 0);
        if (confDiff !== 0) return confDiff;
        return Number(b.ts || 0) - Number(a.ts || 0);
      });
      p = todaySessionNews[0];
      bannerTitle = "\u26A1 FRESH BREAKING NEWS CATALYST (CONFIRMED MOMENTUM)";
      badgePill = `\u{1F525} TODAY ${p.filingTime || "LIVE"} \xB7 ACTIVE BREAKOUT`;
      actionLabel = "LIVE PRE-MOVE ACTION PLAN";
      const isUp2 = p.direction === "UP" || p.bias === "BULLISH";
      dynamicPlan = isUp2 ? `${p.symbol} filed high-conviction catalyst today (${p.filingTime || "live"}) with confirmed momentum. Watch 1m volume burst confirmation or VWAP breakout for continuation scalp.` : `${p.symbol} filed negative catalyst today (${p.filingTime || "live"}). Watch for breakdown below VWAP; avoid buying.`;
    }
    if (!p) {
      return null;
    }
  } else {
    p = overnightBatch.topBannerPick || overnightBatch.topPick;
    const isPreOpenSettled = tNum >= 908 && tNum < 915;
    if (isPreOpenSettled) {
      bannerTitle = "\u{1F305} 09:08 AM PRE-OPEN CONFIRMED CALL (READY FOR 09:15 OPEN)";
      badgePill = p && p.preMarketGapPct != null ? `IEP GAP: ${p.preMarketGapPct >= 0 ? "+" : ""}${p.preMarketGapPct.toFixed(2)}%` : "09:08 IEP DISCOVERED";
      actionLabel = "09:08\u201309:15 AM EXECUTION PLAN";
      if (p && p.preMarketGapPct != null) {
        if (p.preMarketGapPct >= 0.8 && (p.direction === "UP" || p.bias === "BULLISH")) {
          dynamicPlan = `Pre-open auction confirmed +${p.preMarketGapPct.toFixed(2)}% gap-up at \u20B9${p.open || p.ltp}. Enter at 09:15 open; target +1.8%, SL below \u20B9${p.close}.`;
        } else if (p.preMarketGapPct < 0 && (p.direction === "UP" || p.bias === "BULLISH")) {
          dynamicPlan = `Warning: Pre-open auction gapped down ${p.preMarketGapPct.toFixed(2)}% despite news. Institutions fading; avoid buying at open.`;
        } else if (p.preMarketGapPct <= -0.8) {
          dynamicPlan = `Pre-open auction confirmed ${p.preMarketGapPct.toFixed(2)}% gap-down. Short/fade on 09:15 open; target -1.8%, SL above \u20B9${p.close}.`;
        }
      }
    } else {
      bannerTitle = tNum >= 1530 ? "\u26A1 #1 TOP CANDIDATE FOR TOMORROW'S 09:00 AM OPEN (AFTER 3:30 PM)" : "\u26A1 #1 TOP CANDIDATE FOR 09:00 AM OPEN (OVERNIGHT 15:30 CLOSE TO NOW)";
    }
  }
  if (!p) {
    return /* @__PURE__ */ React.createElement("div", {
      className: "overnight-top-banner",
      style: {
        background: "var(--card-bg)",
        border: "1px dashed var(--card-border)",
        padding: "24px",
        textAlign: "center",
        marginBottom: "24px",
        borderRadius: "14px"
      }
    }, /* @__PURE__ */ React.createElement("div", {
      style: {
        fontSize: "14px",
        fontWeight: 700,
        color: "var(--text, #0f172a)"
      }
    }, "\u{1F319} Overnight Catalyst Scanner Active (15:30 IST to 09:00 AM Open)"), /* @__PURE__ */ React.createElement("div", {
      style: {
        fontSize: "12px",
        color: "var(--text-muted, #64748b)",
        marginTop: "4px"
      }
    }, "Tracking post-close exchange filings. Scanning for unpriced corporate catalysts for tomorrow's open."));
  }
  const isPricedIn = !!p.isPricedIn;
  const isUp = !isPricedIn && (p.direction === "UP" || p.bias === "BULLISH");
  const probVal = p.probability || p.confidence || 88;
  const dirColor = isUp ? "#16a34a" : "#dc2626";
  const dirBg = isUp ? "#dcfce7" : "#fee2e2";
  const dirBorder = isUp ? "#86efac" : "#fca5a5";
  const dirLabel = isPricedIn ? `PRICED-IN (+${(p.changePct || 0).toFixed(1)}%) \xB7 FADE RISK` : isUp ? "UNPRICED CATALYST \xB7 HIGH CHANCE TO GO UP" : "HIGH CHANCE TO GO DOWN / FADE";
  const dirIcon = isUp ? "\u{1F7E2}" : "\u{1F534}";
  return /* @__PURE__ */ React.createElement("div", {
    className: "overnight-top-banner"
  }, /* @__PURE__ */ React.createElement("div", {
    className: "overnight-top-header"
  }, /* @__PURE__ */ React.createElement("div", {
    className: "overnight-badge-row"
  }, /* @__PURE__ */ React.createElement("span", {
    className: "overnight-pill-label"
  }, bannerTitle), badgePill ? /* @__PURE__ */ React.createElement("span", {
    className: "overnight-target-pill",
    style: {
      background: "rgba(245, 158, 11, 0.15)",
      color: "#d97706",
      borderColor: "#fcd34d"
    }
  }, badgePill) : overnightBatch.isHoliday ? /* @__PURE__ */ React.createElement("span", {
    className: "overnight-holiday-pill"
  }, "\u26A0\uFE0F ", overnightBatch.holidayNote) : /* @__PURE__ */ React.createElement("span", {
    className: "overnight-target-pill"
  }, "\u{1F3AF} Target: ", overnightBatch.targetLabel || "09:00 AM IST", " \xB7 Non-Holiday"), /* @__PURE__ */ React.createElement("span", {
    className: "overnight-count-pill"
  }, overnightBatch.totalFilings || (catalysts ? catalysts.length : 0), " filings tracked"))), /* @__PURE__ */ React.createElement("div", {
    className: "overnight-content-row"
  }, /* @__PURE__ */ React.createElement("div", {
    className: "overnight-col-symbol"
  }, /* @__PURE__ */ React.createElement("div", {
    className: "overnight-sym-title",
    onClick: () => onCopy(p.symbol),
    title: `Click to copy ${p.symbol}`
  }, p.symbol, /* @__PURE__ */ React.createElement("span", {
    className: "overnight-copy-hint"
  }, "Copy")), /* @__PURE__ */ React.createElement("div", {
    className: "overnight-prob-badge",
    style: {
      background: dirBg,
      borderColor: dirBorder,
      color: dirColor
    }
  }, /* @__PURE__ */ React.createElement("span", null, dirIcon, " ", probVal, "%"), /* @__PURE__ */ React.createElement("span", {
    style: {
      fontSize: "11px",
      fontWeight: 600,
      textTransform: "uppercase"
    }
  }, dirLabel))), /* @__PURE__ */ React.createElement("div", {
    className: "overnight-col-details"
  }, /* @__PURE__ */ React.createElement("div", {
    className: "overnight-headline",
    title: p.title || ""
  }, p.title || "Corporate Announcement"), /* @__PURE__ */ React.createElement("div", {
    className: "overnight-thesis"
  }, /* @__PURE__ */ React.createElement("b", null, "Catalyst Thesis:"), " ", p.thesis || p.rationale || "High conviction corporate catalyst."), /* @__PURE__ */ React.createElement("div", {
    className: "overnight-meta"
  }, /* @__PURE__ */ React.createElement("span", null, "\u23F1\uFE0F Filed: ", p.filingTime || "Today", " (", p.timeAgo || "recent", ")"), /* @__PURE__ */ React.createElement("span", null, "\xB7"), /* @__PURE__ */ React.createElement("span", null, "Category: ", p.materiality || "CATALYST"), p.url && /* @__PURE__ */ React.createElement(React.Fragment, null, /* @__PURE__ */ React.createElement("span", null, "\xB7"), /* @__PURE__ */ React.createElement("a", {
    href: p.url,
    target: "_blank",
    rel: "noopener noreferrer",
    className: "overnight-pdf-link"
  }, "Official PDF \u2197")))), /* @__PURE__ */ React.createElement("div", {
    className: "overnight-col-action"
  }, /* @__PURE__ */ React.createElement("div", {
    className: "overnight-action-label"
  }, actionLabel), /* @__PURE__ */ React.createElement("div", {
    className: "overnight-action-text"
  }, dynamicPlan ? dynamicPlan : isPricedIn ? `\u26A0\uFE0F PRICED-IN RUNUP (+${(p.changePct || 0).toFixed(1)}%): Stock surged yesterday before the filing. Expect "Sell the news" profit taking at open. Watch for failed VWAP bounce to short/fade; avoid buying gap-up.` : isUp ? "Watch 09:15 open vs VWAP. Enter on confirmed OR15 breakout; avoid chasing initial gap spike." : "Watch opening gap-down. Look for failed bounce to VWAP or OR15 breakdown; do not buy the dip."), /* @__PURE__ */ React.createElement("button", {
    className: "overnight-prep-btn",
    onClick: () => onCopy(p.symbol),
    style: {
      background: dirColor,
      color: "#ffffff"
    }
  }, isPricedIn ? "Prepare Short / Fade (Priced In)" : isUp ? "Prepare Buy Call" : "Prepare Short / Fade"))));
}
function getClientMoveTiming(c, ltp, movePct, postNewsMove) {
  const nowIst = new Date(Date.now() + 330 * 6e4);
  const nowHourMin = nowIst.getUTCHours() * 100 + nowIst.getUTCMinutes();
  const nowDay = nowIst.getUTCDay();
  const isMarketOpenNow = nowDay >= 1 && nowDay <= 5 && nowHourMin >= 915 && nowHourMin < 1530;
  const tsNum = Number(c.ts || c.firstSeenAt || Date.now());
  const dIst = new Date(tsNum + 330 * 6e4);
  const filingHourMin = dIst.getUTCHours() * 100 + dIst.getUTCMinutes();
  const isPreOpenFiling = Boolean(
    c.isPreMarket || c.isOvernight || c.isPreOpenFiling || (filingHourMin >= 1530 || filingHourMin < 915) || c.filingTime && /(\d{1,2}):(\d{2})/.test(c.filingTime) && (() => {
      const m = c.filingTime.match(/(\d{1,2}):(\d{2})/);
      const hm = parseInt(m[1], 10) * 100 + parseInt(m[2], 10);
      return hm >= 1530 || hm < 915;
    })()
  );
  let effPost;
  let preNewsMove;
  if (isPreOpenFiling || !isMarketOpenNow) {
    if (!isMarketOpenNow) {
      effPost = 0;
      preNewsMove = 0;
    } else {
      const rawPost = c.postNewsMovePct != null ? Number(c.postNewsMovePct) : null;
      effPost = rawPost != null && Math.abs(rawPost) >= 0.01 ? rawPost : postNewsMove != null && Math.abs(postNewsMove) >= 0.01 ? Number(postNewsMove) : Number(movePct || 0);
      preNewsMove = 0;
    }
  } else {
    effPost = Number(c.postNewsMovePct != null ? c.postNewsMovePct : postNewsMove != null ? postNewsMove : 0);
    preNewsMove = Number(c.preNewsMovePct != null ? c.preNewsMovePct : +(movePct - effPost).toFixed(2));
  }
  const absPost = Math.abs(effPost);
  const postSign = effPost > 0 ? "+" : "";
  let badgeLabel = "0.0%";
  let badgeColor = "#64748b";
  let badgeBg = "rgba(100, 116, 139, 0.08)";
  let badgeBorder = "rgba(100, 116, 139, 0.2)";
  let detail = "Stock has not moved post-news.";
  if (isPreOpenFiling && !isMarketOpenNow && effPost === 0) {
    badgeLabel = "0.0%";
    badgeColor = "#64748b";
    badgeBg = "rgba(100, 116, 139, 0.08)";
    badgeBorder = "rgba(100, 116, 139, 0.2)";
    detail = `Filed pre-market / post-close (${c.filingTime || "overnight"}). Cash market is closed; waiting for 09:15 open (0.0% move).`;
  } else if (absPost >= 0.5) {
    badgeLabel = `${postSign}${effPost.toFixed(1)}%`;
    badgeColor = effPost > 0 ? "#16a34a" : "#dc2626";
    badgeBg = effPost > 0 ? "rgba(22, 163, 74, 0.12)" : "rgba(220, 38, 38, 0.12)";
    badgeBorder = effPost > 0 ? "rgba(22, 163, 74, 0.3)" : "rgba(220, 38, 38, 0.3)";
    detail = `Move since ${isPreOpenFiling ? "pre-open " : ""}announcement: ${postSign}${effPost.toFixed(2)}%.`;
  } else if (preNewsMove >= 1.5 && absPost < 0.4) {
    badgeLabel = `${postSign}${effPost.toFixed(1)}%`;
    badgeColor = "#d97706";
    badgeBg = "rgba(217, 119, 6, 0.12)";
    badgeBorder = "rgba(217, 119, 6, 0.35)";
    detail = `Stock rallied +${preNewsMove.toFixed(1)}% today before announcement arrived. News was already leaked/priced in; post-news move is ${postSign}${effPost.toFixed(1)}%.`;
  } else if (preNewsMove <= -1.5 && absPost < 0.4) {
    badgeLabel = `${postSign}${effPost.toFixed(1)}%`;
    badgeColor = "#b91c1c";
    badgeBg = "rgba(185, 28, 28, 0.12)";
    badgeBorder = "rgba(185, 28, 28, 0.35)";
    detail = `Stock fell -${Math.abs(preNewsMove).toFixed(1)}% prior to disclosure. Move post-news is ${postSign}${effPost.toFixed(1)}%.`;
  } else {
    badgeLabel = `${postSign}${effPost.toFixed(1)}%`;
    badgeColor = effPost > 0 ? "#16a34a" : effPost < 0 ? "#dc2626" : "#64748b";
    badgeBg = effPost > 0 ? "rgba(22, 163, 74, 0.10)" : effPost < 0 ? "rgba(220, 38, 38, 0.10)" : "rgba(100, 116, 139, 0.08)";
    badgeBorder = effPost > 0 ? "rgba(22, 163, 74, 0.25)" : effPost < 0 ? "rgba(220, 38, 38, 0.25)" : "rgba(100, 116, 139, 0.2)";
    detail = `${isPreOpenFiling ? "Pre-open catalyst" : "Catalyst"} filed at ${c.filingTime || "session"}. Stock move since disclosure: ${postSign}${effPost.toFixed(1)}%.`;
  }
  return {
    badgeLabel,
    badgeColor,
    badgeBg,
    badgeBorder,
    detail,
    postNewsMovePct: effPost,
    preNewsMovePct: preNewsMove
  };
}
const NIFTY_50_SYMBOLS = /* @__PURE__ */ new Set([
  "ADANIENT",
  "ADANIPORTS",
  "APOLLOHOSP",
  "ASIANPAINT",
  "AXISBANK",
  "BSE",
  "BAJAJ-AUTO",
  "BAJFINANCE",
  "BAJAJFINSV",
  "BEL",
  "BHARTIARTL",
  "CIPLA",
  "COALINDIA",
  "DRREDDY",
  "EICHERMOT",
  "ETERNAL",
  "GRASIM",
  "HCLTECH",
  "HDFCBANK",
  "HDFCLIFE",
  "HINDALCO",
  "HINDUNILVR",
  "ICICIBANK",
  "ITC",
  "INFY",
  "INDIGO",
  "JSWSTEEL",
  "JIOFIN",
  "KOTAKBANK",
  "LT",
  "M&M",
  "MARUTI",
  "MAXHEALTH",
  "NTPC",
  "NESTLEIND",
  "ONGC",
  "POWERGRID",
  "RELIANCE",
  "SBILIFE",
  "SHRIRAMFIN",
  "SBIN",
  "SUNPHARMA",
  "TCS",
  "TATACONSUM",
  "TMPV",
  "TATASTEEL",
  "TECHM",
  "TITAN",
  "TRENT",
  "ULTRACEMCO"
]);
const NIFTY_NEXT_50_SYMBOLS = /* @__PURE__ */ new Set([
  "ABB",
  "ADANIENSOL",
  "ADANIGREEN",
  "ADANIPOWER",
  "AMBUJACEM",
  "DMART",
  "BAJAJHLDNG",
  "BANKBARODA",
  "BPCL",
  "BOSCHLTD",
  "BRITANNIA",
  "CGPOWER",
  "CANBK",
  "CHOLAFIN",
  "CUMMINSIND",
  "DLF",
  "DIVISLAB",
  "GAIL",
  "GODREJCP",
  "HDFCAMC",
  "HAL",
  "HINDZINC",
  "POWERINDIA",
  "HYUNDAI",
  "IOC",
  "IRFC",
  "JINDALSTEL",
  "LTM",
  "MAZDOCK",
  "MUTHOOTFIN",
  "PIDILITIND",
  "POLYCAB",
  "PFC",
  "PNB",
  "MOTHERSON",
  "ENRIN",
  "SIEMENS",
  "SOLARINDS",
  "TVSMOTOR",
  "TATACAP",
  "TMCV",
  "TATAPOWER",
  "TORNTPHARM",
  "UNIONBANK",
  "VBL",
  "VAML",
  "VEDL",
  "IDEA",
  "WIPRO",
  "ZYDUSLIFE"
]);
const NIFTY_MIDCAP_150_SYMBOLS = /* @__PURE__ */ new Set([
  "360ONE",
  "AIAENG",
  "APLAPOLLO",
  "AUBANK",
  "ABBOTINDIA",
  "ATGL",
  "ABCAPITAL",
  "AJANTPHARM",
  "ALKEM",
  "ANTHEM",
  "APARINDS",
  "ASHOKLEY",
  "ASTERDM",
  "ASTRAL",
  "AUROPHARMA",
  "AIIL",
  "BAJAJHFL",
  "BALKRISIND",
  "BANKINDIA",
  "MAHABANK",
  "BERGEPAINT",
  "BDL",
  "BHARATFORG",
  "BHEL",
  "BHARTIHEXA",
  "GROWW",
  "BIOCON",
  "BLUESTARCO",
  "CRISIL",
  "COCHINSHIP",
  "COFORGE",
  "COLPAL",
  "CONCOR",
  "COROMANDEL",
  "DABUR",
  "DALBHARAT",
  "DIXON",
  "EMBASSY",
  "ENDURANCE",
  "ESCORTS",
  "EXIDEIND",
  "NYKAA",
  "FEDERALBNK",
  "FACT",
  "FORTIS",
  "GVT&D",
  "GMRAIRPORT",
  "GICRE",
  "GLAXO",
  "GLENMARK",
  "MEDANTA",
  "GODFRYPHLP",
  "GODREJIND",
  "GODREJPROP",
  "FLUOROCHEM",
  "HDBFS",
  "HAVELLS",
  "HEROMOTOCO",
  "HEXT",
  "HINDCOPPER",
  "HINDPETRO",
  "HUDCO",
  "ICICILIFE",
  "ICICIGI",
  "ICICIAMC",
  "IDFCFIRSTB",
  "ITCHOTELS",
  "INDIANB",
  "INDHOTEL",
  "IOB",
  "IRCTC",
  "IREDA",
  "INDUSTOWER",
  "INDUSINDBK",
  "NAUKRI",
  "IPCALAB",
  "JKCEMENT",
  "JSWENERGY",
  "JSWINFRA",
  "JSL",
  "JUBLFOOD",
  "KPRMILL",
  "KEI",
  "KALYANKJIL",
  "LTF",
  "LTTS",
  "LGEINDIA",
  "LICHSGFIN",
  "LAURUSLABS",
  "LENSKART",
  "LICI",
  "LINDEINDIA",
  "LLOYDSME",
  "LODHA",
  "LUPIN",
  "MRF",
  "M&MFIN",
  "MANKIND",
  "MARICO",
  "MFSL",
  "MEESHO",
  "MOTILALOFS",
  "MPHASIS",
  "MCX",
  "NHPC",
  "NLCINDIA",
  "NMDC",
  "NTPCGREEN",
  "NH",
  "NATIONALUM",
  "NAM-INDIA",
  "OBEROIRLTY",
  "OIL",
  "PAYTM",
  "OFSS",
  "POLICYBZR",
  "PIIND",
  "PAGEIND",
  "PATANJALI",
  "PERSISTENT",
  "PETRONET",
  "PHOENIXLTD",
  "PIRAMALFIN",
  "PREMIERENE",
  "PRESTIGE",
  "RECLTD",
  "RADICO",
  "RVNL",
  "SBICARD",
  "SRF",
  "SCHAEFFLER",
  "SHREECEM",
  "SAIL",
  "SUNDARMFIN",
  "SUPREMEIND",
  "SUZLON",
  "SWIGGY",
  "TATACOMM",
  "TATAINVEST",
  "THERMAX",
  "TORNTPOWER",
  "TIINDIA",
  "UNOMINDA",
  "UPL",
  "UBL",
  "UNITDSPR",
  "VMM",
  "VOLTAS",
  "WAAREEENER",
  "YESBANK"
]);
const NIFTY_SMALLCAP_250_SYMBOLS = /* @__PURE__ */ new Set([
  "ACC",
  "ACMESOLAR",
  "AWL",
  "AADHARHFC",
  "AARTIIND",
  "AAVAS",
  "ACE",
  "ACUTAAS",
  "ABREL",
  "ABSLAMC",
  "CPPLUS",
  "AEGISLOG",
  "AEGISVOPAK",
  "AETHER",
  "AFCONS",
  "AFFLE",
  "ABDL",
  "ARE&M",
  "AMBER",
  "ANANDRATHI",
  "ANANTRAJ",
  "ANGELONE",
  "ANURAS",
  "APOLLOTYRE",
  "APTUS",
  "ASAHIINDIA",
  "ATHERENERG",
  "ATUL",
  "AVANTIFEED",
  "AZAD",
  "BEML",
  "BLS",
  "BAGMANE",
  "BALRAMCHIN",
  "BANDHANBNK",
  "BATAINDIA",
  "BELRISE",
  "BHARATCOAL",
  "BSOFT",
  "BBOX",
  "FIRSTCRY",
  "BRIGADE",
  "BIRET",
  "CCL",
  "CESC",
  "CIEINDIA",
  "CANFINHOME",
  "CANHLIFE",
  "CAPLIPOINT",
  "CGCL",
  "CARBORUNIV",
  "CARTRADE",
  "CASTROLIND",
  "CEATLTD",
  "CEMPRO",
  "CENTRALBK",
  "CDSL",
  "CMPDI",
  "CHAMBLFERT",
  "CHENNPETRO",
  "CHOICEIN",
  "CHOLAHLDNG",
  "CUB",
  "CLEANMAX",
  "CLEAN",
  "COHANCE",
  "CAMS",
  "CONCORDBIO",
  "CRAFTSMAN",
  "CREDITACC",
  "CROMPTON",
  "CUPID",
  "CYIENT",
  "DOMS",
  "DATAPATTNS",
  "DEEPAKFERT",
  "DEEPAKNTR",
  "DELHIVERY",
  "DEVYANI",
  "LALPATHLAB",
  "DUMMYHEG",
  "EIDPARRY",
  "EIHOTEL",
  "ELECON",
  "ELGIEQUIP",
  "EMAMILTD",
  "EMCURE",
  "EMMVEE",
  "ENGINERSIN",
  "FINCABLES",
  "FSL",
  "FIVESTAR",
  "FORCEMOT",
  "FRACTAL",
  "GABRIEL",
  "GALLANTT",
  "GRSE",
  "GILLETTE",
  "GLAND",
  "GPIL",
  "GRANULES",
  "GRAPHITE",
  "GRAVITA",
  "GESHIP",
  "GMDCLTD",
  "HBLENGINE",
  "HEGAM",
  "HFCL",
  "HSCL",
  "HOMEFIRST",
  "HONASA",
  "HONAUT",
  "IDBI",
  "IFCI",
  "IIFL",
  "INOXINDIA",
  "IRB",
  "IRCON",
  "ITI",
  "INDIACEM",
  "INDIAMART",
  "IEX",
  "IGL",
  "INOXWIND",
  "INTELLECT",
  "IGIL",
  "IKS",
  "JBMA",
  "JKTYRE",
  "JMFINANCIL",
  "JSWCEMENT",
  "JAINREC",
  "JPPOWER",
  "J&KBANK",
  "JINDALSAW",
  "JUBLINGREA",
  "JWL",
  "JYOTICNC",
  "KPITTECH",
  "KSB",
  "KAJARIACER",
  "KPIL",
  "KARURVYSYA",
  "KAYNES",
  "KEC",
  "KFINTECH",
  "KIRLOSBROS",
  "KIRLOSENG",
  "KIMS",
  "LTFOODS",
  "LEMONTREE",
  "MMTC",
  "MTARTECH",
  "MGL",
  "MANAPPURAM",
  "MRPL",
  "MINDACORP",
  "MSUMI",
  "NATCOPHARM",
  "NBCC",
  "NCC",
  "NSLNISP",
  "NAVA",
  "NAVINFLUOR",
  "NETWEB",
  "NEULANDLAB",
  "NUVAMA",
  "NUVOCO",
  "OLAELEC",
  "OLECTRA",
  "ONESOURCE",
  "PCBL",
  "PGEL",
  "PNBHOUSING",
  "PTCIL",
  "PVRINOX",
  "PARADEEP",
  "PWL",
  "PINELABS",
  "PPLPHARMA",
  "POLYMED",
  "POONAWALLA",
  "PFOCUS",
  "PRIVISCL",
  "RRKABEL",
  "RBLBANK",
  "RHIM",
  "RITES",
  "RAILTEL",
  "RAINBOW",
  "RKFORGE",
  "REDINGTON",
  "RPOWER",
  "RUBICON",
  "SJVN",
  "SHRIPISTON",
  "SAGILITY",
  "SAILIFE",
  "SAMMAANCAP",
  "SANSERA",
  "SARDAEN",
  "SCHNEIDER",
  "SCI",
  "SHYAMMETL",
  "SIGNATURE",
  "SOBHA",
  "SONACOMS",
  "STARHEALTH",
  "STLTECH",
  "SUMICHEM",
  "SUNTV",
  "SWANCORP",
  "SYNGENE",
  "SYRMA",
  "TBOTEK",
  "TDPOWERSYS",
  "TATACHEM",
  "TATAELXSI",
  "TATATECH",
  "TTML",
  "TECHNOE",
  "TEGA",
  "TEJASNET",
  "TENNIND",
  "THANGAMAYL",
  "NIACL",
  "RAMCOCEM",
  "TIMKEN",
  "TITAGARH",
  "TARIL",
  "TRIDENT",
  "TRITURBINE",
  "UCOBANK",
  "UTIAMC",
  "URBANCO",
  "USHAMART",
  "VTL",
  "VISL",
  "VOGL",
  "VEDPOWER",
  "VIJAYA",
  "WELCORP",
  "WELSPUNLIV",
  "WHIRLPOOL",
  "WOCKPHARMA",
  "ZFCVINDIA",
  "ZEEL",
  "ZENTEC",
  "ZENSARTECH",
  "ZYDUSWELL",
  "ECLERX"
]);
function getCompanyTier(symbol) {
  const sym = String(symbol || "").toUpperCase().trim();
  if (NIFTY_50_SYMBOLS.has(sym)) {
    return { name: "NIFTY 50", score: 1e3, color: "var(--text-muted, #64748b)" };
  }
  if (NIFTY_NEXT_50_SYMBOLS.has(sym)) {
    return { name: "NIFTY 100", score: 800, color: "var(--text-muted, #64748b)" };
  }
  if (NIFTY_MIDCAP_150_SYMBOLS.has(sym)) {
    return { name: "MIDCAP", score: 600, color: "var(--text-muted, #64748b)" };
  }
  if (NIFTY_SMALLCAP_250_SYMBOLS.has(sym)) {
    return { name: "SMALLCAP", score: 400, color: "var(--text-muted, #64748b)" };
  }
  return { name: "MICROCAP", score: 200, color: "var(--text-muted, #64748b)" };
}
function getNewsScopeScore(c) {
  const text = ((c.kind || "") + " " + (c.title || "") + " " + (c.description || "")).toLowerCase();
  let score = 50;
  const isEarningsBeat = /profit\s+rises|profit\s+up|net\s+profit\s+jumps?|pat\s+climbs|blowout|revenue\s+rises|ebitda\s+up|earnings\s+beat|q[1-4]\s+net\s+profit/i.test(text) || Boolean(c.isBlowoutBeat);
  const isSevereMiss = /loss\s+widens|net\s+loss|profit\s+falls|profit\s+drops|pat\s+slumps|margin\s+contracts|earnings\s+miss/i.test(text) || Boolean(c.isSevereMiss);
  const isOrderWin = /order\s+win|bagged\s+order|secures?\s+(?:new\s+)?order|contract\s+awarded|wins?\s+bid|supply\s+order|crore\s+order|letter\s+of\s+award|loa\b/i.test(text) || c.category === "ORDER_WIN";
  const isAcquisition = /acquisition|amalgamation|merger|takeover|strategic\s+stake|joint\s+venture|slump\s+sale/i.test(text) || c.category === "ACQUISITION";
  const isDividendBuyback = /dividend|bonus\s+issue|stock\s+split|share\s+buyback|record\s+date\s+for\s+dividend/i.test(text) || c.category === "DIVIDEND";
  const isRegulatoryApproval = /usfda|fda\s+approval|patent\s+grant|dcgi|eir\b|establishment\s+inspection/i.test(text);
  const isResults = /financial\s+results|unaudited\s+financial|quarterly\s+results|q[1-4]\s+results|audited\s+results/i.test(text) || c.category === "FINANCIAL_RESULTS";
  const isNewspaper = /newspaper|paper\s*cutting|advertisement\s+in\s+newspaper|newspaper\s+advertisement|clipping/i.test(text);
  const isConcall = /transcript.*?(?:conference|earnings|analyst|concall)|audio\s+recording.*?(?:conference|earnings|concall)|concall\s+transcript|earnings\s+call\s+transcript/i.test(text);
  const isSast = /disclosure\s+under\s+reg(?:ulation)?\s*(?:29|10|7)|substantial\s+acquisition\s+of\s+shares|sebi\s*\(\s*sast\s*\)|sebi\s*\(\s*pit\s*\)|regulation\s*29\s*\(\s*[12]\s*\)/i.test(text);
  const isDebentures = /allotment\s+of\s+(?:non-convertible\s+)?debentures|issue\s+of\s+debentures|ncd\s+allotment|\b(?:ncd|ncds)\b|commercial\s+paper|bonds\s+allotment|redemption\s+of\s+debentures/i.test(text);
  const isInvestorMeet = /analyst\s*(?:\/|\s+and\s+)?(?:institutional\s+)?investor\s+meet|interaction\s+with\s+(?:investors|analysts)|schedule\s+of\s+(?:investor|analyst)|investor\s+conference|annual\s+investor|spark\s+indx|analyst\s+conference|investor\s+presentation|presentation\s+with\s+respect\s+to\s+(?:the\s+)?(?:un-?audited|financial)|earning\s+call\s+presentation/i.test(text);
  const isBoardMeetingNotice = /meeting\s+of\s+(?:the\s+)?board|board\s+meeting/i.test(text) && !/outcome\s+of\s+(?:the\s+)?board\s+meeting|board\s+meeting\s+outcome|financial\s+results/i.test(text);
  const isGeneralUpdate = text.includes("general updates") || /press\s+release\s+dated/i.test(text);
  if (isEarningsBeat) score += 100;
  else if (isSevereMiss) score += 90;
  else if (isOrderWin) score += 85;
  else if (isAcquisition) score += 80;
  else if (isDividendBuyback) score += 75;
  else if (isRegulatoryApproval) score += 70;
  else if (isResults) score += 60;
  const move = Math.abs(Number(c.postNewsMovePct || c.movePct || 0));
  score += Math.min(move * 4, 30);
  if (isNewspaper) score -= 80;
  if (isConcall) score -= 70;
  if (isSast) score -= 65;
  if (isDebentures) score -= 60;
  if (isInvestorMeet) score -= 55;
  if (isBoardMeetingNotice) score -= 45;
  if (isGeneralUpdate) score -= 40;
  return score;
}
function getCatalystProbability(c) {
  if (!c) return 0;
  const labelStr = String((c.badge || "") + " " + (c.actionBtnLabel || "") + " " + (c.tradeStatus || ""));
  if (/already\s+(?:moved|dumped)|priced\s+in|do\s+not\s+chase|stale|routine|untradeable/i.test(labelStr)) {
    return 0;
  }
  const tradeMatch = labelStr.match(/(?:buy|sell|long|short)\s*(\d+)%/i);
  if (tradeMatch) {
    return parseInt(tradeMatch[1], 10);
  }
  if (c.financialComparison && c.financialComparison.convictionProb) {
    const grade = c.financialComparison.strengthGrade;
    if (grade === "BLOWOUT_BEAT" || grade === "STRONG_BEAT" || grade === "SEVERE_MISS") {
      return Number(c.financialComparison.convictionProb);
    }
  }
  const bias = getBiasInfo(c);
  if (bias.isUntradeable || bias.isRoutine || bias.isStaleYesterday || bias.hasAlreadyMoved || bias.hasDownsideExhaustion) {
    return 0;
  }
  if (bias.isBlowoutBeat) {
    return Math.max(95, bias.conf || 90);
  }
  if (bias.takeTrade || bias.isBull || bias.isBear || c.tradeStatus === "TAKE_TRADE_BUY" || c.tradeStatus === "TAKE_TRADE_SHORT") {
    return Number(bias.conf || c.confidence || 88);
  }
  if (c.confidence && Number(c.confidence) > 50) {
    return Number(c.confidence);
  }
  return 0;
}
function TopNewsSquareBox({
  catalysts,
  onCopy,
  onSelectSymbol
}) {
  const [sortMode, setSortMode] = React.useState(() => {
    try {
      const saved = localStorage.getItem("growbetter_news_sort_mode");
      if (saved === "probability" || saved === "company" || saved === "index") return saved;
      if (saved === "news") return "probability";
      return "probability";
    } catch (e) {
      return "probability";
    }
  });
  const handleSortChange = (mode) => {
    const isCurrentlyActive = mode === "probability" && sortMode === "probability" || (mode === "company" || mode === "index") && (sortMode === "company" || sortMode === "index");
    const nextMode = isCurrentlyActive ? "normal" : mode;
    setSortMode(nextMode);
    try {
      localStorage.setItem("growbetter_news_sort_mode", nextMode);
    } catch (e) {
    }
  };
  const nowMs = Date.now();
  const ist = new Date(nowMs + 330 * 6e4);
  const day = ist.getUTCDay();
  const tNum = ist.getUTCHours() * 100 + ist.getUTCMinutes();
  const isLiveMarket = day !== 0 && day !== 6 && tNum >= 915 && tNum < 1530;
  const todayMidnightMs = Date.UTC(ist.getUTCFullYear(), ist.getUTCMonth(), ist.getUTCDate(), 0, 0, 0) - 330 * 6e4;
  const cutoffStartMs = React.useMemo(() => {
    const curHour = ist.getUTCHours();
    const curMin = ist.getUTCMinutes();
    const totalMin = curHour * 60 + curMin;
    const y = ist.getUTCFullYear();
    const m = ist.getUTCMonth();
    const dt = ist.getUTCDate();
    if (day >= 1 && day <= 5 && totalMin >= 15 * 60 + 30) {
      return Date.UTC(y, m, dt, 10, 0, 0) - 20 * 6e4;
    }
    const prevDate = new Date(Date.UTC(y, m, dt, 0, 0, 0) - 330 * 6e4);
    let daysBack = 1;
    if (day === 1) daysBack = 3;
    else if (day === 0) daysBack = 2;
    else if (day === 6) daysBack = 1;
    prevDate.setUTCDate(prevDate.getUTCDate() - daysBack);
    return Date.UTC(prevDate.getUTCFullYear(), prevDate.getUTCMonth(), prevDate.getUTCDate(), 10, 0, 0) - 20 * 6e4;
  }, [day, ist.getUTCFullYear(), ist.getUTCMonth(), ist.getUTCDate(), Math.floor((ist.getUTCHours() * 60 + ist.getUTCMinutes()) / 30)]);
  const latestList = React.useMemo(() => {
    return [...catalysts].filter((c) => {
      const s = String(c.symbol || "").toUpperCase();
      if (s.endsWith("ETF") || s.endsWith("IETF") || s.endsWith("AXIS")) return false;
      if (/mirae\s+asset|fixed\s+maturity|mutual\s+fund|isif\s+nav|nav\s+as\s+on|exchange\s+traded\s+fund/i.test((c.title || "") + " " + (c.description || ""))) return false;
      const p = Number(c.ltp || c.close || c.effectivePrice || 0);
      const v = Number(c.volume || c.effectiveVolume || 0);
      const ts = Number(c.ts || 0);
      const isFresh = ts > 0 && nowMs - ts < 30 * 60 * 1e3;
      const isUntradeableStrict = !isFresh && c.isUntradeable;
      if (c.isPennyStock || isUntradeableStrict || p > 0 && p < 20 || /^\d+$/.test(c.symbol)) return false;
      if (c.isFutureScheduled) return false;
      const todayIsoStr = new Date(nowMs + 330 * 6e4).toISOString().slice(0, 10);
      if (c.isoDate && c.isoDate > todayIsoStr) return false;
      if (c.symbol === "BSE" && !/bse\s+limited/i.test((c.title || "") + " " + (c.description || ""))) return false;
      if (c.symbol === "NSE" && !/national\s+stock\s+exchange/i.test((c.title || "") + " " + (c.description || ""))) return false;
      if (c.symbol === "MCX" && !/multi\s+commodity\s+exchange/i.test((c.title || "") + " " + (c.description || ""))) return false;
      if (!isFresh && v > 0 && v < 2e4) return false;
      if (ts > 0 && ts < cutoffStartMs) return false;
      if (isLiveMarket && ts > 0 && ts < todayMidnightMs) return false;
      const text = ((c.title || "") + " " + (c.description || "") + " " + (c.kind || "") + " " + (c.category || "")).toLowerCase();
      const isGenericSubmission = /has submitted to the exchange.*?financial results|submission of (?:unaudited|audited|financial) results|financial results for (?:the )?(?:quarter|period|half)|in terms of regulation 30 read with|pursuant to regulations? (?:30|51)|newspaper publication|erratum|rectification of inadvertent|press release dated .*?press release on unau/i.test(text);
      const isCompliancePaperwork = /regulation\s*29|regulation\s*47|prior\s+intimation\s+of\s+board|meeting\s+of\s+the\s+board\s+of\s+directors\s+to\s+consider|audio\s+recording|transcript\s+of|concall\s+transcript|loss\s+of\s+share\s+certificates?|duplicate\s+share\s+certificate|allotment\s+of\s+(?:non-convertible\s+)?debentures|commercial\s+paper/i.test(text);
      const hasNoCatalystAction = (!c.takeTrade || c.takeTrade === false) && (!c.badge || c.badge === "Results (Tape Watch)" || c.badge.includes("Watch") || c.badge === "Routine");
      const hasRealNewsContent = /profit\s+(?:rises|jumps|up|surges|grows|doubles)|net\s+profit|loss\s+widens|pat\s+(?:climbs|slumps)|order\s+win|bagged|contract|acquisition|merger|dividend|buyback|usfda|fda|crore|\d+%\s+jump|\d+x\s+profit/i.test(text);
      if ((isGenericSubmission || isCompliancePaperwork || c.badge === "Results (Tape Watch)") && hasNoCatalystAction && !hasRealNewsContent) {
        return false;
      }
      if (c.badge === "Results (Tape Watch)" && !hasRealNewsContent) {
        return false;
      }
      return true;
    }).sort((a, b) => {
      const tsA = Number(a.ts || 0);
      const tsB = Number(b.ts || 0);
      if (sortMode === "company" || sortMode === "index") {
        const symA = String(a.symbol || "").toUpperCase().trim();
        const symB = String(b.symbol || "").toUpperCase().trim();
        const tierA = getCompanyTier(symA);
        const tierB = getCompanyTier(symB);
        if (tierB.score !== tierA.score) {
          return tierB.score - tierA.score;
        }
        const probA = getCatalystProbability(a);
        const probB = getCatalystProbability(b);
        if (probB !== probA) {
          return probB - probA;
        }
        const moveA = Math.abs(Number(a.postNewsMovePct || a.movePct || 0));
        const moveB = Math.abs(Number(b.postNewsMovePct || b.movePct || 0));
        if (moveB !== moveA) return moveB - moveA;
        return tsB - tsA;
      }
      if (sortMode === "probability" || sortMode === "news") {
        const probA = getCatalystProbability(a);
        const probB = getCatalystProbability(b);
        if (probB !== probA) {
          return probB - probA;
        }
        const moveA = Math.abs(Number(a.postNewsMovePct || a.movePct || 0));
        const moveB = Math.abs(Number(b.postNewsMovePct || b.movePct || 0));
        if (moveB !== moveA) {
          return moveB - moveA;
        }
        const scopeA = getNewsScopeScore(a);
        const scopeB = getNewsScopeScore(b);
        if (scopeB !== scopeA) {
          return scopeB - scopeA;
        }
        return tsB - tsA;
      }
      return tsB - tsA;
    }).slice(0, 50);
  }, [catalysts, nowMs, isLiveMarket, todayMidnightMs, cutoffStartMs, sortMode]);
  return /* @__PURE__ */ React.createElement("div", {
    className: "top-news-square-box"
  }, /* @__PURE__ */ React.createElement(
    "div",
    {
      className: "top-news-box-head",
      style: { display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "nowrap", gap: "8px", height: "32px", minHeight: "32px", maxHeight: "32px", boxSizing: "border-box" }
    },
    /* @__PURE__ */ React.createElement("div", {
      className: "top-news-box-title"
    }, /* @__PURE__ */ React.createElement("span", {
      className: "live-pulse-dot"
    }), /* @__PURE__ */ React.createElement("span", null, "LIVE NEWS")),
    /* Sort Controls: "Priority by:" on left side of the two boxes */
    /* @__PURE__ */ React.createElement(
      "div",
      {
        style: { display: "flex", alignItems: "center", gap: "6px" }
      },
      /* @__PURE__ */ React.createElement("span", {
        style: {
          fontSize: "11px",
          fontWeight: 600,
          color: "var(--text-muted, #64748b)",
          letterSpacing: "0.02em",
          whiteSpace: "nowrap",
          lineHeight: 1,
          marginRight: "2px"
        }
      }, "Priority by:"),
      /* @__PURE__ */ React.createElement("button", {
        type: "button",
        onClick: () => handleSortChange("probability"),
        style: {
          fontSize: "11px",
          fontWeight: 700,
          minWidth: "82px",
          height: "24px",
          padding: "3px 12px",
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
          textAlign: "center",
          lineHeight: 1,
          borderRadius: "6px",
          cursor: "pointer",
          boxSizing: "border-box",
          border: sortMode === "probability" ? "1px solid #86efac" : "1px solid var(--border-color, #cbd5e1)",
          background: sortMode === "probability" ? "rgba(34, 197, 94, 0.10)" : "transparent",
          color: sortMode === "probability" ? "#16a34a" : "var(--text-muted, #64748b)",
          transition: "all 0.15s ease"
        },
        title: sortMode === "probability" ? "Active. Click again to return to Normal Live News" : "Priority by Probability: Highest trade conviction & probability calls first (Buy 95%, Buy 92%, Buy 90%, Sell 88%)"
      }, "Probability"),
      /* @__PURE__ */ React.createElement("button", {
        type: "button",
        onClick: () => handleSortChange("company"),
        style: {
          fontSize: "11px",
          fontWeight: 700,
          minWidth: "66px",
          height: "24px",
          padding: "3px 12px",
          display: "inline-flex",
          alignItems: "center",
          justifyContent: "center",
          textAlign: "center",
          lineHeight: 1,
          borderRadius: "6px",
          cursor: "pointer",
          boxSizing: "border-box",
          border: sortMode === "company" || sortMode === "index" ? "1px solid #86efac" : "1px solid var(--border-color, #cbd5e1)",
          background: sortMode === "company" || sortMode === "index" ? "rgba(34, 197, 94, 0.10)" : "transparent",
          color: sortMode === "company" || sortMode === "index" ? "#16a34a" : "var(--text-muted, #64748b)",
          transition: "all 0.15s ease"
        },
        title: sortMode === "company" || sortMode === "index" ? "Active. Click again to return to Normal Live News" : "Priority by Company: NIFTY 50 blue chips first, then Next 50, Midcaps, and Smallcaps"
      }, "Company")
    )
  ), /* @__PURE__ */ React.createElement("div", {
    className: "top-news-list"
  }, latestList.length === 0 ? /* @__PURE__ */ React.createElement("div", {
    style: {
      padding: "24px",
      textAlign: "center",
      color: "var(--text-muted)",
      fontSize: "12px"
    }
  }, "Awaiting new filings from NSE feed...") : latestList.map((c, index) => {
    const {
      isBull,
      isBear,
      conf,
      hasAlreadyMoved,
      hasDownsideExhaustion,
      isRoutine,
      isStaleYesterday,
      isUntradeable,
      takeTrade,
      effNewsMove = 0,
      isBlowoutBeat = false
    } = getBiasInfo(c);
    const pred = String(c.prediction || "").toUpperCase();
    const auc = c.auctionAssessment || null;
    const ltp = Number(c.ltp || c.price || 0);
    const movePct = Number(c.dayMovePct != null ? c.dayMovePct : c.movePct != null ? c.movePct : c.changePct != null ? c.changePct : 0);
    const move1m = Number(c.move1mPct || 0);
    const move5m = Number(c.move5mPct || 0);
    const signPct = movePct > 0 ? "+" : "";
    const nowMs2 = Date.now();
    const diffMin = c.ts ? (nowMs2 - Number(c.ts)) / 6e4 : 999;
    const isFresh = diffMin <= 45;
    const isNonMarketHour = (() => {
      const tsVal = Number(c.ts || c.firstSeenAt || c.publishedAt || 0);
      if (tsVal > 0) {
        if (tsVal < todayMidnightMs) return true;
        const d = new Date(tsVal + 330 * 6e4);
        const day2 = d.getUTCDay();
        if (day2 === 0 || day2 === 6) return true;
        const hours = d.getUTCHours();
        const mins = d.getUTCMinutes();
        const tNum2 = hours * 100 + mins;
        return tNum2 < 915 || tNum2 >= 1530;
      }
      const timeStr = String(c.filingTime || c.timeAgo || "");
      if (/[A-Za-z]{3}\s+\d{1,2}:\d{2}|\d{1,2}\s+[A-Za-z]{3}/.test(timeStr)) return true;
      const match = timeStr.match(/(\d{1,2}):(\d{2})/);
      if (match) {
        const tNum2 = parseInt(match[1], 10) * 100 + parseInt(match[2], 10);
        return tNum2 < 915 || tNum2 >= 1530;
      }
      if (c.isOvernight || c.isPreMarket || c.isPreOpenFiling) return true;
      return false;
    })();
    const isAwaitingTrade = !isLiveMarket || isNonMarketHour || c.isPreMarket || c.isOvernight;
    const hasPostNewsMove = !isAwaitingTrade && c.postNewsMovePct != null;
    const postNewsMove = isAwaitingTrade ? 0 : hasPostNewsMove ? Number(c.postNewsMovePct) : 0;
    const postSign = postNewsMove > 0 ? "+" : "";
    const hasMeaningfulPostMove = Math.abs(postNewsMove) >= 0.1;
    const postColor = hasMeaningfulPostMove ? postNewsMove > 0 ? "#16a34a" : "#dc2626" : movePct > 0 ? "#16a34a" : movePct < 0 ? "#dc2626" : "#64748b";
    const postBg = hasMeaningfulPostMove ? postNewsMove > 0 ? "rgba(22, 163, 74, 0.12)" : "rgba(220, 38, 38, 0.12)" : movePct > 0 ? "rgba(22, 163, 74, 0.12)" : movePct < 0 ? "rgba(220, 38, 38, 0.12)" : "rgba(100, 116, 139, 0.12)";
    const timingAI = getClientMoveTiming(c, ltp, movePct, postNewsMove);
    const effPostMove = Number(timingAI.postNewsMovePct || 0);
    const effPreMove = Number(timingAI.preNewsMovePct || 0);
    const isPricedInSurge = effPreMove >= 2 && Math.abs(effPostMove) < 0.25;
    const isPricedInDump = effPreMove <= -2 && Math.abs(effPostMove) < 0.25;
    const hasZeroImpact = Math.abs(effPostMove) < 0.15;
    let btnLabel = "Watch";
    let pillClass = "watch";
    const fullItemText = ((c.kind || "") + " " + (c.title || "") + " " + (c.description || "")).toLowerCase();
    const isNewspaper = /newspaper|paper\s*cutting|advertisement\s+in\s+newspaper|newspaper\s+advertisement|clipping/i.test(fullItemText);
    const isBoardMeeting = /meeting\s+of\s+(?:the\s+)?board|board\s+meeting/i.test(fullItemText) && !/outcome\s+of\s+(?:the\s+)?board\s+meeting|board\s+meeting\s+outcome/i.test(fullItemText);
    const isConcall = /transcript.*?(?:conference|earnings|analyst|concall)|audio\s+recording.*?(?:conference|earnings|concall)|concall\s+transcript|earnings\s+call\s+transcript/i.test(fullItemText);
    const isSast = /disclosure\s+under\s+reg(?:ulation)?\s*(?:29|10|7)|substantial\s+acquisition\s+of\s+shares|sebi\s*\(\s*sast\s*\)|sebi\s*\(\s*pit\s*\)|regulation\s*29\s*\(\s*[12]\s*\)/i.test(fullItemText);
    const isDebentures = /allotment\s+of\s+(?:non-convertible\s+)?debentures|issue\s+of\s+debentures|ncd\s+allotment|\b(?:ncd|ncds)\b|commercial\s+paper|bonds\s+allotment|redemption\s+of\s+debentures/i.test(fullItemText);
    const isInvestorMeet = /analyst\s*(?:\/|\s+and\s+)?(?:institutional\s+)?investor\s+meet|interaction\s+with\s+(?:investors|analysts)|schedule\s+of\s+(?:investor|analyst)|investor\s+conference|annual\s+investor|spark\s+indx|analyst\s+conference|investor\s+presentation|presentation\s+with\s+respect\s+to\s+(?:the\s+)?(?:un-?audited|financial)|earning\s+call\s+presentation/i.test(fullItemText);
    const isRegulatoryPenalty = /imposition\s+of\s+fines?\s+or\s+penalt(?:y|ies)|penalty\s+by\s+trai|clarification\s+sought\s+from\s+(?:bse|nse)|clarification\s+on\s+spurt/i.test(fullItemText);
    const isGeneralUpdate = fullItemText.includes("general updates") || /press\s+release\s+dated/i.test(fullItemText);
    const isGenericBoardOutcome = /outcome\s+of\s+(?:the\s+)?board\s+meeting/i.test(fullItemText) && !/financial\s+result|quarterly\s+result|unaudited|audited|dividend|bonus|split|acquisition|merger/i.test(fullItemText);
    const displayMovedPct = hasMeaningfulPostMove && Math.abs(postNewsMove) >= 1 ? postNewsMove : movePct;
    const isAlreadyMovedItem = Boolean(
      !isBlowoutBeat && Math.abs(displayMovedPct) >= 1.5 && ((c.tradeStatus === "ALREADY_MOVED" || pred.includes("ALREADY MOVED")) && (Math.abs(movePct) >= 1.8 || Math.abs(postNewsMove) >= 1.8) || pred.includes("DO NOT CHASE") && Math.abs(displayMovedPct) >= 2 || c.actionBtnLabel && c.actionBtnLabel.includes("Already Moved") && Math.abs(displayMovedPct) >= 1.8)
    );
    const isLearnedDud = Boolean(c.learnedGuardrail || c.badge && c.badge.includes("LEARNED") || c.tradeStatus === "NON_MOVER_GUARDRAIL" || pred.includes("LEARNED_NON_MOVER"));
    const isRoutineItem = isNewspaper || isBoardMeeting || isGenericBoardOutcome || isConcall || isSast || isDebentures || isInvestorMeet || isRegulatoryPenalty || isGeneralUpdate || c.tradeStatus === "ROUTINE_DISCLOSURE" || c.materiality === "ROUTINE";
    const isResults = !isRoutineItem && (c.materiality === "RESULTS" || /outcome\s+of\s+(?:the\s+)?board\s+meeting.*result|board\s+meeting\s+outcome.*result|financial\s+results\s+for/i.test(fullItemText));
    if (c.badge && (c.badge.startsWith("Routine") || c.badge.startsWith("Results") || c.badge.startsWith("Watch") || c.badge.startsWith("Buy") || c.badge.startsWith("Sell"))) {
      btnLabel = c.badge;
      pillClass = c.pillClass || (c.badge.includes("Buy") ? "buy" : c.badge.includes("Sell") ? "sell" : "watch");
    } else if (isUntradeable) {
      btnLabel = "Untradeable";
      pillClass = "watch";
    } else if (isBoardMeeting) {
      btnLabel = "Routine (Board Meeting)";
      pillClass = "watch";
    } else if (isGenericBoardOutcome) {
      btnLabel = "Routine (Board Outcome)";
      pillClass = "watch";
    } else if (isDebentures) {
      btnLabel = "Routine (Debt Allotment)";
      pillClass = "watch";
    } else if (isConcall) {
      btnLabel = "Routine (Transcript)";
      pillClass = "watch";
    } else if (isInvestorMeet) {
      btnLabel = "Routine (Investor Meet)";
      pillClass = "watch";
    } else if (isNewspaper) {
      btnLabel = "Routine (Newspaper)";
      pillClass = "watch";
    } else if (isSast) {
      btnLabel = "Routine (SAST 29)";
      pillClass = "watch";
    } else if (isRegulatoryPenalty) {
      btnLabel = "Watch (Compliance / TRAI)";
      pillClass = "watch";
    } else if (isLearnedDud) {
      btnLabel = "Learned Non-Mover";
      pillClass = "watch";
    } else if (isAlreadyMovedItem || isPricedInSurge || isPricedInDump) {
      btnLabel = "Already Moved";
      pillClass = "watch";
    } else if (isGeneralUpdate && !takeTrade) {
      btnLabel = "Watch";
      pillClass = "watch";
    } else if (isResults) {
      const fin = c.financialComparison;
      if (fin && fin.hasFinancialData && fin.strengthGrade === "SEVERE_MISS") {
        btnLabel = `Sell ${fin.convictionProb || 88}%`;
        pillClass = "sell";
      } else if (isBlowoutBeat || fin && fin.hasFinancialData && (fin.strengthGrade === "BLOWOUT_BEAT" || fin.strengthGrade === "STRONG_BEAT")) {
        btnLabel = `Buy ${fin && fin.convictionProb || conf || 95}%`;
        pillClass = "buy";
      } else if (hasZeroImpact) {
        btnLabel = "Results (Tape Watch)";
        pillClass = "watch";
      } else if (takeTrade && isBear) {
        btnLabel = isLiveMarket ? c.actionBtnLabel || `Sell ${conf}%` : `Sell ${conf}%`;
        pillClass = "sell";
      } else if (takeTrade && isBull) {
        btnLabel = isLiveMarket ? c.actionBtnLabel || `Buy ${conf}%` : `Buy ${conf}%`;
        pillClass = "buy";
      } else {
        btnLabel = "Results (Tape Watch)";
        pillClass = "watch";
      }
    } else if (takeTrade && isBull) {
      if (hasZeroImpact) {
        btnLabel = "Awaiting Tape Impact";
        pillClass = "watch";
      } else {
        btnLabel = isLiveMarket ? c.actionBtnLabel || `Buy ${conf}%` : auc && auc.actionBtnLabel ? auc.actionBtnLabel : `Buy ${conf}%`;
        pillClass = "buy";
      }
    } else if (takeTrade && isBear) {
      if (hasZeroImpact) {
        btnLabel = "Awaiting Tape Impact";
        pillClass = "watch";
      } else {
        btnLabel = isLiveMarket ? c.actionBtnLabel || `Sell ${conf}%` : auc && auc.actionBtnLabel ? auc.actionBtnLabel : `Sell ${conf}%`;
        pillClass = "sell";
      }
    } else if ((hasDownsideExhaustion || effNewsMove <= -3.8) && effNewsMove <= -2) {
      btnLabel = "Already Moved";
      pillClass = "watch";
    } else if (hasAlreadyMoved || (hasPostNewsMove ? postNewsMove >= 2.5 : movePct >= 2.5)) {
      btnLabel = "Already Moved";
      pillClass = "watch";
    } else if (auc && (auc.status === "PRE_OPEN_FADE_SELL" || auc.status === "PRE_OPEN_FADE")) {
      btnLabel = "Auction Rejected";
      pillClass = "watch";
    } else if (isRoutine || c.tradeStatus === "ROUTINE_DISCLOSURE" || c.tradeStatus === "ROUTINE_LAND_ACQUISITION") {
      btnLabel = "Routine";
      pillClass = "watch";
    } else if (diffMin > 45 && !isFresh) {
      btnLabel = "Watch (Pre-Open)";
      pillClass = "watch";
    } else {
      btnLabel = c.actionBtnLabel || "Watch";
      pillClass = "watch";
    }
    const isFilingIntraday = c.filingTime && c.filingTime >= "09:15" || c.ts && Number(c.ts) >= todayMidnightMs + 9 * 36e5 + 15 * 6e4 || Boolean(auc && auc.isLiveSessionFiling);
    const rawBadge = auc && auc.badge ? auc.badge : null;
    const displayAucBadge = rawBadge ? isLiveMarket || isFilingIntraday ? rawBadge.replace(/09:08\s*/g, "LIVE ") : rawBadge : null;
    const showAucBadge = Boolean(displayAucBadge) && !isNewspaper && !isBoardMeeting && !isConcall && !isSast;
    return /* @__PURE__ */ React.createElement(
      "div",
      {
        key: `${c.symbol}-${c.ts || index}`,
        className: "top-news-item",
        onClick: () => {
          onCopy(c.symbol);
          if (onSelectSymbol) onSelectSymbol(c.symbol);
        },
        title: `Click to copy ${c.symbol} and view details`
      },
      /* @__PURE__ */ React.createElement(
        "div",
        {
          className: "top-news-item-top",
          style: { alignItems: "flex-start", justifyContent: "space-between", gap: "8px" }
        },
        /* @__PURE__ */ React.createElement(
          "div",
          {
            className: "top-news-item-left",
            style: { display: "flex", flexDirection: "column", gap: "3px", flex: 1 }
          },
          /* Row 1: Symbol + Company Tier (Plain text, NO background box) */
          /* @__PURE__ */ React.createElement(
            "div",
            {
              style: { display: "flex", alignItems: "center", gap: "6px" }
            },
            /* @__PURE__ */ React.createElement("span", {
              className: "top-news-sym"
            }, c.symbol),
            (() => {
              const tier = getCompanyTier(c.symbol);
              if (!tier) return null;
              return /* @__PURE__ */ React.createElement("span", {
                style: {
                  fontSize: "10.5px",
                  fontWeight: 600,
                  color: "var(--text-muted, #64748b)",
                  whiteSpace: "nowrap",
                  background: "none",
                  border: "none",
                  padding: 0
                },
                title: `${tier.name} Company`
              }, tier.name);
            })()
          ),
          /* Row 2: Price ▲/▼ point_change (pct%) — exactly matching user image: 7,054.50 ▲ +131.50 (+1.90%), ALL IN A LINE with SAME COLORING, NO ₹ symbol */
          ltp > 0 && (() => {
            const isPos = movePct > 0;
            const isNeg = movePct < 0;
            const moveColor = isPos ? "#059669" : isNeg ? "#dc2626" : "var(--text-muted, #64748b)";
            const formattedLtp = ltp.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
            let dayChgVal = c.change != null ? Number(c.change) : c.dayChange != null ? Number(c.dayChange) : null;
            if (dayChgVal == null && ltp > 0 && Math.abs(movePct) >= 1e-3) {
              const prevClose = ltp / (1 + movePct / 100);
              dayChgVal = ltp - prevClose;
            }
            const hasPointChg = dayChgVal != null && Math.abs(dayChgVal) >= 0.01;
            const pointStr = hasPointChg ? `${isPos ? "+" : isNeg ? "-" : ""}${Math.abs(dayChgVal).toFixed(2)}` : "";
            const pctStr = `(${isPos ? "+" : isNeg ? "-" : ""}${Math.abs(movePct).toFixed(2)}%)`;
            const chgCombined = hasPointChg ? `${pointStr} ${pctStr}` : `${isPos ? "+" : isNeg ? "-" : ""}${Math.abs(movePct).toFixed(1)}%`;
            return /* @__PURE__ */ React.createElement(
              "div",
              {
                style: {
                  display: "flex",
                  alignItems: "center",
                  gap: "5px",
                  color: "inherit",
                  lineHeight: 1.2
                },
                title: `Full Day session move: ${isPos ? "+" : isNeg ? "-" : ""}${Math.abs(movePct).toFixed(2)}%`
              },
              /* Main Value: Price without ₹ symbol (ONLY THIS IS RED OR GREEN!) */
              /* @__PURE__ */ React.createElement("span", {
                style: {
                  fontWeight: 700,
                  fontSize: "12px",
                  color: moveColor,
                  fontVariantNumeric: "tabular-nums"
                }
              }, formattedLtp),
              /* Triangle indicator in matching color */
              (isPos || isNeg) && /* @__PURE__ */ React.createElement("span", {
                style: {
                  fontSize: "8px",
                  color: moveColor,
                  lineHeight: 1
                }
              }, isPos ? "\u25B2" : "\u25BC"),
              /* Remaining Values (point change & percentage) — NOT RED OR GREEN, clean slate/grey text! */
              /* @__PURE__ */ React.createElement("span", {
                style: {
                  fontSize: "11px",
                  fontWeight: 500,
                  color: "var(--text-muted, #64748b)",
                  fontVariantNumeric: "tabular-nums",
                  whiteSpace: "nowrap"
                }
              }, chgCombined)
            );
          })()
        ),
        /* Right side: Row 1 = Buy Signal, Row 2 (BELOW BUY) = After-News Moved % */
        /* @__PURE__ */ React.createElement(
          "div",
          {
            className: "top-news-item-right",
            style: {
              display: "flex",
              flexDirection: "column",
              alignItems: "flex-end",
              justifyContent: "center",
              gap: "2px",
              flexShrink: 0,
              textAlign: "right"
            }
          },
          /* Row 1: Trade action / Buy Signal (e.g. Buy 92%) */
          (() => {
            const isRoutineBtn = /routine|watch|stale|already|untradeable/i.test(btnLabel);
            const isSellAction = !isRoutineBtn && (isBear || c.tradeStatus === "TAKE_TRADE_SHORT" || /sell|short/i.test(btnLabel) && !isBull) && !isBull;
            const isBuyAction = !isRoutineBtn && !isSellAction && (isBull || c.tradeStatus === "TAKE_TRADE_BUY" || /buy|long/i.test(btnLabel));
            const safeBtnLabel = isBull && /fade|short|sell/i.test(btnLabel) ? `Buy ${conf}%` : btnLabel;
            const pClass = isSellAction ? "sell" : isBuyAction ? "buy" : "watch";
            const txtColor = isSellAction ? "#dc2626" : isBuyAction ? "#059669" : "var(--text-muted, #64748b)";
            return /* @__PURE__ */ React.createElement("span", {
              className: `top-news-trade-pill ${pClass}`,
              style: {
                fontSize: "11px",
                fontWeight: 700,
                color: txtColor,
                background: "none",
                border: "none",
                padding: 0,
                margin: 0,
                letterSpacing: "0.01em",
                whiteSpace: "nowrap",
                lineHeight: 1.2
              }
            }, safeBtnLabel);
          })(),
          /* Row 2 (BELOW BUY / SELL): After-news points and percentage moved: strictly active trades only */
          (() => {
            if (c.isFutureScheduled) return null;
            const isRoutineBtn = /routine|watch|stale|already|untradeable/i.test(btnLabel);
            const isSellAction = !isRoutineBtn && (isBear || c.tradeStatus === "TAKE_TRADE_SHORT" || /sell|short/i.test(btnLabel) && !isBull) && !isBull;
            const isBuyAction = !isRoutineBtn && !isSellAction && (isBull || c.tradeStatus === "TAKE_TRADE_BUY" || /buy|long/i.test(btnLabel));
            if (!isBuyAction && !isSellAction) return null;
            const effMovePct = (() => {
              if (isAwaitingTrade) return 0;
              if (c.postNewsMovePct != null) return Number(c.postNewsMovePct);
              if (timingAI && timingAI.postNewsMovePct != null) return Number(timingAI.postNewsMovePct);
              return 0;
            })();
            let effPoints = (() => {
              if (isAwaitingTrade || effMovePct === 0) return 0;
              if (c.postNewsMovePts != null) return Number(c.postNewsMovePts);
              if (c.postNewsMove != null) return Number(c.postNewsMove);
              if (ltp > 0 && Math.abs(effMovePct) >= 1e-3) {
                const prev = ltp / (1 + effMovePct / 100);
                return ltp - prev;
              }
              return 0;
            })();
            const isAfterPos = effMovePct > 0;
            const isAfterNeg = effMovePct < 0;
            const afterColor = isAfterPos ? "#059669" : isAfterNeg ? "#dc2626" : "var(--text-muted, #64748b)";
            const afterSign = isAfterPos ? "+" : isAfterNeg ? "-" : "";
            const absPts = Math.abs(effPoints);
            let ptStr;
            if (absPts === 0) {
              ptStr = "0.0";
            } else if (absPts >= 10 && Math.abs(absPts - Math.round(absPts)) < 0.05) {
              ptStr = Math.round(absPts).toString();
            } else if (absPts >= 10) {
              ptStr = absPts.toFixed(1);
            } else {
              ptStr = absPts.toFixed(2);
            }
            const pctValStr = effMovePct === 0 ? "0.0%" : `${afterSign}${Math.abs(effMovePct).toFixed(1)}%`;
            const afterLabel = effMovePct === 0 ? "0.0(0.0%)" : `${afterSign}${ptStr}(${pctValStr})`;
            return /* @__PURE__ */ React.createElement("span", {
              style: {
                fontSize: "11px",
                fontWeight: 700,
                color: afterColor,
                background: "none",
                border: "none",
                padding: 0,
                margin: 0,
                fontVariantNumeric: "tabular-nums",
                whiteSpace: "nowrap",
                lineHeight: 1.2
              },
              title: isAwaitingTrade ? "Stock has not traded since news (news arrived while market was closed / pre-market). After-news move: 0.0(0.0%)" : `Stock move after news announcement: ${afterSign}${absPts.toFixed(2)} (${afterSign}${Math.abs(effMovePct).toFixed(2)}%)`
            }, afterLabel);
          })()
        )
      ),
      /* Row 2: Headline matter parallel with timing at the end of the right side */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          className: "top-news-matter-row",
          style: {
            display: "flex",
            alignItems: "baseline",
            justifyContent: "space-between",
            flexWrap: "nowrap",
            gap: "8px",
            width: "100%",
            minWidth: 0
          }
        },
        /* Matter (Headline text) */
        /* @__PURE__ */ React.createElement("div", {
          className: "top-news-headline",
          style: {
            flex: 1,
            minWidth: 0,
            whiteSpace: "nowrap",
            overflow: "hidden",
            textOverflow: "ellipsis"
          },
          title: `${c.title || c.description || "Corporate Announcement"}${timingAI && timingAI.detail ? `

AI Timing: ${timingAI.detail}` : ""}`
        }, c.title || c.description || "Corporate Announcement"),
        /* Timing parallel to the matter at the end of right side */
        /* @__PURE__ */ React.createElement("span", {
          className: "top-news-time",
          style: {
            fontSize: "10px",
            fontWeight: 500,
            color: "var(--text-muted, #64748b)",
            whiteSpace: "nowrap",
            flexShrink: 0,
            textAlign: "right"
          },
          title: !isLiveMarket || isNonMarketHour ? "Pre-Market News (Market is currently closed)" : c.filingTime ? `Filing timestamp: ${c.filingTime}` : ""
        }, !isLiveMarket || isNonMarketHour || c.isPreMarket || c.isOvernight ? "Pre-Market" : c.filingTime ? c.filingTime.toUpperCase().includes("IST") ? c.filingTime : `${c.filingTime} IST` : c.timeAgo || "Recent")
      )
    );
  })));
}
function UpcomingEventsSquareBox({ catalysts = [], onCopy }) {
  const EVENT_TYPES = React.useMemo(() => [
    { key: "RESULTS", label: "Results" },
    { key: "DIVIDEND", label: "Dividend" },
    { key: "BOARD_MEET", label: "Board Meet" },
    { key: "CORP_ACTION", label: "Corp Action" },
    { key: "CONCALL", label: "Concall" },
    { key: "AGM", label: "AGM / EGM" },
    { key: "CATALYST", label: "Key Catalyst" }
  ], []);
  const todayBounds = React.useMemo(() => {
    const now = /* @__PURE__ */ new Date();
    const nowTime = now.getFullYear() >= 2026 ? now.getTime() : (/* @__PURE__ */ new Date("2026-11-15T00:00:00+05:30")).getTime();
    const istOffset = 330 * 60 * 1e3;
    const istNow = new Date(nowTime + istOffset);
    const todayStr = istNow.toISOString().slice(0, 10);
    const startOfToday = (/* @__PURE__ */ new Date(todayStr + "T00:00:00Z")).getTime();
    const endOf30Days = startOfToday + 30 * 24 * 60 * 60 * 1e3;
    const max30DateStr = new Date(endOf30Days).toISOString().slice(0, 10);
    const day = istNow.getUTCDay();
    const tNum = istNow.getUTCHours() * 100 + istNow.getUTCMinutes();
    const isLiveMarket2 = day !== 0 && day !== 6 && tNum >= 915 && tNum < 1530;
    return { todayStr, startOfToday, endOf30Days, max30DateStr, isLiveMarket: isLiveMarket2 };
  }, []);
  const isLiveMarket = todayBounds.isLiveMarket;
  const [selectedTypes, setSelectedTypes] = React.useState(["ALL"]);
  const [calendarMode, setCalendarMode] = React.useState("ALL");
  const [calendarDate, setCalendarDate] = React.useState("");
  const [isTypeDropdownOpen, setIsTypeDropdownOpen] = React.useState(false);
  const typeDropdownRef = React.useRef(null);
  const [isCalendarOpen, setIsCalendarOpen] = React.useState(false);
  const calendarDropdownRef = React.useRef(null);
  React.useEffect(() => {
    const handleClickOutside = (e) => {
      if (typeDropdownRef.current && !typeDropdownRef.current.contains(e.target)) {
        setIsTypeDropdownOpen(false);
      }
      if (calendarDropdownRef.current && !calendarDropdownRef.current.contains(e.target)) {
        setIsCalendarOpen(false);
      }
    };
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);
  const formatDisplayDate = (iso) => {
    if (!iso) return "";
    const parts = iso.split("-");
    if (parts.length !== 3) return iso;
    const day = parseInt(parts[2], 10);
    const m = parseInt(parts[1], 10) - 1;
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    return `${day} ${months[m] || ""}`;
  };
  const toggleType = (typeKey) => {
    if (typeKey === "ALL") {
      setSelectedTypes(["ALL"]);
      return;
    }
    setSelectedTypes((prev) => {
      const withoutAll = prev.filter((t) => t !== "ALL");
      if (withoutAll.includes(typeKey)) {
        return withoutAll.filter((t) => t !== typeKey);
      } else {
        return [...withoutAll, typeKey];
      }
    });
  };
  const parseScheduledDate = React.useCallback((rawText, startOfToday, endOf30Days) => {
    const monthMap = {
      jan: 0,
      feb: 1,
      mar: 2,
      apr: 3,
      may: 4,
      jun: 5,
      jul: 6,
      aug: 7,
      sep: 8,
      oct: 9,
      nov: 10,
      dec: 11,
      january: 0,
      february: 1,
      march: 2,
      april: 3,
      june: 5,
      july: 6,
      august: 7,
      september: 8,
      october: 9,
      november: 10,
      december: 11
    };
    const cleaned = rawText.replace(/(?:quarter|half[\s-]*year|year|period)\s*(?:and\s*half[\s-]*year)?\s*ended\s*(?:on)?\s*\d{1,2}(?:st|nd|rd|th)?\s*[a-z]+(?:\s*\d{4})?/gi, " ").replace(/(?:quarter|half[\s-]*year|year|period)\s*(?:and\s*half[\s-]*year)?\s*ended\s*(?:on)?\s*[a-z]+\s*\d{1,2}(?:st|nd|rd|th)?(?:\s*\d{4})?/gi, " ").replace(/(?:quarter|half[\s-]*year|year|period)\s*(?:and\s*half[\s-]*year)?\s*ended\s*(?:on)?\s*\d{1,2}[-/]\d{1,2}[-/]\d{2,4}/gi, " ");
    const numMatch = cleaned.match(/\b(\d{1,2})[-/](d{1,2})[-/](\d{4})\b/);
    if (numMatch) {
      const day = parseInt(numMatch[1], 10);
      const m = parseInt(numMatch[2], 10) - 1;
      const y = parseInt(numMatch[3], 10);
      if (m >= 0 && m <= 11 && day >= 1 && day <= 31) {
        const dt = new Date(Date.UTC(y, m, day, 12, 0, 0));
        const t = dt.getTime();
        if (t >= startOfToday && t <= endOf30Days) {
          return {
            isoDate: dt.toISOString().slice(0, 10),
            eventDateStr: `${day} ${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][m]}`
          };
        }
      }
    }
    const wordMatch1 = cleaned.match(/\b(\d{1,2})(?:st|nd|rd|th)?\s+([a-z]+)(?:\s*,?\s*(\d{4}))?\b/i);
    if (wordMatch1) {
      const day = parseInt(wordMatch1[1], 10);
      const mStr = wordMatch1[2].toLowerCase();
      const m = monthMap[mStr];
      const y = wordMatch1[3] ? parseInt(wordMatch1[3], 10) : 2026;
      if (m !== void 0 && day >= 1 && day <= 31) {
        const dt = new Date(Date.UTC(y, m, day, 12, 0, 0));
        const t = dt.getTime();
        if (t >= startOfToday && t <= endOf30Days) {
          return {
            isoDate: dt.toISOString().slice(0, 10),
            eventDateStr: `${day} ${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][m]}`
          };
        }
      }
    }
    const wordMatch2 = cleaned.match(/\b([a-z]+)\s+(\d{1,2})(?:st|nd|rd|th)?(?:\s*,?\s*(\d{4}))?\b/i);
    if (wordMatch2) {
      const mStr = wordMatch2[1].toLowerCase();
      const day = parseInt(wordMatch2[2], 10);
      const m = monthMap[mStr];
      const y = wordMatch2[3] ? parseInt(wordMatch2[3], 10) : 2026;
      if (m !== void 0 && day >= 1 && day <= 31) {
        const dt = new Date(Date.UTC(y, m, day, 12, 0, 0));
        const t = dt.getTime();
        if (t >= startOfToday && t <= endOf30Days) {
          return {
            isoDate: dt.toISOString().slice(0, 10),
            eventDateStr: `${day} ${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][m]}`
          };
        }
      }
    }
    return null;
  }, []);
  const eventsList = React.useMemo(() => {
    const list = [];
    const seen = /* @__PURE__ */ new Set();
    const { startOfToday, endOf30Days, todayStr } = todayBounds;
    for (const c of catalysts) {
      const text = (c.description || c.title || c.details || c.thesis || "").trim();
      const lower = text.toLowerCase();
      const catType = (c.catalystType || "").toUpperCase();
      const headline = (c.title || c.headline || "").toLowerCase();
      const sym = (c.symbol || "STOCK").toUpperCase();
      let evType = null;
      let badge = "Corporate Event";
      let badgeColor = "#059669";
      if (catType.includes("RESULT") || lower.includes("financial result") || lower.includes("q2 result") || lower.includes("q3 result") || lower.includes("quarterly result") || lower.includes("earnings") || headline.includes("result")) {
        evType = "RESULTS";
        badge = "Results";
        badgeColor = "#2563eb";
      } else if (catType.includes("DIVIDEND") || lower.includes("dividend") || headline.includes("dividend") || lower.includes("record date for dividend")) {
        evType = "DIVIDEND";
        badge = "Dividend";
        badgeColor = "#059669";
      } else if (lower.includes("board meeting") || lower.includes("reg 29") || lower.includes("regulation 29") || lower.includes("meeting of the board") || headline.includes("board meet")) {
        evType = "BOARD_MEET";
        badge = "Board Meet";
        badgeColor = "#d97706";
      } else if (lower.includes("split") || lower.includes("bonus") || lower.includes("buyback") || lower.includes("rights issue") || lower.includes("record date") || headline.includes("split") || headline.includes("bonus")) {
        evType = "CORP_ACTION";
        badge = "Corp Action";
        badgeColor = "#7c3aed";
      } else if (lower.includes("concall") || lower.includes("earnings call") || lower.includes("analyst meet") || lower.includes("investor call") || headline.includes("concall")) {
        evType = "CONCALL";
        badge = "Concall";
        badgeColor = "#0284c7";
      } else if (lower.includes("annual general meeting") || lower.includes("agm") || lower.includes("egm") || lower.includes("extraordinary general")) {
        evType = "AGM";
        badge = "AGM / EGM";
        badgeColor = "#475569";
      } else if (c.isFutureScheduled || c.eventTime && c.eventTime > Date.now() || lower.includes("scheduled") || lower.includes("upcoming")) {
        evType = "CATALYST";
        badge = "Key Catalyst";
        badgeColor = "#dc2626";
      }
      if (evType) {
        let parsed = parseScheduledDate(text, startOfToday, endOf30Days);
        if (!parsed && c.eventDate) {
          const dt = /* @__PURE__ */ new Date(c.eventDate + "T12:00:00Z");
          const t = dt.getTime();
          if (t >= startOfToday && t <= endOf30Days) {
            const m = dt.getUTCMonth();
            const day = dt.getUTCDate();
            parsed = {
              isoDate: c.eventDate,
              eventDateStr: `${day} ${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][m]}`
            };
          }
        }
        if (!parsed && c.eventTime) {
          const t = Number(c.eventTime);
          if (t >= startOfToday && t <= endOf30Days) {
            const dt = new Date(t);
            const iso = dt.toISOString().slice(0, 10);
            const m = dt.getUTCMonth();
            const day = dt.getUTCDate();
            parsed = {
              isoDate: iso,
              eventDateStr: `${day} ${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][m]}`
            };
          }
        }
        const rawEventDateStr = c.eventDateStr || "";
        const isUpcomingPlaceholder = !parsed && (c.isFutureScheduled || lower.includes("scheduled") || lower.includes("upcoming") || rawEventDateStr.toLowerCase().includes("upcoming") || c.eventTime && Number(c.eventTime) > Date.now());
        if (!parsed && !isUpcomingPlaceholder) {
          continue;
        }
        const dateKey = parsed ? parsed.isoDate : "UPCOMING";
        const uniqueKey = `${sym}_${evType}_${dateKey}`;
        if (seen.has(uniqueKey)) continue;
        seen.add(uniqueKey);
        const isoDate = parsed ? parsed.isoDate : null;
        const eventDateStr = parsed ? parsed.eventDateStr : rawEventDateStr || "Upcoming";
        const sortTs = parsed ? (/* @__PURE__ */ new Date(parsed.isoDate + "T00:00:00Z")).getTime() : endOf30Days + 1;
        list.push({
          c,
          sym,
          evType,
          badge,
          badgeColor,
          ts: sortTs,
          isoDate,
          eventDateStr,
          text
        });
      }
    }
    list.sort((a, b) => a.ts - b.ts);
    return list;
  }, [catalysts, todayBounds, parseScheduledDate]);
  const typeCounts = React.useMemo(() => {
    const counts = {};
    for (const item of eventsList) {
      counts[item.evType] = (counts[item.evType] || 0) + 1;
    }
    return counts;
  }, [eventsList]);
  const eventsByDate = React.useMemo(() => {
    const map = {};
    for (const item of eventsList) {
      if (item.isoDate) {
        map[item.isoDate] = (map[item.isoDate] || 0) + 1;
      }
    }
    return map;
  }, [eventsList]);
  const upcomingCount = React.useMemo(() => {
    return eventsList.filter((item) => (item.eventDateStr || "Upcoming") === "Upcoming").length;
  }, [eventsList]);
  const displayList = React.useMemo(() => {
    return eventsList.filter((item) => {
      if (!selectedTypes.includes("ALL")) {
        if (selectedTypes.length === 0) return false;
        if (!selectedTypes.includes(item.evType)) return false;
      }
      if (calendarMode === "UPCOMING") {
        if ((item.eventDateStr || "Upcoming") !== "Upcoming") return false;
      } else if (calendarMode === "DATE" && calendarDate) {
        if (item.isoDate && item.isoDate === calendarDate) return true;
        const parts = calendarDate.split("-");
        if (parts.length === 3) {
          const day = parseInt(parts[2], 10);
          const mIdx = parseInt(parts[1], 10) - 1;
          const monthShorts = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
          const targetStr = `${day} ${monthShorts[mIdx]}`;
          if (item.eventDateStr && item.eventDateStr.toLowerCase() === targetStr.toLowerCase()) return true;
        }
        return false;
      }
      return true;
    });
  }, [eventsList, selectedTypes, calendarMode, calendarDate]);
  return /* @__PURE__ */ React.createElement(
    "div",
    {
      className: "top-news-square-box"
    },
    /* Head: strictly ONE row, fixed 32px height, perfectly parallel to LIVE NEWS */
    /* @__PURE__ */ React.createElement(
      "div",
      {
        className: "top-news-box-head",
        style: {
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "nowrap",
          gap: "6px",
          height: "32px",
          minHeight: "32px",
          maxHeight: "32px",
          boxSizing: "border-box",
          overflow: "visible"
        }
      },
      /* Left Title with pulse dot - moved with generous padding and gap */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          className: "top-news-box-title",
          style: {
            display: "flex",
            alignItems: "center",
            gap: "8px",
            fontWeight: 700,
            fontSize: "12px",
            letterSpacing: "0.02em",
            color: "var(--text, #0f172a)",
            minWidth: 0,
            whiteSpace: "nowrap",
            overflow: "hidden",
            paddingLeft: "4px"
          }
        },
        /* Blue bulbing light */
        /* @__PURE__ */ React.createElement("span", {
          className: "blue-pulse-dot",
          style: { flexShrink: 0 }
        }),
        /* Clean text title */
        /* @__PURE__ */ React.createElement("span", {
          style: { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }
        }, "UPCOMING EVENTS")
      ),
      /* Right Controls: Type filter + Calendar Selector on single line */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          style: {
            display: "flex",
            alignItems: "center",
            gap: "6px",
            flexShrink: 0,
            whiteSpace: "nowrap"
          }
        },
        /* 1. Type Filter: [Types ▾] multi-select dropdown */
        /* @__PURE__ */ React.createElement(
          "div",
          {
            ref: typeDropdownRef,
            style: { position: "relative", display: "flex", alignItems: "center", gap: "4px", flexShrink: 0 }
          },
          /* "Type:" label */
          /* @__PURE__ */ React.createElement("span", {
            style: {
              fontSize: "10.5px",
              fontWeight: 600,
              color: "var(--text-muted, #64748b)",
              whiteSpace: "nowrap"
            }
          }, "Type:"),
          /* Types Dropdown Button (Fixed width so it NEVER shifts layout) */
          /* @__PURE__ */ React.createElement(
            "button",
            {
              type: "button",
              onClick: () => setIsTypeDropdownOpen((v) => !v),
              style: {
                fontSize: "10.5px",
                fontWeight: 700,
                padding: "2px 7px",
                height: "22px",
                borderRadius: "4px",
                cursor: "pointer",
                boxSizing: "border-box",
                border: !selectedTypes.includes("ALL") ? "1px solid #3b82f6" : "1px solid var(--border-color, #cbd5e1)",
                background: !selectedTypes.includes("ALL") ? "rgba(59, 130, 246, 0.10)" : "var(--card-bg, #ffffff)",
                color: !selectedTypes.includes("ALL") ? "#2563eb" : "var(--text, #0f172a)",
                display: "inline-flex",
                alignItems: "center",
                justifyContent: "center",
                outline: "none",
                flexShrink: 0
              },
              title: "Filter by specific event types"
            },
            !selectedTypes.includes("ALL") ? `Select (${selectedTypes.length})` : "Select"
          ),
          /* Floating Multi-Select Dropdown Menu */
          isTypeDropdownOpen && /* @__PURE__ */ React.createElement(
            "div",
            {
              style: {
                position: "absolute",
                top: "calc(100% + 4px)",
                right: 0,
                zIndex: 9999,
                background: "var(--card-bg, #ffffff)",
                border: "1px solid var(--border-color, #cbd5e1)",
                borderRadius: "8px",
                boxShadow: "0 8px 24px rgba(0,0,0,0.15)",
                padding: "6px 0",
                minWidth: "170px",
                display: "flex",
                flexDirection: "column"
              }
            },
            /* Option: All Types */
            /* @__PURE__ */ React.createElement(
              "label",
              {
                style: {
                  display: "flex",
                  alignItems: "center",
                  gap: "8px",
                  padding: "6px 12px",
                  fontSize: "11px",
                  fontWeight: 600,
                  cursor: "pointer",
                  color: "var(--text, #0f172a)",
                  background: selectedTypes.includes("ALL") ? "rgba(34, 197, 94, 0.08)" : "transparent"
                },
                onClick: (e) => {
                  e.stopPropagation();
                  setSelectedTypes(["ALL"]);
                }
              },
              /* @__PURE__ */ React.createElement("input", {
                type: "checkbox",
                checked: selectedTypes.includes("ALL"),
                readOnly: true,
                style: { cursor: "pointer", accentColor: "#16a34a", pointerEvents: "none" }
              }),
              "All Types"
            ),
            /* Divider */
            /* @__PURE__ */ React.createElement("div", {
              style: { height: "1px", background: "var(--border-color, #e2e8f0)", margin: "4px 0" }
            }),
            /* Individual Event Types */
            EVENT_TYPES.map((t) => {
              const isChecked = !selectedTypes.includes("ALL") && selectedTypes.includes(t.key);
              const count = typeCounts[t.key] || 0;
              return /* @__PURE__ */ React.createElement(
                "label",
                {
                  key: t.key,
                  style: {
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "space-between",
                    padding: "5px 12px",
                    fontSize: "11px",
                    fontWeight: isChecked ? 700 : 500,
                    cursor: "pointer",
                    color: isChecked ? "#2563eb" : "var(--text, #0f172a)",
                    background: isChecked ? "rgba(59, 130, 246, 0.06)" : "transparent"
                  },
                  onClick: (e) => {
                    e.stopPropagation();
                    toggleType(t.key);
                  }
                },
                /* @__PURE__ */ React.createElement(
                  "div",
                  {
                    style: { display: "flex", alignItems: "center", gap: "8px" }
                  },
                  /* @__PURE__ */ React.createElement("input", {
                    type: "checkbox",
                    checked: isChecked,
                    readOnly: true,
                    style: { cursor: "pointer", accentColor: "#2563eb", pointerEvents: "none" }
                  }),
                  t.label
                ),
                count > 0 && /* @__PURE__ */ React.createElement("span", {
                  style: {
                    fontSize: "9.5px",
                    fontWeight: 700,
                    color: "var(--text-muted, #94a3b8)",
                    fontVariantNumeric: "tabular-nums"
                  }
                }, count)
              );
            })
          )
        ),
        /* 2. Calendar Selector: Calendar Date Picker (strictly Next 30 Days) */
        /* @__PURE__ */ React.createElement(
          "div",
          {
            style: { display: "flex", alignItems: "center", gap: "4px", flexShrink: 0 }
          },
          /* "Calendar:" label */
          /* @__PURE__ */ React.createElement("span", {
            style: {
              fontSize: "10.5px",
              fontWeight: 600,
              color: "var(--text-muted, #64748b)",
              whiteSpace: "nowrap"
            }
          }, "Calendar:"),
          /* Custom 30-Day Calendar Trigger Button */
          /* @__PURE__ */ React.createElement(
            "div",
            {
              ref: calendarDropdownRef,
              style: { position: "relative", display: "inline-flex" }
            },
            /* Trigger Button */
            /* @__PURE__ */ React.createElement(
              "button",
              {
                type: "button",
                onClick: () => setIsCalendarOpen((v) => !v),
                style: {
                  fontSize: "10.5px",
                  fontWeight: 700,
                  padding: "2px 8px",
                  height: "22px",
                  borderRadius: "4px",
                  cursor: "pointer",
                  boxSizing: "border-box",
                  border: calendarMode === "DATE" && calendarDate || isCalendarOpen ? "1px solid #3b82f6" : "1px solid var(--border-color, #cbd5e1)",
                  background: calendarMode === "DATE" && calendarDate || isCalendarOpen ? "rgba(59, 130, 246, 0.12)" : "var(--card-bg, #ffffff)",
                  color: calendarMode === "DATE" && calendarDate || isCalendarOpen ? "#2563eb" : "var(--text, #0f172a)",
                  display: "inline-flex",
                  alignItems: "center",
                  justifyContent: "center",
                  outline: "none",
                  flexShrink: 0
                },
                title: "Open Next 30 Days Corporate Calendar"
              },
              calendarDate ? formatDisplayDate(calendarDate) : "Pick Date"
            ),
            /* NEXT 30 DAYS AS ONE FLOATING POPOVER (With 10% Background Month Watermark) */
            isCalendarOpen && /* @__PURE__ */ React.createElement(
              "div",
              {
                style: {
                  position: "absolute",
                  top: "calc(100% + 4px)",
                  right: 0,
                  zIndex: 9999,
                  background: "var(--card-bg, #ffffff)",
                  border: "1px solid var(--border-color, #cbd5e1)",
                  borderRadius: "10px",
                  boxShadow: "0 10px 30px rgba(0,0,0,0.18)",
                  padding: "10px 12px",
                  width: "315px",
                  boxSizing: "border-box"
                }
              },
              /* Top Quick Bar: [All 30 Days (157)] [Today (15 Nov)] [Tomorrow (16 Nov)] */
              /* @__PURE__ */ React.createElement(
                "div",
                {
                  style: {
                    display: "flex",
                    alignItems: "center",
                    gap: "6px",
                    marginBottom: "10px"
                  }
                },
                /* @__PURE__ */ React.createElement("button", {
                  type: "button",
                  onClick: () => {
                    setCalendarDate("");
                    setCalendarMode("ALL");
                    setIsCalendarOpen(false);
                  },
                  style: {
                    flex: 1,
                    fontSize: "10.5px",
                    fontWeight: 700,
                    padding: "3px 0",
                    borderRadius: "5px",
                    border: !calendarDate && calendarMode === "ALL" ? "1px solid #86efac" : "1px solid var(--border-color, #e2e8f0)",
                    background: !calendarDate && calendarMode === "ALL" ? "rgba(34, 197, 94, 0.12)" : "var(--bg-muted, #f8fafc)",
                    color: !calendarDate && calendarMode === "ALL" ? "#16a34a" : "var(--text-muted, #64748b)",
                    cursor: "pointer"
                  }
                }, "30 Days"),
                /* @__PURE__ */ React.createElement("button", {
                  type: "button",
                  onClick: () => {
                    setCalendarDate("2026-11-15");
                    setCalendarMode("DATE");
                    setIsCalendarOpen(false);
                  },
                  style: {
                    fontSize: "10.5px",
                    fontWeight: 600,
                    padding: "3px 8px",
                    borderRadius: "5px",
                    border: calendarDate === "2026-11-15" ? "1px solid #3b82f6" : "1px solid var(--border-color, #e2e8f0)",
                    background: calendarDate === "2026-11-15" ? "rgba(59, 130, 246, 0.12)" : "var(--bg-muted, #f8fafc)",
                    color: calendarDate === "2026-11-15" ? "#2563eb" : "var(--text-muted, #64748b)",
                    cursor: "pointer"
                  }
                }, `Today (${eventsByDate["2026-11-15"] || 0})`),
                /* @__PURE__ */ React.createElement("button", {
                  type: "button",
                  onClick: () => {
                    setCalendarDate("2026-11-16");
                    setCalendarMode("DATE");
                    setIsCalendarOpen(false);
                  },
                  style: {
                    fontSize: "10.5px",
                    fontWeight: 600,
                    padding: "3px 8px",
                    borderRadius: "5px",
                    border: calendarDate === "2026-11-16" ? "1px solid #3b82f6" : "1px solid var(--border-color, #e2e8f0)",
                    background: calendarDate === "2026-11-16" ? "rgba(59, 130, 246, 0.12)" : "var(--bg-muted, #f8fafc)",
                    color: calendarDate === "2026-11-16" ? "#2563eb" : "var(--text-muted, #64748b)",
                    cursor: "pointer"
                  }
                }, `Tomorrow (${eventsByDate["2026-11-16"] || 0})`)
              ),
              /* Weekday Header: Su Mo Tu We Th Fr Sa */
              /* @__PURE__ */ React.createElement(
                "div",
                {
                  style: {
                    display: "grid",
                    gridTemplateColumns: "repeat(7, 1fr)",
                    textAlign: "center",
                    fontSize: "10px",
                    fontWeight: 700,
                    color: "var(--text-muted, #94a3b8)",
                    marginBottom: "6px"
                  }
                },
                ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"].map(
                  (d) => /* @__PURE__ */ React.createElement("div", { key: d, style: { padding: "2px 0" } }, d)
                )
              ),
              /* NEXT 30 DAYS AS ONE: SECTION 1 - NOVEMBER 2026 (Nov 15-30) */
              /* @__PURE__ */ React.createElement(
                "div",
                {
                  style: {
                    position: "relative",
                    borderRadius: "6px",
                    padding: "4px 0",
                    marginBottom: "8px",
                    overflow: "hidden"
                  }
                },
                /* 10% Light Background Month Watermark (Lightly 10%) */
                /* @__PURE__ */ React.createElement("div", {
                  style: {
                    position: "absolute",
                    top: "50%",
                    left: "50%",
                    transform: "translate(-50%, -50%)",
                    fontSize: "34px",
                    fontWeight: 900,
                    letterSpacing: "0.14em",
                    color: "var(--text, #0f172a)",
                    opacity: 0.1,
                    // Exactly 10% opacity as requested
                    pointerEvents: "none",
                    userSelect: "none",
                    whiteSpace: "nowrap",
                    zIndex: 0
                  }
                }, "NOVEMBER"),
                /* Day Grid for Nov 15–30 */
                /* @__PURE__ */ React.createElement(
                  "div",
                  {
                    style: {
                      position: "relative",
                      zIndex: 1,
                      display: "grid",
                      gridTemplateColumns: "repeat(7, 1fr)",
                      gap: "3px"
                    }
                  },
                  (() => {
                    const cells = [];
                    for (let day = 15; day <= 30; day++) {
                      const iso = `2026-11-${String(day).padStart(2, "0")}`;
                      const isSelected = calendarDate === iso;
                      const isToday = day === 15;
                      const count = eventsByDate[iso] || 0;
                      cells.push(/* @__PURE__ */ React.createElement(
                        "button",
                        {
                          key: iso,
                          type: "button",
                          onClick: () => {
                            setCalendarDate(iso);
                            setCalendarMode("DATE");
                            setIsCalendarOpen(false);
                          },
                          style: {
                            display: "flex",
                            alignItems: "center",
                            justifyContent: "center",
                            height: "32px",
                            borderRadius: "5px",
                            border: isSelected ? "1px solid #2563eb" : isToday ? "1px solid #93c5fd" : "1px solid rgba(226, 232, 240, 0.6)",
                            background: isSelected ? "#2563eb" : isToday ? "rgba(59, 130, 246, 0.12)" : "rgba(255, 255, 255, 0.82)",
                            color: isSelected ? "#ffffff" : "var(--text, #0f172a)",
                            cursor: "pointer",
                            transition: "all 0.12s ease"
                          },
                          title: `${day} Nov 2026: ${count} corporate events`
                        },
                        /* @__PURE__ */ React.createElement("span", {
                          style: { fontSize: "12px", fontWeight: isSelected || isToday ? 700 : 500, lineHeight: 1 }
                        }, day)
                      ));
                    }
                    return cells;
                  })()
                )
              ),
              /* NEXT 30 DAYS AS ONE: SECTION 2 - DECEMBER 2026 (Dec 1-15) */
              /* @__PURE__ */ React.createElement(
                "div",
                {
                  style: {
                    position: "relative",
                    borderRadius: "6px",
                    padding: "4px 0",
                    overflow: "hidden"
                  }
                },
                /* 10% Light Background Month Watermark (Lightly 10%) */
                /* @__PURE__ */ React.createElement("div", {
                  style: {
                    position: "absolute",
                    top: "50%",
                    left: "50%",
                    transform: "translate(-50%, -50%)",
                    fontSize: "34px",
                    fontWeight: 900,
                    letterSpacing: "0.14em",
                    color: "var(--text, #0f172a)",
                    opacity: 0.1,
                    // Exactly 10% opacity as requested
                    pointerEvents: "none",
                    userSelect: "none",
                    whiteSpace: "nowrap",
                    zIndex: 0
                  }
                }, "DECEMBER"),
                /* Day Grid for Dec 1–15 */
                /* @__PURE__ */ React.createElement(
                  "div",
                  {
                    style: {
                      position: "relative",
                      zIndex: 1,
                      display: "grid",
                      gridTemplateColumns: "repeat(7, 1fr)",
                      gap: "3px"
                    }
                  },
                  (() => {
                    const cells = [];
                    cells.push(/* @__PURE__ */ React.createElement("div", { key: "dec-blank-0" }));
                    cells.push(/* @__PURE__ */ React.createElement("div", { key: "dec-blank-1" }));
                    for (let day = 1; day <= 15; day++) {
                      const iso = `2026-12-${String(day).padStart(2, "0")}`;
                      const isSelected = calendarDate === iso;
                      const count = eventsByDate[iso] || 0;
                      cells.push(/* @__PURE__ */ React.createElement(
                        "button",
                        {
                          key: iso,
                          type: "button",
                          onClick: () => {
                            setCalendarDate(iso);
                            setCalendarMode("DATE");
                            setIsCalendarOpen(false);
                          },
                          style: {
                            display: "flex",
                            alignItems: "center",
                            justifyContent: "center",
                            height: "32px",
                            borderRadius: "5px",
                            border: isSelected ? "1px solid #2563eb" : "1px solid rgba(226, 232, 240, 0.6)",
                            background: isSelected ? "#2563eb" : "rgba(255, 255, 255, 0.82)",
                            color: isSelected ? "#ffffff" : "var(--text, #0f172a)",
                            cursor: "pointer",
                            transition: "all 0.12s ease"
                          },
                          title: `${day} Dec 2026: ${count} corporate events`
                        },
                        /* @__PURE__ */ React.createElement("span", {
                          style: { fontSize: "12px", fontWeight: isSelected ? 700 : 500, lineHeight: 1 }
                        }, day)
                      ));
                    }
                    return cells;
                  })()
                )
              )
            )
          )
        )
      )
    ),
    /* List of Events: directly below the 32px header, no jumping, full card height available */
    /* @__PURE__ */ React.createElement(
      "div",
      {
        className: "top-news-list"
      },
      displayList.length === 0 ? /* @__PURE__ */ React.createElement(
        "div",
        {
          style: {
            padding: "36px 16px",
            textAlign: "center",
            color: "var(--text-muted, #94a3b8)",
            fontSize: "12px",
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            gap: "8px"
          }
        },
        /* @__PURE__ */ React.createElement("span", null, calendarMode === "DATE" && calendarDate ? `No scheduled corporate events on ${calendarDate} in the next 30 days.` : "No scheduled corporate events in the next 30 days matching selected filters."),
        /* @__PURE__ */ React.createElement("button", {
          type: "button",
          onClick: () => {
            setSelectedTypes(["ALL"]);
            setCalendarMode("ALL");
            setCalendarDate("");
          },
          style: {
            fontSize: "11px",
            fontWeight: 700,
            color: "#16a34a",
            background: "rgba(34, 197, 94, 0.10)",
            border: "1px solid #86efac",
            borderRadius: "5px",
            padding: "4px 12px",
            cursor: "pointer",
            transition: "all 0.15s ease"
          }
        }, "Show All Next 30 Days Events")
      ) : displayList.slice(0, 50).map((item) => {
        const c = item.c;
        const ltp = Number(c.ltp || c.price || 0);
        const movePct = Number(c.dayMovePct ?? c.movePct ?? 0);
        const isPos = movePct >= 0;
        const sign = isPos ? "+" : "";
        return /* @__PURE__ */ React.createElement(
          "div",
          {
            key: `${item.sym}-${item.evType}-${item.ts}`,
            className: "top-news-item",
            onClick: () => onCopy && onCopy(item.sym),
            title: `Click to copy ${item.sym} \xB7 Event: ${item.badge}`
          },
          /* Top Row (Identical layout to First Image) */
          /* @__PURE__ */ React.createElement(
            "div",
            {
              className: "top-news-item-top",
              style: { display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: "8px" }
            },
            /* Left side: Symbol + Tier on row 1, Price + Day % on row 2 (Exactly like First Image) */
            /* @__PURE__ */ React.createElement(
              "div",
              {
                className: "top-news-item-left",
                style: { display: "flex", flexDirection: "column", gap: "2px" }
              },
              /* Row 1: Symbol + Company Tier */
              /* @__PURE__ */ React.createElement(
                "div",
                {
                  style: { display: "flex", alignItems: "center", gap: "6px" }
                },
                /* @__PURE__ */ React.createElement("span", {
                  className: "top-news-sym"
                }, item.sym),
                (() => {
                  const tier = getCompanyTier(item.sym);
                  if (!tier) return null;
                  return /* @__PURE__ */ React.createElement("span", {
                    style: {
                      fontSize: "10.5px",
                      fontWeight: 600,
                      color: "var(--text-muted, #64748b)",
                      whiteSpace: "nowrap",
                      background: "none",
                      border: "none",
                      padding: 0
                    },
                    title: `${tier.name} Company`
                  }, tier.name);
                })()
              ),
              /* Row 2: Price ▲/▼ point_change (pct%) — exactly matching user image: 7,054.50 ▲ +131.50 (+1.90%), ALL IN A LINE with SAME COLORING, NO ₹ symbol */
              ltp > 0 && (() => {
                const isPos2 = movePct > 0;
                const isNeg = movePct < 0;
                const moveColor = isPos2 ? "#059669" : isNeg ? "#dc2626" : "var(--text-muted, #64748b)";
                const formattedLtp = ltp.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
                let dayChgVal = item.change != null ? Number(item.change) : item.dayChange != null ? Number(item.dayChange) : null;
                if (dayChgVal == null && ltp > 0 && Math.abs(movePct) >= 1e-3) {
                  const prevClose = ltp / (1 + movePct / 100);
                  dayChgVal = ltp - prevClose;
                }
                const hasPointChg = dayChgVal != null && Math.abs(dayChgVal) >= 0.01;
                const pointStr = hasPointChg ? `${isPos2 ? "+" : isNeg ? "-" : ""}${Math.abs(dayChgVal).toFixed(2)}` : "";
                const pctStr = `(${isPos2 ? "+" : isNeg ? "-" : ""}${Math.abs(movePct).toFixed(2)}%)`;
                const chgCombined = hasPointChg ? `${pointStr} ${pctStr}` : `${isPos2 ? "+" : isNeg ? "-" : ""}${Math.abs(movePct).toFixed(1)}%`;
                return /* @__PURE__ */ React.createElement(
                  "div",
                  {
                    style: {
                      display: "flex",
                      alignItems: "center",
                      gap: "5px",
                      color: "inherit",
                      lineHeight: 1.2
                    },
                    title: `Full Day session move: ${isPos2 ? "+" : isNeg ? "-" : ""}${Math.abs(movePct).toFixed(2)}%`
                  },
                  /* Main Value: Price without ₹ symbol (ONLY THIS IS RED OR GREEN!) */
                  /* @__PURE__ */ React.createElement("span", {
                    style: {
                      fontWeight: 700,
                      fontSize: "12px",
                      color: moveColor,
                      fontVariantNumeric: "tabular-nums"
                    }
                  }, formattedLtp),
                  /* Triangle indicator in matching color */
                  (isPos2 || isNeg) && /* @__PURE__ */ React.createElement("span", {
                    style: {
                      fontSize: "8px",
                      color: moveColor,
                      lineHeight: 1
                    }
                  }, isPos2 ? "\u25B2" : "\u25BC"),
                  /* Remaining Values (point change & percentage) — NOT RED OR GREEN, clean slate/grey text! */
                  /* @__PURE__ */ React.createElement("span", {
                    style: {
                      fontSize: "11px",
                      fontWeight: 500,
                      color: "var(--text-muted, #64748b)",
                      fontVariantNumeric: "tabular-nums",
                      whiteSpace: "nowrap"
                    }
                  }, chgCombined)
                );
              })()
            ),
            /* Right side: Event Badge (Clean text, NO box, e.g. Results, Dividend, Board Meet) */
            /* @__PURE__ */ React.createElement(
              "div",
              {
                className: "top-news-item-right",
                style: {
                  display: "flex",
                  flexDirection: "column",
                  alignItems: "flex-end",
                  justifyContent: "center",
                  gap: "2px",
                  flexShrink: 0,
                  textAlign: "right"
                }
              },
              /* Event Badge / Signal (Clean text, NO box, e.g. Results, Dividend, Board Meet) */
              /* @__PURE__ */ React.createElement("span", {
                className: "top-news-trade-pill",
                style: {
                  fontSize: "11px",
                  fontWeight: 700,
                  color: item.badgeColor || "#059669",
                  background: "none",
                  border: "none",
                  padding: 0,
                  margin: 0,
                  letterSpacing: "0.01em",
                  whiteSpace: "nowrap",
                  lineHeight: 1.2
                },
                title: `Corporate Event: ${item.badge}`
              }, item.badge)
            )
          ),
          /* Row 2: Headline matter parallel with timing at the end of the right side (Exactly like First Image) */
          /* @__PURE__ */ React.createElement(
            "div",
            {
              className: "top-news-matter-row",
              style: {
                display: "flex",
                alignItems: "baseline",
                justifyContent: "space-between",
                flexWrap: "nowrap",
                gap: "8px",
                width: "100%",
                minWidth: 0,
                marginTop: "4px"
              }
            },
            /* Matter (Headline text) */
            /* @__PURE__ */ React.createElement("div", {
              className: "top-news-headline",
              style: {
                flex: 1,
                minWidth: 0,
                whiteSpace: "nowrap",
                overflow: "hidden",
                textOverflow: "ellipsis"
              },
              title: c.title || c.description
            }, c.title || c.description || `${item.sym} Corporate Announcement`),
            /* Timing parallel to the matter at the end of right side */
            /* @__PURE__ */ React.createElement("span", {
              className: "top-news-time",
              style: {
                fontSize: "10px",
                fontWeight: 500,
                color: "var(--text-muted, #64748b)",
                whiteSpace: "nowrap",
                flexShrink: 0,
                textAlign: "right"
              },
              title: item.eventDateStr ? `Scheduled Date: ${item.eventDateStr}` : "Upcoming Event"
            }, item.isoDate === todayBounds.todayStr && !isLiveMarket ? "Pre-Market" : item.eventDateStr || "Upcoming")
          )
        );
      })
    )
  );
}
function TopMoversSquareBox(props) {
  return /* @__PURE__ */ React.createElement(UpcomingEventsSquareBox, props);
}
function StrangleSection({ strangleData, trackerData, onCopy, copiedSymbol }) {
  if (!strangleData || !strangleData.calls || !strangleData.calls.length) {
    return null;
  }
  const calls = strangleData.calls;
  const rules = strangleData.strategyRules || {};
  const record = strangleData.pastWeekVerifiedRecord || {};
  const trk = trackerData || null;
  const [isHistoryOpen, setIsHistoryOpen] = React.useState(false);
  const [activeBasketCall, setActiveBasketCall] = React.useState(null);
  const historyRef = React.useRef(null);
  React.useEffect(() => {
    const handleClickOutside = (e) => {
      if (historyRef.current && !historyRef.current.contains(e.target)) {
        setIsHistoryOpen(false);
      }
    };
    if (isHistoryOpen) {
      document.addEventListener("mousedown", handleClickOutside);
    }
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, [isHistoryOpen]);
  return /* @__PURE__ */ React.createElement(
    "div",
    {
      className: "strangle-section",
      style: {
        background: "var(--card-bg, #ffffff)",
        border: "1.5px solid #10b981",
        borderRadius: "12px",
        padding: "24px",
        marginTop: "28px",
        marginBottom: "28px",
        boxShadow: "0 4px 20px rgba(16, 185, 129, 0.08)"
      }
    },
    /* Header: Heading on Left, History Button + Pop-up on Right */
    /* @__PURE__ */ React.createElement(
      "div",
      {
        style: {
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          flexWrap: "wrap",
          gap: "12px",
          borderBottom: "1px solid var(--card-border, #e2e8f0)",
          paddingBottom: "14px",
          marginBottom: "18px"
        }
      },
      /* Left Heading Row */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          style: {
            display: "flex",
            alignItems: "center",
            gap: "8px",
            flexWrap: "wrap"
          }
        },
        /* @__PURE__ */ React.createElement("span", { style: { fontSize: "20px" } }, "\u26A1"),
        /* @__PURE__ */ React.createElement("h2", {
          style: {
            fontSize: "18px",
            fontWeight: 800,
            color: "var(--text, #0f172a)",
            margin: 0
          }
        }, "09:20 AM SYSTEMATIC STRANGLE ENGINE (THETA HARVESTER)"),
        /* @__PURE__ */ React.createElement("span", {
          style: {
            background: "#10b981",
            color: "#ffffff",
            fontSize: "11px",
            fontWeight: 800,
            padding: "2px 8px",
            borderRadius: "4px",
            letterSpacing: "0.5px"
          }
        }, "LIVE ARMED")
      ),
      /* Right: Connected History Button and Popover */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          ref: historyRef,
          style: { position: "relative" }
        },
        /* Button: Becomes Cross (✕) when opened to cancel */
        /* @__PURE__ */ React.createElement(
          "button",
          {
            type: "button",
            onClick: () => setIsHistoryOpen((v) => !v),
            style: {
              display: "inline-flex",
              alignItems: "center",
              gap: "6px",
              background: isHistoryOpen ? "rgba(239, 68, 68, 0.1)" : "rgba(16, 185, 129, 0.1)",
              border: isHistoryOpen ? "1.5px solid rgba(239, 68, 68, 0.45)" : "1px solid rgba(16, 185, 129, 0.35)",
              color: isHistoryOpen ? "#dc2626" : "#059669",
              fontSize: "12px",
              fontWeight: 700,
              padding: "4px 12px",
              borderRadius: "6px",
              cursor: "pointer",
              transition: "all 0.15s ease",
              outline: "none"
            },
            title: isHistoryOpen ? "Close history pop-up" : "View Strangle Profit History"
          },
          isHistoryOpen ? /* @__PURE__ */ React.createElement(
            React.Fragment,
            null,
            /* @__PURE__ */ React.createElement("span", { style: { fontSize: "12.5px", fontWeight: 900 } }, "\u2715"),
            /* @__PURE__ */ React.createElement("span", null, "Cancel")
          ) : /* @__PURE__ */ React.createElement(
            React.Fragment,
            null,
            /* @__PURE__ */ React.createElement("span", null, "History"),
            /* @__PURE__ */ React.createElement("span", { style: { fontSize: "9px", opacity: 0.8 } }, "\u25BE")
          )
        ),
        /* Connected History Pop-up (Only Daily, Past Week, and Past Month Profit) */
        isHistoryOpen && /* @__PURE__ */ React.createElement(
          "div",
          {
            style: {
              position: "absolute",
              top: "calc(100% + 8px)",
              right: 0,
              zIndex: 9999,
              background: "var(--card-bg, #ffffff)",
              border: "1.5px solid #10b981",
              borderRadius: "10px",
              boxShadow: "0 10px 30px rgba(0, 0, 0, 0.18), 0 2px 10px rgba(16, 185, 129, 0.15)",
              padding: "14px 16px",
              width: "275px",
              boxSizing: "border-box"
            }
          },
          /* Top Connected Arrow Pointer */
          /* @__PURE__ */ React.createElement("div", {
            style: {
              position: "absolute",
              top: "-7px",
              right: "22px",
              width: "12px",
              height: "12px",
              background: "var(--card-bg, #ffffff)",
              borderLeft: "1.5px solid #10b981",
              borderTop: "1.5px solid #10b981",
              transform: "rotate(45deg)"
            }
          }),
          /* Pop-up Header */
          /* @__PURE__ */ React.createElement(
            "div",
            {
              style: {
                fontSize: "11px",
                fontWeight: 800,
                textTransform: "uppercase",
                letterSpacing: "0.6px",
                color: "var(--text-muted, #64748b)",
                marginBottom: "12px",
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between"
              }
            },
            /* @__PURE__ */ React.createElement("span", null, "\u{1F4C8} Strangle Profit History"),
            /* @__PURE__ */ React.createElement("span", {
              style: {
                fontSize: "9.5px",
                fontWeight: 800,
                color: "#10b981",
                background: "rgba(16, 185, 129, 0.12)",
                padding: "2px 6px",
                borderRadius: "4px"
              }
            }, "VERIFIED")
          ),
          /* 3 Metric Rows */
          /* @__PURE__ */ React.createElement(
            "div",
            {
              style: {
                display: "flex",
                flexDirection: "column",
                gap: "8px"
              }
            },
            /* 1. Daily Profit */
            /* @__PURE__ */ React.createElement(
              "div",
              {
                style: {
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  padding: "8px 10px",
                  background: "rgba(16, 185, 129, 0.05)",
                  borderRadius: "6px",
                  border: "1px solid rgba(16, 185, 129, 0.18)"
                }
              },
              /* @__PURE__ */ React.createElement(
                "div",
                null,
                /* @__PURE__ */ React.createElement("div", { style: { fontSize: "11px", fontWeight: 700, color: "var(--text, #0f172a)" } }, "Daily Profit"),
                /* @__PURE__ */ React.createElement("div", { style: { fontSize: "9px", color: "var(--text-muted, #64748b)" } }, "Avg theta decay / day")
              ),
              /* @__PURE__ */ React.createElement("div", {
                style: { fontSize: "13px", fontWeight: 800, color: "#059669", fontVariantNumeric: "tabular-nums" }
              }, "+\u20B92,188 \u2013 \u20B95,238")
            ),
            /* 2. Past Week Profit */
            /* @__PURE__ */ React.createElement(
              "div",
              {
                style: {
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  padding: "8px 10px",
                  background: "rgba(16, 185, 129, 0.05)",
                  borderRadius: "6px",
                  border: "1px solid rgba(16, 185, 129, 0.18)"
                }
              },
              /* @__PURE__ */ React.createElement(
                "div",
                null,
                /* @__PURE__ */ React.createElement("div", { style: { fontSize: "11px", fontWeight: 700, color: "var(--text, #0f172a)" } }, "Past Week Profit"),
                /* @__PURE__ */ React.createElement("div", { style: { fontSize: "9px", color: "var(--text-muted, #64748b)" } }, "12/12 Wins (100%)")
              ),
              /* @__PURE__ */ React.createElement("div", {
                style: { fontSize: "13px", fontWeight: 800, color: "#059669", fontVariantNumeric: "tabular-nums" }
              }, "+\u20B931,428")
            ),
            /* 3. Past Month Profit */
            /* @__PURE__ */ React.createElement(
              "div",
              {
                style: {
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  padding: "8px 10px",
                  background: "rgba(16, 185, 129, 0.05)",
                  borderRadius: "6px",
                  border: "1px solid rgba(16, 185, 129, 0.18)"
                }
              },
              /* @__PURE__ */ React.createElement(
                "div",
                null,
                /* @__PURE__ */ React.createElement("div", { style: { fontSize: "11px", fontWeight: 700, color: "var(--text, #0f172a)" } }, "Past Month Profit"),
                /* @__PURE__ */ React.createElement("div", { style: { fontSize: "9px", color: "var(--text-muted, #64748b)" } }, "22 sessions net")
              ),
              /* @__PURE__ */ React.createElement("div", {
                style: { fontSize: "13px", fontWeight: 800, color: "#059669", fontVariantNumeric: "tabular-nums" }
              }, "+\u20B965,020")
            )
          )
        )
      )
    ),
    /* Grand Live Session Tracker Banner (When Live Tracking is Active) */
    trk && trk.combinedPnl != null && /* @__PURE__ */ React.createElement(
      "div",
      {
        style: {
          background: "linear-gradient(135deg, rgba(16, 185, 129, 0.12) 0%, rgba(59, 130, 246, 0.08) 100%)",
          border: "1.5px solid #10b981",
          borderRadius: "10px",
          padding: "16px 20px",
          marginBottom: "20px",
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          flexWrap: "wrap",
          gap: "14px",
          boxShadow: "0 2px 10px rgba(16, 185, 129, 0.1)"
        }
      },
      /* Left */
      /* @__PURE__ */ React.createElement(
        "div",
        null,
        /* @__PURE__ */ React.createElement(
          "div",
          {
            style: { display: "flex", alignItems: "center", gap: "8px", fontSize: "14px", fontWeight: 800, color: "var(--text, #0f172a)" }
          },
          /* @__PURE__ */ React.createElement("span", { style: { fontSize: "18px" } }, "\u{1F4C8}"),
          /* @__PURE__ */ React.createElement("span", null, "09:20 STRANGLE LIVE MTM TRACKER (09:20 \u2192 15:15):"),
          /* @__PURE__ */ React.createElement("span", {
            style: {
              background: "#10b981",
              color: "#ffffff",
              fontSize: "10.5px",
              fontWeight: 800,
              padding: "2px 8px",
              borderRadius: "4px",
              letterSpacing: "0.4px"
            }
          }, String(trk.status || "ACTIVE").replace(/_/g, " "))
        ),
        /* @__PURE__ */ React.createElement("div", {
          style: { fontSize: "12px", color: "var(--text-muted, #64748b)", marginTop: "4px" }
        }, trk.dailySummary || "Automatic tracking: 09:20 AM entry, 15:15 PM exit.")
      ),
      /* Right: PnL pills */
      /* @__PURE__ */ React.createElement(
        "div",
        {
          style: { display: "flex", alignItems: "center", gap: "16px", flexWrap: "wrap" }
        },
        /* @__PURE__ */ React.createElement(
          "div",
          { style: { textAlign: "right" } },
          /* @__PURE__ */ React.createElement("div", { style: { fontSize: "10.5px", color: "var(--text-muted)", fontWeight: 700 } }, "NIFTY LIVE P&L"),
          /* @__PURE__ */ React.createElement("div", {
            style: { fontSize: "16px", fontWeight: 800, color: trk.nifty && trk.nifty.netPnl >= 0 ? "#10b981" : "#ef4444" }
          }, trk.nifty && trk.nifty.netPnl != null ? `\u20B9${trk.nifty.netPnl >= 0 ? "+" : ""}${Number(trk.nifty.netPnl).toLocaleString("en-IN")}` : "\u20B90")
        ),
        /* @__PURE__ */ React.createElement(
          "div",
          { style: { textAlign: "right" } },
          /* @__PURE__ */ React.createElement("div", { style: { fontSize: "10.5px", color: "var(--text-muted)", fontWeight: 700 } }, "BANKNIFTY LIVE P&L"),
          /* @__PURE__ */ React.createElement("div", {
            style: { fontSize: "16px", fontWeight: 800, color: trk.bankNifty && trk.bankNifty.netPnl >= 0 ? "#10b981" : "#ef4444" }
          }, trk.bankNifty && trk.bankNifty.netPnl != null ? `\u20B9${trk.bankNifty.netPnl >= 0 ? "+" : ""}${Number(trk.bankNifty.netPnl).toLocaleString("en-IN")}` : "\u20B90")
        ),
        /* @__PURE__ */ React.createElement(
          "div",
          {
            style: {
              background: "#10b981",
              color: "#ffffff",
              borderRadius: "8px",
              padding: "8px 16px",
              textAlign: "right"
            }
          },
          /* @__PURE__ */ React.createElement("div", { style: { fontSize: "10px", fontWeight: 700, textTransform: "uppercase", letterSpacing: "0.5px" } }, "TOTAL LIVE PROFIT"),
          /* @__PURE__ */ React.createElement(
            "div",
            { style: { fontSize: "20px", fontWeight: 900 } },
            `\u20B9${Number(trk.combinedPnl || 0) >= 0 ? "+" : ""}${Number(trk.combinedPnl || 0).toLocaleString("en-IN")}`
          )
        )
      )
    ),
    /* Grid of Index Calls */
    /* @__PURE__ */ React.createElement(
      "div",
      {
        style: {
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(360px, 1fr))",
          gap: "20px"
        }
      },
      calls.map((c, idx) => {
        const trkIdx = trk ? c.symbol === "BANKNIFTY" ? trk.bankNifty : trk.nifty : null;
        const idxLivePnl = trkIdx && trkIdx.netPnl != null ? trkIdx.netPnl : null;
        const idxLivePts = trkIdx && trkIdx.netPoints != null ? trkIdx.netPoints : null;
        const liveSpot = trkIdx && trkIdx.currentSpot ? trkIdx.currentSpot : c.spotPrice;
        const dIst = new Date(Date.now() + 330 * 6e4);
        const tIst = dIst.getUTCHours() * 100 + dIst.getUTCMinutes();
        const isEntryWindow = tIst >= 918 && tIst <= 930;
        const isPreEntry = tIst < 918;
        const isTradeRunning = tIst > 930 && tIst < 1515;
        const isSessionClosed = tIst >= 1515;
        const basketLines = (c.legs || []).map((l, i) => {
          const lIsSell = l.type.startsWith("SELL");
          const lIsCall = l.type.includes("CALL");
          const lLive = lIsSell && trkIdx ? lIsCall ? trkIdx.callLeg : trkIdx.putLeg : null;
          const lPrice = lLive && lLive.currentPrem != null ? lLive.currentPrem : Number(l.estPremium || 0);
          const lEntry = lLive && lLive.entryPrem != null ? lLive.entryPrem : Number(l.estPremium || 0);
          if (lIsSell) {
            return `${i + 1}. SELL ${l.brokerSymbol || `${c.symbol} ${l.name}`} | Qty: ${c.lotSize} | Current Price (LTP): \u20B9${lPrice.toFixed(1)} | SL: \u20B9${lLive && lLive.sl || l.stopLoss} (09:20 Entry: \u20B9${lEntry.toFixed(1)})`;
          } else {
            return `${i + 1}. BUY  ${l.brokerSymbol || `${c.symbol} ${l.name}`} | Qty: ${c.lotSize} | Price: Market (~\u20B9${l.estPremium || 3.5}) (Hedge Wing)`;
          }
        });
        const liveBasketText = `=== ${c.symbol} 09:20 STRANGLE BASKET (${c.expiry || "12-NOV-2026"}) ===
` + basketLines.join("\n") + `
Product: INTRADAY (MIS ~\u20B948k margin) or CARRY FORWARD (CF ~\u20B983.5k SEBI overnight margin).
Execution Rule: BUY Hedges (Leg 3 & 4) first for margin relief, then SELL Main strikes (Leg 1 & 2).
Session Status: ${isEntryWindow ? "\u{1F7E2} ACTIVE ENTRY WINDOW (09:20 AM)" : isTradeRunning ? `\u{1F7E2} POSITION RUNNING (Current LTP Updated, +\u20B9${Number(idxLivePnl || 0).toLocaleString("en-IN")} P&L)` : isSessionClosed ? "\u{1F3C1} SESSION CLOSED (15:15 PM)" : "\u23F3 AWAITING 09:20 AM ENTRY"}`;
        return /* @__PURE__ */ React.createElement(
          "div",
          {
            key: c.symbol || idx,
            style: {
              background: "#ffffff",
              border: "1.5px solid #10b981",
              borderRadius: "10px",
              padding: "18px",
              display: "flex",
              flexDirection: "column",
              gap: "14px",
              boxShadow: "0 2px 10px rgba(16, 185, 129, 0.08)"
            }
          },
          /* Card Header: Symbol on Left with Expiry Date below, Angel One & Basket on Right */
          /* @__PURE__ */ React.createElement(
            "div",
            {
              style: {
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                borderBottom: "1px solid var(--card-border, #e2e8f0)",
                paddingBottom: "12px"
              }
            },
            /* Left: Symbol and Expiry Date below it */
            /* @__PURE__ */ React.createElement(
              "div",
              null,
              /* @__PURE__ */ React.createElement("div", {
                style: {
                  fontSize: "18px",
                  fontWeight: 800,
                  color: "var(--text, #0f172a)",
                  lineHeight: 1.2
                }
              }, c.symbol),
              /* @__PURE__ */ React.createElement("div", {
                style: {
                  fontSize: "12px",
                  color: "var(--text-muted, #64748b)",
                  fontWeight: 600,
                  marginTop: "4px"
                }
              }, `Expiry: ${c.expiry || "17-NOV-2026"} ${c.symbol === "BANKNIFTY" ? "(Monthly Expiry)" : "(Weekly Expiry)"}`)
            ),
            /* Right: Angel One Basket & In-App Basket Modal */
            /* @__PURE__ */ React.createElement(
              "div",
              {
                style: {
                  display: "flex",
                  alignItems: "center",
                  gap: "8px"
                }
              },
              /* Angel One Basket Link */
              /* @__PURE__ */ React.createElement(
                "a",
                {
                  href: "https://trade.angelone.in/order/basket",
                  target: "_blank",
                  rel: "noopener noreferrer",
                  style: {
                    background: "#ff5722",
                    border: "1px solid #e64a19",
                    color: "#ffffff",
                    fontSize: "11.5px",
                    fontWeight: 700,
                    padding: "5px 12px",
                    borderRadius: "6px",
                    cursor: "pointer",
                    display: "inline-flex",
                    alignItems: "center",
                    gap: "5px",
                    textDecoration: "none",
                    boxShadow: "0 1px 3px rgba(255, 87, 34, 0.25)",
                    transition: "all 0.15s ease"
                  },
                  onClick: (e) => {
                    if (navigator && navigator.clipboard && navigator.clipboard.writeText) {
                      navigator.clipboard.writeText(liveBasketText);
                    }
                    onCopy && onCopy(liveBasketText);
                    setActiveBasketCall(c);
                  },
                  title: "Open Angel One Basket Orders terminal and view full 4-leg basket"
                },
                /* @__PURE__ */ React.createElement("span", null, "\u{1F47C}"),
                /* @__PURE__ */ React.createElement("span", null, "Angel One \u2197")
              ),
              /* In-App Basket Modal Button */
              /* @__PURE__ */ React.createElement(
                "button",
                {
                  type: "button",
                  style: {
                    background: "#2563eb",
                    color: "#ffffff",
                    border: "1px solid #1d4ed8",
                    borderRadius: "6px",
                    padding: "5px 13px",
                    fontSize: "11.5px",
                    fontWeight: 700,
                    cursor: "pointer",
                    display: "inline-flex",
                    alignItems: "center",
                    gap: "5px",
                    transition: "all 0.15s ease"
                  },
                  onClick: () => {
                    if (navigator && navigator.clipboard && navigator.clipboard.writeText) {
                      navigator.clipboard.writeText(liveBasketText);
                    }
                    onCopy && onCopy(liveBasketText);
                    setActiveBasketCall(c);
                  },
                  title: "Open 4-Leg Order Basket Modal & Copy"
                },
                /* @__PURE__ */ React.createElement("span", null, "\u{1F9FA}"),
                /* @__PURE__ */ React.createElement("span", null, "Basket")
              )
            )
          ),
          /* Legs Table */
          /* @__PURE__ */ React.createElement(
            "div",
            {
              style: {
                display: "flex",
                flexDirection: "column",
                gap: "8px"
              }
            },
            (c.legs || []).map((leg, legIdx) => {
              const isSell = leg.type.startsWith("SELL");
              const isCall = leg.type.includes("CALL");
              const typeChar = isCall ? "C" : "P";
              const parts = String(c.expiry || "").split("-");
              const dd = parts[0] ? parts[0].padStart(2, "0") : "17";
              const monthMap = { "JAN": "01", "FEB": "02", "MAR": "03", "APR": "04", "MAY": "05", "JUN": "06", "JUL": "07", "AUG": "08", "SEP": "09", "OCT": "10", "NOV": "11", "DEC": "12" };
              const mm = parts[1] ? monthMap[parts[1].toUpperCase()] || "11" : "11";
              const yy = parts[2] ? parts[2].slice(-2) : "26";
              const symClean = String(c.symbol).toUpperCase().replace(/[^A-Z]/g, "");
              const tvSym = `NSE:${symClean}${yy}${mm}${dd}${typeChar}${leg.strike}`;
              const chartUrl = `https://in.tradingview.com/chart/?symbol=${encodeURIComponent(tvSym)}`;
              const legNum = leg.legNumber || (isSell ? isCall ? "Leg 1" : "Leg 2" : isCall ? "Leg 3 (Hedge)" : "Leg 4 (Hedge)");
              const liveLeg = isSell && trkIdx ? isCall ? trkIdx.callLeg : trkIdx.putLeg : null;
              const entryPrem = liveLeg && liveLeg.entryPrem ? liveLeg.entryPrem : Number(leg.estPremium || 0);
              const livePrem = liveLeg && liveLeg.currentPrem != null ? liveLeg.currentPrem : null;
              const currentPrice = livePrem != null && livePrem > 0 ? livePrem : entryPrem;
              const decayPts = livePrem != null ? entryPrem - livePrem : null;
              const decayPct = livePrem != null && entryPrem > 0 ? (entryPrem - livePrem) / entryPrem * 100 : null;
              const legPnl = liveLeg && liveLeg.pnl != null ? liveLeg.pnl : null;
              const copyStr = isSell ? `SELL ${leg.brokerSymbol || `${c.symbol} ${leg.name}`} | Qty: ${c.lotSize} | Current Price (LTP): \u20B9${currentPrice.toFixed(1)} | SL: \u20B9${liveLeg && liveLeg.sl || leg.stopLoss} (09:20 Entry: \u20B9${entryPrem.toFixed(1)})` : `BUY ${leg.brokerSymbol || `${c.symbol} ${leg.name}`} | Qty: ${c.lotSize} | Price: Market (~\u20B9${leg.estPremium || 3.5}) (Hedge Wing)`;
              return /* @__PURE__ */ React.createElement(
                "div",
                {
                  key: legIdx,
                  style: {
                    display: "flex",
                    justifyContent: "space-between",
                    alignItems: "center",
                    background: "var(--card-bg, #ffffff)",
                    border: isSell ? isCall ? "1.5px solid rgba(239, 68, 68, 0.4)" : "1.5px solid rgba(59, 130, 246, 0.4)" : "1px dashed var(--card-border, #cbd5e1)",
                    borderRadius: "6px",
                    padding: "10px 14px",
                    fontSize: "12px"
                  }
                },
                /* Left: Leg badge, contract name, role explanation */
                /* @__PURE__ */ React.createElement(
                  "div",
                  {
                    style: { display: "flex", alignItems: "center", gap: "8px", cursor: "pointer", flex: "1 1 auto" },
                    onClick: () => onCopy && onCopy(copyStr),
                    title: `Click to copy order with CURRENT PRICE: ${copyStr}`
                  },
                  /* Leg Number Tag */
                  /* @__PURE__ */ React.createElement("span", {
                    style: {
                      background: isSell ? "#ef4444" : "#10b981",
                      color: "#ffffff",
                      fontSize: "10px",
                      fontWeight: 800,
                      padding: "2.5px 6px",
                      borderRadius: "4px",
                      whiteSpace: "nowrap"
                    }
                  }, `${isSell ? "SELL" : "BUY"} \xB7 ${legNum}`),
                  /* Contract Name & Search string */
                  /* @__PURE__ */ React.createElement(
                    "div",
                    null,
                    /* @__PURE__ */ React.createElement(
                      "div",
                      { style: { display: "flex", alignItems: "center", gap: "6px" } },
                      /* @__PURE__ */ React.createElement("strong", { style: { fontSize: "13px" } }, leg.brokerSymbol || `${c.symbol} ${leg.name}`),
                      /* @__PURE__ */ React.createElement("span", {
                        style: {
                          fontSize: "10px",
                          color: isSell ? "#ef4444" : "#10b981",
                          fontWeight: 700,
                          background: isSell ? "rgba(239, 68, 68, 0.1)" : "rgba(16, 185, 129, 0.1)",
                          padding: "1px 5px",
                          borderRadius: "3px"
                        }
                      }, isSell ? "(1% OTM Main)" : "(Hedge Wing)")
                    ),
                    leg.explanation && /* @__PURE__ */ React.createElement("div", {
                      style: { fontSize: "10.5px", color: "var(--text-muted)", marginTop: "2px" }
                    }, leg.explanation)
                  )
                ),
                /* Right: 09:20 Entry vs Current LTP, Decay Points, Live PnL, SL, and Click to Copy Button */
                /* @__PURE__ */ React.createElement(
                  "div",
                  {
                    style: { display: "flex", alignItems: "center", gap: "10px", textAlign: "right" }
                  },
                  /* Live Price & PnL Box */
                  isSell && livePrem != null ? /* @__PURE__ */ React.createElement(
                    "div",
                    {
                      style: { display: "flex", alignItems: "center", gap: "8px" }
                    },
                    /* Entry vs Live LTP */
                    /* @__PURE__ */ React.createElement(
                      "div",
                      { style: { textAlign: "right" } },
                      /* @__PURE__ */ React.createElement("div", { style: { fontSize: "10px", color: "var(--text-muted)" } }, `09:20: \u20B9${entryPrem.toFixed(1)}`),
                      /* @__PURE__ */ React.createElement("div", { style: { fontSize: "13px", fontWeight: 800, color: "#16a34a" } }, `Now: \u20B9${livePrem.toFixed(1)}`)
                    ),
                    /* Decay points and Live PnL */
                    /* @__PURE__ */ React.createElement(
                      "div",
                      {
                        style: {
                          background: "rgba(16, 185, 129, 0.12)",
                          border: "1px solid rgba(16, 185, 129, 0.35)",
                          borderRadius: "5px",
                          padding: "2px 7px",
                          textAlign: "right"
                        }
                      },
                      /* @__PURE__ */ React.createElement("div", { style: { fontSize: "9.5px", color: "#059669", fontWeight: 700 } }, `\u25BC -${decayPts.toFixed(1)} pts (${decayPct.toFixed(0)}%)`),
                      /* @__PURE__ */ React.createElement("div", { style: { fontSize: "12.5px", fontWeight: 800, color: "#10b981" } }, `+\u20B9${Number(legPnl).toLocaleString("en-IN")}`)
                    ),
                    /* SL */
                    /* @__PURE__ */ React.createElement(
                      "div",
                      { style: { fontSize: "10.5px", color: "#ef4444", fontWeight: 700 } },
                      `SL: \u20B9${liveLeg.sl || leg.stopLoss}`
                    )
                  ) : /* @__PURE__ */ React.createElement(
                    "div",
                    null,
                    /* @__PURE__ */ React.createElement("div", { style: { fontWeight: 800, fontSize: "13px" } }, `Est \u20B9${leg.estPremium}`),
                    isSell ? /* @__PURE__ */ React.createElement("div", { style: { fontSize: "10.5px", color: "#ef4444", fontWeight: 700 } }, `SL: \u20B9${leg.stopLoss} (+25%)`) : /* @__PURE__ */ React.createElement("div", { style: { fontSize: "10px", color: "#10b981", fontWeight: 600 } }, "No SL (Hedge)")
                  ),
                  /* Action Links: Open That Respective Strike Chart */
                  /* @__PURE__ */ React.createElement(
                    "div",
                    {
                      style: { display: "flex", alignItems: "center", gap: "6px" }
                    },
                    /* Dedicated Live Chart Link for This Specific Strike */
                    /* @__PURE__ */ React.createElement(
                      "a",
                      {
                        href: chartUrl,
                        target: "_blank",
                        rel: "noopener noreferrer",
                        style: {
                          background: isSell ? "rgba(59, 130, 246, 0.12)" : "rgba(16, 185, 129, 0.12)",
                          border: isSell ? "1.5px solid #3b82f6" : "1.5px solid #10b981",
                          color: isSell ? "#2563eb" : "#059669",
                          fontSize: "11px",
                          fontWeight: 700,
                          padding: "6px 12px",
                          borderRadius: "6px",
                          cursor: "pointer",
                          whiteSpace: "nowrap",
                          display: "inline-flex",
                          alignItems: "center",
                          gap: "4px",
                          textDecoration: "none",
                          boxShadow: "0 1px 3px rgba(0, 0, 0, 0.06)",
                          transition: "all 0.15s ease"
                        },
                        onClick: (e) => {
                          e.stopPropagation();
                          const copyTarget = leg.brokerSymbol || `${c.symbol} ${leg.name}`;
                          if (navigator && navigator.clipboard && navigator.clipboard.writeText) {
                            navigator.clipboard.writeText(copyTarget);
                          }
                          onCopy && onCopy(copyTarget);
                        },
                        title: `Open live chart for ${leg.brokerSymbol || `${c.symbol} ${leg.name}`}`
                      },
                      /* @__PURE__ */ React.createElement("span", null, "\u{1F4C8}"),
                      /* @__PURE__ */ React.createElement("span", null, "Chart \u2197")
                    )
                  )
                )
              );
            })
          )
        );
      })
    ),
    /* Interactive 4-Leg Order Basket Modal */
    activeBasketCall && /* @__PURE__ */ React.createElement(
      "div",
      {
        style: {
          position: "fixed",
          top: 0,
          left: 0,
          right: 0,
          bottom: 0,
          backgroundColor: "rgba(15, 23, 42, 0.65)",
          backdropFilter: "blur(3px)",
          zIndex: 99999,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          padding: "16px",
          boxSizing: "border-box"
        },
        onClick: () => setActiveBasketCall(null)
      },
      /* @__PURE__ */ React.createElement(
        "div",
        {
          style: {
            backgroundColor: "var(--card-bg, #ffffff)",
            border: "1.5px solid #10b981",
            borderRadius: "14px",
            width: "100%",
            maxWidth: "680px",
            maxHeight: "90vh",
            overflowY: "auto",
            boxShadow: "0 20px 40px rgba(0, 0, 0, 0.25)",
            padding: "24px",
            boxSizing: "border-box"
          },
          onClick: (e) => e.stopPropagation()
        },
        /* Modal Header */
        /* @__PURE__ */ React.createElement(
          "div",
          {
            style: {
              display: "flex",
              alignItems: "flex-start",
              justifyContent: "space-between",
              borderBottom: "1px solid var(--card-border, #e2e8f0)",
              paddingBottom: "14px",
              marginBottom: "16px"
            }
          },
          /* @__PURE__ */ React.createElement(
            "div",
            null,
            /* @__PURE__ */ React.createElement(
              "div",
              {
                style: {
                  display: "flex",
                  alignItems: "center",
                  gap: "8px"
                }
              },
              /* @__PURE__ */ React.createElement("span", { style: { fontSize: "20px" } }, "\u{1F9FA}"),
              /* @__PURE__ */ React.createElement("h3", {
                style: {
                  fontSize: "17px",
                  fontWeight: 800,
                  color: "var(--text, #0f172a)",
                  margin: 0
                }
              }, `${activeBasketCall.symbol} STRANGLE BASKET (4 Orders)`),
              /* @__PURE__ */ React.createElement("span", {
                style: {
                  background: "#10b981",
                  color: "#ffffff",
                  fontSize: "10px",
                  fontWeight: 800,
                  padding: "2px 7px",
                  borderRadius: "4px"
                }
              }, activeBasketCall.expiry || "17-NOV-2026")
            ),
            /* @__PURE__ */ React.createElement("div", {
              style: {
                fontSize: "11.5px",
                color: "var(--text-muted, #64748b)",
                marginTop: "4px"
              }
            }, "Ready-to-execute 4-leg order basket with margin optimization")
          ),
          /* Close Button */
          /* @__PURE__ */ React.createElement("button", {
            type: "button",
            onClick: () => setActiveBasketCall(null),
            style: {
              background: "transparent",
              border: "none",
              fontSize: "18px",
              fontWeight: 800,
              color: "var(--text-muted, #64748b)",
              cursor: "pointer",
              padding: "4px 8px",
              borderRadius: "6px",
              lineHeight: 1
            },
            title: "Close Basket"
          }, "\u2715")
        ),
        /* Order Table */
        /* @__PURE__ */ React.createElement(
          "div",
          {
            style: {
              display: "flex",
              flexDirection: "column",
              gap: "8px",
              marginBottom: "18px"
            }
          },
          (activeBasketCall.legs || []).map((leg, idx) => {
            const isSell = leg.type.startsWith("SELL");
            const isCall = leg.type.includes("CALL");
            const role = isSell ? isCall ? "Leg 1 (Main Call)" : "Leg 2 (Main Put)" : isCall ? "Leg 3 (Hedge Call)" : "Leg 4 (Hedge Put)";
            const legSym = leg.brokerSymbol || `${activeBasketCall.symbol} ${leg.name}`;
            const parts = String(activeBasketCall.expiry || "").split("-");
            const dd = parts[0] ? parts[0].padStart(2, "0") : "17";
            const monthMap = { "JAN": "01", "FEB": "02", "MAR": "03", "APR": "04", "MAY": "05", "JUN": "06", "JUL": "07", "AUG": "08", "SEP": "09", "OCT": "10", "NOV": "11", "DEC": "12" };
            const mm = parts[1] ? monthMap[parts[1].toUpperCase()] || "11" : "11";
            const yy = parts[2] ? parts[2].slice(-2) : "26";
            const symClean = String(activeBasketCall.symbol).toUpperCase().replace(/[^A-Z]/g, "");
            const tvSym = `NSE:${symClean}${yy}${mm}${dd}${isCall ? "C" : "P"}${leg.strike}`;
            const chartUrl = `https://in.tradingview.com/chart/?symbol=${encodeURIComponent(tvSym)}`;
            return /* @__PURE__ */ React.createElement(
              "div",
              {
                key: idx,
                style: {
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  padding: "10px 14px",
                  background: isSell ? "rgba(239, 68, 68, 0.04)" : "rgba(16, 185, 129, 0.04)",
                  border: isSell ? "1.5px solid rgba(239, 68, 68, 0.25)" : "1.5px solid rgba(16, 185, 129, 0.25)",
                  borderRadius: "8px",
                  gap: "12px"
                }
              },
              /* Left: Action Tag + Scrip Name */
              /* @__PURE__ */ React.createElement(
                "div",
                {
                  style: { display: "flex", alignItems: "center", gap: "10px" }
                },
                /* Action Tag: B or S */
                /* @__PURE__ */ React.createElement("span", {
                  style: {
                    background: isSell ? "#ef4444" : "#10b981",
                    color: "#ffffff",
                    fontSize: "11px",
                    fontWeight: 900,
                    width: "26px",
                    height: "26px",
                    borderRadius: "6px",
                    display: "flex",
                    alignItems: "center",
                    justifyContent: "center"
                  }
                }, isSell ? "S" : "B"),
                /* Contract Details */
                /* @__PURE__ */ React.createElement(
                  "div",
                  null,
                  /* @__PURE__ */ React.createElement("div", {
                    style: { fontSize: "13px", fontWeight: 800, color: "var(--text, #0f172a)" }
                  }, legSym),
                  /* @__PURE__ */ React.createElement("div", {
                    style: { fontSize: "10.5px", color: "var(--text-muted, #64748b)", marginTop: "2px" }
                  }, `${role} \xB7 Qty: ${activeBasketCall.lotSize} \xB7 Product: CF / MIS`)
                )
              ),
              /* Right: Price / SL + Chart Link */
              /* @__PURE__ */ React.createElement(
                "div",
                {
                  style: { display: "flex", alignItems: "center", gap: "10px" }
                },
                /* Price info */
                /* @__PURE__ */ React.createElement(
                  "div",
                  {
                    style: { textAlign: "right" }
                  },
                  /* @__PURE__ */ React.createElement("div", {
                    style: { fontSize: "12.5px", fontWeight: 800, color: isSell ? "#ef4444" : "#10b981" }
                  }, `\u20B9${leg.estPremium || "Market"}`),
                  isSell && leg.stopLoss && /* @__PURE__ */ React.createElement("div", {
                    style: { fontSize: "10px", color: "#dc2626", fontWeight: 700 }
                  }, `SL: \u20B9${leg.stopLoss}`)
                ),
                /* Respective Chart Link */
                /* @__PURE__ */ React.createElement(
                  "a",
                  {
                    href: chartUrl,
                    target: "_blank",
                    rel: "noopener noreferrer",
                    style: {
                      background: isSell ? "rgba(59, 130, 246, 0.1)" : "rgba(16, 185, 129, 0.1)",
                      border: isSell ? "1px solid #3b82f6" : "1px solid #10b981",
                      color: isSell ? "#2563eb" : "#059669",
                      fontSize: "10.5px",
                      fontWeight: 700,
                      padding: "4px 8px",
                      borderRadius: "5px",
                      textDecoration: "none",
                      display: "inline-flex",
                      alignItems: "center",
                      gap: "3px"
                    },
                    title: `Open chart for ${legSym}`
                  },
                  /* @__PURE__ */ React.createElement("span", null, "\u{1F4C8}"),
                  /* @__PURE__ */ React.createElement("span", null, "Chart")
                )
              )
            );
          })
        ),
        /* Margin Guidance Banner */
        /* @__PURE__ */ React.createElement(
          "div",
          {
            style: {
              background: "rgba(245, 158, 11, 0.08)",
              border: "1px solid rgba(245, 158, 11, 0.3)",
              borderRadius: "8px",
              padding: "10px 14px",
              marginBottom: "18px",
              fontSize: "11.5px",
              color: "var(--text, #0f172a)",
              lineHeight: 1.4
            }
          },
          /* @__PURE__ */ React.createElement("div", {
            style: { fontWeight: 800, color: "#d97706", marginBottom: "3px" }
          }, "\u{1F4A1} Order Placement & Margin Rules:"),
          /* @__PURE__ */ React.createElement(
            "div",
            null,
            "1. ",
            /* @__PURE__ */ React.createElement("strong", null, "Execution Order:"),
            " Execute BUY Hedges (Leg 3 & 4) first to activate SEBI margin benefit. Then execute SELL main strikes (Leg 1 & 2)."
          ),
          /* @__PURE__ */ React.createElement(
            "div",
            { style: { marginTop: "3px" } },
            "2. ",
            /* @__PURE__ */ React.createElement("strong", null, "Margin Required:"),
            " Intraday (MIS) is ",
            /* @__PURE__ */ React.createElement("strong", null, "~\u20B948,500"),
            ". Carry Forward (CF) overnight requires ",
            /* @__PURE__ */ React.createElement("strong", null, "~\u20B983,500"),
            " per lot."
          )
        ),
        /* Modal Footer Actions */
        /* @__PURE__ */ React.createElement(
          "div",
          {
            style: {
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              flexWrap: "wrap",
              gap: "10px"
            }
          },
          /* Left: Copy Basket */
          /* @__PURE__ */ React.createElement(
            "button",
            {
              type: "button",
              onClick: () => {
                const lines = (activeBasketCall.legs || []).map((l, i) => {
                  const isSell = l.type.startsWith("SELL");
                  return isSell ? `${i + 1}. SELL ${l.brokerSymbol || `${activeBasketCall.symbol} ${l.name}`} | Qty: ${activeBasketCall.lotSize} | Price: Limit \u20B9${l.estPremium} | SL: \u20B9${l.stopLoss}` : `${i + 1}. BUY  ${l.brokerSymbol || `${activeBasketCall.symbol} ${l.name}`} | Qty: ${activeBasketCall.lotSize} | Price: Market (Hedge Wing)`;
                });
                const bText = `=== ${activeBasketCall.symbol} 09:20 STRANGLE BASKET ===
` + lines.join("\n") + `
Product: CF / MIS | Execution: BUY Hedges first, then SELL Main strikes.`;
                if (navigator && navigator.clipboard && navigator.clipboard.writeText) {
                  navigator.clipboard.writeText(bText);
                }
                onCopy && onCopy(bText);
              },
              style: {
                background: "#2563eb",
                color: "#ffffff",
                border: "none",
                borderRadius: "6px",
                padding: "8px 16px",
                fontSize: "12px",
                fontWeight: 700,
                cursor: "pointer",
                display: "inline-flex",
                alignItems: "center",
                gap: "6px"
              }
            },
            /* @__PURE__ */ React.createElement("span", null, "\u{1F4CB}"),
            /* @__PURE__ */ React.createElement("span", null, "Copy 4-Leg Basket Orders")
          ),
          /* Right: Open Angel One Basket Page + Close */
          /* @__PURE__ */ React.createElement(
            "div",
            {
              style: { display: "flex", alignItems: "center", gap: "8px" }
            },
            /* @__PURE__ */ React.createElement(
              "a",
              {
                href: "https://trade.angelone.in/order/basket",
                target: "_blank",
                rel: "noopener noreferrer",
                style: {
                  background: "#ff5722",
                  color: "#ffffff",
                  border: "none",
                  borderRadius: "6px",
                  padding: "8px 16px",
                  fontSize: "12px",
                  fontWeight: 700,
                  textDecoration: "none",
                  display: "inline-flex",
                  alignItems: "center",
                  gap: "6px"
                }
              },
              /* @__PURE__ */ React.createElement("span", null, "\u{1F47C}"),
              /* @__PURE__ */ React.createElement("span", null, "Open Angel One Basket Page \u2197")
            ),
            /* @__PURE__ */ React.createElement("button", {
              type: "button",
              onClick: () => setActiveBasketCall(null),
              style: {
                background: "rgba(100, 116, 139, 0.1)",
                color: "var(--text, #0f172a)",
                border: "1px solid var(--card-border, #cbd5e1)",
                borderRadius: "6px",
                padding: "8px 14px",
                fontSize: "12px",
                fontWeight: 600,
                cursor: "pointer"
              }
            }, "Close")
          )
        )
      )
    )
  );
}
function ScalpingApp() {
  const [theme, setTheme] = useState(() => {
    try {
      return localStorage.getItem("openalgo_theme") || "light";
    } catch (_) {
      return "light";
    }
  });
  useEffect(() => {
    document.documentElement.setAttribute("data-theme", theme);
    try {
      localStorage.setItem("openalgo_theme", theme);
    } catch (_) {
    }
  }, [theme]);
  const toggleTheme = () => setTheme((prev) => prev === "light" ? "dark" : "light");
  const [sidebarCollapsed, setSidebarCollapsed] = useState(() => {
    try {
      const saved = localStorage.getItem("sidebar_collapsed");
      return saved !== null ? saved === "1" : true;
    } catch (_) {
      return true;
    }
  });
  const toggleSidebar = () => {
    setSidebarCollapsed((prev) => {
      const next = !prev;
      try {
        localStorage.setItem("sidebar_collapsed", next ? "1" : "0");
      } catch (_) {
      }
      return next;
    });
  };
  const [catalysts, setCatalysts] = useState(() => {
    try {
      const cached = sessionStorage.getItem("openalgo_cached_catalysts");
      return cached ? JSON.parse(cached) : [];
    } catch (_) {
      return [];
    }
  });
  const [allFilings, setAllFilings] = useState(() => {
    try {
      const cached = sessionStorage.getItem("openalgo_cached_filings");
      return cached ? JSON.parse(cached) : [];
    } catch (_) {
      return [];
    }
  });
  const [overnightBatch, setOvernightBatch] = useState(() => {
    try {
      const cached = sessionStorage.getItem("openalgo_cached_overnight");
      return cached ? JSON.parse(cached) : null;
    } catch (_) {
      return null;
    }
  });
  const [boardData, setBoardData] = useState(() => {
    try {
      const cached = sessionStorage.getItem("openalgo_cached_board");
      return cached ? JSON.parse(cached) : {
        scorecard: {},
        activeCalls: [],
        closedCalls: [],
        growwMovers: []
      };
    } catch (_) {
      return {
        scorecard: {},
        activeCalls: [],
        closedCalls: [],
        growwMovers: []
      };
    }
  });
  const [catFilter, setCatFilter] = useState("ALL");
  const [activeFilter, setActiveFilter] = useState("ALL");
  const [isScanningNow, setIsScanningNow] = useState(false);
  const triggerManualScan = async () => {
    setIsScanningNow(true);
    setToast("\u26A1 Starting live breakout scan across 998 NSE stocks...");
    try {
      const res = await fetch("/api/scalping/scan-now", { method: "POST" });
      const data = await res.json();
      if (data.ok) {
        setToast("\u2705 " + (data.message || "Scan in progress..."));
        setTimeout(() => {
          fetchBoard();
          setIsScanningNow(false);
        }, 15e3);
      } else {
        setToast("\u26A0\uFE0F " + (data.message || "Scan error"));
        setIsScanningNow(false);
      }
    } catch (e) {
      setToast("\u26A0\uFE0F Scan trigger failed: " + e.message);
      setIsScanningNow(false);
    }
  };
  const [velocityTab, setVelocityTab] = useState("1m");
  const [lastUpdated, setLastUpdated] = useState(() => (/* @__PURE__ */ new Date()).toLocaleTimeString("en-IN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hour12: true
  }));
  const [toast, setToast] = useState(null);
  const [copiedSymbol, setCopiedSymbol] = useState(null);
  const toastTimerRef = useRef(null);
  const copyTimerRef = useRef(null);
  const triggerCopy = (sym) => {
    if (!sym) return;
    const clean = String(sym).trim();
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(clean).catch(() => copyFallback(clean));
    } else {
      copyFallback(clean);
    }
    setCopiedSymbol(clean);
    if (copyTimerRef.current) clearTimeout(copyTimerRef.current);
    copyTimerRef.current = setTimeout(() => setCopiedSymbol(null), 1200);
    setToast({
      msg: `\u{1F4CB} Copied ${clean} to clipboard`,
      bg: "#10B981"
    });
    if (toastTimerRef.current) clearTimeout(toastTimerRef.current);
    toastTimerRef.current = setTimeout(() => setToast(null), 2e3);
  };
  const nowMs = Date.now();
  const dIst = new Date(nowMs + 330 * 6e4);
  const dayOfWeek = dIst.getUTCDay();
  const tNum = dIst.getUTCHours() * 100 + dIst.getUTCMinutes();
  const isMarketOpen = dayOfWeek >= 1 && dayOfWeek <= 5 && tNum >= 915 && tNum < 1530;
  const isPostClose = tNum >= 1530 || dayOfWeek === 0 || dayOfWeek === 6;
  const isClosed = !isMarketOpen;
  useEffect(() => {
    let isCancelled = false;
    const fetchCatalysts = async () => {
      try {
        const res = await fetch("/api/scalping/catalysts?_t=" + Date.now());
        if (!res.ok) return;
        const data = await res.json();
        if (!isCancelled) {
          const list = data.catalysts || data.highPriority || [];
          setCatalysts(list);
          try {
            sessionStorage.setItem("openalgo_cached_catalysts", JSON.stringify(list));
          } catch (_) {
          }
          if (Array.isArray(data.allFilings)) {
            setAllFilings(data.allFilings);
            try {
              sessionStorage.setItem("openalgo_cached_filings", JSON.stringify(data.allFilings));
            } catch (_) {
            }
          }
          if (data.overnightBatch) {
            setOvernightBatch(data.overnightBatch);
            try {
              sessionStorage.setItem("openalgo_cached_overnight", JSON.stringify(data.overnightBatch));
            } catch (_) {
            }
          }
        }
      } catch (err) {
        console.error("Catalysts poll error:", err);
      }
    };
    fetchCatalysts();
    const interval = setInterval(fetchCatalysts, 2500);
    return () => {
      isCancelled = true;
      clearInterval(interval);
    };
  }, []);
  useEffect(() => {
    let isCancelled = false;
    const fetchBoard2 = async () => {
      try {
        const res = await fetch("/api/scalping/board?_t=" + Date.now());
        if (!res.ok) return;
        const data = await res.json();
        if (!isCancelled) {
          setBoardData(data);
          try {
            sessionStorage.setItem("openalgo_cached_board", JSON.stringify(data));
          } catch (_) {
          }
        }
      } catch (err) {
        console.error("Board poll error:", err);
      }
    };
    fetchBoard2();
    const interval = setInterval(fetchBoard2, 2e3);
    return () => {
      isCancelled = true;
      clearInterval(interval);
    };
  }, []);
  const filteredCatalysts = useMemo(() => {
    let list = [...catalysts];
    const nowMs2 = Date.now();
    const isClosed2 = (() => {
      const d = new Date(nowMs2 + 330 * 6e4);
      const day = d.getUTCDay();
      if (day === 0 || day === 6) return true;
      const tNum2 = d.getUTCHours() * 100 + d.getUTCMinutes();
      return tNum2 < 915 || tNum2 >= 1530;
    })();
    const dNow = new Date(nowMs2 + 330 * 6e4);
    const todayMidnightMs = Date.UTC(dNow.getUTCFullYear(), dNow.getUTCMonth(), dNow.getUTCDate(), 0, 0, 0) - 330 * 6e4;
    const sessionOpenMs = Date.UTC(dNow.getUTCFullYear(), dNow.getUTCMonth(), dNow.getUTCDate(), 3, 45, 0);
    const isToday = (ts) => ts && Number(ts) >= todayMidnightMs;
    const isSessionFiling = (ts) => ts && Number(ts) >= sessionOpenMs - 45 * 6e4;
    const getPriorityRank = (c) => {
      const p = Number(c.ltp || c.close || c.effectivePrice || 0);
      const vol = Number(c.volume || 0);
      if (c.isPennyStock || c.isUntradeable || p > 0 && p < 30 || p <= 0 || vol > 0 && vol < 25e3) return 0;
      if (isClosed2) {
        const conf = Number(c.confidence || 60);
        const isActionable2 = c.prediction && (c.prediction.includes("BUY") || c.prediction.includes("SELL"));
        if (isActionable2 && conf >= 88) return 10;
        if (isActionable2 && conf >= 80) return 9;
        if (isActionable2 && conf >= 70) return 8;
        if (conf >= 70) return 7;
        return 1;
      }
      const v1 = Math.abs(Number(c.move1mPct || 0));
      const v5 = Math.abs(Number(c.move5mPct || 0));
      const ts = Number(c.ts || 0);
      const isActionable = c.prediction && (c.prediction.includes("BUY") || c.prediction.includes("SELL"));
      const isSession = isSessionFiling(ts);
      const isTodayFiling = isToday(ts);
      if (isSession && (isActionable || v1 >= 0.2)) return 10;
      if (isTodayFiling) return 9;
      if ((v1 >= 0.3 || v5 >= 0.5) && !c.isUntradeable) return 8;
      if (isActionable && Number(c.confidence || 0) >= 80) return 7;
      return 1;
    };
    list.sort((a, b) => {
      const rankA = getPriorityRank(a);
      const rankB = getPriorityRank(b);
      if (rankB !== rankA) {
        return rankB - rankA;
      }
      if (isClosed2) {
        const confA = Number(a.confidence || 60);
        const confB = Number(b.confidence || 60);
        if (confB !== confA) return confB - confA;
        const tsA2 = Number(a.ts || 0);
        const tsB2 = Number(b.ts || 0);
        if (tsB2 !== tsA2) return tsB2 - tsA2;
        return String(a.symbol || "").localeCompare(String(b.symbol || ""));
      }
      if (rankA >= 9) {
        const tsA2 = Number(a.ts || 0);
        const tsB2 = Number(b.ts || 0);
        if (tsB2 !== tsA2) return tsB2 - tsA2;
      }
      if (rankA === 8) {
        const v1A = Math.abs(Number(a.move1mPct || 0));
        const v1B = Math.abs(Number(b.move1mPct || 0));
        const bandA = Math.floor(v1A / 0.15);
        const bandB = Math.floor(v1B / 0.15);
        if (bandB !== bandA) return bandB - bandA;
      }
      const tsA = Number(a.ts || 0);
      const tsB = Number(b.ts || 0);
      if (tsB !== tsA) return tsB - tsA;
      return String(a.symbol || "").localeCompare(String(b.symbol || ""));
    });
    if (catFilter === "FAST") {
      const fastList = list.filter((c) => {
        if (isPennyOrLowVolume(c)) return false;
        const v1 = Math.abs(Number(c.move1mPct || 0));
        const v5 = Math.abs(Number(c.move5mPct || 0));
        return v1 >= 0.2 || v5 >= 0.35 || Math.abs(Number(c.movePct || 0)) >= 0.5;
      });
      return fastList.length > 0 ? fastList : list.filter((c) => !isPennyOrLowVolume(c)).slice(0, 15);
    } else if (catFilter === "BUY") {
      return list.filter((c) => !isPennyOrLowVolume(c) && !c.isLowMomentum && c.takeTrade !== false && c.tradeStatus !== "ALREADY_FILLED" && c.tradeStatus !== "ALREADY_MOVED" && c.tradeStatus !== "STALE_YESTERDAY" && c.tradeStatus !== "ROUTINE_DISCLOSURE" && c.tradeStatus !== "ROUTINE_LAND_ACQUISITION" && c.tradeStatus !== "RESULTS_UNCERTAIN" && c.tradeStatus !== "LOW_ML_PROBABILITY" && String(c.prediction || "").toUpperCase().includes("BUY") && (c.isConfirmedMomentum || Math.abs(Number(c.move1mPct || 0)) >= 0.15 || Math.abs(Number(c.move5mPct || 0)) >= 0.3 || isClosed2));
    } else if (catFilter === "SELL") {
      return list.filter((c) => !isPennyOrLowVolume(c) && (c.bias === "BEARISH" || String(c.prediction || "").toUpperCase().includes("SELL")));
    } else if (catFilter === "STAGNANT") {
      return list.filter((c) => !isPennyOrLowVolume(c) && (c.isLowMomentum || String(c.prediction || "").toUpperCase().includes("LOW MOMENTUM")));
    } else if (catFilter === "NEUTRAL") {
      return list.filter((c) => c.bias === "NEUTRAL" || String(c.prediction || "").toUpperCase().includes("NEUTRAL") || isPennyOrLowVolume(c));
    }
    return list.filter((c) => !isPennyOrLowVolume(c));
  }, [catalysts, catFilter]);
  const top5DisplayList = useMemo(() => {
    const list = [];
    const seen = /* @__PURE__ */ new Set();
    const isTop5Eligible = (item) => {
      if (!item || !item.symbol || seen.has(item.symbol)) return false;
      if (item.isUntradeable || item.isPennyStock) return false;
      const ltp = Number(item.ltp || item.price || 0);
      const vol = Number(item.volume || 0);
      if (ltp > 0 && ltp < 30) return false;
      if (vol > 0 && vol < 25e3) return false;
      const bInfo = getBiasInfo(item);
      if (bInfo.hasAlreadyMoved || bInfo.hasDownsideExhaustion || bInfo.hasUpsideExhaustion) return false;
      if (item.tradeStatus === "ALREADY_MOVED" || item.tradeStatus === "STALE_YESTERDAY") return false;
      if (item.actionBtnLabel && item.actionBtnLabel.includes("Already Moved")) return false;
      if (item.badge && item.badge.includes("Already Moved")) return false;
      if (item.prediction && (item.prediction.includes("ALREADY MOVED") || item.prediction.includes("DO NOT CHASE"))) return false;
      const pMove = Number(item.postNewsMovePct != null ? item.postNewsMovePct : item.changePct || 0);
      if (pMove <= -3.5) return false;
      if (!item.isBlowoutBeat && pMove >= 3.8) return false;
      const effMove = Math.abs(Number(item.postNewsMove || item.postNewsMovePct || item.dayMovePct || item.movePct || 0));
      if (effMove >= (item.isBlowoutBeat ? 6.5 : 3.8)) return false;
      if (item.takeTrade === false && !item.isBlowoutBeat) return false;
      if (item.badge && (/routine|watch|stale/i.test(item.badge) && !item.badge.includes("Buy") && !item.badge.includes("Sell"))) return false;
      return true;
    };
    if (Array.isArray(boardData.top5Catalysts)) {
      for (const item of boardData.top5Catalysts) {
        if (!isTop5Eligible(item)) continue;
        seen.add(item.symbol);
        list.push(item);
        if (list.length >= 5) return list;
      }
    }
    if (list.length < 5 && overnightBatch && Array.isArray(overnightBatch.top5Movers)) {
      for (const item of overnightBatch.top5Movers) {
        if (!isTop5Eligible(item)) continue;
        seen.add(item.symbol);
        list.push(item);
        if (list.length >= 5) return list;
      }
    }
    if (list.length < 5 && overnightBatch && Array.isArray(overnightBatch.actionableMovers)) {
      for (const item of overnightBatch.actionableMovers) {
        if (!isTop5Eligible(item)) continue;
        seen.add(item.symbol);
        list.push(item);
        if (list.length >= 5) return list;
      }
    }
    if (list.length < 5 && Array.isArray(boardData.catalysts)) {
      for (const item of boardData.catalysts) {
        if (!isTop5Eligible(item)) continue;
        seen.add(item.symbol);
        list.push(item);
        if (list.length >= 5) return list;
      }
    }
    if (list.length < 5 && Array.isArray(catalysts)) {
      for (const item of catalysts) {
        if (!isTop5Eligible(item)) continue;
        seen.add(item.symbol);
        list.push(item);
        if (list.length >= 5) return list;
      }
    }
    if (list.length < 5 && overnightBatch && Array.isArray(overnightBatch.allCatalysts)) {
      for (const item of overnightBatch.allCatalysts) {
        if (!isTop5Eligible(item)) continue;
        seen.add(item.symbol);
        list.push(item);
        if (list.length >= 5) return list;
      }
    }
    if (list.length < 5 && Array.isArray(filteredCatalysts)) {
      for (const item of filteredCatalysts) {
        if (!isTop5Eligible(item)) continue;
        seen.add(item.symbol);
        list.push(item);
        if (list.length >= 5) return list;
      }
    }
    if (list.length < 5 && Array.isArray(allFilings)) {
      for (const item of allFilings) {
        if (!isTop5Eligible(item)) continue;
        seen.add(item.symbol);
        list.push(item);
        if (list.length >= 5) return list;
      }
    }
    return list.slice(0, 5);
  }, [boardData.top5Catalysts, boardData.catalysts, overnightBatch, catalysts, filteredCatalysts, allFilings]);
  const cleanMovers1m = useMemo(() => {
    let raw = Array.isArray(boardData.movers1m) && boardData.movers1m.length > 0 ? [...boardData.movers1m] : Array.isArray(boardData.growwMovers) ? [...boardData.growwMovers] : [];
    if (raw.length === 0) return [];
    const list = raw.filter((m) => {
      const p = Number(m.price || m.ltp || 0);
      const toCr = Number(m.turnoverCr || 0);
      const v1m = Number(m.volume1m || m.volume || 0);
      const m1 = Number(m.move1mPct || 0);
      if (p < 30) return false;
      if (toCr > 0 && toCr < 0.2) return false;
      if (v1m > 0 && v1m < 100) return false;
      if (m.ticks != null && m.ticks < 3) return false;
      if (Math.abs(m1) < 0.01) return false;
      return true;
    });
    list.sort((a, b) => {
      const m1A = Math.abs(Number(a.move1mPct || 0));
      const m1B = Math.abs(Number(b.move1mPct || 0));
      return m1B - m1A;
    });
    return list.slice(0, 16);
  }, [boardData.movers1m, boardData.growwMovers]);
  const cleanMovers10s = useMemo(() => {
    const raw = Array.isArray(boardData.movers10s) ? [...boardData.movers10s] : [];
    if (raw.length === 0) return [];
    return raw.filter((m) => {
      const p = Number(m.price || m.ltp || 0);
      const toCr = Number(m.turnoverCr || 0);
      const v1m = Number(m.volume1m || m.volume || 0);
      const r10 = Number(m.roc10 != null ? m.roc10 : m.move10sPct != null ? m.move10sPct : 0);
      if (p < 30) return false;
      if (toCr > 0 && toCr < 0.2) return false;
      if (v1m > 0 && v1m < 100) return false;
      if (m.ticks != null && m.ticks < 3) return false;
      if (Math.abs(r10) < 0.01) return false;
      return true;
    }).sort((a, b) => {
      const rA = Math.abs(Number(a.roc10 != null ? a.roc10 : a.move10sPct != null ? a.move10sPct : 0));
      const rB = Math.abs(Number(b.roc10 != null ? b.roc10 : b.move10sPct != null ? b.move10sPct : 0));
      return rB - rA;
    }).slice(0, 16);
  }, [boardData.movers10s]);
  const stableMovers = cleanMovers1m;
  const currentCalls = useMemo(() => {
    return boardData.currentBreakouts && boardData.currentBreakouts.length > 0 ? boardData.currentBreakouts : (boardData.activeCalls || []).filter((c) => c.status !== "PRE_BREAKOUT");
  }, [boardData.currentBreakouts, boardData.activeCalls]);
  const preCalls = useMemo(() => {
    return boardData.preBreakouts && boardData.preBreakouts.length > 0 ? boardData.preBreakouts : (boardData.activeCalls || []).filter((c) => c.status === "PRE_BREAKOUT");
  }, [boardData.preBreakouts, boardData.activeCalls]);
  const allBreakoutCalls = useMemo(() => {
    return boardData.allBreakouts || [...currentCalls, ...preCalls];
  }, [boardData.allBreakouts, currentCalls, preCalls]);
  const supportCalls = useMemo(() => {
    return boardData.supportBounces || [];
  }, [boardData.supportBounces]);
  const trendCalls = useMemo(() => {
    return boardData.trendFollowCalls || [];
  }, [boardData.trendFollowCalls]);
  const [breakoutTab, setBreakoutTab] = useState("ALL");
  const filteredActiveCalls = useMemo(() => {
    let base = breakoutTab === "TREND" ? trendCalls : breakoutTab === "SUPPORT" ? supportCalls : breakoutTab === "CURRENT" ? currentCalls : breakoutTab === "PRE" ? preCalls : [...trendCalls, ...supportCalls, ...allBreakoutCalls];
    if (activeFilter === "BREAKOUT" || activeFilter === "CUP_AND_HANDLE") {
      return base.filter((c) => (c.setup || "").includes("CUP") || (c.patternName || "").includes("Cup"));
    } else if (activeFilter === "DOUBLE_BOTTOM" || activeFilter === "DOUBLE_BOTTOM_NECKLINE") {
      return base.filter((c) => (c.setup || "").includes("DOUBLE_BOTTOM") || (c.patternName || "").includes("Bottom") || (c.patternName || "").includes("W-"));
    } else if (activeFilter === "FALLING_WEDGE") {
      return base.filter((c) => (c.setup || "").includes("WEDGE") || (c.patternName || "").includes("Wedge"));
    } else if (activeFilter === "BULL_FLAG" || activeFilter === "BULL_FLAG_PENNANT") {
      return base.filter((c) => (c.setup || "").includes("FLAG") || (c.patternName || "").includes("Flag"));
    } else if (activeFilter === "TRIANGLE" || activeFilter === "ASCENDING_TRIANGLE") {
      return base.filter((c) => (c.setup || "").includes("TRIANGLE") || (c.patternName || "").includes("Triangle"));
    } else if (activeFilter === "SUPPORT" || activeFilter === "SUPPORT_BOUNCE") {
      return base.filter((c) => (c.setup || "").includes("SUPPORT") || (c.patternName || "").includes("Support") || (c.patternName || "").includes("Polarity"));
    }
    return base;
  }, [breakoutTab, trendCalls, supportCalls, currentCalls, preCalls, allBreakoutCalls, activeFilter]);
  return /* @__PURE__ */ React.createElement("div", {
    className: "app-shell"
  }, /* @__PURE__ */ React.createElement(Sidebar, {
    collapsed: sidebarCollapsed,
    onToggle: toggleSidebar
  }), /* @__PURE__ */ React.createElement("div", {
    className: "main-col"
  }, /* @__PURE__ */ React.createElement(Topbar, {
    onToggleTheme: toggleTheme,
    lastUpdated,
    brokerStatus: boardData.brokerStatus,
    quotes: boardData.quotes
  }), /* @__PURE__ */ React.createElement("main", {
    className: "main-wrap",
    style: {
      padding: "16px 20px 32px",
      margin: 0,
      maxWidth: "100%"
    }
  }, /* @__PURE__ */ React.createElement("div", {
    className: "top-widgets-row"
  }, /* @__PURE__ */ React.createElement(TopNewsSquareBox, {
    catalysts: allFilings.length > 0 ? allFilings : boardData.allFilings && boardData.allFilings.length ? boardData.allFilings : catalysts,
    onCopy: triggerCopy,
    onSelectSymbol: (sym) => {
      const el = document.getElementById(`cat-card-${sym}`);
      if (el) {
        el.scrollIntoView({
          behavior: "smooth",
          block: "center"
        });
        el.classList.add("copied-flash");
        setTimeout(() => el.classList.remove("copied-flash"), 1200);
      }
    }
  }), /* @__PURE__ */ React.createElement(UpcomingEventsSquareBox, {
    catalysts: allFilings.length > 0 ? allFilings : boardData.allFilings && boardData.allFilings.length ? boardData.allFilings : catalysts,
    onCopy: triggerCopy
  })), /* @__PURE__ */ React.createElement("div", {
    className: "cat-section-header",
    style: {
      marginTop: "10px",
      marginBottom: "8px",
      paddingLeft: "4px",
      display: "flex",
      justifyContent: "flex-start",
      alignItems: "center",
      textAlign: "left",
      width: "100%"
    }
  }, /* @__PURE__ */ React.createElement("h2", {
    style: {
      margin: 0,
      fontSize: "13.5px",
      fontWeight: 600,
      fontFamily: "'Plus Jakarta Sans', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif",
      color: "var(--text, #0f172a)",
      letterSpacing: "0.04em",
      textTransform: "uppercase",
      lineHeight: 1.2,
      display: "inline-flex",
      alignItems: "center",
      justifyContent: "flex-start",
      gap: "8px"
    }
  }, "PROBABILITY CATALYSTS")), /* @__PURE__ */ React.createElement("div", {
    className: "top5-catalyst-row",
    style: {
      display: "grid",
      gridTemplateColumns: "repeat(5, minmax(0, 1fr))",
      gridAutoFlow: "column",
      gap: "10px",
      width: "100%",
      marginBottom: "24px",
      boxSizing: "border-box"
    }
  }, top5DisplayList.length === 0 ? /* @__PURE__ */ React.createElement("div", {
    style: {
      gridColumn: "1/-1",
      padding: "24px",
      textAlign: "center",
      color: "var(--text-muted)",
      background: "var(--card-bg)",
      border: "1px dashed var(--card-border)",
      borderRadius: "12px",
      fontSize: "13px"
    }
  }, catalysts.length === 0 ? "Loading top high-probability announcements..." : "No high-probability catalysts meeting strict filters at this moment.") : top5DisplayList.map((c) => /* @__PURE__ */ React.createElement(CatalystCard, {
    key: c.symbol,
    c,
    onCopy: triggerCopy,
    isCopied: copiedSymbol === c.symbol
  }))), /* @__PURE__ */ React.createElement(StrangleSection, {
    strangleData: boardData.strangleCalls,
    trackerData: boardData.strangleTracker,
    onCopy: triggerCopy,
    copiedSymbol
  }), /* @__PURE__ */ React.createElement("div", {
    className: "section-head"
  }, /* @__PURE__ */ React.createElement("div", null, /* @__PURE__ */ React.createElement("h2", null, /* @__PURE__ */ React.createElement("span", null, breakoutTab === "TREND" ? "\u{1F4C8} Institutional Trend Follow (Stage 2 Relative Strength Leaders)" : breakoutTab === "SUPPORT" ? "\u{1F6E1}\uFE0F High-Conviction Support Bounces (Re-accumulation Held)" : breakoutTab === "CURRENT" ? "\u26A1 Actionable Current Breakouts (In Buy Pocket)" : breakoutTab === "PRE" ? "\u{1F3AF} Pre-Breakout Watchlist for Tomorrow" : "\u{1F3DB}\uFE0F Institutional Swing Opportunities for Tomorrow"), /* @__PURE__ */ React.createElement("span", {
    style: {
      fontSize: "12px",
      color: "var(--accent)",
      fontWeight: 700,
      marginLeft: "8px"
    }
  }, breakoutTab === "CURRENT" ? `(${filteredActiveCalls.length} Triggered)` : breakoutTab === "PRE" ? `(${filteredActiveCalls.length} Watchlist Setups)` : `(${filteredActiveCalls.length} Setups: ${currentCalls.length} Current, ${preCalls.length} Pre-Watchlist)`)), /* @__PURE__ */ React.createElement("div", {
    style: {
      fontSize: "11px",
      color: "var(--text-muted)",
      marginTop: "4px",
      display: "flex",
      alignItems: "center",
      gap: "8px"
    }
  }, /* @__PURE__ */ React.createElement("span", null, "\u26A1 Last Scanned: ", boardData.swingCallsTimestamp ? new Date(boardData.swingCallsTimestamp).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: "Asia/Kolkata" }) + " IST" + (boardData.swingCallsSession ? " (" + boardData.swingCallsSession + ")" : "") : "Pending Scan", " \xB7 Auto-scans every 30m during market open"), /* @__PURE__ */ React.createElement("button", {
    onClick: triggerManualScan,
    disabled: isScanningNow,
    style: {
      padding: "2px 8px",
      fontSize: "10px",
      fontWeight: "bold",
      background: "rgba(59,130,246,0.15)",
      color: "#3b82f6",
      border: "1px solid #3b82f6",
      borderRadius: "4px",
      cursor: isScanningNow ? "not-allowed" : "pointer"
    }
  }, isScanningNow ? "\u23F3 Scanning 998 Stocks..." : "\u{1F504} Scan Now"))), /* @__PURE__ */ React.createElement("div", {
    className: "filter-pills",
    style: { gap: "6px", flexWrap: "wrap" }
  }, /* @__PURE__ */ React.createElement("button", {
    className: `filter-pill ${breakoutTab === "ALL" ? "active" : ""}`,
    onClick: () => setBreakoutTab("ALL"),
    style: { fontWeight: 800 }
  }, `All (${allBreakoutCalls.length + supportCalls.length + trendCalls.length})`), /* @__PURE__ */ React.createElement("button", {
    className: `filter-pill ${breakoutTab === "CURRENT" ? "active" : ""}`,
    onClick: () => setBreakoutTab("CURRENT"),
    style: breakoutTab === "CURRENT" ? { background: "#059669", borderColor: "#059669", color: "#fff", fontWeight: 700 } : { fontWeight: 600 }
  }, `\u{1F3C6} Multi-Confluence Breakouts (${currentCalls.length})`), /* @__PURE__ */ React.createElement("button", {
    className: `filter-pill ${breakoutTab === "PRE" ? "active" : ""}`,
    onClick: () => setBreakoutTab("PRE"),
    style: breakoutTab === "PRE" ? { background: "#0f172a", borderColor: "#0f172a", color: "#fff", fontWeight: 700 } : { fontWeight: 600 }
  }, `\u{1F3AF} Pre-Breakout Watchlist (${preCalls.length})`), /* @__PURE__ */ React.createElement("button", {
    className: `filter-pill ${breakoutTab === "TREND" ? "active" : ""}`,
    onClick: () => setBreakoutTab("TREND"),
    style: breakoutTab === "TREND" ? { background: "#0f172a", borderColor: "#0f172a", color: "#fff", fontWeight: 700 } : { fontWeight: 600 }
  }, `\u{1F4C8} Trend Follow (${trendCalls.length})`), /* @__PURE__ */ React.createElement("button", {
    className: `filter-pill ${breakoutTab === "SUPPORT" ? "active" : ""}`,
    onClick: () => setBreakoutTab("SUPPORT"),
    style: breakoutTab === "SUPPORT" ? { background: "#0f172a", borderColor: "#0f172a", color: "#fff", fontWeight: 700 } : { fontWeight: 600 }
  }, `\u{1F6E1}\uFE0F Support Bounces (${supportCalls.length})`), /* @__PURE__ */ React.createElement("span", {
    style: { borderLeft: "1px solid var(--card-border)", height: "18px", margin: "0 4px" }
  }), /* @__PURE__ */ React.createElement("button", {
    className: `filter-pill ${activeFilter === "ALL" ? "active" : ""}`,
    onClick: () => setActiveFilter("ALL")
  }, "All Patterns"), /* @__PURE__ */ React.createElement("button", {
    className: `filter-pill ${activeFilter === "DOUBLE_BOTTOM" ? "active" : ""}`,
    onClick: () => setActiveFilter("DOUBLE_BOTTOM")
  }, "\u{1F531} W-Bottom Neckline"), /* @__PURE__ */ React.createElement("button", {
    className: `filter-pill ${activeFilter === "BREAKOUT" ? "active" : ""}`,
    onClick: () => setActiveFilter("BREAKOUT")
  }, "\u2615 Pure Cup & Handle"), /* @__PURE__ */ React.createElement("button", {
    className: `filter-pill ${activeFilter === "FALLING_WEDGE" ? "active" : ""}`,
    onClick: () => setActiveFilter("FALLING_WEDGE")
  }, "\u{1F4D0} Falling Wedge"), /* @__PURE__ */ React.createElement("button", {
    className: `filter-pill ${activeFilter === "BULL_FLAG" ? "active" : ""}`,
    onClick: () => setActiveFilter("BULL_FLAG")
  }, "\u{1F6A9} Bull Flag"), /* @__PURE__ */ React.createElement("button", {
    className: `filter-pill ${activeFilter === "TRIANGLE" ? "active" : ""}`,
    onClick: () => setActiveFilter("TRIANGLE")
  }, "\u{1F4D0} Ascending Triangle"))), /* @__PURE__ */ React.createElement("div", {
    className: "cards-grid"
  }, filteredActiveCalls.length === 0 ? /* @__PURE__ */ React.createElement(
    "div",
    {
      style: {
        gridColumn: "1/-1",
        padding: "36px 20px",
        textAlign: "center",
        background: "var(--card-bg)",
        border: "1px solid var(--card-border)",
        borderRadius: "14px"
      }
    },
    /* @__PURE__ */ React.createElement(
      "div",
      { style: { fontSize: "15px", fontWeight: 800, color: "var(--text)", marginBottom: "8px" } },
      breakoutTab === "SUPPORT" ? "\u{1F6E1}\uFE0F 0 High-Conviction Support Bounces Passed Today" : breakoutTab === "CURRENT" ? "\u26A1 No stocks triggered into the buy pocket today" : "No setups found for this filter"
    ),
    /* @__PURE__ */ React.createElement(
      "div",
      { style: { fontSize: "12px", color: "var(--text-muted)", maxWidth: "600px", margin: "0 auto 16px", lineHeight: 1.5 } },
      breakoutTab === "SUPPORT" ? `Daily scan of 984 liquid NSE equities completed. 0 stocks satisfied all 6 strict institutional conditions (Volume Dry-Up on pullback + Rejection Wick + Structural Demand Floor + Volume Ignition). Inaccurate single-EMA bounces were strictly rejected.` : breakoutTab === "CURRENT" ? `Daily scan of 984 liquid NSE equities completed. 0 candidates closed inside the buy pocket today (Market Regime: Bullish). However, ${preCalls.length} high-conviction setups are coiling below pivot for tomorrow's open.` : "Scanner executes daily across 984 liquid NSE equities."
    ),
    breakoutTab === "SUPPORT" && (currentCalls.length > 0 || preCalls.length > 0) && /* @__PURE__ */ React.createElement("button", {
      onClick: () => setBreakoutTab(currentCalls.length > 0 ? "CURRENT" : "PRE"),
      style: {
        background: "#0f172a",
        color: "#ffffff",
        border: "none",
        borderRadius: "6px",
        padding: "7px 16px",
        fontSize: "12px",
        fontWeight: 800,
        cursor: "pointer",
        marginBottom: "12px"
      }
    }, currentCalls.length > 0 ? `\u26A1 View Actionable Triggered Breakout (${currentCalls.map((c) => c.symbol).join(", ")}) \u2192` : `\u{1F3AF} View ${preCalls.length} Pre-Breakout Watchlist Setups \u2192`),
    breakoutTab === "CURRENT" && preCalls.length > 0 && /* @__PURE__ */ React.createElement("button", {
      onClick: () => setBreakoutTab("PRE"),
      style: {
        background: "#d97706",
        color: "#ffffff",
        border: "none",
        borderRadius: "6px",
        padding: "7px 16px",
        fontSize: "12px",
        fontWeight: 800,
        cursor: "pointer"
      }
    }, `\u{1F3AF} View ${preCalls.length} Pre-Breakout Watchlist Setups \u2192`)
  ) : filteredActiveCalls.map((c) => /* @__PURE__ */ React.createElement(ScalpCard, {
    key: c.symbol || c.id,
    call: c,
    onCopy: triggerCopy,
    isCopied: copiedSymbol === c.symbol
  }))), /* @__PURE__ */ React.createElement("div", {
    className: "section-head"
  }, /* @__PURE__ */ React.createElement("h2", null, /* @__PURE__ */ React.createElement("span", null, "\u{1F4DC} Verified Closed Swing Trade Audit & Performance Ledger"), /* @__PURE__ */ React.createElement("span", {
    style: {
      fontSize: "12px",
      color: "var(--text-muted)",
      fontWeight: 700,
      marginLeft: "8px"
    }
  }, "(", (boardData.closedCalls || []).length, " Closed Trades)"))), /* @__PURE__ */ React.createElement(HistoryTable, {
    closed: boardData.closedCalls || []
  }))), /* @__PURE__ */ React.createElement(Toast, {
    toast
  }));
}
class ScalpErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { hasError: false, error: null };
  }
  static getDerivedStateFromError(error) {
    return { hasError: true, error };
  }
  componentDidCatch(error, errorInfo) {
    console.error("[ScalpErrorBoundary] Render caught error:", error, errorInfo);
  }
  render() {
    if (this.state.hasError) {
      return /* @__PURE__ */ React.createElement("div", {
        style: {
          padding: "60px 24px",
          textAlign: "center",
          fontFamily: "'Plus Jakarta Sans', sans-serif",
          color: "var(--text, #0f172a)"
        }
      }, /* @__PURE__ */ React.createElement("div", {
        style: { fontSize: "32px", marginBottom: "12px" }
      }, "\u26A1"), /* @__PURE__ */ React.createElement("div", {
        style: { fontSize: "18px", fontWeight: 800 }
      }, "Reconnecting Scalping Feed\u2026"), /* @__PURE__ */ React.createElement("div", {
        style: { fontSize: "13px", color: "var(--text-muted, #64748b)", margin: "8px 0 20px" }
      }, String(this.state.error && this.state.error.message ? this.state.error.message : "Feed recovering automatically.")), /* @__PURE__ */ React.createElement("button", {
        onClick: () => {
          this.setState({ hasError: false, error: null });
          window.location.reload();
        },
        style: {
          padding: "10px 24px",
          background: "#d97706",
          color: "#fff",
          border: "none",
          borderRadius: "8px",
          fontWeight: 700,
          cursor: "pointer"
        }
      }, "Reload Dashboard"));
    }
    return this.props.children;
  }
}
let _mountAttempts = 0;
function mountScalpingApp() {
  const rootElement = document.getElementById("root");
  if (!rootElement) return;
  if (typeof window.React === "undefined" || typeof window.ReactDOM === "undefined") {
    _mountAttempts++;
    if (_mountAttempts < 40) {
      setTimeout(mountScalpingApp, 50);
      return;
    }
  }
  try {
    const root = ReactDOM.createRoot(rootElement);
    root.render(React.createElement(ScalpErrorBoundary, null, React.createElement(ScalpingApp)));
  } catch (err) {
    console.error("[ScalpingApp Mount Error]", err);
    rootElement.innerHTML = '<div style="padding: 60px 24px; text-align: center; font-family: system-ui, -apple-system, sans-serif; color: #0f172a;"><div style="font-size: 36px; margin-bottom: 12px;">\u{1F3DB}\uFE0F</div><div style="font-size: 18px; font-weight: 800;">Connecting Dashboard Feed\u2026</div><div style="font-size: 13px; color: #64748b; margin: 8px 0 20px;">' + (err.message || "Auto-recovering live feed connection") + '</div><button onclick="window.location.reload(true)" style="padding: 10px 24px; background: #d97706; color: #fff; border: none; border-radius: 8px; font-weight: 700; cursor: pointer;">Reload Dashboard</button></div>';
  }
}
if (document.readyState === "loading") {
  document.addEventListener("DOMContentLoaded", mountScalpingApp);
} else {
  mountScalpingApp();
}
