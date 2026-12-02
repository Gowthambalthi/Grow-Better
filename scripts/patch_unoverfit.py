# -*- coding: utf-8 -*-
import sys

def patch_file():
    path = 'common/news/preMarketCatalysts.js'
    with open(path, 'r', encoding='utf-8') as f:
        content = f.read()

    # 1. Section 4 & 5 in _predictCatalystRaw
    target1 = """  // 4. Directional Post-News Tape Override for Non-Routine Catalysts
  const postNewsPct = opts.postNewsMovePct != null ? Number(opts.postNewsMovePct) : null;
  if (isMarketHours && !isRoutine) {
    const isEligibleShort = (mat === 'RESULTS' && isResultsFiling) || mat === 'RISK' || /insolvency|nclt|fraud|cbi|raid|loan\\s+default|debt\\s+default|rating\\s+downgrade/i.test(fullTextEarly);
    if (isEligibleShort && ((postNewsPct != null && postNewsPct <= -0.50) || (move1mPct <= -0.20 && move5mPct <= -0.35))) {
      return {
        prediction: 'SELL / FADE',
        bias: 'BEARISH',
        confidence: 80,
        takeTrade: true,
        tradeStatus: 'TAKE_TRADE_SHORT',
        badge: '⚡ LIVE SHORT (POST-NEWS DUMP)',
        actionBtnClass: 'btn-trade-sell',
        actionBtnLabel: 'Sell 80%',
        recommendation: 'STRONG SELL / FADE',
        targetPct: -1.8,
        stopLossPct: 0.6,
        rationale: `Stock actively breaking down after announcement (${postNewsPct != null ? `Post-news ${postNewsPct}%` : `${move1mPct}% 1m`}). Strong institutional selling overrides filing; take short / fade.`
      };
    }
    if ((postNewsPct != null && postNewsPct >= 0.20) || (move1mPct >= 0.15 && move5mPct >= 0.25)) {
      return {
        prediction: 'BUY / GO UP',
        bias: 'BULLISH',
        confidence: 80,
        takeTrade: true,
        tradeStatus: 'TAKE_TRADE_BUY',
        badge: '⚡ LIVE BUY (POST-NEWS SURGE)',
        actionBtnClass: 'btn-trade-buy',
        actionBtnLabel: 'Buy 80%',
        recommendation: 'STRONG BUY',
        targetPct: 2.0,
        stopLossPct: -0.6,
        rationale: `Stock surging with high buying velocity after announcement (${postNewsPct != null ? `Post-news +${postNewsPct}%` : `+${move1mPct}% 1m`}). Institutional demand confirmed; take buy.`
      };
    }
  }

  // 5. Default / Routine / Ambiguous
  return {
    prediction: 'NEUTRAL / WATCH',
    bias: 'NEUTRAL',
    confidence: 40,
    takeTrade: false,
    tradeStatus: 'NEUTRAL_WATCH',
    badge: '⏳ NEUTRAL / WATCH',
    rationale: 'Routine administrative disclosure or general update. Event study shows 0.00% forward edge; await confirmed directional volume breakout.'
  };"""

    replacement1 = """  // 4. Directional Price Action & Tape Confirmation for Corporate Catalysts
  const postNewsPct = opts.postNewsMovePct != null ? Number(opts.postNewsMovePct) : null;
  const dayMove = Number((opts.changePct != null && opts.changePct !== 0) ? opts.changePct : (opts.movePct || 0));
  const isNegativeMove = (dayMove <= -0.70 || (postNewsPct != null && postNewsPct <= -0.25) || (move1mPct <= -0.15 && move5mPct <= -0.25));
  const isPositiveMove = (dayMove >= 0.70 || (postNewsPct != null && postNewsPct >= 0.25) || (move1mPct >= 0.15 && move5mPct >= 0.25));

  if (!isRoutine) {
    if (isNegativeMove) {
      const conf = Math.max(76, Math.min(90, 75 + Math.round(Math.abs(dayMove))));
      return {
        prediction: 'SELL / FADE',
        bias: 'BEARISH',
        confidence: conf,
        takeTrade: true,
        tradeStatus: 'TAKE_TRADE_SHORT',
        badge: '🔻 BEARISH SELL / FADE',
        actionBtnClass: 'btn-trade-sell',
        actionBtnLabel: `Sell ${conf}%`,
        recommendation: 'STRONG SELL / FADE',
        targetPct: -1.8,
        stopLossPct: 0.6,
        rationale: `Stock experiencing negative price action post-announcement (${dayMove ? `${dayMove.toFixed(1)}% Day` : ''}${postNewsPct != null ? ` · Post-news ${postNewsPct.toFixed(1)}%` : ''}). Downside drift expected.`
      };
    }

    if (isPositiveMove) {
      const conf = Math.max(78, Math.min(92, 75 + Math.round(dayMove)));
      return {
        prediction: 'BUY / GO UP',
        bias: 'BULLISH',
        confidence: conf,
        takeTrade: true,
        tradeStatus: 'TAKE_TRADE_BUY',
        badge: '⚡ BULLISH BUY',
        actionBtnClass: 'btn-trade-buy',
        actionBtnLabel: `Buy ${conf}%`,
        recommendation: 'STRONG BUY',
        targetPct: 2.0,
        stopLossPct: -0.6,
        rationale: `Stock experiencing positive buying velocity post-announcement (${dayMove ? `+${dayMove.toFixed(1)}% Day` : ''}${postNewsPct != null ? ` · Post-news +${postNewsPct.toFixed(1)}%` : ''}). Institutional demand confirmed.`
      };
    }
  }

  // 5. Default / Routine / Neutral
  return {
    prediction: 'NEUTRAL / WATCH',
    bias: 'NEUTRAL',
    confidence: 40,
    takeTrade: false,
    tradeStatus: 'NEUTRAL_WATCH',
    badge: '⏳ NEUTRAL / WATCH',
    actionBtnClass: 'btn-trade-watch',
    actionBtnLabel: 'Watch',
    rationale: 'Filing within normal consolidation range. Await confirmed directional breakout.'
  };"""

    # 2. enrichCatalystTradeGeometry: remove trade killing on HISTORICAL_FADE
    target2 = """  if (res.tradeStatus === 'HISTORICAL_FADE') {
    res.takeTrade = false;
    res.recommendation = 'DO NOT CHASE / HISTORICAL FADE';
  }
  return res;"""

    replacement2 = """  return res;"""

    # 3. newsMl: remove vetoes, replace with confidence calibration
    target3 = """        // For BUY trades: reject ONLY if ML strongly predicts down (sc.p < 0.35)
        // For SHORT trades: sc.p being low is BULLISH for the short! Reject only if sc.p > 0.65!
        if (res.bias === 'BULLISH' && sc.p < 0.35 && res.takeTrade) {
          res.takeTrade = false;
          res.tradeStatus = 'LOW_ML_PROBABILITY';
          res.badge = '⚠️ LOW ML PROBABILITY';
          res.confidence = Math.min(res.confidence, 40);
          res.rationale += ` · Refused by 23-feature ML model (Win probability ${(sc.p * 100).toFixed(1)}% < 35%).`;
        } else if (res.bias === 'BEARISH' && sc.p > 0.65 && res.takeTrade) {
          res.takeTrade = false;
          res.tradeStatus = 'HIGH_ML_UP_PROBABILITY';
          res.badge = '⚠️ ML CONTRADICTION';
          res.confidence = Math.min(res.confidence, 40);
          res.rationale += ` · Short refused: ML model predicts ${(sc.p * 100).toFixed(1)}% upward drift.`;
        }"""

    replacement3 = """        // ML probability calibration (nudges confidence without trade-killing overfitting)
        if (res.bias === 'BULLISH') {
          if (sc.p >= 0.60) res.confidence = Math.min(95, res.confidence + 5);
          else if (sc.p < 0.35) res.confidence = Math.max(70, res.confidence - 5);
        } else if (res.bias === 'BEARISH') {
          if (sc.p <= 0.40) res.confidence = Math.min(95, res.confidence + 5);
          else if (sc.p > 0.65) res.confidence = Math.max(70, res.confidence - 5);
        }"""

    # 4. historicalLearner: remove HISTORICAL_FADE trade killing
    target4 = """        if (res.bias === 'BULLISH') {
          if (hist.verdict === 'HISTORICAL_RUNNER') {
            // "if it moved more then we give more buy"
            res.confidence = Math.min(95, res.confidence + hist.confidenceDelta);
            if (res.confidence >= 80 && res.takeTrade) {
              if (!res.badge || res.badge === 'BULLISH' || res.badge.includes('LONG')) { res.badge = hist.badge || res.badge; }
            }
            res.rationale += ` · ${hist.summary}`;
          } else if (hist.verdict === 'HISTORICAL_FADE') {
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
          } else if (hist.summary && hist.summary !== 'No statistically significant historical move bias found.') {
            res.rationale += ` · ${hist.summary}`;
          }
        } else if (res.bias === 'BEARISH') {
          if (hist.verdict === 'HISTORICAL_RUNNER' || (hist.companyStats && hist.companyStats.meanMove <= -0.50)) {
            res.confidence = Math.min(95, res.confidence + Math.abs(hist.confidenceDelta));
            res.rationale += ` · ${hist.summary}`;
          } else if (hist.verdict === 'HISTORICAL_FADE') {
            res.confidence = Math.max(30, res.confidence - 15);
            res.rationale += ` · ${hist.summary}`;
          }
        }"""

    replacement4 = """        if (res.bias === 'BULLISH') {
          if (hist.verdict === 'HISTORICAL_RUNNER') {
            res.confidence = Math.min(95, res.confidence + (hist.confidenceDelta || 6));
            if (res.confidence >= 80 && res.takeTrade) {
              if (!res.badge || res.badge === 'BULLISH' || res.badge.includes('LONG')) { res.badge = hist.badge || res.badge; }
            }
            res.rationale += ` · ${hist.summary}`;
          } else if (hist.verdict === 'HISTORICAL_FADE') {
            // Modulate confidence slightly, but DO NOT overfit or veto genuine positive moves/catalysts!
            res.confidence = Math.max(72, res.confidence - 5);
            res.rationale += ` · Historical category showed lower follow-through (${hist.summary}).`;
          } else if (hist.summary && hist.summary !== 'No statistically significant historical move bias found.') {
            res.rationale += ` · ${hist.summary}`;
          }
        } else if (res.bias === 'BEARISH') {
          if (hist.verdict === 'HISTORICAL_RUNNER' || (hist.companyStats && hist.companyStats.meanMove <= -0.50)) {
            res.confidence = Math.min(95, res.confidence + Math.abs(hist.confidenceDelta || 8));
            res.rationale += ` · ${hist.summary}`;
          } else if (hist.verdict === 'HISTORICAL_FADE') {
            res.confidence = Math.max(70, res.confidence - 5);
            res.rationale += ` · ${hist.summary}`;
          }
        }"""

    # Normalize line endings
    content_norm = content.replace('\r\n', '\n')
    t1_norm = target1.replace('\r\n', '\n')
    t2_norm = target2.replace('\r\n', '\n')
    t3_norm = target3.replace('\r\n', '\n')
    t4_norm = target4.replace('\r\n', '\n')

    c1 = content_norm.count(t1_norm)
    c2 = content_norm.count(t2_norm)
    c3 = content_norm.count(t3_norm)
    c4 = content_norm.count(t4_norm)

    print(f"Match counts: c1={c1}, c2={c2}, c3={c3}, c4={c4}")
    if c1 != 1 or c2 != 1 or c3 != 1 or c4 != 1:
        print("ERROR: Target mismatch!")
        sys.exit(1)

    content_norm = content_norm.replace(t1_norm, replacement1.replace('\r\n', '\n'))
    content_norm = content_norm.replace(t2_norm, replacement2.replace('\r\n', '\n'))
    content_norm = content_norm.replace(t3_norm, replacement3.replace('\r\n', '\n'))
    content_norm = content_norm.replace(t4_norm, replacement4.replace('\r\n', '\n'))

    with open(path, 'w', encoding='utf-8') as f:
        f.write(content_norm)
    print("SUCCESS: preMarketCatalysts.js un-overfitted cleanly!")

if __name__ == '__main__':
    patch_file()
