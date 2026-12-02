# -*- coding: utf-8 -*-
import sys

def patch_file():
    path = 'common/news/preMarketCatalysts.js'
    with open(path, 'r', encoding='utf-8') as f:
        content = f.read()

    # 1. DO_NOT_TRADE_LOW_MOMENTUM patch
    target1 = """  const isBreakingFresh = catalyst.ts && (effectiveAgeMs < 10 * 60 * 1000) && move1mPct >= 0;
  if (isMarketHours && isPositiveHeadline && hasTapeData && !isBreakingFresh && !(move1mPct >= 0.15 || move5mPct >= 0.30)) {
    return {
      prediction: 'NEUTRAL / LOW MOMENTUM',
      bias: 'NEUTRAL',
      confidence: 40,
      takeTrade: false,
      tradeStatus: 'DO_NOT_TRADE_LOW_MOMENTUM',
      badge: '⏳ DO NOT TRADE (LOW MOMENTUM)',
      actionBtnClass: 'btn-trade-watch',
      actionBtnLabel: 'Observing Tape',
      rationale: `Low momentum post-news: Stock is flat or lacking thrust (${move1mPct > 0 ? '+' : ''}${move1mPct.toFixed(2)}% 1m, ${move5mPct > 0 ? '+' : ''}${move5mPct.toFixed(2)}% 5m). Avoid sluggish chop.`
    };
  }"""

    replacement1 = """  const isBreakingFresh = catalyst.ts && (effectiveAgeMs < 10 * 60 * 1000) && move1mPct >= 0;
  const isHighImpactCatalyst = (mat === 'ORDER' || mat === 'RESULTS' || mat === 'SALES_UPDATE' || (finComp && finComp.hasFinancialData && finComp.strengthGrade !== 'SEVERE_MISS' && finComp.strengthGrade !== 'FLAT_DISAPPOINTING'));
  const isDumpFading = (move1mPct < -0.20 || move5mPct < -0.50);

  if (isMarketHours && isPositiveHeadline && hasTapeData && !isBreakingFresh && !(move1mPct >= 0.15 || move5mPct >= 0.30)) {
    if (isHighImpactCatalyst && !isDumpFading) {
      let conf = is5CandlesTight ? 88 : 85;
      if (finComp && finComp.hasFinancialData) {
        if (finComp.strengthGrade === 'BLOWOUT_BEAT' || (finComp.order && finComp.order.tier === 'MEGA_ORDER')) {
          conf = Math.max(conf, finComp.convictionProb || 92);
        } else if (finComp.strengthGrade === 'SOLID_BEAT') {
          conf = Math.max(conf, finComp.convictionProb || 86);
        }
      }
      return {
        prediction: 'BUY / GO UP',
        bias: 'BULLISH',
        confidence: conf,
        takeTrade: true,
        tradeStatus: 'TAKE_TRADE_BUY',
        badge: mat === 'ORDER' ? '⚡ ORDER WIN BUY' : (mat === 'RESULTS' ? '⚡ EARNINGS BEAT BUY' : '⚡ HIGH CONVICTION BUY'),
        actionBtnClass: 'btn-trade-buy',
        actionBtnLabel: `Buy ${conf}%`,
        recommendation: 'STRONG BUY',
        targetPct: 2.0,
        stopLossPct: -0.6,
        rationale: `High-impact ${mat === 'ORDER' ? 'order win' : 'catalyst'} basing cleanly post-filing. Pristine entry on consolidation before continuation.`
      };
    }

    return {
      prediction: 'NEUTRAL / LOW MOMENTUM',
      bias: 'NEUTRAL',
      confidence: 40,
      takeTrade: false,
      tradeStatus: 'DO_NOT_TRADE_LOW_MOMENTUM',
      badge: '⏳ DO NOT TRADE (LOW MOMENTUM)',
      actionBtnClass: 'btn-trade-watch',
      actionBtnLabel: 'Observing Tape',
      rationale: `Low momentum post-news: Stock is flat or lacking thrust (${move1mPct > 0 ? '+' : ''}${move1mPct.toFixed(2)}% 1m, ${move5mPct > 0 ? '+' : ''}${move5mPct.toFixed(2)}% 5m). Avoid sluggish chop.`
    };
  }"""

    # 2. HUGE_RUNUP patch
    target2 = """  if (c5Net >= 1.2 || effRange >= 1.5 || (opts.movePct >= 1.2 || priorMove >= 1.2)) {
    fiveCandleState = 'HUGE_RUNUP';
    fiveCandleVerdict = `Past 5 candles HUGE (+${c5Net.toFixed(1)}% move, range ${effRange.toFixed(1)}%). Move was ALREADY TAKEN by earlier candles.`;"""

    replacement2 = """  if (c5Net >= 1.2 || effRange >= 1.5) {
    fiveCandleState = 'HUGE_RUNUP';
    fiveCandleVerdict = `Past 5 candles HUGE (+${c5Net.toFixed(1)}% move, range ${effRange.toFixed(1)}%). Move was ALREADY TAKEN by earlier candles.`;"""

    # 3. HISTORICAL_FADE patch
    target3 = """          } else if (hist.verdict === 'HISTORICAL_FADE') {
            // "if it moved less / faded, learn from old"
            // Verified fundamental beats (Blowout Beat, Solid Beat, Record Sales Updates) have strong idiosyncratic alpha and must NOT be killed by generic category statistics!
            const isFundamentalBeat = (res.financialComparison && (res.financialComparison.strengthGrade === 'BLOWOUT_BEAT' || res.financialComparison.strengthGrade === 'SOLID_BEAT')) || (mat === 'SALES_UPDATE' && /record|highest|surge|growth|jump|increase|up\\s+\\d+|soar/i.test(fullText));
            if ((hasLiveTapeThrust || isFundamentalBeat) && res.takeTrade) {
              res.confidence = Math.max(78, res.confidence - 5);
              res.rationale += ` · Verified fundamental beat (${res.financialComparison && res.financialComparison.comparisonSummary ? res.financialComparison.comparisonSummary : 'record turnover'}) overrides generic historical category fade.`;
            } else {
              // Historical category shows low follow-through / historical fade:
              // Strictly AVOID trade / DO NOT CHASE! NEVER flip a bullish catalyst into a suicidal short call!
              res.takeTrade = false;
              res.tradeStatus = 'HISTORICAL_FADE';
              res.badge = '🚫 HISTORICAL FADE (DO NOT CHASE)';
              res.prediction = 'DO NOT CHASE / HISTORICAL FADE';
              res.actionBtnClass = 'btn-trade-watch';
              res.actionBtnLabel = 'Do Not Chase (Historical Fade)';
              res.targetPct = null;
              res.stopLossPct = null;
              res.rationale += ` · Historical corpus (${hist.summary}) indicates low follow-through on this category. Edge is poor; DO NOT CHASE.`;
            }
          }"""

    replacement3 = """          } else if (hist.verdict === 'HISTORICAL_FADE') {
            // "if it moved less / faded, learn from old"
            // Verified fundamental beats (Blowout Beat, Solid Beat, Record Sales Updates) and institutional Order Wins have strong idiosyncratic alpha and must NOT be killed by generic category statistics!
            const isFundamentalBeat = (res.financialComparison && (res.financialComparison.strengthGrade === 'BLOWOUT_BEAT' || res.financialComparison.strengthGrade === 'SOLID_BEAT')) || (mat === 'SALES_UPDATE' && /record|highest|surge|growth|jump|increase|up\\s+\\d+|soar/i.test(fullText));
            const isOrderWin = (mat === 'ORDER' || /order|contract|award|bagged|wins|received|loa|letter of award/i.test(catalyst.title || '')) && !/penalty|gst|tax|show-cause|cancel/i.test(catalyst.title || '');
            const isCompanyHistoricallyPositive = hist.companyStats && (hist.companyStats.winRate >= 50 || hist.companyStats.meanMove >= 0);

            if ((hasLiveTapeThrust || isFundamentalBeat || isOrderWin || isCompanyHistoricallyPositive || res.confidence >= 80) && res.takeTrade) {
              res.confidence = Math.max(82, res.confidence);
              res.tradeStatus = 'TAKE_TRADE_BUY';
              res.prediction = 'BUY / GO UP';
              res.badge = isOrderWin ? '⚡ ORDER WIN BUY' : (res.badge || '⚡ HIGH CONVICTION BUY');
              res.actionBtnClass = 'btn-trade-buy';
              res.actionBtnLabel = `Buy ${res.confidence}%`;
              res.recommendation = 'STRONG BUY';
              res.rationale += isOrderWin
                ? ` · Verified institutional order win overrides generic small-cap historical category fade.`
                : ` · Verified fundamental catalyst overrides generic historical category fade.`;
            } else {
              // Historical category shows low follow-through / historical fade:
              // Strictly AVOID trade / DO NOT CHASE! NEVER flip a bullish catalyst into a suicidal short call!
              res.takeTrade = false;
              res.tradeStatus = 'HISTORICAL_FADE';
              res.badge = '🚫 HISTORICAL FADE (DO NOT CHASE)';
              res.prediction = 'DO NOT CHASE / HISTORICAL FADE';
              res.actionBtnClass = 'btn-trade-watch';
              res.actionBtnLabel = 'Do Not Chase (Historical Fade)';
              res.targetPct = null;
              res.stopLossPct = null;
              res.rationale += ` · Historical corpus (${hist.summary}) indicates low follow-through on this category. Edge is poor; DO NOT CHASE.`;
            }
          }"""

    # 4. Debt paper in evaluatePreMarketAuction
    target4 = """  const isTradingWindow = /trading\\s+window/i.test(titleText);
  const isRealCatalyst = (mat === 'RESULTS' || mat === 'ORDER' || mat === 'CAPITAL' || mat === 'CORPORATE_ACTION' || mat === 'SALES_UPDATE') && !isNewspaper && !isBoardMeeting && !isConcall && !isSast && !isTradingWindow;
  const isRoutineFiling = !isRealCatalyst && (isNewspaper || isBoardMeeting || isConcall || isSast || isTradingWindow || c.tradeStatus === 'ROUTINE_DISCLOSURE' || mat === 'ROUTINE' || mat === 'BOARD');"""

    replacement4 = """  const isTradingWindow = /trading\\s+window/i.test(titleText);
  const isDebtPaper = /commercial paper|redemption of|allotment of (?:equity )?shares under esop|loss of share certificate/i.test(titleText);
  const isRealCatalyst = (mat === 'RESULTS' || mat === 'ORDER' || mat === 'CAPITAL' || mat === 'CORPORATE_ACTION' || mat === 'SALES_UPDATE') && !isNewspaper && !isBoardMeeting && !isConcall && !isSast && !isTradingWindow && !isDebtPaper;
  const isRoutineFiling = !isRealCatalyst && (isNewspaper || isBoardMeeting || isConcall || isSast || isTradingWindow || isDebtPaper || c.tradeStatus === 'ROUTINE_DISCLOSURE' || mat === 'ROUTINE' || mat === 'BOARD');"""

    # Normalize line endings for replacement
    content_norm = content.replace('\r\n', '\n')
    t1_norm = target1.replace('\r\n', '\n')
    t2_norm = target2.replace('\r\n', '\n')
    t3_norm = target3.replace('\r\n', '\n')
    t4_norm = target4.replace('\r\n', '\n')

    count1 = content_norm.count(t1_norm)
    count2 = content_norm.count(t2_norm)
    count3 = content_norm.count(t3_norm)
    count4 = content_norm.count(t4_norm)

    print(f"Match counts: t1={count1}, t2={count2}, t3={count3}, t4={count4}")
    if count1 != 1 or count2 != 1 or count3 != 1 or count4 != 1:
        print("ERROR: Target mismatch!")
        sys.exit(1)

    content_norm = content_norm.replace(t1_norm, replacement1.replace('\r\n', '\n'))
    content_norm = content_norm.replace(t2_norm, replacement2.replace('\r\n', '\n'))
    content_norm = content_norm.replace(t3_norm, replacement3.replace('\r\n', '\n'))
    content_norm = content_norm.replace(t4_norm, replacement4.replace('\r\n', '\n'))

    with open(path, 'w', encoding='utf-8') as f:
        f.write(content_norm)
    print("SUCCESS: preMarketCatalysts.js patched cleanly!")

if __name__ == '__main__':
    patch_file()
