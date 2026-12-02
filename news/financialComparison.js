'use strict';

/**
 * common/news/financialComparison.js
 *
 * INSTITUTIONAL COMPREHENSIVE FINANCIAL NEWS COMPARISON ENGINE
 *
 * Compares incoming corporate disclosure values against historical/prior references
 * ("the old one vs the new one") across ALL fundamental financial dimensions:
 *   1. Sales & Revenue / Topline (₹ Cr Current vs Prior, & Delta %)
 *   2. EBITDA (Operating Profit) (₹ Cr Current vs Prior, & Delta %)
 *   3. EBITDA Margin % (Current vs Prior %, Basis Points bps shift)
 *   4. EBIT (Operating Earnings) (₹ Cr Current vs Prior, & Delta %)
 *   5. PBT (Profit Before Tax) (₹ Cr Current vs Prior, & Delta %)
 *   6. Net Profit / PAT (Bottomline) (₹ Cr Current vs Prior, Delta %, Loss -> Profit turnarounds)
 *   7. PAT / Net Margin % (Current vs Prior %, Basis Points bps shift)
 *   8. EPS (Earnings Per Share) (₹ Current vs Prior, & Delta %)
 *   9. Commercial Order Wins & Total Order Book (₹ Cr contract size & executable backlog)
 *  10. Finance Costs & Debt Reduction
 *  11. Dividend Declared (₹ / share)
 *
 * Generates an exhaustive structured `metricsList` so users and UI dashboards
 * can see ALL metrics clearly side-by-side.
 */

function cleanNum(str) {
  if (!str) return null;
  const n = Number(String(str).replace(/,/g, '').trim());
  return isFinite(n) ? n : null;
}

/**
 * Extracts current and prior values when phrased as "X [metric] ... at/to/of Rs [CUR] Cr vs Rs [PREV] Cr"
 */
function extractMetricComparison(text, metricRegex) {
  const reg = new RegExp(
    '(?:' + metricRegex.source + ')(?:[^;.,]{0,80}?(?:at|to|of|is|reaches))?\\s*(?:rs\\.?|inr|₹)?\\s*([\\d,]+(?:\\.\\d+)?)\\s*(?:cr|crore)?\\s*(?:vs|against|from)\\s*(?:rs\\.?|inr|₹)?\\s*([\\d,]+(?:\\.\\d+)?)\\s*(?:cr|crore)?',
    'i'
  );
  const m = text.match(reg);
  if (m) {
    const cur = cleanNum(m[1]);
    const prev = cleanNum(m[2]);
    if (cur !== null && prev !== null && prev > 0) {
      return { current: cur, prior: prev, changePct: +(((cur - prev) / prev) * 100).toFixed(1) };
    }
  }
  return null;
}

/**
 * Extracts percentage growth/decline when explicit Rs figures are not paired
 */
function extractMetricPct(text, metricRegex) {
  const regUp = new RegExp('(?:' + metricRegex.source + ')\\s*(?:jumps|surges|rises|rose|up|grew|increased by)\\s*([\\d,]+(?:\\.\\d+)?)\\s*%', 'i');
  const mUp = text.match(regUp);
  if (mUp) return cleanNum(mUp[1]);

  const regDn = new RegExp('(?:' + metricRegex.source + ')\\s*(?:drops|falls|declines|fell|down|slumps|contracted by)\\s*([\\d,]+(?:\\.\\d+)?)\\s*%', 'i');
  const mDn = text.match(regDn);
  if (mDn) return -Math.abs(cleanNum(mDn[1]));

  return null;
}

/**
 * Extracts and compares ALL financial metrics between Current (New) and Prior (Old).
 * 
 * @param {string} rawText - Body or full description of filing
 * @param {string} rawTitle - Headline or subject of filing
 * @param {object} [opts] - Optional symbol context
 * @returns {object} Full financial comparison and quantitative strength evaluation
 */
