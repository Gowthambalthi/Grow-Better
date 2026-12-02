'use strict';

const fs = require('fs');
const path = require('path');

const targetFiles = [
  path.join(__dirname, '..', 'news', 'preMarketCatalysts.js'),
  path.join(__dirname, '..', 'common', 'news', 'preMarketCatalysts.js')
];

const batchCode = `
/**
 * Overnight Catalyst Batch (Post-15:30 IST to Next 09:00 AM Open)
 * Collects filings posted from 15:30 IST onwards, checks holiday schedule,
 * and ranks candidates by probability to move UP or DOWN.
 */
function getOvernightCatalystBatch(now = new Date(), quotes = {}) {
  let activeQuotes = quotes;
  if (!activeQuotes || Object.keys(activeQuotes).length === 0) {
    try {
      const fsQuotes = require('fs');
      const pQuotes = require('path').join(__dirname, '..', '..', 'data', 'catalyst_stock_quotes.json');
      if (fsQuotes.existsSync(pQuotes)) {
        activeQuotes = JSON.parse(fsQuotes.readFileSync(pQuotes, 'utf8'));
      }
    } catch (_) {
      activeQuotes = {};
    }
  }

  const ist = new Date(now.getTime() + 330 * 60000);
  const nowHours = ist.getUTCHours();
  const nowMins = ist.getUTCMinutes();
  const nowTimeNum = nowHours * 100 + nowMins;

  const pad = n => (n < 10 ? '0' : '') + n;
  const toDateStr = d => d.getUTCFullYear() + '-' + pad(d.getUTCMonth() + 1) + '-' + pad(d.getUTCDate());

  const sessionTiming = (require.main ? (() => { try { return require('../market/sessionTiming'); } catch (_) { return require('../common/market/sessionTiming'); } })() : require('../common/market/sessionTiming'));

  // 1. Determine Window Start (Most recent 15:30 IST market close)
  let closeProbe = new Date(ist.getTime());
  if (nowTimeNum < 1530) {
    closeProbe.setUTCDate(closeProbe.getUTCDate() - 1);
  }
  while (closeProbe.getUTCDay() === 0 || closeProbe.getUTCDay() === 6 || sessionTiming.isHoliday(toDateStr(closeProbe), 'india')) {
    closeProbe.setUTCDate(closeProbe.getUTCDate() - 1);
  }
  const cy = closeProbe.getUTCFullYear(), cm = closeProbe.getUTCMonth(), cd = closeProbe.getUTCDate();
  const windowStartInstant = Date.UTC(cy, cm, cd, 10, 0, 0); // 15:30 IST = 10:00 UTC
  const closeDateStr = toDateStr(closeProbe);

  // 2. Determine Next Trading Session (Target 09:00 AM Open)
  let openProbe = new Date(closeProbe.getTime());
  openProbe.setUTCDate(openProbe.getUTCDate() + 1);

  const tomorrowDateStr = toDateStr(openProbe);
  const isTomorrowHoliday = sessionTiming.isHoliday(tomorrowDateStr, 'india');
  const holidayName = isTomorrowHoliday ? sessionTiming.holidayCalendar('india')[tomorrowDateStr] : null;

  let skippedHolidays = [];
  while (openProbe.getUTCDay() === 0 || openProbe.getUTCDay() === 6 || sessionTiming.isHoliday(toDateStr(openProbe), 'india')) {
    const ds = toDateStr(openProbe);
    if (sessionTiming.isHoliday(ds, 'india')) {
      skippedHolidays.push({ date: ds, name: sessionTiming.holidayCalendar('india')[ds] });
    }
    openProbe.setUTCDate(openProbe.getUTCDate() + 1);
  }
  const targetTradingDate = toDateStr(openProbe);
  const ty = openProbe.getUTCFullYear(), tm = openProbe.getUTCMonth(), td = openProbe.getUTCDate();
  const targetOpenInstant = Date.UTC(ty, tm, td, 3, 30, 0); // 09:00 AM IST = 03:30 UTC

  // 3. Collect filings from windowStartInstant to targetOpenInstant
  const allItems = flashNews.readAll();
  const postCloseFilings = allItems.filter(it => {
    if (!it || !it.symbol) return false;
    const ts = Number(it.ts || it.firstSeenAt);
    const mat = String(it.materiality || 'OTHER').toUpperCase();
    if (!isFinite(ts) || ts < windowStartInstant || ts > targetOpenInstant) return false;
    if (mat === 'ROUTINE') return false;
    return true;
  });

  // 4. Deduplicate by symbol
  const bySymbol = new Map();
  for (const it of postCloseFilings) {
    const sym = String(it.symbol).toUpperCase().trim();
    const existing = bySymbol.get(sym);
    if (!existing) {
      bySymbol.set(sym, it);
      continue;
    }
    const predThis = predictCatalyst(it);
    const predExist = predictCatalyst(existing);
    const scoreThis = (predThis.takeTrade ? 100 : 0) + (predThis.confidence || 0);
    const scoreExist = (predExist.takeTrade ? 100 : 0) + (predExist.confidence || 0);
    if (scoreThis > scoreExist || (scoreThis === scoreExist && it.ts > existing.ts)) {
      bySymbol.set(sym, it);
    }
  }

  // 5. Score Probability & Check Pre-Runup
  const scoredStocks = [];
  for (const [sym, it] of bySymbol) {
    const q = (activeQuotes && activeQuotes[sym]) || null;
    const stockPrice = q ? (q.ltp || q.close || q.open || 0) : 0;
    if (stockPrice > 0 && stockPrice < 30.0) continue; // Penny stock floor

    const changePct = q && q.changePct != null ? Number(q.changePct) : 0;

    const pred = predictCatalyst(it, {
      ltp: stockPrice,
      changePct: changePct,
      volume: q ? q.volume : 0
    });

    const isPricedIn = changePct >= 2.5 || pred.tradeStatus === 'ALREADY_MOVED';
    const itemTs = Number(it.ts || it.firstSeenAt);
    const filingTimeIST = new Date(itemTs + 330 * 60000).toISOString().slice(11, 16) + ' IST';
    const diffSec = Math.max(0, Math.round((now.getTime() - itemTs) / 1000));
    const timeAgo = diffSec < 60 ? diffSec + 's ago' : (diffSec < 3600 ? Math.round(diffSec / 60) + 'm ago' : Math.round(diffSec / 3600) + 'h ago');

    const isPostCloseFiling = (itemTs >= windowStartInstant);
    let reactionStatus = {};
    if (isPostCloseFiling) {
      reactionStatus = {
        moved: false,
        movePct: 0.00,
        moveText: 'Not Moved Yet (0.00%)',
        moveTag: 'UNPRICED',
        timeText: \`Filed \${filingTimeIST} · Post-Market Close\`,
        volumeStatus: 'Market Closed · Awaiting 09:08 Pre-Open Surge',
        volumeIncreasing: false,
        summary: '⚡ 100% Unpriced Overnight · Prime Coiled Setup for Tomorrow 09:15 Open'
      };
    } else {
      const postMove = Number(changePct || 0);
      const postVol = Number(q ? q.volume : 0);
      const hasMoved = Math.abs(postMove) >= 0.50;
      const volInc = (q && q.rvol && q.rvol >= 1.5) || false;
      reactionStatus = {
        moved: hasMoved,
        movePct: postMove,
        moveText: hasMoved ? \`Moved \${postMove > 0 ? '+' : ''}\${postMove.toFixed(2)}% post-news\` : 'Flat / Low Reaction (< 0.5%)',
        moveTag: hasMoved ? 'MOVED_POST_NEWS' : 'FLAT',
        timeText: \`Filed \${filingTimeIST} · Intraday\`,
        volumeStatus: volInc ? \`Volume surged \${q.rvol}x (₹\${((postVol * (stockPrice || 1)) / 1e7).toFixed(1)} Cr)\` : 'Volume quiet / normal',
        volumeIncreasing: volInc,
        summary: hasMoved ? \`Post-news reaction confirmed (\${postMove > 0 ? '+' : ''}\${postMove.toFixed(2)}%)\` : 'Low reaction post-news'
      };
    }

    scoredStocks.push(Object.assign({}, it, {
      price: stockPrice,
      volume: q ? q.volume : 0,
      changePct,
      prediction: pred.prediction,
      bias: pred.bias,
      confidence: pred.confidence,
      probability: pred.probability || pred.confidence,
      takeTrade: pred.takeTrade,
      tradeStatus: pred.tradeStatus,
      badge: pred.badge,
      rationale: pred.rationale,
      filingTime: filingTimeIST,
      timeAgo,
      reactionStatus
    }));
  }

  const qualifiedMovers = scoredStocks.filter(s => {
    const p = Number(s.price || 0);
    if (p > 0 && p < 30.0) return false;
    if (s.tradeStatus === 'ROUTINE_DISCLOSURE' || s.tradeStatus === 'RESULTS_UNCERTAIN') return false;
    return true;
  }).sort((a, b) => {
    if (b.probability !== a.probability) return b.probability - a.probability;
    return (b.ts || 0) - (a.ts || 0);
  });

  for (const stockObj of qualifiedMovers) {
    const q = (activeQuotes && activeQuotes[stockObj.symbol]) || null;
    stockObj.auctionAssessment = evaluatePreMarketAuction(stockObj, q);
  }

  const top5Movers = qualifiedMovers.slice(0, 5);
  const topPick = qualifiedMovers.find(s => s.takeTrade) || (top5Movers.length > 0 ? top5Movers[0] : null);

  return {
    targetDate: targetTradingDate,
    targetDateStr: targetTradingDate,
    closeDateStr,
    holidayName,
    isHoliday: isTomorrowHoliday,
    skippedHolidays,
    totalLoaded: postCloseFilings.length,
    allCatalysts: scoredStocks,
    topPick,
    top5Movers
  };
}

/**
 * Pre-Market Auction Gap Evaluation (09:08 - 09:15 AM Relief Window)
 */
function evaluatePreMarketAuction(catalyst, quote = {}) {
  const c = catalyst || {};
  const q = quote || {};
  const ltp = Number(q.ltp || c.ltp || c.price || 0);
  const close = Number(q.close || c.close || c.prevClose || 0);
  const open = Number(q.open || c.open || 0);

  let gapPct = null;
  if (open > 0 && close > 0) {
    gapPct = +(((open - close) / close) * 100).toFixed(2);
  } else if (c.preMarketGapPct != null) {
    gapPct = Number(c.preMarketGapPct);
  }

  const ist = new Date(Date.now() + 330 * 60000);
  const tNum = ist.getUTCHours() * 100 + ist.getUTCMinutes();
  const day = ist.getUTCDay();
  const isWeekend = (day === 0 || day === 6);
  const isLiveMarket = !isWeekend && (tNum >= 915 && tNum < 1530);
  const isPreOpenRelief = !isWeekend && (tNum >= 908 && tNum < 915);
  const isPreAuction = !isWeekend && (tNum >= 900 && tNum < 908);
  const isClosed = isWeekend || tNum >= 1530 || tNum < 900;

  const isBull = c.bias === 'BULLISH' || c.direction === 'UP' || (c.prediction && c.prediction.includes('BUY'));
  const isBear = c.bias === 'BEARISH' || c.direction === 'DOWN' || (c.prediction && c.prediction.includes('SELL'));

  const titleText = ((c.title || '') + ' ' + (c.description || '')).toLowerCase();
  const mat = String(c.materiality || '').toUpperCase();
  const isDemerger = titleText.includes('demerger') || titleText.includes('scheme of arrangement');
  const isOrder = mat === 'ORDER' || (titleText.includes('order') && !titleText.includes('order passed'));
  const isMA = mat === 'CORPORATE_ACTION' || titleText.includes('acquisition') || titleText.includes('takeover');
  const isExpansion = titleText.includes('commercial production') || titleText.includes('capacity addition') || titleText.includes('capacity expansion') || titleText.includes('bess project');

  let catType = 'STANDARD';
  let expectedGapMin = 0.8;
  let expectedGapMax = 3.8;
  let circuitLimit = 6.0;
  let catalystDesc = 'Corporate catalyst';

  if (isDemerger) {
    catType = 'DEMERGER';
    expectedGapMin = 0.8;
    expectedGapMax = 6.5;
    circuitLimit = 9.0;
    catalystDesc = 'Demerger value unlock';
  } else if (isOrder) {
    catType = 'ORDER_WIN';
    expectedGapMin = 0.8;
    expectedGapMax = 5.5;
    circuitLimit = 8.0;
    catalystDesc = 'Major order win';
  } else if (isMA) {
    catType = 'STRATEGIC_MA';
    expectedGapMin = 0.8;
    expectedGapMax = 5.0;
    circuitLimit = 7.5;
    catalystDesc = 'Strategic corporate acquisition';
  } else if (isExpansion) {
    catType = 'EXPANSION';
    expectedGapMin = 0.8;
    expectedGapMax = 4.0;
    circuitLimit = 6.5;
    catalystDesc = 'Commercial production / expansion';
  } else if (isBear) {
    catType = 'NEGATIVE';
    expectedGapMin = -2.0;
    expectedGapMax = -7.0;
    circuitLimit = -10.0;
    catalystDesc = 'Distress / governance issue';
  }

  // 1. If Market is Closed or Pre-Auction or auction data not yet arrived
  if ((isClosed || isPreAuction || gapPct == null) && !c.isPreMarketEvaluated) {
    let customPlan = '';
    if (isBull) {
      customPlan = \`\${catalystDesc}. Expected 09:08 IEP gap: +\${expectedGapMin.toFixed(1)}% to +\${expectedGapMax.toFixed(1)}%. Buy on 09:15 open with VWAP support. Avoid only if gapping > +\${circuitLimit.toFixed(1)}% (circuit risk).\`;
    } else if (isBear) {
      customPlan = \`\${catalystDesc}. Expected 09:08 IEP gap: \${expectedGapMin.toFixed(1)}% to \${expectedGapMax.toFixed(1)}%. Short continuation on 09:15 open if gap holds below VWAP.\`;
    } else {
      customPlan = \`Awaiting 09:08 AM auction discovery. Await confirmed volume breakout before entry.\`;
    }

    return {
      status: 'AWAITING_AUCTION',
      label: '⏳ AWAITING 09:08 IEP',
      badge: '⏳ AWAITING 09:08 IEP',
      color: '#64748b',
      bg: 'rgba(100, 116, 139, 0.12)',
      border: 'rgba(100, 116, 139, 0.3)',
      action: isBull ? 'PREPARE BUY CALL' : (isBear ? 'PREPARE SHORT / FADE' : 'WATCH'),
      actionBtnClass: isBull ? 'btn-trade-buy' : (isBear ? 'btn-trade-sell' : 'btn-trade-watch'),
      actionBtnLabel: isBull ? \`Prepare Buy Call (\${c.probability || c.confidence || 80}%)\` : \`Prepare Short (\${c.probability || c.confidence || 80}%)\`,
      plan: \`Awaiting 09:08 AM auction discovery. \${customPlan}\`,
      expectedGapMin,
      expectedGapMax,
      circuitLimit,
      catType
    };
  }

  // 2. Pre-Market Auction Gap Evaluation (09:08 - 09:15 AM Relief Window or simulated pre-market)
  if (gapPct != null) {
    if (isBull) {
      const overExtendedCutoff = (catType === 'DEMERGER') ? 4.5 : 3.8;
      const isHighConvictionRunner = (
        isDemerger ||
        (isOrder && (c.orderCrore == null || c.orderCrore >= 50)) ||
        isMA ||
        isExpansion ||
        mat === 'RESULTS' ||
        (c.confidence && c.confidence >= 80)
      );

      if (ltp > 0 && open > 0 && ltp < open && ((open - ltp) / open) >= 0.002) {
        const fadePct = +(((ltp - open) / open) * 100).toFixed(1);
        return {
          status: 'FADE_SELL',
          label: \`📉 FADING GAP (\${fadePct}%)\`,
          badge: '📉 GIVE SELL (FADE)',
          color: '#dc2626',
          bg: 'rgba(220, 38, 38, 0.12)',
          border: 'rgba(220, 38, 38, 0.3)',
          action: 'GIVE SELL / SHORT FADE',
          actionBtnClass: 'btn-trade-sell',
          actionBtnLabel: 'Take Short / Fade',
          targetPrice: close,
          stopLoss: open,
          plan: \`Stock opened at ₹\${open.toFixed(2)} (+\${gapPct.toFixed(1)}%) but is fading on tape. STRATEGY: Enter SHORT on breakdown below VWAP. Target gap fill to ₹\${close.toFixed(2)}. SL ₹\${open.toFixed(2)}.\`
        };
      } else if (gapPct > overExtendedCutoff) {
        const gapFillTarget = Number((close + (open - close) * 0.45).toFixed(2));
        const gapStopLoss = Number((open * 1.012).toFixed(2));
        return {
          status: 'GAP_FILL_FADE',
          label: \`⚡ GAP-FILL FADE (+\${gapPct.toFixed(1)}%)\`,
          badge: '⚡ GAP-FILL SHORT',
          color: '#f59e0b',
          bg: 'rgba(245, 158, 11, 0.12)',
          border: 'rgba(245, 158, 11, 0.3)',
          action: 'TAKE GAP-FILL SHORT / FADE',
          actionBtnClass: 'btn-trade-sell',
          actionBtnLabel: 'Take Gap-Fill Short',
          isGapFillStrategy: true,
          strategyType: 'GAP_FILL_REVERSAL',
          targetPrice: gapFillTarget,
          stopLoss: gapStopLoss,
          plan: \`Extreme gap-up (+\${gapPct.toFixed(1)}% at ₹\${open.toFixed(2)}). Catalyst fully priced in. Wait for 09:15 push to fail; enter SHORT on break below 1m low. Target ₹\${gapFillTarget}.\`
        };
      } else if (isHighConvictionRunner && gapPct >= -0.5 && gapPct <= 1.5) {
        const target1 = Number((open * 1.04).toFixed(2));
        return {
          status: 'RUNNER_SWEET_SPOT',
          label: \`🎯 09:08 CONFIRMED (+\${gapPct.toFixed(1)}%)\`,
          badge: '🎯 09:08 BUY CONFIRMED',
          color: '#16a34a',
          bg: 'rgba(22, 163, 74, 0.12)',
          border: 'rgba(22, 163, 74, 0.3)',
          action: 'CONFIRMED BUY CALL',
          actionBtnClass: 'btn-trade-buy',
          actionBtnLabel: \`Confirmed Buy (\${c.probability || c.confidence || 85}%)\`,
          targetPrice: target1,
          stopLoss: open,
          confirmed: true,
          plan: \`09:08 auction confirms optimal sweet spot (+\${gapPct.toFixed(1)}% at ₹\${open.toFixed(2)}). Enter at 09:15 open near ₹\${open.toFixed(2)}. Target ₹\${target1}, SL ₹\${open.toFixed(2)}.\`
        };
      } else if (gapPct >= expectedGapMin && gapPct <= expectedGapMax) {
        const targetPrice = Number((open * 1.015).toFixed(2));
        return {
          status: 'SWEET_SPOT_GAP',
          label: \`🎯 09:08 CONFIRMED (+\${gapPct.toFixed(1)}%)\`,
          badge: '🎯 09:08 BUY CONFIRMED',
          color: '#16a34a',
          bg: 'rgba(22, 163, 74, 0.12)',
          border: 'rgba(22, 163, 74, 0.3)',
          action: 'CONFIRMED BUY CALL',
          actionBtnClass: 'btn-trade-buy',
          actionBtnLabel: \`Confirmed Buy (\${c.probability || c.confidence || 80}%)\`,
          targetPrice,
          stopLoss: open,
          confirmed: true,
          plan: \`09:08 auction confirmed (+\${gapPct.toFixed(1)}% at ₹\${open.toFixed(2)}). Enter on 09:15 open candle near ₹\${open.toFixed(2)} with VWAP support.\`
        };
      } else if (gapPct < -0.5) {
        return {
          status: 'PRE_OPEN_FADE_SELL',
          label: \`❌ AUCTION REJECTED (\${gapPct.toFixed(1)}%)\`,
          badge: '❌ AUCTION REJECTED',
          color: '#dc2626',
          bg: 'rgba(220, 38, 38, 0.12)',
          border: 'rgba(220, 38, 38, 0.3)',
          action: 'AUCTION REJECTED',
          actionBtnClass: 'btn-trade-watch',
          actionBtnLabel: 'Auction Rejected',
          confirmed: false,
          plan: \`Auction rejected positive news (\${gapPct.toFixed(1)}% gap-down). AVOID LONG; do not buy news that auction dumps.\`
        };
      } else {
        return {
          status: 'AWAITING_BURST',
          label: \`⏳ FLAT PRE-OPEN (\${gapPct >= 0 ? '+' : ''}\${gapPct.toFixed(1)}%)\`,
          badge: '⏳ FLAT PRE-OPEN',
          color: '#6366f1',
          bg: 'rgba(99, 102, 241, 0.12)',
          border: 'rgba(99, 102, 241, 0.3)',
          action: 'WAIT OR15 BREAKOUT',
          actionBtnClass: 'btn-trade-watch',
          actionBtnLabel: 'Wait OR15 Breakout',
          confirmed: false,
          plan: \`Stock opened flat (\${gapPct >= 0 ? '+' : ''}\${gapPct.toFixed(1)}%). Wait for 09:15 open volume burst.\`
        };
      }
    } else if (isBear) {
      if (gapPct < -3.8) {
        return {
          status: 'ALREADY_MOVED',
          label: \`⚠️ EXTENDED GAP-DOWN (\${gapPct.toFixed(1)}%)\`,
          badge: '⚠️ DUMP EXHAUSTED',
          color: '#d97706',
          bg: 'rgba(245, 158, 11, 0.12)',
          border: 'rgba(245, 158, 11, 0.3)',
          action: 'AVOID CHASE SHORT',
          actionBtnClass: 'btn-trade-warn',
          actionBtnLabel: 'Avoid Chase Short',
          confirmed: false,
          plan: \`Stock crashed in pre-open auction (\${gapPct.toFixed(1)}%). Downside move already priced in; avoid chasing shorts at 09:15 open.\`
        };
      } else if (gapPct <= -0.8 && gapPct >= -3.8) {
        return {
          status: 'SWEET_SPOT_GAP',
          label: \`🎯 09:08 SHORT CONFIRMED (\${gapPct.toFixed(1)}%)\`,
          badge: '🎯 09:08 SHORT CONFIRMED',
          color: '#dc2626',
          bg: 'rgba(220, 38, 38, 0.12)',
          border: 'rgba(220, 38, 38, 0.3)',
          action: 'SHORT / FADE CALL',
          actionBtnClass: 'btn-trade-sell',
          actionBtnLabel: \`Prepare Short / Fade (\${c.probability || c.confidence || 80}%)\`,
          confirmed: true,
          plan: \`Pre-open auction confirmed \${gapPct.toFixed(1)}% breakdown at ₹\${open.toFixed(2)}. Enter short on 09:15 open; target -1.8%, SL above ₹\${close.toFixed(2)}.\`
        };
      } else {
        return {
          status: 'AWAITING_BURST',
          label: \`⏳ FLAT PRE-OPEN (\${gapPct.toFixed(1)}%)\`,
          badge: '⏳ FLAT PRE-OPEN',
          color: '#6366f1',
          bg: 'rgba(99, 102, 241, 0.12)',
          border: 'rgba(99, 102, 241, 0.3)',
          action: 'WATCH BREAKDOWN',
          actionBtnClass: 'btn-trade-watch',
          actionBtnLabel: 'Watch Breakdown',
          confirmed: false,
          plan: \`Pre-open flat. Watch for breakdown below VWAP on 09:15 open candle.\`
        };
      }
    }
  }

  // 3. LIVE MARKET HOURS (09:15 - 15:30 IST)
  const m1 = Number(c.move1mPct || 0);
  const m5 = Number(c.move5mPct || 0);
  const mDay = Number(c.movePct || 0);
  if (mDay >= 3.8 || mDay <= -3.8 || m5 >= 2.5) {
    return {
      status: 'ALREADY_MOVED',
      label: \`⚠️ ALREADY MOVED (\${mDay > 0 ? '+' : ''}\${mDay.toFixed(1)}%)\`,
      badge: '⚠️ ALREADY MOVED',
      color: '#d97706',
      bg: 'rgba(245, 158, 11, 0.12)',
      border: 'rgba(245, 158, 11, 0.3)',
      action: 'DO NOT CHASE',
      actionBtnClass: 'btn-trade-warn',
      actionBtnLabel: 'Already Moved (Do Not Chase)',
      confirmed: false,
      plan: \`Stock already moved \${mDay > 0 ? '+' : ''}\${mDay.toFixed(1)}% on news. Move exhausted; avoid chasing.\`
    };
  } else if (m1 >= 0.18 || m5 >= 0.35) {
    return {
      status: 'ACTIVE_BREAKOUT',
      label: \`🚀 BREAKOUT (+\${m1.toFixed(2)}% 1m)\`,
      badge: '🚀 ACTIVE BREAKOUT',
      color: '#16a34a',
      bg: 'rgba(22, 163, 74, 0.12)',
      border: 'rgba(22, 163, 74, 0.3)',
      action: 'ACTIVE BUY SCALP',
      actionBtnClass: 'btn-trade-buy',
      actionBtnLabel: \`Active Scalp (+\${m1.toFixed(2)}% 1m)\`,
      confirmed: true,
      plan: \`Confirmed volume thrust (+\${m1.toFixed(2)}% 1m). Enter on shallow 1m pullback above VWAP.\`
    };
  } else {
    return {
      status: 'STAGNANT',
      label: '⏳ AWAITING VOLUME',
      badge: '⏳ AWAITING VOLUME',
      color: '#64748b',
      bg: 'rgba(100, 116, 139, 0.12)',
      border: 'rgba(100, 116, 139, 0.3)',
      action: 'AWAIT BREAKOUT',
      actionBtnClass: 'btn-trade-watch',
      actionBtnLabel: 'Await Volume Burst',
      confirmed: false,
      plan: \`Stock tape quiet post-filing. Wait for 1m volume burst above VWAP before entry.\`
    };
  }
}
`;

for (const filePath of targetFiles) {
  let content = fs.readFileSync(filePath, 'utf8');

  // Find where module.exports starts
  const exportIdx = content.indexOf('module.exports = {');
  if (exportIdx === -1) {
    console.error('Could not find module.exports in', filePath);
    continue;
  }

  // Find where getOvernightCatalystBatch starts
  const batchIdx = content.indexOf('function getOvernightCatalystBatch(');
  if (batchIdx !== -1) {
    content = content.slice(0, batchIdx) + batchCode + '\n' + content.slice(exportIdx);
  } else {
    content = content.slice(0, exportIdx) + batchCode + '\n' + content.slice(exportIdx);
  }

  fs.writeFileSync(filePath, content, 'utf8');
  console.log('Successfully rebuilt preMarketCatalysts at:', path.basename(filePath));
}