function parseFinancialComparison(rawText = '', rawTitle = '', opts = {}) {
  const text = (String(rawTitle || '') + ' ' + String(rawText || '')).replace(/\s+/g, ' ').trim();

  const result = {
    hasFinancialData: false,
    sales: { current: null, prior: null, changePct: null },
    revenue: { current: null, prior: null, changePct: null },
    ebitda: { current: null, prior: null, changePct: null },
    margin: { currentPct: null, priorPct: null, changeBps: null },
    ebit: { current: null, prior: null, changePct: null },
    pbt: { current: null, prior: null, changePct: null },
    pat: { current: null, prior: null, changePct: null, isTurnaroundProfit: false, isTurnaroundLoss: false },
    netMargin: { currentPct: null, priorPct: null, changeBps: null },
    eps: { current: null, prior: null, changePct: null },
    order: { valueCrore: null, tier: null },
    orderBook: { totalCrore: null },
    financeCost: { current: null, prior: null, changePct: null },
    dividend: { perShare: null },
    metricsList: [],
    strengthScore: 50,
    strengthGrade: 'UNQUANTIFIED',
    convictionProb: 65,
    comparisonSummary: '',
    allMetricsSummary: '',
    suggestedBias: 'NEUTRAL',
    suggestedAction: 'WATCH'
  };

  // =========================================================================
  // 1. SALES & REVENUE / TOPLINE EXTRACTION
  // =========================================================================
  const revComp = extractMetricComparison(text, /(?:revenue|sales|income|topline|turnover)/i);
  if (revComp) {
    result.revenue = revComp;
    result.sales = revComp;
    result.hasFinancialData = true;
  } else {
    const revPct = extractMetricPct(text, /(?:revenue|sales|income|topline|turnover)/i);
    if (revPct !== null) {
      result.revenue.changePct = revPct;
      result.sales.changePct = revPct;
      result.hasFinancialData = true;
    }
  }

  // =========================================================================
  // 2. EBITDA (OPERATING PROFIT) EXTRACTION
  // =========================================================================
  const ebitdaComp = extractMetricComparison(text, /(?:ebitda|operating profit)/i);
  if (ebitdaComp) {
    result.ebitda = ebitdaComp;
    result.hasFinancialData = true;
  } else {
    const ebitdaPct = extractMetricPct(text, /(?:ebitda|operating profit)/i);
    if (ebitdaPct !== null) {
      result.ebitda.changePct = ebitdaPct;
      result.hasFinancialData = true;
    }
  }

  // EBITDA Margin % and Bps shift
  const marginVsMatch = text.match(/(?:ebitda )?margin\s*(?:at|of|is|to)?\s*([\d,]+(?:\.\d+)?)\s*%\s*(?:vs|against|from)\s*([\d,]+(?:\.\d+)?)\s*%/i);
  if (marginVsMatch) {
    const curM = cleanNum(marginVsMatch[1]);
    const prevM = cleanNum(marginVsMatch[2]);
    if (curM !== null && prevM !== null) {
      result.margin.currentPct = curM;
      result.margin.priorPct = prevM;
      result.margin.changeBps = Math.round((curM - prevM) * 100);
      result.hasFinancialData = true;
    }
  }
  if (result.margin.changeBps === null) {
    const marginBpsMatch = text.match(/(?:ebitda )?margin\s*(?:expands|expanded|up|widened by|rises by)\s*([\d,]+(?:\.\d+)?)\s*(?:bps|basis points)/i);
    if (marginBpsMatch) {
      result.margin.changeBps = Math.round(cleanNum(marginBpsMatch[1]));
      result.hasFinancialData = true;
    } else {
      const marginDropBps = text.match(/(?:ebitda )?margin\s*(?:contracts|contracted|compressed by|down by|falls by)\s*([\d,]+(?:\.\d+)?)\s*(?:bps|basis points)/i);
      if (marginDropBps) {
        result.margin.changeBps = -Math.round(cleanNum(marginDropBps[1]));
        result.hasFinancialData = true;
      }
    }
  }

  // =========================================================================
  // 3. EBIT (OPERATING EARNINGS)
  // =========================================================================
  const ebitComp = extractMetricComparison(text, /\bebit\b|operating earnings/i);
  if (ebitComp) {
    result.ebit = ebitComp;
    result.hasFinancialData = true;
  } else {
    const ebitPct = extractMetricPct(text, /\bebit\b|operating earnings/i);
    if (ebitPct !== null) {
      result.ebit.changePct = ebitPct;
      result.hasFinancialData = true;
    }
  }

  // =========================================================================
  // 4. PBT (PROFIT BEFORE TAX)
  // =========================================================================
  const pbtComp = extractMetricComparison(text, /\bpbt\b|profit before tax/i);
  if (pbtComp) {
    result.pbt = pbtComp;
    result.hasFinancialData = true;
  } else {
    const pbtPct = extractMetricPct(text, /\bpbt\b|profit before tax/i);
    if (pbtPct !== null) {
      result.pbt.changePct = pbtPct;
      result.hasFinancialData = true;
    }
  }

  // =========================================================================
  // 5. NET PROFIT / PAT & TURNAROUND DETECTION
  // =========================================================================
  const turnaroundProfitMatch = text.match(/(?:posts|reports|turns|swings to)?\s*(?:net )?profit\s*(?:of)?\s*(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d+)?)\s*cr\s*(?:vs|against|from)\s*(?:net )?loss\s*(?:of)?\s*(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d+)?)\s*cr/i);
  if (turnaroundProfitMatch || /turns profitable|swings to profit|loss to profit/i.test(text)) {
    result.pat.isTurnaroundProfit = true;
    result.hasFinancialData = true;
    if (turnaroundProfitMatch) {
      result.pat.current = cleanNum(turnaroundProfitMatch[1]);
      result.pat.prior = -Math.abs(cleanNum(turnaroundProfitMatch[2]));
      result.pat.changePct = 200;
    }
  }

  const turnaroundLossMatch = text.match(/(?:posts|reports|swings to)?\s*(?:net )?loss\s*(?:of)?\s*(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d+)?)\s*cr\s*(?:vs|against|from)\s*(?:net )?profit\s*(?:of)?\s*(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d+)?)\s*cr/i);
  if (turnaroundLossMatch || /swings to loss|profit to loss/i.test(text)) {
    result.pat.isTurnaroundLoss = true;
    result.hasFinancialData = true;
    if (turnaroundLossMatch) {
      result.pat.current = -Math.abs(cleanNum(turnaroundLossMatch[1]));
      result.pat.prior = cleanNum(turnaroundLossMatch[2]);
      result.pat.changePct = -150;
    }
  }

  if (result.pat.current === null && !result.pat.isTurnaroundProfit && !result.pat.isTurnaroundLoss) {
    const patComp = extractMetricComparison(text, /\bpat\b|net profit|profit after tax/i);
    if (patComp) {
      result.pat = patComp;
      result.hasFinancialData = true;
    }
  }

  if (result.pat.changePct === null && !result.pat.isTurnaroundProfit && !result.pat.isTurnaroundLoss) {
    const patPct = extractMetricPct(text, /\bpat\b|net profit|profit after tax/i);
    if (patPct !== null) {
      result.pat.changePct = patPct;
      result.hasFinancialData = true;
    }
  }

  // General profit jump headline fallback
  if (result.pat.changePct === null && !result.pat.isTurnaroundProfit && !result.pat.isTurnaroundLoss) {
    const genPctMatch = text.match(/(?:profit|earnings)\s*(?:surges|jumps|up|rises|rose)\s*([\d,]+(?:\.\d+)?)\s*%/i);
    if (genPctMatch) {
      result.pat.changePct = cleanNum(genPctMatch[1]);
      result.hasFinancialData = true;
    }
  }

  // =========================================================================
  // 6. PAT / NET MARGIN
  // =========================================================================
  const netMarginMatch = text.match(/(?:pat|net profit|net)\s*margin\s*(?:at|of|is|to)?\s*([\d,]+(?:\.\d+)?)\s*%\s*(?:vs|against|from)\s*([\d,]+(?:\.\d+)?)\s*%/i);
  if (netMarginMatch) {
    const curNM = cleanNum(netMarginMatch[1]);
    const prevNM = cleanNum(netMarginMatch[2]);
    if (curNM !== null && prevNM !== null) {
      result.netMargin.currentPct = curNM;
      result.netMargin.priorPct = prevNM;
      result.netMargin.changeBps = Math.round((curNM - prevNM) * 100);
      result.hasFinancialData = true;
    }
  }

  // =========================================================================
  // 7. EPS (EARNINGS PER SHARE)
  // =========================================================================
  const regEps = /(?:eps|earnings per share|basic eps|diluted eps)[^;.,]{0,40}?(?:at|to|of|is)?\s*(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d+)?)\s*(?:vs|against|from)\s*(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d+)?)/i;
  const mEps = text.match(regEps);
  if (mEps) {
    const curEps = cleanNum(mEps[1]);
    const prevEps = cleanNum(mEps[2]);
    if (curEps !== null && prevEps !== null && prevEps > 0) {
      result.eps = {
        current: curEps,
        prior: prevEps,
        changePct: +(((curEps - prevEps) / prevEps) * 100).toFixed(1)
      };
      result.hasFinancialData = true;
    }
  } else {
    const epsPct = extractMetricPct(text, /(?:eps|earnings per share|basic eps|diluted eps)/i);
    if (epsPct !== null) {
      result.eps.changePct = epsPct;
      result.hasFinancialData = true;
    }
  }

  // =========================================================================
  // 8. ORDERS WON & TOTAL ORDER BOOK
  // =========================================================================
  const orderMatch = text.match(/(?:order|contract|award|tender|project|mandate)\s*(?:worth|valued at|of)?\s*(?:inr|rs\.?|₹)?\s*([\d,]+(?:\.\d+)?)\s*(?:cr|crore)/i);
  if (orderMatch && orderMatch[1]) {
    const crVal = cleanNum(orderMatch[1]);
    if (crVal > 0) {
      result.order.valueCrore = crVal;
      result.hasFinancialData = true;
      if (crVal >= 1000) result.order.tier = 'MEGA_ORDER';
      else if (crVal >= 200) result.order.tier = 'SIGNIFICANT_ORDER';
      else if (crVal >= 50) result.order.tier = 'MODERATE_ORDER';
      else result.order.tier = 'SMALL_ORDER';
    }
  }

  const orderBookMatch = text.match(/(?:order book|order backlog|execution pipeline)[^;.,]{0,50}?(?:stands at|at|reaches|of|worth)?\s*(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d+)?)\s*(?:cr|crore)/i);
  if (orderBookMatch && orderBookMatch[1]) {
    const obVal = cleanNum(orderBookMatch[1]);
    if (obVal > 0) {
      result.orderBook.totalCrore = obVal;
      result.hasFinancialData = true;
    }
  }

  // =========================================================================
  // 9. DIVIDEND
  // =========================================================================
  const divMatch = text.match(/(?:interim|final|special)?\s*dividend\s*(?:of)?\s*(?:rs\.?|inr|₹)?\s*([\d,]+(?:\.\d+)?)\s*(?:per share|\/share)?/i);
  if (divMatch && divMatch[1]) {
    const divVal = cleanNum(divMatch[1]);
    if (divVal > 0) {
      result.dividend.perShare = divVal;
      result.hasFinancialData = true;
    }
  }

  // =========================================================================
  // 10. STRUCTURED METRICS LIST BUILDER (For direct UI table & card rendering)
  // =========================================================================
  const metricsList = [];
  const parts = [];

  // Sales / Revenue
  if (result.revenue.current && result.revenue.prior) {
    const chg = result.revenue.changePct;
    metricsList.push({
      key: 'sales',
      name: 'Sales / Revenue',
      current: `₹${result.revenue.current} Cr`,
      prior: `₹${result.revenue.prior} Cr`,
      change: `${chg >= 0 ? '+' : ''}${chg}%`,
      changeNum: chg,
      status: chg >= 20 ? 'BEAT' : (chg <= -10 ? 'MISS' : 'IN_LINE')
    });
    parts.push(`Sales: ₹${result.revenue.current} Cr vs ₹${result.revenue.prior} Cr (${chg >= 0 ? '+' : ''}${chg}%)`);
  } else if (result.revenue.changePct !== null) {
    const chg = result.revenue.changePct;
    metricsList.push({
      key: 'sales',
      name: 'Sales / Revenue',
      current: '—',
      prior: '—',
      change: `${chg >= 0 ? '+' : ''}${chg}%`,
      changeNum: chg,
      status: chg >= 20 ? 'BEAT' : (chg <= -10 ? 'MISS' : 'IN_LINE')
    });
    parts.push(`Sales: ${chg >= 0 ? '+' : ''}${chg}%`);
  }

  // EBITDA
  if (result.ebitda.current && result.ebitda.prior) {
    const chg = result.ebitda.changePct;
    metricsList.push({
      key: 'ebitda',
      name: 'EBITDA (Op. Profit)',
      current: `₹${result.ebitda.current} Cr`,
      prior: `₹${result.ebitda.prior} Cr`,
      change: `${chg >= 0 ? '+' : ''}${chg}%`,
      changeNum: chg,
      status: chg >= 25 ? 'BEAT' : (chg <= -15 ? 'MISS' : 'IN_LINE')
    });
    parts.push(`EBITDA: ₹${result.ebitda.current} Cr vs ₹${result.ebitda.prior} Cr (${chg >= 0 ? '+' : ''}${chg}%)`);
  } else if (result.ebitda.changePct !== null) {
    const chg = result.ebitda.changePct;
    metricsList.push({
      key: 'ebitda',
      name: 'EBITDA (Op. Profit)',
      current: '—',
      prior: '—',
      change: `${chg >= 0 ? '+' : ''}${chg}%`,
      changeNum: chg,
      status: chg >= 25 ? 'BEAT' : (chg <= -15 ? 'MISS' : 'IN_LINE')
    });
    parts.push(`EBITDA: ${chg >= 0 ? '+' : ''}${chg}%`);
  }

  // EBITDA Margin
  if (result.margin.currentPct && result.margin.priorPct) {
    const bps = result.margin.changeBps;
    metricsList.push({
      key: 'margin',
      name: 'EBITDA Margin',
      current: `${result.margin.currentPct}%`,
      prior: `${result.margin.priorPct}%`,
      change: `${bps >= 0 ? '+' : ''}${bps} bps`,
      changeNum: bps,
      status: bps >= 150 ? 'BEAT' : (bps <= -150 ? 'MISS' : 'IN_LINE')
    });
    parts.push(`Margin: ${result.margin.currentPct}% vs ${result.margin.priorPct}% (${bps >= 0 ? '+' : ''}${bps} bps)`);
  } else if (result.margin.changeBps !== null) {
    const bps = result.margin.changeBps;
    metricsList.push({
      key: 'margin',
      name: 'EBITDA Margin',
      current: '—',
      prior: '—',
      change: `${bps >= 0 ? '+' : ''}${bps} bps`,
      changeNum: bps,
      status: bps >= 150 ? 'BEAT' : (bps <= -150 ? 'MISS' : 'IN_LINE')
    });
    parts.push(`Margin: ${bps >= 0 ? '+' : ''}${bps} bps`);
  }

  // EBIT
  if (result.ebit.current && result.ebit.prior) {
    const chg = result.ebit.changePct;
    metricsList.push({
      key: 'ebit',
      name: 'EBIT',
      current: `₹${result.ebit.current} Cr`,
      prior: `₹${result.ebit.prior} Cr`,
      change: `${chg >= 0 ? '+' : ''}${chg}%`,
      changeNum: chg,
      status: chg >= 20 ? 'BEAT' : (chg <= -15 ? 'MISS' : 'IN_LINE')
    });
    parts.push(`EBIT: ₹${result.ebit.current} Cr vs ₹${result.ebit.prior} Cr (${chg >= 0 ? '+' : ''}${chg}%)`);
  }

  // PBT
  if (result.pbt.current && result.pbt.prior) {
    const chg = result.pbt.changePct;
    metricsList.push({
      key: 'pbt',
      name: 'PBT',
      current: `₹${result.pbt.current} Cr`,
      prior: `₹${result.pbt.prior} Cr`,
      change: `${chg >= 0 ? '+' : ''}${chg}%`,
      changeNum: chg,
      status: chg >= 25 ? 'BEAT' : (chg <= -15 ? 'MISS' : 'IN_LINE')
    });
    parts.push(`PBT: ₹${result.pbt.current} Cr vs ₹${result.pbt.prior} Cr (${chg >= 0 ? '+' : ''}${chg}%)`);
  } else if (result.pbt.changePct !== null) {
    const chg = result.pbt.changePct;
    metricsList.push({
      key: 'pbt',
      name: 'PBT',
      current: '—',
      prior: '—',
      change: `${chg >= 0 ? '+' : ''}${chg}%`,
      changeNum: chg,
      status: chg >= 25 ? 'BEAT' : (chg <= -15 ? 'MISS' : 'IN_LINE')
    });
    parts.push(`PBT: ${chg >= 0 ? '+' : ''}${chg}%`);
  }

  // PAT (Net Profit)
  if (result.pat.isTurnaroundProfit) {
    metricsList.push({
      key: 'pat',
      name: 'Net Profit (PAT)',
      current: result.pat.current ? `₹${result.pat.current} Cr` : 'Profitable',
      prior: result.pat.prior ? `₹${result.pat.prior} Cr (Loss)` : 'Loss',
      change: 'Turnaround to Profit',
      changeNum: 200,
      status: 'BLOWOUT'
    });
    parts.push(result.pat.current ? `PAT: Turnaround into Profit (₹${result.pat.current} Cr vs ₹${result.pat.prior} Cr loss)` : `PAT: Turnaround into Profit (swings from prior loss)`);
  } else if (result.pat.isTurnaroundLoss) {
    metricsList.push({
      key: 'pat',
      name: 'Net Profit (PAT)',
      current: result.pat.current ? `₹${result.pat.current} Cr (Loss)` : 'Loss',
      prior: result.pat.prior ? `₹${result.pat.prior} Cr` : 'Profit',
      change: 'Swings into Loss',
      changeNum: -150,
      status: 'SEVERE_MISS'
    });
    parts.push(result.pat.current ? `PAT: Swings to Loss (₹${result.pat.current} Cr vs ₹${result.pat.prior} Cr profit)` : `PAT: Severe Miss — Swings into Net Loss`);
  } else if (result.pat.current && result.pat.prior) {
    const chg = result.pat.changePct;
    metricsList.push({
      key: 'pat',
      name: 'Net Profit (PAT)',
      current: `₹${result.pat.current} Cr`,
      prior: `₹${result.pat.prior} Cr`,
      change: `${chg >= 0 ? '+' : ''}${chg}%`,
      changeNum: chg,
      status: chg >= 30 ? 'BEAT' : (chg <= -20 ? 'MISS' : 'IN_LINE')
    });
    parts.push(`PAT: ₹${result.pat.current} Cr vs ₹${result.pat.prior} Cr (${chg >= 0 ? '+' : ''}${chg}% YoY)`);
  } else if (result.pat.changePct !== null) {
    const chg = result.pat.changePct;
    metricsList.push({
      key: 'pat',
      name: 'Net Profit (PAT)',
      current: '—',
      prior: '—',
      change: `${chg >= 0 ? '+' : ''}${chg}%`,
      changeNum: chg,
      status: chg >= 30 ? 'BEAT' : (chg <= -20 ? 'MISS' : 'IN_LINE')
    });
    parts.push(`PAT: ${chg >= 0 ? '+' : ''}${chg}% YoY`);
  }

  // Net Margin
  if (result.netMargin.currentPct && result.netMargin.priorPct) {
    const bps = result.netMargin.changeBps;
    metricsList.push({
      key: 'netMargin',
      name: 'Net Margin',
      current: `${result.netMargin.currentPct}%`,
      prior: `${result.netMargin.priorPct}%`,
      change: `${bps >= 0 ? '+' : ''}${bps} bps`,
      changeNum: bps,
      status: bps >= 100 ? 'BEAT' : (bps <= -100 ? 'MISS' : 'IN_LINE')
    });
    parts.push(`Net Margin: ${result.netMargin.currentPct}% vs ${result.netMargin.priorPct}% (${bps >= 0 ? '+' : ''}${bps} bps)`);
  }

  // EPS
  if (result.eps.current && result.eps.prior) {
    const chg = result.eps.changePct;
    metricsList.push({
      key: 'eps',
      name: 'EPS',
      current: `₹${result.eps.current}`,
      prior: `₹${result.eps.prior}`,
      change: `${chg >= 0 ? '+' : ''}${chg}%`,
      changeNum: chg,
      status: chg >= 25 ? 'BEAT' : (chg <= -15 ? 'MISS' : 'IN_LINE')
    });
    parts.push(`EPS: ₹${result.eps.current} vs ₹${result.eps.prior} (${chg >= 0 ? '+' : ''}${chg}%)`);
  } else if (result.eps.changePct !== null) {
    const chg = result.eps.changePct;
    metricsList.push({
      key: 'eps',
      name: 'EPS',
      current: '—',
      prior: '—',
      change: `${chg >= 0 ? '+' : ''}${chg}%`,
      changeNum: chg,
      status: chg >= 25 ? 'BEAT' : (chg <= -15 ? 'MISS' : 'IN_LINE')
    });
    parts.push(`EPS: ${chg >= 0 ? '+' : ''}${chg}%`);
  }

  // Order Win
  if (result.order.valueCrore) {
    metricsList.push({
      key: 'order',
      name: 'Order Win Value',
      current: `₹${result.order.valueCrore} Cr`,
      prior: '—',
      change: result.order.tier.replace(/_/g, ' '),
      changeNum: result.order.valueCrore,
      status: result.order.tier === 'MEGA_ORDER' ? 'BLOWOUT' : 'BEAT'
    });
    parts.push(`Order Size: ₹${result.order.valueCrore} Cr (${result.order.tier.replace(/_/g, ' ')})`);
  }

  // Order Book
  if (result.orderBook.totalCrore) {
    metricsList.push({
      key: 'orderBook',
      name: 'Total Order Book',
      current: `₹${result.orderBook.totalCrore} Cr`,
      prior: '—',
      change: 'Active Backlog',
      changeNum: result.orderBook.totalCrore,
      status: 'INFO'
    });
    parts.push(`Order Book: ₹${result.orderBook.totalCrore} Cr`);
  }

  // Dividend
  if (result.dividend.perShare) {
    metricsList.push({
      key: 'dividend',
      name: 'Dividend',
      current: `₹${result.dividend.perShare} / share`,
      prior: '—',
      change: 'Cash Return',
      changeNum: result.dividend.perShare,
      status: 'INFO'
    });
    parts.push(`Dividend: ₹${result.dividend.perShare}/sh`);
  }

  result.metricsList = metricsList;

  // =========================================================================
  // 11. COMPREHENSIVE STRENGTH CLASSIFICATION & CONVICTION
  // =========================================================================
  const patChg = result.pat.changePct;
  const ebitdaChg = result.ebitda.changePct;
  const revChg = result.revenue.changePct;
  const pbtChg = result.pbt.changePct;
  const epsChg = result.eps.changePct;
  const bps = result.margin.changeBps;

  if (
    result.pat.isTurnaroundLoss ||
    (patChg !== null && patChg <= -25) ||
    (ebitdaChg !== null && ebitdaChg <= -30) ||
    (pbtChg !== null && pbtChg <= -30) ||
    (bps !== null && bps <= -350)
  ) {
    // SEVERE EARNINGS MISS / BREAKDOWN
    result.strengthScore = 12;
    result.strengthGrade = 'SEVERE_MISS';
    result.convictionProb = 88;
    result.suggestedBias = 'BEARISH';
    result.suggestedAction = 'STRONG SELL / FADE';
    result.comparisonSummary = parts.join(' · ') || 'Earnings missed significantly with fundamental contraction.';
  } else if (
    result.pat.isTurnaroundProfit ||
    (patChg !== null && patChg >= 50) ||
    (ebitdaChg !== null && ebitdaChg >= 40) ||
    (pbtChg !== null && pbtChg >= 50) ||
    (epsChg !== null && epsChg >= 50) ||
    (bps !== null && bps >= 300) ||
    result.order.tier === 'MEGA_ORDER'
  ) {
    // BLOWOUT BEAT
    result.strengthScore = 95;
    result.strengthGrade = 'BLOWOUT_BEAT';
    result.convictionProb = 92;
    result.suggestedBias = 'BULLISH';
    result.suggestedAction = 'STRONG BUY';
    result.comparisonSummary = parts.join(' · ') || 'Blowout results with massive quantitative expansion across multiple metrics.';
  } else if (
    (patChg !== null && patChg < 5 && patChg >= 0) ||
    (bps !== null && bps < 0 && patChg !== null && patChg <= 10) ||
    result.order.tier === 'SMALL_ORDER'
  ) {
    // FLAT / DISAPPOINTING (Bottomline failed to grow; profit is flat or margins compressed)
    result.strengthScore = 40;
    result.strengthGrade = 'FLAT_DISAPPOINTING';
    result.convictionProb = 35;
    result.suggestedBias = 'NEUTRAL';
    result.suggestedAction = 'DO NOT CHASE / LOW CONVICTION';
    result.comparisonSummary = parts.join(' · ') || 'Tepid results with flat growth and margin compression.';
  } else if (
    (patChg !== null && patChg >= 20) ||
    (ebitdaChg !== null && ebitdaChg >= 15) ||
    (revChg !== null && revChg >= 20) ||
    (pbtChg !== null && pbtChg >= 20) ||
    (epsChg !== null && epsChg >= 20) ||
    (bps !== null && bps >= 100) ||
    result.order.tier === 'SIGNIFICANT_ORDER'
  ) {
    // SOLID BEAT
    result.strengthScore = 85;
    result.strengthGrade = 'SOLID_BEAT';
    result.convictionProb = 86;
    result.suggestedBias = 'BULLISH';
    result.suggestedAction = 'STRONG BUY';
    result.comparisonSummary = parts.join(' · ') || 'Solid financial beat over prior year metrics.';
  } else if (
    (patChg !== null && patChg >= 5) ||
    (ebitdaChg !== null && ebitdaChg >= 5) ||
    (revChg !== null && revChg >= 5) ||
    result.order.tier === 'MODERATE_ORDER'
  ) {
    // MODERATE / IN-LINE
    result.strengthScore = 70;
    result.strengthGrade = 'MODERATE_BEAT';
    result.convictionProb = 75;
    result.suggestedBias = 'BULLISH';
    result.suggestedAction = 'GOOD BUY';
    result.comparisonSummary = parts.join(' · ') || 'Moderate beat in-line with expectations.';
  } else {
    result.strengthScore = 55;
    result.strengthGrade = 'QUALITATIVE_CATALYST';
    result.convictionProb = 70;
    result.suggestedBias = /loss|decline|drop|slump|resignation|fraud|penalty/i.test(text) ? 'BEARISH' : 'BULLISH';
    result.suggestedAction = result.suggestedBias === 'BULLISH' ? 'WATCH' : 'SELL / FADE';
    result.comparisonSummary = parts.join(' · ') || 'Qualitative corporate disclosure without numerical prior comparison.';
  }

  // Multiline summary for rich UI or alerts
  result.allMetricsSummary = metricsList.map(m => `• ${m.name}: ${m.current} vs ${m.prior} (${m.change})`).join('\n');

  return result;
}

module.exports = {
  compareFinancialMetrics: parseFinancialComparison,
  parseFinancialComparison,
  cleanNum,
  extractMetricComparison,
  extractMetricPct
};
